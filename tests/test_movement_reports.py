"""اختبارات تقارير الحركات الخمسة (المرحلة 6، القرار 34): الغيابات · الخصومات · المكافآت · السلف · الأجازات —
**بتصميم «تقرير الوقت الإضافي» وسلوكه** (القرار 33): الفترة الافتراضية الشهر الحالي · كلّ الموظفين (و«النشطون فقط») ·
التجميع «بدون» وبالموظف/القسم/الجنسية/الشهر · كروت ملوّنة · الطباعة بالقالب «ب» (الأجازات A4 بالعرض) · Excel ·
صلاحيات ``rep.<التقرير>.*`` المستقلّة. كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from PySide6.QtCore import Qt

from app.database import db as dbm
from app.database import migrator
from app.repositories.movement_report_repository import MovementFilters
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.auth_service import AuthService
from app.services.errors import PermissionDenied
from app.services.movement_report_service import (ABSENCES, ADVANCES, BONUSES, DEDUCTIONS, LEAVES, SPECS,
                                                  MovementReportService, default_filters)
from app.services.navigation_service import find_item, menu_tree
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import html_print, messages
from app.ui.common import print_choices as pc
from app.ui.common import report_columns as rc
from app.ui.common.movement_report_columns import UI_SPECS
from app.ui.common.movement_report_print import MovementReportPrint, build_movement_html
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import movement_report_screen as screen_mod
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

TODAY = dt.date(2026, 12, 12)
D = dt.date
DEC = MovementFilters(date_from=D(2026, 12, 1), date_to=D(2026, 12, 31))
TARGETS = ("rep_absences", "rep_deductions", "rep_bonuses", "rep_advances", "rep_leaves")
TITLES = {"rep_absences": "تقرير الغيابات", "rep_deductions": "تقرير الخصومات", "rep_bonuses": "تقرير المكافآت",
          "rep_advances": "تقرير السلف", "rep_leaves": "تقرير الأجازات"}


@pytest.fixture()
def env(qapp, temp_db, monkeypatch, tmp_path):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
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


# (رقم القيد، التاريخ، الموظف، القيمة، ملاحظات) — خمس في ديسمبر 2026 وواحدة في نوفمبر وواحدة في 2025
MOVES = [(1, D(2026, 12, 3), 1, 100, "تأخير العيد"), (2, D(2026, 12, 6), 1, 50, "تأخير"), (3, D(2026, 12, 8), 2, 200, "مخالفة"),
         (4, D(2026, 11, 20), 2, 70, "نوفمبر"), (5, D(2026, 12, 10), 3, 30, None), (6, D(2026, 12, 11), 4, 80, "تصريح"),
         (7, D(2025, 12, 8), 1, 40, "العام الماضي")]


def seed(db) -> None:  # noqa: ANN001
    """4 موظفين (أحدهم غير نشط وآخر بلا قسم وجنسية) و7 حركات في كلّ جدول من الخمسة."""
    db.execute("INSERT INTO hr.employee_statuses (name) VALUES ('نشط'), ('غير نشط')")
    db.execute("INSERT INTO hr.departments (name) VALUES ('المطبخ - K'), ('الإدارة - M')")
    db.execute("INSERT INTO hr.nationalities (name) VALUES ('الهند'), ('مصر')")
    db.execute("INSERT INTO hr.leave_types (name, is_deducted, is_not_deducted) VALUES ('سنوية', true, false), "
               "('مرضية', false, true)")
    for name, dept, nat, status in (("حنيف الرحمن", 1, 1, 1), ("أحمد عبد السلام", 2, 2, 1), ("خالد مجمل", 1, 1, 2),
                                    ("سارة علي", None, None, None)):
        db.execute("INSERT INTO hr.employees (full_name, department_id, nationality_id, status_id, hire_date) "
                   "VALUES (%s,%s,%s,%s,%s)", [name, dept, nat, status, D(2020, 1, 15)])
    for no, day, emp, value, note in MOVES:
        for table in ("hr.deductions", "hr.bonuses"):
            db.execute(f"INSERT INTO {table} (entry_no, entry_date, employee_id, amount, notes) VALUES (%s,%s,%s,%s,%s)",
                       [no, day, emp, value, note])
        db.execute("INSERT INTO hr.advances (entry_no, entry_date, employee_id, amount, other_amount, notes) "
                   "VALUES (%s,%s,%s,%s,%s,%s)", [no, day, emp, value, 5 if no == 3 else 0, note])
        db.execute("INSERT INTO hr.absences (entry_no, entry_date, employee_id, absence_days, daily_wage, notes) "
                   "VALUES (%s,%s,%s,%s,%s,%s)", [no, day, emp, value / 50, 50, note])
        db.execute("INSERT INTO hr.leaves (entry_no, entry_date, employee_id, leave_type_id, start_date, end_date, daily_wage, "
                   "balance_before, balance_after, salary_advance, no_salary_advance, ticket_obtained, ticket_status, notes) "
                   "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                   [no, day, emp, 1 if no % 2 else 2, day, day + dt.timedelta(days=no - 1), 10, 30, 30 - no, no % 2 == 1,
                    no % 2 == 0, no == 3, "تم الحصول على تذكرة" if no == 3 else None, note])


def login_with(db, codes: list[str], username: str = "u1") -> None:  # noqa: ANN001
    SESSION.clear()
    assert AuthService(db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    perms = PermissionService(db)
    role = perms.create_role({"role_code": username.upper(), "role_name_ar": f"دور {username}"})
    ids = {p["permission_code"]: p["id"] for p in perms.repository.list_permissions()}
    perms.save_role_permissions(role, {ids[c]: True for c in codes})
    UserService(db, hasher=FAST).create_user({"username": username, "role_id": role}, "pw")
    SESSION.clear()
    assert AuthService(db, hasher=FAST).login(username, "pw").ok


def nos(rows) -> list[int]:
    return [r["entry_no"] for r in rows]


def make_screen(target: str, **kw):
    return screen_mod.SCREENS[target](today=TODAY, **kw)


def table_texts(screen, row: int) -> list[str]:
    return [screen.table.item(row, c).text() if screen.table.item(row, c) else "" for c in range(screen.table.columnCount())]


def headers(screen) -> list[str]:
    return [screen.table.horizontalHeaderItem(c).text() for c in range(screen.table.columnCount())]


# ---- القائمة والصلاحيات ---------------------------------------------------------------------------
@pytest.mark.parametrize("target", TARGETS)
def test_each_report_is_its_own_menu_button(target):
    t = reg.find_target("rep", target)
    assert t.kind == "report" and t.menu and t.action_codes() == ("view", "preview", "print", "export")
    assert target in SCREEN_FACTORIES and SPECS[target].title == TITLES[target] == UI_SPECS[target].title
    assert find_item(menu_tree(), target)["title"] == TITLES[target]
    assert find_item(menu_tree(lambda code: code != f"rep.{target}.view"), target) is None


def test_default_filters_are_current_month_and_all_employees():
    f = default_filters(TODAY)
    assert (f.date_from, f.date_to, f.employee_id, f.kind_id, f.active_only) == (D(2026, 12, 1), D(2026, 12, 31), None, None,
                                                                               False)


# ---- الخدمة ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("spec", [ABSENCES, DEDUCTIONS, BONUSES, ADVANCES, LEAVES], ids=lambda s: s.target)
def test_listing_filters_and_pagination_are_the_same_for_all(env, spec):
    seed(env["db"])
    service = MovementReportService(spec, env["db"])
    assert nos(service.listing(MovementFilters())) == [7, 4, 1, 2, 3, 5, 6]                    # التاريخ ثم القيد
    dec = service.listing(DEC)
    assert nos(dec) == [1, 2, 3, 5, 6] and [r["seq"] for r in dec] == [1, 2, 3, 4, 5]
    assert dec[-1]["department_name"] == "بلا قسم" and dec[-1]["nationality_name"] == "غير محدّد"

    def f(**kw):
        return nos(service.listing(MovementFilters(date_from=D(2026, 12, 1), date_to=D(2026, 12, 31), **kw)))

    assert f(employee_id=1) == [1, 2] and f(department_id=1) == [1, 2, 5] and f(nationality_id=2) == [3]
    assert f(active_only=True) == [1, 2, 3, 6]                                                   # بدون «غير نشط»
    assert f(search="العيد") == [1] and f(search="سارة") == [6] and f(search="%") == []
    assert nos(service.listing(MovementFilters(), None, 0, 3) + service.listing(MovementFilters(), None, 3, 3)) == [7, 4, 1, 2, 3, 5]
    listed = service.listing(DEC, "department")
    assert [r["department_name"] for r in listed] == ["الإدارة - M", "المطبخ - K", "المطبخ - K", "المطبخ - K", "بلا قسم"]
    assert [r["seq"] for r in listed] == [1, 1, 2, 3, 1]
    by_month = service.groups(MovementFilters(), "month")
    assert [(g["label"], g["entries"]) for g in by_month] == [("ديسمبر 2025", 1), ("نوفمبر 2026", 1), ("ديسمبر 2026", 5)]
    with pytest.raises(ValueError):
        service.listing(DEC, "bogus")


def test_absences_totals_days_amount_and_top(env):
    seed(env["db"])
    service = MovementReportService(ABSENCES, env["db"])
    t = service.totals(DEC)
    assert (t["entries"], t["employees"], t["days"], t["amount"]) == (5, 4, 9.2, 460.0)        # المبلغ = الأيام × الأجر
    assert (t["top_name"], t["top_value"]) == ("أحمد عبد السلام", 4.0)                               # الأكثر غيابًا بالأيام
    row = service.listing(DEC)[2]
    assert (row["days"], row["daily_wage"], row["amount"]) == (4.0, 50.0, 200.0)
    by_dept = {g["label"]: (g["entries"], g["days"], g["amount"]) for g in service.groups(DEC, "department")}
    assert by_dept == {"المطبخ - K": (3, 3.6, 180.0), "الإدارة - M": (1, 4.0, 200.0), "بلا قسم": (1, 1.6, 80.0)}
    empty = service.totals(MovementFilters(search="لا يوجد"))
    assert (empty["entries"], empty["days"], empty["top_name"]) == (0, 0.0, "")


@pytest.mark.parametrize("spec", [DEDUCTIONS, BONUSES], ids=lambda s: s.target)
def test_amount_reports_totals(env, spec):
    seed(env["db"])
    service = MovementReportService(spec, env["db"])
    t = service.totals(DEC)
    assert (t["entries"], t["employees"], t["amount"], t["top_name"], t["top_value"]) == (5, 4, 460.0, "أحمد عبد السلام", 200.0)
    assert service.totals(MovementFilters())["amount"] == 570.0
    nat = service.summary("export", DEC, "nationality")
    assert [(g["label"], g["amount"]) for g in nat] == [("مصر", 200.0), ("الهند", 180.0), ("غير محدّد", 80.0)]   # بالأكثر


def test_advances_amount_other_and_total(env):
    seed(env["db"])
    service = MovementReportService(ADVANCES, env["db"])
    t = service.totals(DEC)
    assert (t["amount"], t["other_amount"], t["total_amount"]) == (460.0, 5.0, 465.0)
    row = next(r for r in service.listing(DEC) if r["entry_no"] == 3)
    assert (row["amount"], row["other_amount"], row["total_amount"]) == (200.0, 5.0, 205.0)


def test_leaves_days_balance_ticket_type_filter(env):
    seed(env["db"])
    service = MovementReportService(LEAVES, env["db"])
    t = service.totals(DEC)
    assert (t["entries"], t["employees"], t["days"], t["advance_days"], t["tickets"]) == (5, 4, 17.0, 9.0, 1)
    rows = service.listing(DEC)
    third = rows[2]
    assert (third["leave_type_name"], third["days"], third["balance_before"], third["balance_after"]) == ("سنوية", 3.0, 30.0, 27.0)
    assert third["ticket_status"] == "تم الحصول على تذكرة" and rows[0]["ticket_status"] == "لم يتم الحصول على تذكرة"
    assert third["advance_text"] == "راتب مقدم" and rows[1]["advance_text"] == "بدون راتب مقدم"
    assert third["hire_date"] == D(2020, 1, 15) and third["deduction_amount"] == 30.0
    assert nos(service.listing(MovementFilters(date_from=D(2026, 12, 1), date_to=D(2026, 12, 31), kind_id=2))) == [2, 6]
    assert [k["name"] for k in service.kinds()] == ["سنوية", "مرضية"] and MovementReportService(BONUSES, env["db"]).kinds() == []
    assert nos(service.listing(MovementFilters(date_from=D(2026, 12, 1), search="مرضية"))) == [2, 6]


def test_permissions_are_independent_per_report(env):
    seed(env["db"])
    login_with(env["db"], ["rep.rep_absences.view", "rep.rep_absences.print"])
    service = MovementReportService(ABSENCES, env["db"])
    assert service.listing(DEC) and service.full_rows("print", DEC)
    for call in (lambda: service.full_rows("preview", DEC), lambda: service.summary("export", DEC, "department"),
                 lambda: MovementReportService(DEDUCTIONS, env["db"]).listing(DEC),
                 lambda: MovementReportService(LEAVES, env["db"]).totals(DEC)):
        with pytest.raises(PermissionDenied):
            call()
    with pytest.raises(ValueError):
        service.full_rows("delete", DEC)


# ---- الأعمدة -----------------------------------------------------------------------------------------
def test_default_columns_follow_access():
    def shown(target):
        return [c.title for c in UI_SPECS[target].columns() if c.screen]

    assert shown("rep_absences") == ["م", "التاريخ", "الكود", "الموظف", "القسم", "الجنسية", "الأجر اليومي", "عدد الأيام",
                                     "المبلغ", "ملاحظات"]
    assert shown("rep_deductions") == shown("rep_bonuses") == ["م", "التاريخ", "الكود", "الموظف", "القسم", "الجنسية", "المبلغ",
                                                               "ملاحظات"]
    assert shown("rep_advances") == ["م", "التاريخ", "الكود", "الموظف", "القسم", "الجنسية", "مبلغ السلفة", "ملاحظات"]
    assert {"أخرى", "إجمالي السلفة"} <= {c.title for c in UI_SPECS["rep_advances"].columns() if not c.print}
    assert shown("rep_leaves") == ["م", "التاريخ", "الموظف", "تاريخ التعيين", "نوع الأجازة", "من", "إلى", "عدد الأيام", "الرصيد",
                                   "المتبقّي", "التذكرة"]
    assert {"الكود", "القسم", "قيمة الأجازة", "راتب مقدم / بدون"} <= {c.title for c in UI_SPECS["rep_leaves"].columns()
                                                                     if not c.screen}


# ---- الشاشة ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("target", TARGETS)
def test_screen_defaults_cards_table_and_total(env, qapp, target):
    seed(env["db"])
    screen = make_screen(target)
    assert screen.windowTitle().endswith(TITLES[target]) and screen.chips["current"].isChecked()
    assert screen.group == "none" and screen.group_chips["none"].isChecked() and not screen.active_only.isChecked()
    assert nos(screen.rows) == [1, 2, 3, 5, 6] and screen.table.rowCount() == 6
    assert len(screen.cards) == 5 and screen.cards["entries"].value.text() == "5"
    assert screen.cards["employees"].value.text() == "4"
    assert screen.count_label.text() == "المعروض 5 من 5" and not screen.more_button.isVisible()
    assert table_texts(screen, 5)[0].startswith("الإجمالي — 5 ")
    assert headers(screen)[0] == "م" and screen.table.item(0, 1).text() == "03/12/2026"
    assert all(screen.table.item(0, c).textAlignment() & Qt.AlignHCenter for c in range(screen.table.columnCount()))
    assert (screen.kind_combo is not None) == (target == "rep_leaves")


def test_absences_screen_cards_and_grouping(env, qapp):
    seed(env["db"])
    screen = make_screen("rep_absences")
    cards = {k: (c.value.text(), c.sub.text()) for k, c in screen.cards.items()}
    assert cards == {"entries": ("5", "حركة غياب"), "employees": ("4", "موظفًا"), "days": ("9.2", "يوم غياب"),
                     "amount": ("460.00", "درهم يُخصم"), "top": ("4", "أحمد عبد السلام")}
    total = table_texts(screen, 5)
    assert "9.2" in total and "460.00" in total
    screen.set_group("department")
    assert screen.table.columnCount() == 9 and screen.table.columnSpan(0, 0) == 9
    assert screen.table.item(2, 0).text() == "▾ المطبخ - K — 3 حركة · 3.6 يوم · 180.00 درهم"
    screen.set_group("none")
    assert screen.table.columnCount() == 10


def test_screen_filters_period_active_search_and_clear(env, qapp):
    seed(env["db"])
    screen = make_screen("rep_deductions")
    screen.set_period("previous")
    assert nos(screen.rows) == [4] and screen.chips["previous"].isChecked()
    screen.set_period("all")
    assert screen.table.rowCount() == 8 and screen.date_from.value() is None
    screen.set_period("year")
    screen.department.setCurrentIndex(screen.department.findText("المطبخ - K"))
    assert nos(screen.rows) == [1, 2, 5]
    screen.active_only.setChecked(True)
    assert nos(screen.rows) == [1, 2]
    screen.reset_filters()
    assert nos(screen.rows) == [1, 2, 3, 5, 6] and not screen.active_only.isChecked()
    screen.search.setText("تصريح")
    screen._timer.stop()
    screen.refresh()
    assert nos(screen.rows) == [6]
    screen.date_from.set_value(D(2026, 12, 9))
    assert not screen.chips["current"].isChecked()


def test_leaves_screen_type_filter_cards_and_colors(env, qapp):
    seed(env["db"])
    screen = make_screen("rep_leaves")
    assert headers(screen)[-1] == "التذكرة" and screen.table.columnCount() == 11
    cards = {k: c.value.text() for k, c in screen.cards.items()}
    assert cards == {"entries": "5", "employees": "4", "days": "17", "advance": "9", "tickets": "1"}
    screen.kind_combo.setCurrentIndex(screen.kind_combo.findText("مرضية"))
    assert nos(screen.rows) == [2, 6] and "نوع الأجازة: مرضية" in screen.subtitle()
    ticket = headers(screen).index("التذكرة")
    assert screen.table.item(0, ticket).text() == "لم يتم الحصول على تذكرة"
    screen.reset_filters()
    assert screen.kind_combo.currentIndex() == 0 and len(screen.rows) == 5
    assert screen.table.item(2, ticket).foreground().color().name() == "#087443"


def test_screen_more_button(env, qapp, monkeypatch):
    seed(env["db"])
    monkeypatch.setattr(screen_mod, "MORE_STEP", 2)
    screen = make_screen("rep_bonuses")
    screen.limit = 2
    screen.refresh()
    assert len(screen.rows) == 2 and screen.count_label.text() == "المعروض 2 من 5" and not screen.more_button.isHidden()
    screen.show_more()
    screen.show_more()
    assert len(screen.rows) == 5 and screen.more_button.isHidden()


def test_screen_buttons_follow_permissions(env, qapp):
    seed(env["db"])
    login_with(env["db"], ["rep.rep_advances.view", "rep.rep_advances.print"])
    screen = make_screen("rep_advances")
    assert screen.print_button.isEnabled() and not screen.preview_button.isEnabled()
    assert not screen.pdf_button.isEnabled() and not screen.excel_button.isEnabled()
    screen.output("preview")
    screen.output("pdf")
    assert env["shown"] == []
    login_with(env["db"], ["rep.rep_advances.view", "rep.rep_advances.export"], "u3")
    screen = make_screen("rep_advances")
    assert screen.pdf_button.isEnabled() and screen.excel_button.isEnabled() and not screen.print_button.isEnabled()


# ---- الطباعة وExcel ----------------------------------------------------------------------------------
def _capture(monkeypatch) -> list[tuple]:
    calls: list[tuple] = []
    monkeypatch.setattr(html_print, "warm_up", lambda: None)
    monkeypatch.setattr(html_print, "preview_pdf", lambda t, p, **kw: calls.append(("preview", t, p, kw)))
    monkeypatch.setattr(html_print, "print_dialog", lambda _w, t, p, **kw: calls.append(("print", t, p, kw)))
    monkeypatch.setattr(html_print, "save_pdf_dialog", lambda _w, t, p, name=None, **kw: calls.append(("pdf", t, p, kw, name)))
    return calls


def test_print_preview_pdf_choices_and_landscape_for_leaves(env, qapp, monkeypatch):
    seed(env["db"])
    calls = _capture(monkeypatch)
    screen = make_screen("rep_bonuses")
    screen.set_group("department")
    for action in ("preview", "print", "pdf"):
        screen.output(action)
    assert [c[0] for c in calls] == ["preview", "print", "pdf"] and all(c[1] == "تقرير المكافآت" for c in calls)
    assert all(c[3] == {"landscape": False} for c in calls) and calls[2][4] == "تقرير المكافآت.pdf"
    page = calls[0][2]
    assert "حنيف الرحمن" in page and "نوفمبر" not in page and "الفترة: من 01/12/2026 إلى 31/12/2026" in page
    assert "مجمَّع بالقسم" in page and "class=g1" in page and "ملخّص حسب" not in page and "size: A4 landscape" not in page
    assert "<span>إجمالي المكافآت</span>460.00" in page and "المطبخ - K — 3 حركة · 180.00 درهم" in page
    choices = screen.print_choices()
    assert choices.shown("details") and not choices.shown("sum_department")
    choices.set_shown({"sum_nationality"})
    choices.save()
    only = screen.build_html("print")
    assert "ملخّص حسب الجنسية" in only and "حنيف الرحمن" not in only and "<th>المبلغ</th>" in only
    assert make_screen("rep_deductions").print_choices().shown("details")                   # كلّ تقرير باختياره
    calls.clear()
    leaves = make_screen("rep_leaves")
    leaves.output("preview")
    assert calls[0][3] == {"landscape": True} and "size: A4 landscape" in calls[0][2] and "<th>التذكرة</th>" in calls[0][2]
    assert "الإجمالي — 5 أجازة · 4 موظفًا" in calls[0][2]


def test_print_html_empty_and_nowrap(env, qapp):
    seed(env["db"])
    spec = UI_SPECS["rep_absences"]
    service = MovementReportService(ABSENCES, env["db"])
    cols = [c for c in spec.columns() if c.print]
    empty = build_movement_html(MovementReportPrint(spec, cols, [], service.totals(MovementFilters(search="لا")), wrap=False))
    assert "لا توجد حركات بهذا الفلتر" in empty and "td, th { white-space: nowrap; }" in empty
    flat = build_movement_html(MovementReportPrint(spec, cols, service.listing(DEC), service.totals(DEC), printed_by="admin"))
    assert "طُبع بواسطة: admin" in flat and "<span>الأكثر غيابًا</span>أحمد عبد السلام (4)" in flat and "<td class=nm>0.6</td>" in flat


@pytest.mark.parametrize("target,total_title,total", [("rep_absences", "المبلغ", 460), ("rep_leaves", "عدد الأيام", 17),
                                                      ("rep_advances", "مبلغ السلفة", 460)])
def test_excel_export(env, qapp, target, total_title, total):
    seed(env["db"])
    screen = make_screen(target)
    path = env["tmp"] / f"{target}.xlsx"
    assert screen.export_to(path) and env["shown"][-1] == "صُدِّر 5 سطرًا."

    from openpyxl import load_workbook

    wb = load_workbook(path)
    values = [[c.value for c in row] for row in wb["التقرير"].iter_rows(min_row=1)]
    header = next(r for r in values if r and r[0] == "م")
    body = [r for r in values if r and isinstance(r[0], int)]
    assert len(body) == 5 and isinstance(body[0][1], dt.date)
    assert sum(r[header.index(total_title)] for r in body) == total
    assert str(next(r for r in values if r and r[0] == "الإجمالي")[header.index(total_title)]).startswith("=SUBTOTAL(109,")
    assert {"ملخّص حسب القسم", "ملخّص حسب الجنسية", "ملخّص حسب الموظف", "ملخّص حسب الشهر"} <= set(wb.sheetnames)
    assert values[2][1] == 5                                                                       # كرت الحركات رقم


def test_column_choice_is_saved_per_user_and_report(env, qapp):
    seed(env["db"])
    screen = make_screen("rep_advances")
    assert screen.table.columnCount() == 8
    screen.prefs.set(screen.prefs.order, set(screen.prefs.screen) | {"other_amount", "total_amount"}, set(screen.prefs.print))
    screen.prefs.save()
    again = make_screen("rep_advances")
    assert again.table.columnCount() == 10 and "205.00" in table_texts(again, 2)
    assert "465.00" in table_texts(again, 5)                                                       # إجمالي السلفة في صفّ الإجمالي
    assert make_screen("rep_deductions").table.columnCount() == 8


def test_employee_column_fits_and_notes_stretch_and_wrap(env, qapp):
    seed(env["db"])
    screen = make_screen("rep_absences")
    screen.resize(1366, 768)
    screen.show()
    qapp.processEvents()
    keys = [c.key for c in screen.prefs.screen_columns()]
    emp, notes = keys.index("employee_name"), keys.index("notes")
    header = screen.table.horizontalHeader()
    assert header.sectionResizeMode(notes) == header.ResizeMode.Stretch
    assert screen_mod.OWNER_MIN_WIDTH <= screen.table.columnWidth(emp) <= screen_mod.OWNER_MAX_WIDTH
    assert "td, th { white-space: nowrap; }" not in screen.build_html("print")
    screen.wrap.setChecked(False)
    assert not screen.table.wordWrap() and all(screen.table.rowHeight(r) == 26 for r in range(screen.table.rowCount()))
    assert "td, th { white-space: nowrap; }" in screen.build_html("print")
