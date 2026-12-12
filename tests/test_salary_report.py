"""اختبارات «تقرير الرواتب» (المرحلة 6، القرار 35) — النموذج 2 «مسيّر الرواتب» (تقرير الأكسس ``reteb2`` / استعلام ``Rateb``):

الصافي = الأساسي (من سجلّ الراتب للشهر) + السكن + المواصلات + أخرى + الإضافي «إضافة للراتب» + المكافآت − الغيابات −
الخصومات − السلف (الإجمالي) − الأجازات «راتب مقدم» · شهر واحد (الافتراضي الحالي) · «النشطون فقط» معلَّمة ومعها غير النشط
الذي عليه حركة · تجميع بالقسم/الجنسية · رأس «الاستحقاقات | الاستقطاعات» · طباعة A4 بالعرض · Excel · صلاحيات ``rep.rep_salaries.*``.
كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from openpyxl import load_workbook

from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.auth_service import AuthService
from app.services.errors import PermissionDenied
from app.services.navigation_service import find_item, menu_tree
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.salary_report_service import (SalaryFilters, SalaryReportService, compute, default_filters, groups_of,
                                                period_month, totals_of)
from app.ui.common import messages
from app.ui.common import print_choices as pc
from app.ui.common import report_columns as rc
from app.ui.common.salary_report_columns import band_runs, salary_columns
from app.ui.common.salary_report_print import SalaryReportPrint, build_salary_html, head_html
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens.salary_report_screen import INACTIVE_MARK, SalaryReportScreen
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_movement_reports import headers, login_with, table_texts

TODAY = dt.date(2026, 12, 12)
D = dt.date
DEC, NOV = D(2026, 12, 1), D(2026, 11, 1)
DEFAULT_TITLES = ["م", "الكود", "الموظف", "القسم", "الراتب", "الإضافي", "المكافآت", "الغيابات", "الخصومات", "السلف",
                  "الأجازات", "صافي الراتب"]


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
    """4 موظفين: (1) نشط بسجلّ راتب يتغيّر في ديسمبر · (2) نشط بلا سجلّ · (3) غير نشط عليه مكافأة في ديسمبر ·
    (4) غير نشط بلا قسم ولا حركة — وحركات ديسمبر ونوفمبر بكلّ الأنواع (ومنها ما لا يدخل الراتب)."""
    db.execute("INSERT INTO hr.employee_statuses (name) VALUES ('نشط'), ('غير نشط')")
    db.execute("INSERT INTO hr.departments (name) VALUES ('المطبخ - K'), ('الإدارة - M')")
    db.execute("INSERT INTO hr.nationalities (name) VALUES ('الهند'), ('مصر')")
    db.execute("INSERT INTO hr.leave_types (name, is_deducted, is_not_deducted) VALUES ('سنوية', true, false)")
    for name, dept, nat, status, basic, h, t, o in (("حنيف الرحمن", 1, 1, 1, 1000, 250, 250, 100),
                                                    ("أحمد عبد السلام", 2, 2, 1, 3000, 500, 500, 0),
                                                    ("خالد مجمل", 1, 1, 2, 500, 0, 0, 0),
                                                    ("سارة علي", None, None, 2, 0, 0, 0, 0)):
        db.execute("INSERT INTO hr.employees (full_name, department_id, nationality_id, status_id, basic_salary, "
                   "housing_allowance, transport_allowance, other_allowance) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                   [name, dept, nat, status, basic, h, t, o])
    db.execute("INSERT INTO hr.salary_history (employee_id, effective_from, basic_salary) VALUES "
               "(1, '2026-11-01', 800), (1, '2026-12-01', 1200)")
    # ديسمبر — الموظف 1: إضافي «للراتب» 100 و«للرصيد» 150 (لا يدخل) · مكافأة 200 · غياب 40 · خصم 30 · سلفة 100 + 20 ·
    # أجازة «راتب مقدم» يومان × 50 = 100 وأجازة بدونه 100 (لا تدخل)
    db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days, day_wage) VALUES "
               "('2026-12-03', 1, 'إضافة للراتب', 2, 50), ('2026-12-04', 1, 'إضافة للرصيد', 3, 50)")
    db.execute("INSERT INTO hr.bonuses (entry_date, employee_id, amount) VALUES ('2026-12-05', 1, 200), "
               "('2026-12-06', 3, 10), ('2026-11-20', 2, 70)")
    db.execute("INSERT INTO hr.absences (entry_date, employee_id, absence_days, daily_wage) VALUES ('2026-12-07', 1, 1, 40)")
    db.execute("INSERT INTO hr.deductions (entry_date, employee_id, amount) VALUES ('2026-12-08', 1, 30), "
               "('2026-12-09', 2, 500)")
    db.execute("INSERT INTO hr.advances (entry_date, employee_id, amount, other_amount) VALUES ('2026-12-10', 1, 100, 20)")
    db.execute("INSERT INTO hr.leaves (entry_date, employee_id, leave_type_id, start_date, end_date, daily_wage, salary_advance, "
               "no_salary_advance) VALUES ('2026-12-11', 1, 1, '2026-12-05', '2026-12-06', 50, true, false), "
               "('2026-12-11', 1, 1, '2026-12-15', '2026-12-16', 50, false, true)")


def service(db) -> SalaryReportService:  # noqa: ANN001
    return SalaryReportService(db)


def by_name(rows) -> dict[str, dict]:
    return {r["employee_name"]: r for r in rows}


def make_screen(**kw) -> SalaryReportScreen:
    return SalaryReportScreen(today=TODAY, **kw)


# ---- القائمة والصلاحيات ---------------------------------------------------------------------------
def test_salary_report_is_its_own_menu_button():
    t = reg.find_target("rep", "rep_salaries")
    assert t.kind == "report" and t.menu and t.action_codes() == ("view", "preview", "print", "export")
    assert "rep_salaries" in SCREEN_FACTORIES
    assert find_item(menu_tree(), "rep_salaries")["title"] == "تقرير الرواتب"
    assert find_item(menu_tree(lambda code: code != "rep.rep_salaries.view"), "rep_salaries") is None


def test_view_permission_required_and_outputs_need_their_own(env):
    db = env["db"]
    login_with(db, ["rep.rep_salaries.view"])
    svc = service(db)
    assert svc.listing(SalaryFilters(month=DEC))
    for action in ("preview", "print", "export"):
        with pytest.raises(PermissionDenied):
            svc.full_rows(action, SalaryFilters(month=DEC))
    with pytest.raises(ValueError):
        svc.full_rows("delete", SalaryFilters(month=DEC))
    screen = make_screen()
    assert not any(b.isEnabled() for b in (screen.preview_button, screen.print_button, screen.pdf_button,
                                           screen.excel_button, screen.print_options_button))
    login_with(db, ["rep.rep_salaries.preview"], "u2")
    with pytest.raises(PermissionDenied):
        svc.listing(SalaryFilters(month=DEC))


# ---- الحساب (معادلة الأكسس) -------------------------------------------------------------------------
def test_net_salary_follows_access_formula_with_basic_from_salary_history(env):
    rows = by_name(service(env["db"]).listing(SalaryFilters(month=DEC)))
    r = rows["حنيف الرحمن"]
    assert (r["basic_salary"], r["housing_allowance"], r["transport_allowance"], r["other_allowance"]) == (1200, 250, 250, 100)
    assert r["salary"] == 1800                                      # الأساسي من سجلّ الراتب لديسمبر (لا 1000 الحالي)
    assert (r["overtime"], r["bonuses"]) == (100, 200)              # «إضافة للرصيد» لا تدخل
    assert (r["absences"], r["deductions"], r["advances"], r["leaves"]) == (40, 30, 120, 100)   # السلفة بالإجمالي، والأجازة «راتب مقدم»
    assert (r["earnings_total"], r["deductions_total"], r["net_salary"]) == (2100, 290, 1810)
    assert rows["أحمد عبد السلام"]["net_salary"] == 4000 - 500     # بلا سجلّ راتب ← الأساسي من ملف الموظف
    nov = by_name(service(env["db"]).listing(SalaryFilters(month=NOV)))
    assert nov["حنيف الرحمن"]["basic_salary"] == 800 and nov["حنيف الرحمن"]["net_salary"] == 1400
    assert nov["أحمد عبد السلام"]["net_salary"] == 4070             # مكافأة نوفمبر في نوفمبر وحده


def test_compute_and_totals_helpers():
    row = compute({"basic_salary": 1000, "housing_allowance": 100, "transport_allowance": None, "other_allowance": 50,
                   "overtime": 20, "bonuses": 0, "absences": 300, "deductions": 0, "advances": 1000, "leaves": 0,
                   "inactive": None})
    assert row["salary"] == 1150 and row["net_salary"] == 1150 + 20 - 1300 and row["inactive"] is False
    t = totals_of([row, dict(row, inactive=True)])
    assert t["employees"] == 2 and t["inactive"] == 1 and t["negative"] == 2 and t["net_salary"] == 2 * row["net_salary"]


def test_month_is_required_and_defaults_to_current():
    assert default_filters(TODAY).month == DEC and default_filters(TODAY).active_only is True
    assert period_month("previous", TODAY) == NOV and period_month("previous", D(2027, 1, 9)) == DEC


# ---- الموظفون والفلاتر والتجميع ------------------------------------------------------------------------
def test_active_only_keeps_inactive_employee_with_movements(env):
    svc = service(env["db"])
    dec = by_name(svc.listing(SalaryFilters(month=DEC)))
    assert set(dec) == {"حنيف الرحمن", "أحمد عبد السلام", "خالد مجمل"}          # خالد غير نشط لكن عليه مكافأة
    assert dec["خالد مجمل"]["inactive"] and dec["خالد مجمل"]["net_salary"] == 510
    assert "خالد مجمل" not in by_name(svc.listing(SalaryFilters(month=NOV)))   # نوفمبر بلا حركة ← لا يظهر
    everyone = svc.listing(SalaryFilters(month=DEC, active_only=False))
    assert len(everyone) == 4 and by_name(everyone)["سارة علي"]["department_name"] == "بلا قسم"
    assert totals_of(svc.listing(SalaryFilters(month=DEC)))["net_salary"] == 1810 + 3500 + 510


def test_filters(env):
    svc = service(env["db"])
    names = lambda **kw: [r["employee_name"] for r in svc.listing(SalaryFilters(month=DEC, **kw))]  # noqa: E731
    assert names(department_id=1) == ["حنيف الرحمن", "خالد مجمل"]
    assert names(nationality_id=2) == ["أحمد عبد السلام"]
    assert names(employee_id=2) == ["أحمد عبد السلام"]
    assert names(search="الرحمن") == ["حنيف الرحمن"] and names(search="3") == ["خالد مجمل"]   # بالاسم أو الكود


def test_grouping_orders_by_group_and_restarts_numbering(env):
    rows = service(env["db"]).listing(SalaryFilters(month=DEC, active_only=False), "department")
    assert [(r["department_name"], r["seq"]) for r in rows] == [("الإدارة - M", 1), ("المطبخ - K", 1), ("المطبخ - K", 2),
                                                               ("بلا قسم", 1)]
    groups = {g["label"]: g for g in groups_of(rows, "department")}
    assert groups["المطبخ - K"]["employees"] == 2 and groups["المطبخ - K"]["net_salary"] == 1810 + 510
    assert [g["label"] for g in groups_of(rows, "department", by_net=True)][0] == "الإدارة - M"
    with pytest.raises(ValueError):
        service(env["db"]).listing(SalaryFilters(month=DEC), "month")


# ---- الشاشة ----------------------------------------------------------------------------------------------
def test_screen_defaults_and_access_columns(env):
    screen = make_screen()
    assert screen.month_value() == DEC and screen.chips["current"].isChecked() and screen.active_only.isChecked()
    assert screen.group == "none" and headers(screen) == DEFAULT_TITLES
    assert screen.header.banded() and screen.header.sizeHint().height() == 2 * screen.header.row_height()
    last = table_texts(screen, screen.table.rowCount() - 1)
    assert last[0] == "الإجمالي — 3 موظفًا" and last[-1] == "5,820.00"
    first = table_texts(screen, 0)
    assert first[2] == "حنيف الرحمن" and first[-1] == "1,810.00" and first[5] == "100.00"
    inactive = next(r for r in range(screen.table.rowCount()) if "خالد مجمل" in table_texts(screen, r)[2])
    assert table_texts(screen, inactive)[2] == "خالد مجمل" + INACTIVE_MARK
    assert screen.cards["net_salary"].value.text() == "5,820.00" and "1 غير نشط" in screen.cards["employees"].sub.text()


def test_screen_month_chips_and_grouping(env):
    screen = make_screen()
    screen.set_period("previous")
    assert screen.month_value() == NOV and screen.chips["previous"].isChecked() and not screen.chips["current"].isChecked()
    assert screen.totals["net_salary"] == 1400 + 4070
    screen.month.setCurrentIndex(11)                                  # ديسمبر يدويًّا ← يُعلَّم «الشهر الحالي»
    assert screen.chips["current"].isChecked() and screen.totals["employees"] == 3
    screen.set_group("department")
    texts = [table_texts(screen, r) for r in range(screen.table.rowCount())]
    assert "القسم" not in headers(screen)                            # عمود بُعد التجميع يُخفى
    assert texts[0][0].startswith("▾ الإدارة - M — 1 موظف") and texts[2][0] == "إجمالي الإدارة - M"
    assert texts[-1][0] == "الإجمالي — 3 موظفًا"
    screen.reset_filters()
    assert screen.group == "none" and screen.month_value() == DEC


def test_band_runs_follow_the_column_order():
    keys = [c.key for c in salary_columns() if c.screen]
    assert band_runs(keys) == [(None, 0, 1), (None, 1, 1), (None, 2, 1), (None, 3, 1), ("earn", 4, 3), ("ded", 7, 4),
                               (None, 11, 1)]
    assert band_runs(["salary", "absences", "overtime"]) == [("earn", 0, 1), ("ded", 1, 1), ("earn", 2, 1)]


def test_grouped_header_paints_bands_over_their_columns(env):
    screen = make_screen()
    screen.resize(1366, 768)
    screen.show()
    rects = dict(screen.header.band_rects())
    earn = [screen.header.sectionViewportPosition(i) for i in range(4, 7)]
    assert rects["earn"].left() == min(earn) and rects["earn"].height() == screen.header.height() // 2
    assert rects["ded"].width() == sum(screen.header.sectionSize(i) for i in range(7, 11))
    screen.close()


# ---- الطباعة وExcel -------------------------------------------------------------------------------------------
def test_print_is_landscape_with_band_header_and_signatures(env):
    screen = make_screen()
    html = screen.build_html("preview")
    assert "size: A4 landscape" in html and "الاستحقاقات" in html and "الاستقطاعات" in html
    assert "شهر ديسمبر 2026" in html and "(غير نشط)" in html and "إعداد" in html and "اعتماد" in html
    assert "ملخّص حسب القسم" not in html                                # الملخّصات اختيارية (مخفيّة افتراضيًّا)
    choices = screen.print_choices()
    choices.hidden = {"signatures"}
    html = screen.build_html("preview", choices)
    assert "ملخّص حسب القسم" in html and "ملخّص حسب الجنسية" in html and "مراجعة" not in html
    screen.set_group("department")
    assert "إجمالي المطبخ - K" in screen.build_html("print")


def test_print_head_without_amount_columns_and_empty_report(env):
    cols = [c for c in salary_columns() if c.key in ("seq", "employee_name", "net_salary")]
    assert "rowspan" not in head_html(cols)
    html = build_salary_html(SalaryReportPrint(cols, [], totals_of([])))
    assert "لا يوجد موظفون بهذا الفلتر" in html


def test_excel_export(env):
    screen = make_screen()
    path = env["tmp"] / "salaries.xlsx"
    assert screen.export_to(path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["الرواتب", "ملخّص حسب القسم", "ملخّص حسب الجنسية"]
    ws = wb["الرواتب"]
    assert [ws.cell(6, c).value for c in range(1, 13)] == DEFAULT_TITLES
    assert ws.cell(7, 3).value == "حنيف الرحمن" and ws.cell(7, 12).value == 1810
    assert str(ws.cell(10, 12).value).startswith("=SUBTOTAL(109,L7:L9)")
    assert env["shown"][-1] == "صُدِّر 3 موظفًا."
