"""اختبارات «حاسبتي الأجازات» (المرحلة 6، القرار 36) — النموذج 1 (تقريرا الأكسس ``HissapAgaza`` / ``HissapAgaza1``):

إجمالي الرصيد بالشهر = DateDiff('m') × 2.5 · بالأيام = (الأيام + 1) × 30 ÷ 365 · الرصيد المستحق = إجمالي الرصيد + الإضافي
«إضافة للرصيد» − الأجازات «راتب مقدم» (و«بدون راتب مقدم» للعلم) · **الحركات حتى تاريخ الاستحقاق فقط** · الافتراضي اليوم و«النشطون
فقط» · شاشتان مستقلّتان بصلاحيات ``rep.rep_leave_calc_month.*`` / ``rep.rep_leave_calc_days.*`` · طباعة A4 بالعرض · Excel.
كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from openpyxl import load_workbook

from app.database import db as dbm
from app.database import migrator
from app.repositories.leave_calc_repository import LeaveCalcFilters
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.auth_service import AuthService
from app.services.errors import PermissionDenied
from app.services.leave_calc_service import (LeaveCalcService, compute, default_filters, due_date, earned_days, groups_of,
                                             totals_of)
from app.services.navigation_service import find_item, menu_tree
from app.services.permissions_sync_service import PermissionsSyncService
from app.ui.common import messages
from app.ui.common import print_choices as pc
from app.ui.common import report_columns as rc
from app.ui.common.leave_calc_columns import days_text
from app.ui.common.leave_calc_print import LeaveCalcPrint, build_leave_calc_html
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens.leave_calc_screen import INACTIVE_MARK, NO_HIRE_TEXT, LeaveCalcDaysScreen, LeaveCalcMonthScreen
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_movement_reports import headers, login_with, table_texts

TODAY = dt.date(2026, 12, 13)
D = dt.date
TITLES = {"month": "حاسبة الأجازات بالشهر", "days": "حاسبة الأجازات بالأيام"}
TARGETS = {"month": "rep_leave_calc_month", "days": "rep_leave_calc_days"}
MONTH_TITLES = ["م", "الكود", "الموظف", "القسم", "تاريخ التعيين", "الأشهر", "إجمالي الرصيد", "إجمالي الإضافي", "أجازة برصيد",
                "الرصيد المستحق", "أجازة بدون رصيد"]


@pytest.fixture()
def env(qapp, temp_db, monkeypatch, tmp_path):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    seed(temp_db)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)
    monkeypatch.setattr(rc, "prefs_path", lambda: tmp_path / "report_columns.json")
    monkeypatch.setattr(pc, "choices_path", lambda: tmp_path / "print_choices.json")
    shown: list[str] = []
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "warn", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    yield {"db": temp_db, "shown": shown, "tmp": tmp_path}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def seed(db) -> None:  # noqa: ANN001
    """5 موظفين: (1) نشط عُيِّن 31/01/2026 بإضافي وأجازات قبل تاريخ الاستحقاق وبعده · (2) نشط أخذ أكثر من رصيده ·
    (3) غير نشط · (4) نشط بلا تاريخ تعيين ولا قسم · (5) نشط يُعيَّن بعد تاريخ الاستحقاق."""
    db.execute("INSERT INTO hr.employee_statuses (name) VALUES ('نشط'), ('غير نشط')")
    db.execute("INSERT INTO hr.departments (name) VALUES ('المطبخ - K'), ('الإدارة - M')")
    db.execute("INSERT INTO hr.nationalities (name) VALUES ('الهند'), ('مصر')")
    db.execute("INSERT INTO hr.leave_types (name, is_deducted, is_not_deducted) VALUES ('سنوية', true, false), "
               "('بدون راتب', false, true)")
    for name, dept, nat, status, hire in (("حنيف الرحمن", 1, 1, 1, "2026-01-31"), ("أحمد عبد السلام", 2, 2, 1, "2025-12-01"),
                                          ("خالد مجمل", 1, 1, 2, "2024-01-01"), ("سارة علي", None, None, 1, None),
                                          ("مراد جديد", 2, 2, 1, "2027-02-01")):
        db.execute("INSERT INTO hr.employees (full_name, department_id, nationality_id, status_id, hire_date, basic_salary) "
                   "VALUES (%s,%s,%s,%s,%s, 1000)", [name, dept, nat, status, hire])
    # الإضافي: «للرصيد» 3 أيام قبل الاستحقاق و2 بعده، و«للراتب» 4 أيام (لا يدخل الرصيد)
    db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days, day_wage) VALUES "
               "('2026-06-01', 1, 'إضافة للرصيد', 3, 0), ('2027-01-05', 1, 'إضافة للرصيد', 2, 0), "
               "('2026-06-02', 1, 'إضافة للراتب', 4, 40), ('2025-01-01', 3, 'إضافة للرصيد', 6, 0)")
    # الأجازات: «راتب مقدم» 5 أيام قبل الاستحقاق و3 بعده، و«بدون» يومان — وللموظف 2 أجازة 40 يومًا
    db.execute("INSERT INTO hr.leaves (entry_date, employee_id, leave_type_id, start_date, end_date, daily_wage, salary_advance, "
               "no_salary_advance) VALUES ('2026-07-01', 1, 1, '2026-07-01', '2026-07-05', 0, true, false), "
               "('2026-08-01', 1, 2, '2026-08-01', '2026-08-02', 0, false, true), "
               "('2027-01-10', 1, 1, '2027-01-10', '2027-01-12', 0, true, false), "
               "('2026-03-01', 2, 1, '2026-03-01', '2026-04-09', 0, true, false)")


def service(db, method: str = "month") -> LeaveCalcService:  # noqa: ANN001
    return LeaveCalcService(method, db)


def by_name(rows) -> dict[str, dict]:
    return {r["employee_name"]: r for r in rows}


# ---- القائمة والصلاحيات ---------------------------------------------------------------------------
@pytest.mark.parametrize("method", ["month", "days"])
def test_each_calculator_is_its_own_menu_button(method):
    target = TARGETS[method]
    t = reg.find_target("rep", target)
    assert t.kind == "report" and t.menu and t.action_codes() == ("view", "preview", "print", "export")
    assert target in SCREEN_FACTORIES and t.name_ar == TITLES[method]
    assert find_item(menu_tree(), target)["title"] == TITLES[method]
    assert find_item(menu_tree(lambda code: code != f"rep.{target}.view"), target) is None


def test_each_calculator_has_its_own_permissions(env):
    db = env["db"]
    login_with(db, ["rep.rep_leave_calc_month.view"])
    assert service(db, "month").listing(default_filters(TODAY))
    with pytest.raises(PermissionDenied):
        service(db, "days").listing(default_filters(TODAY))              # «بالشهر» لا تفتح «بالأيام»
    for action in ("preview", "print", "export"):
        with pytest.raises(PermissionDenied):
            service(db, "month").full_rows(action, default_filters(TODAY))
    with pytest.raises(ValueError):
        service(db, "month").full_rows("delete", default_filters(TODAY))
    screen = LeaveCalcMonthScreen(today=TODAY)
    assert not any(b.isEnabled() for b in (screen.preview_button, screen.print_button, screen.pdf_button,
                                           screen.excel_button, screen.print_options_button))
    login_with(db, ["rep.rep_leave_calc_days.view", "rep.rep_leave_calc_days.export"], "u2")
    assert service(db, "days").full_rows("export", default_filters(TODAY))
    with pytest.raises(PermissionDenied):
        service(db, "month").listing(default_filters(TODAY))
    with pytest.raises(ValueError):
        LeaveCalcService("weeks", db)


# ---- الحساب -------------------------------------------------------------------------------------------
def test_month_formula_matches_leaves_screen(env):
    rows = by_name(service(env["db"], "month").listing(LeaveCalcFilters(due_date=TODAY)))
    r = rows["حنيف الرحمن"]
    assert r["months"] == 11 and r["earned"] == 27.5                    # DateDiff('m', 31/01, 13/12) = 11 × 2.5
    assert (r["overtime_days"], r["paid_days"], r["unpaid_days"]) == (3, 5, 2)   # «للراتب» وما بعد الاستحقاق لا يدخلان
    assert r["balance"] == 27.5 + 3 - 5                                 # «بدون راتب مقدم» لا تُخصم
    assert rows["أحمد عبد السلام"]["balance"] == 12 * 2.5 - 40 and rows["أحمد عبد السلام"]["balance"] < 0
    assert rows["سارة علي"]["earned"] is None and rows["سارة علي"]["balance"] is None   # بلا تاريخ تعيين
    assert rows["مراد جديد"]["months"] == 0 and rows["مراد جديد"]["balance"] == 0       # يُعيَّن بعد الاستحقاق


def test_days_formula_like_access(env):
    rows = by_name(service(env["db"], "days").listing(LeaveCalcFilters(due_date=TODAY)))
    r = rows["حنيف الرحمن"]
    assert r["days"] == (TODAY - D(2026, 1, 31)).days + 1 == 317
    assert r["earned"] == round(317 * 30 / 365, 2) == 26.05 and r["balance"] == round(26.05 + 3 - 5, 2)
    assert "months" not in r and rows["مراد جديد"]["days"] == 0


def test_movements_after_due_date_are_not_counted(env):
    svc = service(env["db"], "month")
    later = by_name(svc.listing(LeaveCalcFilters(due_date=D(2027, 1, 31))))["حنيف الرحمن"]
    assert (later["overtime_days"], later["paid_days"], later["months"]) == (5, 8, 12)
    early = by_name(svc.listing(LeaveCalcFilters(due_date=D(2026, 6, 30))))["حنيف الرحمن"]
    assert (early["overtime_days"], early["paid_days"], early["balance"]) == (3, 0, 5 * 2.5 + 3)


def test_earned_days_and_helpers():
    assert earned_days("month", D(2026, 11, 30), D(2026, 12, 1)) == (1, 2.5)     # حدود الشهور كالأكسس
    assert earned_days("days", D(2026, 11, 30), D(2026, 12, 1)) == (2, round(2 * 30 / 365, 2))
    assert earned_days("month", D(2027, 1, 1), D(2026, 12, 1)) == (0, 0)
    assert due_date("month_end", TODAY) == D(2026, 12, 31) and due_date("month_end", D(2027, 2, 3)) == D(2027, 2, 28)
    assert due_date("year_end", TODAY) == D(2026, 12, 31) and due_date("today", TODAY) == TODAY
    assert default_filters(TODAY).due_date == TODAY and default_filters(TODAY).active_only is True
    row = compute({"hire_date": dt.datetime(2026, 1, 1, 8, 0), "overtime_days": None, "paid_days": "4", "unpaid_days": 0,
                   "inactive": None}, "month", D(2026, 3, 5))
    assert row["balance"] == 1 and row["inactive"] is False
    t = totals_of([row, compute({"hire_date": None, "inactive": True}, "month", TODAY)])
    assert t["employees"] == 2 and t["no_hire"] == 1 and t["inactive"] == 1 and t["balance"] == 1
    assert days_text(None) == "—" and days_text(105.5) == "105.5" and days_text(1731.0) == "1,731"
    assert days_text(26.05, 2) == "26.05" and days_text(-10) == "-10"


# ---- الموظفون والفلاتر والتجميع ------------------------------------------------------------------------
def test_active_only_and_filters(env):
    svc = service(env["db"])
    names = lambda **kw: [r["employee_name"] for r in svc.listing(LeaveCalcFilters(due_date=TODAY, **kw))]  # noqa: E731
    assert names() == ["حنيف الرحمن", "أحمد عبد السلام", "سارة علي", "مراد جديد"]
    assert "خالد مجمل" in names(active_only=False)
    assert names(department_id=1, active_only=False) == ["حنيف الرحمن", "خالد مجمل"]
    assert names(nationality_id=2) == ["أحمد عبد السلام", "مراد جديد"]
    assert names(employee_id=2) == ["أحمد عبد السلام"]
    assert names(search="الرحمن") == ["حنيف الرحمن"] and names(search="4") == ["سارة علي"]


def test_grouping(env):
    rows = service(env["db"]).listing(LeaveCalcFilters(due_date=TODAY, active_only=False), "department")
    assert [(r["department_name"], r["seq"]) for r in rows][:3] == [("الإدارة - M", 1), ("الإدارة - M", 2), ("المطبخ - K", 1)]
    groups = {g["label"]: g for g in groups_of(rows, "department")}
    assert groups["الإدارة - M"]["balance"] == -10 and groups["بلا قسم"]["no_hire"] == 1
    assert groups_of(rows, "department", by_balance=True)[0]["label"] == "المطبخ - K"
    with pytest.raises(ValueError):
        service(env["db"]).listing(default_filters(TODAY), "month")


# ---- الشاشتان ----------------------------------------------------------------------------------------------
def test_month_screen_defaults_and_access_columns(env):
    screen = LeaveCalcMonthScreen(today=TODAY)
    assert screen.windowTitle().endswith("حاسبة الأجازات بالشهر") and screen.REPORT_KEY == "rep_leave_calc_month"
    assert screen.due_value() == TODAY and screen.chips["today"].isChecked() and screen.active_only.isChecked()
    assert headers(screen) == MONTH_TITLES and screen.group == "none"
    first = table_texts(screen, 0)
    assert first[2] == "حنيف الرحمن" and first[4] == "31/01/2026" and first[5] == "11" and first[9] == "25.5"
    sara = next(table_texts(screen, r) for r in range(screen.table.rowCount()) if table_texts(screen, r)[2] == "سارة علي")
    assert sara[4] == NO_HIRE_TEXT and sara[9] == "—"
    last = table_texts(screen, screen.table.rowCount() - 1)
    assert last[0] == "الإجمالي — 4 موظفًا" and last[9] == "15.5"               # 25.5 − 10 + 0
    assert screen.cards["balance"].value.text() == "15.5" and "1 بالسالب" in screen.cards["balance"].sub.text()
    assert "1 بلا تاريخ تعيين" in screen.cards["employees"].sub.text()
    screen.active_only.setChecked(False)
    names = [table_texts(screen, r)[2] for r in range(screen.table.rowCount() - 1)]
    assert "خالد مجمل" + INACTIVE_MARK in names


def test_days_screen_uses_days_column_and_decimals(env):
    screen = LeaveCalcDaysScreen(today=TODAY)
    assert screen.REPORT_KEY == "rep_leave_calc_days" and headers(screen)[5] == "الأيام"
    first = table_texts(screen, 0)
    assert first[5] == "317" and first[6] == "26.05" and first[9] == "24.05"


def test_due_chips_and_grouping_on_screen(env):
    screen = LeaveCalcMonthScreen(today=TODAY)
    screen.set_due("month_end")
    assert screen.due_value() == D(2026, 12, 31) and screen.chips["month_end"].isChecked()
    assert screen.chips["year_end"].isChecked() and not screen.chips["today"].isChecked()   # 31/12 = آخر الشهر والسنة
    screen.due.set_value(D(2026, 6, 30))
    assert not any(c.isChecked() for c in screen.chips.values())
    assert by_name(screen.rows)["حنيف الرحمن"]["paid_days"] == 0
    screen.set_group("department")
    texts = [table_texts(screen, r) for r in range(screen.table.rowCount())]
    assert "القسم" not in headers(screen)
    assert texts[0][0].startswith("▾ الإدارة - M — 2 موظف") and texts[3][0] == "إجمالي الإدارة - M"
    screen.reset_filters()
    assert screen.group == "none" and screen.due_value() == TODAY


# ---- الطباعة وExcel -------------------------------------------------------------------------------------------
def test_print_is_landscape_and_follows_print_columns(env):
    screen = LeaveCalcMonthScreen(today=TODAY)
    html = screen.build_html("preview")
    assert "size: A4 landscape" in html and "حاسبة الأجازات بالشهر" in html and "13/12/2026" in html
    assert "الأشهر من التعيين × 2.5" in html and "أجازة بدون رصيد" in html and "ملخّص حسب القسم" not in html
    order, shown, printed = screen.prefs.defaults()
    screen.prefs.set(order, shown, printed - {"unpaid_days"})                  # اختيار أعمدة الطباعة يؤثّر في الورقة
    html = screen.build_html("print")
    assert "<th>أجازة بدون رصيد</th>" not in html and "أجازة بدون رصيد" in headers(screen)
    choices = screen.print_choices()
    choices.hidden = set()
    assert "ملخّص حسب الجنسية" in screen.build_html("preview", choices)
    screen.set_group("department")
    assert "إجمالي المطبخ - K" in screen.build_html("print")


def test_print_days_and_empty(env):
    screen = LeaveCalcDaysScreen(today=TODAY)
    html = screen.build_html("preview")
    assert "(الأيام من التعيين × 30) ÷ 365" in html and "26.05" in html
    empty = build_leave_calc_html(LeaveCalcPrint(screen.spec, screen.prefs.print_columns(), [], totals_of([]), TODAY))
    assert "لا يوجد موظفون بهذا الفلتر" in empty


def test_excel_export(env):
    screen = LeaveCalcMonthScreen(today=TODAY)
    path = env["tmp"] / "leave_calc.xlsx"
    assert screen.export_to(path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["رصيد الأجازات", "ملخّص حسب القسم", "ملخّص حسب الجنسية"]
    ws = wb["رصيد الأجازات"]
    assert [ws.cell(6, c).value for c in range(1, 12)] == MONTH_TITLES
    assert ws.cell(7, 3).value == "حنيف الرحمن" and ws.cell(7, 10).value == 25.5
    assert str(ws.cell(11, 10).value).startswith("=SUBTOTAL(109,J7:J10)")
    assert env["shown"][-1] == "صُدِّر 4 موظفًا."
