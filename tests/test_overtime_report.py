"""اختبارات تقرير «الوقت الإضافي» (المرحلة 6 — الحركات، النموذج 1، القرار 33).

* الأكسس (``RepOverTIME``): كلّ حركات الإضافي بفلتر التاريخ والموظف، بلا إجماليات ولا تجميع؛ هنا فوقه (باختيار المستخدم):
  الفترة الافتراضية **الشهر الحالي** · **كلّ الموظفين** (و«النشطون فقط») · عمود **«النوع»** وفلتره · التجميع الافتراضي **«بدون»**
  وبالموظف أو القسم أو الجنسية أو الشهر · كروت ملوّنة · الطباعة بالقالب «ب» · Excel · صلاحيات ``rep.rep_overtime.*`` المستقلّة.
* كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from PySide6.QtCore import Qt

from app.database import db as dbm
from app.database import migrator
from app.repositories.overtime_report_repository import TYPE_BALANCE, TYPE_SALARY, OvertimeFilters
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.auth_service import AuthService
from app.services.errors import PermissionDenied
from app.services.navigation_service import find_item, menu_tree
from app.services.overtime_report_service import (GROUP_NONE, OvertimeReportService, default_filters, number_rows,
                                                  period_range)
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import html_print, messages
from app.ui.common import print_choices as pc
from app.ui.common import report_columns as rc
from app.ui.common.overtime_report_columns import overtime_columns, visible
from app.ui.common.overtime_report_print import OvertimeReportPrint, build_overtime_html
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import overtime_report_screen as screen_mod
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

TODAY = dt.date(2026, 12, 12)
D = dt.date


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


def seed(db) -> None:  # noqa: ANN001
    """4 موظفين (أحدهم غير نشط وآخر بلا قسم وجنسية) و7 حركات إضافي: خمس في ديسمبر 2026 وواحدة في نوفمبر وواحدة في 2025."""
    db.execute("INSERT INTO hr.employee_statuses (name) VALUES ('نشط'), ('غير نشط')")
    db.execute("INSERT INTO hr.departments (name) VALUES ('المطبخ - K'), ('الإدارة - M')")
    db.execute("INSERT INTO hr.nationalities (name) VALUES ('الهند'), ('مصر')")
    for name, dept, nat, status in (("حنيف الرحمن", 1, 1, 1), ("أحمد عبد السلام", 2, 2, 1), ("خالد مجمل", 1, 1, 2),
                                    ("سارة علي", None, None, None)):
        db.execute("INSERT INTO hr.employees (full_name, department_id, nationality_id, status_id) VALUES (%s,%s,%s,%s)",
                   [name, dept, nat, status])
    rows = [(1, D(2026, 12, 3), 1, TYPE_BALANCE, 2, 0, "بدل إجازة العيد"), (2, D(2026, 12, 6), 1, TYPE_BALANCE, 1, 0, "بدل أسبوعية"),
            (3, D(2026, 12, 8), 2, TYPE_SALARY, 2, 100, "عمل إضافي"), (4, D(2026, 11, 20), 2, TYPE_SALARY, 1.5, 100, "نوفمبر"),
            (5, D(2026, 12, 10), 3, TYPE_BALANCE, 1, 0, None), (6, D(2026, 12, 11), 4, TYPE_SALARY, 3, 80, "تصريح"),
            (7, D(2025, 12, 8), 1, TYPE_BALANCE, 2, 0, "العام الماضي")]
    for r in rows:
        db.execute("INSERT INTO hr.overtime (entry_no, entry_date, employee_id, overtime_type, days, day_wage, notes) "
                   "VALUES (%s,%s,%s,%s,%s,%s,%s)", list(r))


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


def names(rows) -> list[str]:
    return [r["employee_name"] for r in rows]


DEC = OvertimeFilters(date_from=D(2026, 12, 1), date_to=D(2026, 12, 31))


# ---- القائمة والفترات -----------------------------------------------------------------------------
def test_report_is_its_own_menu_button_with_independent_permissions():
    target = reg.find_target("rep", "rep_overtime")
    assert target.kind == "report" and target.menu and target.action_codes() == ("view", "preview", "print", "export")
    assert "rep_overtime" in SCREEN_FACTORIES
    assert find_item(menu_tree(), "rep_overtime")["title"] == "تقرير الوقت الإضافي"
    assert find_item(menu_tree(lambda code: code != "rep.rep_overtime.view"), "rep_overtime") is None


def test_default_period_is_current_month_and_quick_periods():
    f = default_filters(TODAY)
    assert (f.date_from, f.date_to) == (D(2026, 12, 1), D(2026, 12, 31))
    assert (f.employee_id, f.overtime_type, f.active_only) == (None, "", False)             # كلّ الموظفين والأنواع
    assert period_range("previous", TODAY) == (D(2026, 11, 1), D(2026, 11, 30))
    assert period_range("previous", D(2027, 1, 15)) == (D(2026, 12, 1), D(2026, 12, 31))   # يناير ← ديسمبر السنة الماضية
    assert period_range("year", TODAY) == (D(2026, 1, 1), D(2026, 12, 31))
    assert period_range("all", TODAY) == (None, None)
    assert period_range("current", D(2028, 2, 10))[1] == D(2028, 2, 29)


# ---- الخدمة -----------------------------------------------------------------------------------------
def test_listing_is_chronological_and_includes_inactive_by_default(env):
    seed(env["db"])
    service = OvertimeReportService(env["db"])
    rows = service.listing(OvertimeFilters())
    assert [r["entry_no"] for r in rows] == [7, 4, 1, 2, 3, 5, 6]                           # التاريخ ثم رقم القيد
    assert [r["seq"] for r in rows] == list(range(1, 8))
    dec = service.listing(DEC)
    assert [r["entry_no"] for r in dec] == [1, 2, 3, 5, 6] and "خالد مجمل" in names(dec)     # غير النشط يظهر
    assert {r["entry_no"] for r in service.listing(DEC)} == {r["entry_no"] for r in service.listing(default_filters(TODAY))}
    row = dec[0]
    assert (row["department_name"], row["nationality_name"], row["amount"]) == ("المطبخ - K", "الهند", 0)
    assert dec[-1]["department_name"] == "بلا قسم" and dec[-1]["nationality_name"] == "غير محدّد"
    assert next(r for r in dec if r["entry_no"] == 3)["amount"] == 200                       # القيمة = الأيام × أجر اليوم


def test_filters_employee_department_nationality_type_search_active(env):
    seed(env["db"])
    service = OvertimeReportService(env["db"])

    def nos(**kw):
        return [r["entry_no"] for r in service.listing(OvertimeFilters(date_from=D(2026, 12, 1), date_to=D(2026, 12, 31), **kw))]

    assert nos(employee_id=1) == [1, 2]
    assert nos(department_id=1) == [1, 2, 5] and nos(department_id=2) == [3]
    assert nos(nationality_id=2) == [3] and nos(nationality_id=1) == [1, 2, 5]
    assert nos(overtime_type=TYPE_SALARY) == [3, 6] and nos(overtime_type=TYPE_BALANCE) == [1, 2, 5]
    assert nos(search="العيد") == [1] and nos(search="سارة") == [6] and nos(search="%") == []       # ٪ حرفيّة
    assert nos(active_only=True) == [1, 2, 3, 6]                                              # بدون «غير نشط»
    assert nos(overtime_type=TYPE_SALARY, department_id=2) == [3]
    assert [r["entry_no"] for r in service.listing(OvertimeFilters(date_to=D(2026, 11, 30)))] == [7, 4]
    assert [r["entry_no"] for r in service.listing(OvertimeFilters(date_from=D(2026, 12, 8)))] == [3, 5, 6]


def test_totals_for_the_cards(env):
    seed(env["db"])
    service = OvertimeReportService(env["db"])
    assert service.totals(DEC) == {"entries": 5, "employees": 4, "days": 9.0, "balance_days": 4.0, "salary_days": 5.0,
                                   "amount": 440.0}
    assert service.totals(OvertimeFilters())["entries"] == 7 and service.totals(OvertimeFilters())["days"] == 12.5
    empty = service.totals(OvertimeFilters(search="لا يوجد"))
    assert (empty["entries"], empty["employees"], empty["days"], empty["amount"]) == (0, 0, 0.0, 0.0)


def test_grouping_by_employee_department_nationality_and_month(env):
    seed(env["db"])
    service = OvertimeReportService(env["db"])
    by_emp = service.groups(OvertimeFilters(), "employee")
    assert [g["label"] for g in by_emp] == ["أحمد عبد السلام", "حنيف الرحمن", "خالد مجمل", "سارة علي"]            # بالتسمية
    assert [(g["entries"], g["days"], g["amount"]) for g in by_emp][:2] == [(2, 3.5, 350.0), (3, 5.0, 0.0)]
    by_dept = service.groups(DEC, "department")
    assert {g["label"]: (g["entries"], g["employees"], g["days"]) for g in by_dept} == {
        "المطبخ - K": (3, 2, 4.0), "الإدارة - M": (1, 1, 2.0), "بلا قسم": (1, 1, 3.0)}
    by_nat = service.groups(OvertimeFilters(), "nationality", by_days=True)
    assert [g["label"] for g in by_nat] == ["الهند", "مصر", "غير محدّد"] and by_nat[0]["days"] == 6.0       # بالأيام الأكثر
    assert by_nat[0]["balance_days"] == 6.0 and by_nat[1]["salary_days"] == 3.5
    by_month = service.groups(OvertimeFilters(), "month")
    assert [(g["label"], g["entries"]) for g in by_month] == [("ديسمبر 2025", 1), ("نوفمبر 2026", 1), ("ديسمبر 2026", 5)]
    listed = service.listing(DEC, "department")
    assert [r["department_name"] for r in listed] == ["الإدارة - M", "المطبخ - K", "المطبخ - K", "المطبخ - K", "بلا قسم"]
    assert [r["seq"] for r in listed] == [1, 1, 2, 3, 1]                                       # «م» من 1 لكلّ مجموعة
    assert service.listing(DEC, GROUP_NONE)[0]["seq"] == 1
    with pytest.raises(ValueError):
        service.listing(DEC, "bogus")


def test_number_rows_restart_per_group():
    rows = [{"department_name": "أ", "year": 2026, "month": 1}, {"department_name": "أ", "year": 2026, "month": 1},
            {"department_name": "ب", "year": 2026, "month": 2}]
    assert [r["seq"] for r in number_rows(rows, "department")] == [1, 2, 1]
    assert [r["seq"] for r in number_rows(rows, None)] == [1, 2, 3]


def test_pagination(env):
    seed(env["db"])
    service = OvertimeReportService(env["db"])
    first = service.listing(OvertimeFilters(), None, 0, 3)
    more = service.listing(OvertimeFilters(), None, 3, 3)
    assert [r["entry_no"] for r in first + more] == [7, 4, 1, 2, 3, 5]


def test_permissions_are_independent(env):
    seed(env["db"])
    login_with(env["db"], ["rep.rep_overtime.view", "rep.rep_overtime.print"])
    service = OvertimeReportService(env["db"])
    assert service.listing(DEC) and service.totals(DEC)["entries"] == 5 and service.groups(DEC, "department")
    assert service.full_rows("print", DEC)
    with pytest.raises(PermissionDenied):
        service.full_rows("preview", DEC)
    with pytest.raises(PermissionDenied):
        service.full_rows("export", DEC)
    with pytest.raises(PermissionDenied):
        service.summary("export", DEC, "department")
    with pytest.raises(ValueError):
        service.full_rows("delete", DEC)
    login_with(env["db"], ["rep.rep_absences.view"], "u2")                                    # تقرير آخر لا يفتح هذا
    with pytest.raises(PermissionDenied):
        OvertimeReportService(env["db"]).listing(DEC)


# ---- الأعمدة والطباعة --------------------------------------------------------------------------------
def test_columns_and_dimension_hiding():
    cols = overtime_columns()
    assert [c.key for c in cols if c.screen] == ["seq", "entry_date", "employee_name", "department_name", "nationality_name",
                                                 "overtime_type", "day_wage", "days", "amount", "notes"]
    assert [c.key for c in cols if not c.screen] == ["employee_id", "employee_no", "entry_no"]
    assert next(c.title for c in cols if c.key == "overtime_type") == "النوع"
    assert "department_name" not in [c.key for c in visible(cols, "department")]
    assert "entry_date" not in [c.key for c in visible(cols, "month")] and len(visible(cols, None)) == len(cols)


def test_print_html_flat_grouped_and_summary(env):
    seed(env["db"])
    service = OvertimeReportService(env["db"])
    cols = [c for c in overtime_columns() if c.print]
    totals = service.totals(DEC)
    flat = build_overtime_html(OvertimeReportPrint(cols, service.listing(DEC), totals, "الفترة: ديسمبر", None, {}, True, {}, "admin",
                                                   dt.datetime(2026, 12, 12, 10, 15)))
    assert "تقرير الوقت الإضافي" in flat and "طُبع بواسطة: admin" in flat and "A-H CODE" in flat
    assert "<span>عدد الحركات</span>5" in flat and "<span>إجمالي الأيام</span>9" in flat and "<span>إجمالي القيمة</span>440.00" in flat
    assert "إضافة للراتب" in flat and "03/12/2026" in flat and "الإجمالي — 5 حركة · 4 موظفًا" in flat and "class=g1" not in flat
    grouped_rows = service.listing(DEC, "department")
    totals_by = {g["label"]: g for g in service.groups(DEC, "department")}
    grouped = build_overtime_html(OvertimeReportPrint(cols, grouped_rows, totals, "", "department", totals_by))
    assert grouped.count("class=g1") == 3 and "المطبخ - K — 3 حركة · 4 يوم · 0.00 درهم" in grouped
    assert "مجمَّعة بالقسم" in grouped and "<th>القسم</th>" not in grouped                    # العمود في سطر المجموعة
    summary = build_overtime_html(OvertimeReportPrint(cols, [], totals, "", None, {}, False,
                                                      {"nationality": service.repository.groups(DEC, "nationality", True)}))
    assert "ملخّص حسب الجنسية" in summary and "الهند" in summary and "الحركات</th>" in summary and "الحركات بالتاريخ" not in summary
    empty = build_overtime_html(OvertimeReportPrint(cols, [], service.totals(OvertimeFilters(search="لا")), "", None, {}, True, {}))
    assert "لا توجد حركات بهذا الفلتر" in empty


# ---- الشاشة -------------------------------------------------------------------------------------------
def make_screen(**kw):
    return screen_mod.OvertimeReportScreen(today=TODAY, **kw)


def table_texts(screen, row: int) -> list[str]:
    return [screen.table.item(row, c).text() if screen.table.item(row, c) else "" for c in range(screen.table.columnCount())]


def test_screen_defaults_current_month_all_employees_and_group_none(env, qapp):
    seed(env["db"])
    screen = make_screen()
    assert screen.date_from.value() == D(2026, 12, 1) and screen.date_to.value() == D(2026, 12, 31)
    assert screen.chips["current"].isChecked() and screen.group == GROUP_NONE and screen.group_chips["none"].isChecked()
    assert not screen.active_only.isChecked() and screen.employee.value() is None
    assert [r["entry_no"] for r in screen.rows] == [1, 2, 3, 5, 6]
    assert screen.table.rowCount() == 6                                                      # + صفّ الإجمالي
    assert screen.table.horizontalHeaderItem(0).text() == "م" and screen.table.columnCount() == 10
    cards = {k: c.value.text() for k, c in screen.cards.items()}
    assert cards == {"entries": "5", "employees": "4", "days": "9", "balance": "4", "amount": "440.00"}
    assert screen.count_label.text() == "المعروض 5 من 5" and not screen.more_button.isVisible()
    total = table_texts(screen, 5)
    assert total[0].startswith("الإجمالي — 5 حركة") and "9" in total and "440.00" in total
    assert screen.table.item(0, 1).text() == "03/12/2026"
    assert all(screen.table.item(0, c).textAlignment() & Qt.AlignHCenter for c in range(1, 10))   # كلّ الخلايا في الوسط


def test_screen_filters_period_type_active_search_and_clear(env, qapp):
    seed(env["db"])
    screen = make_screen()
    screen.set_period("previous")
    assert [r["entry_no"] for r in screen.rows] == [4] and screen.chips["previous"].isChecked()
    screen.set_period("all")
    assert screen.table.rowCount() == 8 and screen.date_from.value() is None
    screen.set_period("year")
    assert [r["entry_no"] for r in screen.rows] == [4, 1, 2, 3, 5, 6]
    screen.type_combo.setCurrentIndex(screen.type_combo.findData(TYPE_SALARY))
    assert [r["entry_no"] for r in screen.rows] == [4, 3, 6]
    screen.type_combo.setCurrentIndex(0)
    screen.department.setCurrentIndex(screen.department.findText("المطبخ - K"))
    assert [r["entry_no"] for r in screen.rows] == [1, 2, 5]
    screen.active_only.setChecked(True)
    assert [r["entry_no"] for r in screen.rows] == [1, 2]
    screen.reset_filters()
    assert [r["entry_no"] for r in screen.rows] == [1, 2, 3, 5, 6] and not screen.active_only.isChecked()
    screen.search.setText("تصريح")
    screen._timer.stop()
    screen.refresh()
    assert [r["entry_no"] for r in screen.rows] == [6]
    screen.nationality.setCurrentIndex(screen.nationality.findText("مصر"))
    assert screen.rows == [] and screen.table.rowCount() == 1                                # صفّ الإجمالي وحده
    screen.employee.set_value(2)
    assert screen.employee.value() == 2
    screen.date_from.set_value(D(2026, 12, 9))
    assert not screen.chips["current"].isChecked()                                            # التعديل اليدويّ يلغي الزرّ السريع


def test_screen_grouping_rows_spans_and_total(env, qapp):
    seed(env["db"])
    screen = make_screen()
    screen.set_group("department")
    assert screen.group == "department" and screen.group_chips["department"].isChecked()
    assert screen.table.columnCount() == 9                                                    # عمود القسم في سطر المجموعة
    assert [screen.table.item(r, 0).text().split(" — ")[0] for r in (0, 2, 6)] == ["▾ الإدارة - M", "▾ المطبخ - K", "▾ بلا قسم"]
    assert screen.table.rowCount() == 3 + 5 + 1 and screen.table.columnSpan(0, 0) == 9
    assert "— 3 حركة · 4 يوم · 0.00 درهم" in screen.table.item(2, 0).text()
    assert screen.table.item(1, 0).text() == "1" and screen.table.item(3, 0).text() == "1"    # «م» من 1 لكلّ مجموعة
    screen.set_group("month")
    assert screen.table.item(0, 0).text().startswith("▾ ديسمبر 2026") and screen.table.columnCount() == 9
    screen.set_group("employee")
    assert "employee_name" not in [c.key for c in visible(screen.prefs.screen_columns(), "employee")]
    screen.set_group("none")
    assert screen.table.columnCount() == 10 and screen.table.rowCount() == 6


def test_screen_more_button(env, qapp, monkeypatch):
    seed(env["db"])
    monkeypatch.setattr(screen_mod, "FIRST_PAGE", 2)
    monkeypatch.setattr(screen_mod, "MORE_STEP", 2)
    screen = make_screen()
    screen.limit = 2
    screen.refresh()
    assert len(screen.rows) == 2 and screen.count_label.text() == "المعروض 2 من 5" and not screen.more_button.isHidden()
    screen.show_more()
    assert len(screen.rows) == 4
    screen.show_more()
    assert len(screen.rows) == 5 and screen.more_button.isHidden()


def test_screen_buttons_follow_permissions(env, qapp):
    seed(env["db"])
    login_with(env["db"], ["rep.rep_overtime.view", "rep.rep_overtime.print"])
    screen = make_screen()
    assert screen.print_button.isEnabled() and not screen.preview_button.isEnabled()
    assert not screen.pdf_button.isEnabled() and not screen.excel_button.isEnabled()
    screen.output("preview")
    screen.output("pdf")
    assert env["shown"] == []
    login_with(env["db"], ["rep.rep_overtime.view", "rep.rep_overtime.export"], "u3")
    screen = make_screen()
    assert screen.pdf_button.isEnabled() and screen.excel_button.isEnabled() and not screen.print_button.isEnabled()


def test_screen_print_preview_pdf_default_is_details_only_and_choices(env, qapp, monkeypatch):
    seed(env["db"])
    calls: list[tuple] = []
    monkeypatch.setattr(html_print, "warm_up", lambda: None)
    monkeypatch.setattr(html_print, "preview_pdf", lambda t, p: calls.append(("preview", t, p)))
    monkeypatch.setattr(html_print, "print_dialog", lambda _w, t, p: calls.append(("print", t, p)))
    monkeypatch.setattr(html_print, "save_pdf_dialog", lambda _w, t, p, name=None: calls.append(("pdf", t, p, name)))
    screen = make_screen()
    screen.set_group("department")
    for action in ("preview", "print", "pdf"):
        screen.output(action)
    assert [c[0] for c in calls] == ["preview", "print", "pdf"] and all(c[1] == "تقرير الوقت الإضافي" for c in calls)
    page = calls[0][2]
    assert "حنيف الرحمن" in page and "نوفمبر" not in page and "الفترة: من 01/12/2026 إلى 31/12/2026" in page
    assert "كلّ الموظفين" in page and "مجمَّع بالقسم" in page and "class=g1" in page and "ملخّص حسب" not in page
    assert calls[2][3] == "تقرير الوقت الإضافي.pdf"
    choices = screen.print_choices()                                                         # الافتراضي: الملخّصات مخفيّة
    assert choices.shown("details") and not choices.shown("sum_department")
    choices.set_shown({"details", "sum_nationality", "sum_month"})
    choices.save()
    page = screen.build_html("print")
    assert "ملخّص حسب الجنسية" in page and "ملخّص حسب الشهر" in page and "ملخّص حسب القسم" not in page and "الحركات مجمَّعة" in page
    again = make_screen()
    only_summary = again.print_choices()
    only_summary.set_shown({"sum_department"})
    assert "ملخّص حسب القسم" in again.build_html("print", only_summary)
    assert "حنيف الرحمن" not in again.build_html("print", only_summary)                      # بلا تفاصيل


def test_screen_print_denied_filters_follow_screen_filters(env, qapp, monkeypatch):
    seed(env["db"])
    calls: list[str] = []
    monkeypatch.setattr(html_print, "warm_up", lambda: None)
    monkeypatch.setattr(html_print, "preview_pdf", lambda t, p: calls.append(p))
    screen = make_screen()
    screen.type_combo.setCurrentIndex(screen.type_combo.findData(TYPE_SALARY))
    screen.output("preview")
    assert "النوع: إضافة للراتب" in calls[0] and "سارة علي" in calls[0] and "حنيف الرحمن" not in calls[0]
    assert "بدل إجازة العيد" not in calls[0]


def test_screen_excel_export(env, qapp):
    seed(env["db"])
    screen = make_screen()
    path = env["tmp"] / "overtime.xlsx"
    assert screen.export_to(path) and env["shown"][-1] == "صُدِّر 5 سطرًا."

    from openpyxl import load_workbook

    wb = load_workbook(path)
    ws = wb["التقرير"]
    values = [[c.value for c in row] for row in ws.iter_rows(min_row=1)]
    header = next(r for r in values if r and r[0] == "م")
    assert header[:5] == ["م", "التاريخ", "الموظف", "القسم", "الجنسية"] and "النوع" in header
    body = [r for r in values if r and isinstance(r[0], int)]
    assert len(body) == 5 and body[0][header.index("الموظف")] == "حنيف الرحمن" and isinstance(body[0][1], dt.date)
    assert body[2][header.index("القيمة")] == 200 and body[2][header.index("عدد الأيام")] == 2
    total = next(r for r in values if r and r[0] == "الإجمالي")
    assert str(total[header.index("القيمة")]).startswith("=SUBTOTAL(109,")
    assert {"ملخّص حسب القسم", "ملخّص حسب الجنسية", "ملخّص حسب الموظف", "ملخّص حسب الشهر"} <= set(wb.sheetnames)
    dept = [[c.value for c in row] for row in wb["ملخّص حسب القسم"].iter_rows(min_row=4)]
    assert dept[0][0] == "المطبخ - K" and dept[0][1] == 3 and dept[0][3] == 4


def test_column_choice_is_saved_per_user(env, qapp):
    seed(env["db"])
    screen = make_screen()
    assert screen.table.columnCount() == 10
    screen.prefs.set(screen.prefs.order, set(screen.prefs.screen) | {"employee_id"}, set(screen.prefs.print) - {"notes"})
    screen.prefs.save()
    again = make_screen()
    assert again.table.columnCount() == 11 and "notes" not in again.prefs.print


def test_screen_employee_column_fits_the_name_and_notes_get_the_rest(env, qapp):
    seed(env["db"])
    env["db"].execute("INSERT INTO hr.employees (full_name) VALUES ('عبد الله محفوظ عبد الواحد محمد السيد')")
    screen = make_screen()
    screen.resize(1366, 768)
    screen.show()
    qapp.processEvents()
    keys = [c.key for c in screen.prefs.screen_columns()]
    emp, notes = keys.index("employee_name"), keys.index("notes")
    header = screen.table.horizontalHeader()
    assert header.sectionResizeMode(notes) == header.ResizeMode.Stretch                       # الملاحظات تتمدّد بباقي العرض
    assert screen_mod.OWNER_MIN_WIDTH <= screen.table.columnWidth(emp) <= screen_mod.OWNER_MAX_WIDTH
    name_width = screen.table.fontMetrics().horizontalAdvance("أحمد عبد السلام")
    assert screen.table.columnWidth(emp) >= name_width + 20                                   # الاسم يكفيه العمود
    assert screen.table.columnWidth(notes) > screen.table.columnWidth(emp)                    # وليس عمودًا كبيرًا وآخر صغيرًا جدًّا
    assert screen.table.columnWidth(emp) * 3 > screen.table.columnWidth(notes)


def test_wrap_text_option_on_screen_and_in_print(env, qapp):
    seed(env["db"])
    screen = make_screen()
    assert screen.wrap.isChecked() and screen.table.wordWrap()
    assert "td, th { white-space: nowrap; }" not in screen.build_html("print")
    screen.wrap.setChecked(False)
    assert not screen.table.wordWrap() and screen.table.textElideMode() == Qt.ElideRight
    assert all(screen.table.rowHeight(r) == 26 for r in range(screen.table.rowCount()))
    assert "td, th { white-space: nowrap; }" in screen.build_html("print")
    screen.wrap.setChecked(True)
    assert screen.table.wordWrap() and screen.table.textElideMode() == Qt.ElideNone
