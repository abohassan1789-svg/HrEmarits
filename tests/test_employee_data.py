"""اختبارات «تقرير بيانات الموظفين» (المرحلة 6، القرار 37) — النموذج 1 (شاشة الأكسس ``FREPDATA`` والتقرير ``data``):

فلاتر الأكسس الأربعة + القسم + البحث، و«— غير محدّد» في كلّ قائمة · الحالة افتراضيًّا «نشط» · الترتيب بالكود والتجميع
بالمجموعة الأكبر أوّلًا · بالقوائم لا بالنصّ القديم · أعمدة الأكسس + م/الكود/القسم والباقي اختياري · لا راتب · الطباعة بالطول
وبالعرض تلقائيًّا لأكثر من 9 أعمدة · Excel · الصلاحيات ``rep.rep_employee_data.*``.
كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from openpyxl import load_workbook

from app.database import db as dbm
from app.database import migrator
from app.repositories.employee_data_repository import UNDEFINED, EmployeeDataFilters
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.auth_service import AuthService
from app.services.employee_data_service import (EmployeeDataService, expiry_state, groups_of, is_landscape, service_months,
                                                service_text, totals_of)
from app.services.errors import PermissionDenied
from app.services.navigation_service import find_item, menu_tree
from app.services.permissions_sync_service import PermissionsSyncService
from app.ui.common import messages
from app.ui.common import print_choices as pc
from app.ui.common import report_columns as rc
from app.ui.common.employee_data_print import EmployeeDataPrint, build_employee_data_html
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens.employee_data_screen import EmployeeDataScreen
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_movement_reports import headers, login_with, table_texts

TODAY = dt.date(2026, 12, 13)
D = dt.date
TITLES = ["م", "الكود", "إسم الموظف", "القسم", "المهنة", "الجنسية", "تاريخ التعيين", "نوع التعيين", "حالة الموظف"]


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
    """5 موظفين: (1) نشط بإقامة منتهية وجواز ينتهي خلال 60 يومًا · (2) غير نشط بالقائمة (والنصّ القديم «نشط») ·
    (3) نشط حديث التعيين · (4) بلا قسم/مهنة/جنسية/نوع/حالة/تعيين · (5) نشط بلا جنسية ورقم وظيفي 77."""
    db.execute("INSERT INTO hr.employee_statuses (name) VALUES ('نشط'), ('غير نشط')")
    db.execute("INSERT INTO hr.departments (name) VALUES ('المطبخ - K'), ('الإدارة - M')")
    db.execute("INSERT INTO hr.professions (name) VALUES ('طباخ'), ('محاسب')")
    db.execute("INSERT INTO hr.nationalities (name) VALUES ('الهند'), ('مصر')")
    db.execute("INSERT INTO hr.employment_types (name) VALUES ('دائم'), ('مؤقت')")
    for (name, dept, prof, nat, typ, status, hire, no, status_text, res_exp, pass_exp, phone) in (
            ("حنيف الرحمن", 1, 1, 1, 1, 1, "2024-06-13", None, None, "2026-12-01", "2027-01-20", "0501234567"),
            ("أحمد عبد السلام", 2, 2, 2, 2, 2, "2022-10-21", None, "نشط", None, None, None),
            ("خالد مجمل", 1, 1, 1, 2, 1, "2026-11-14", None, None, "2028-01-01", None, None),
            ("سارة علي", None, None, None, None, None, None, None, None, None, None, None),
            ("روهيل أحمد", 1, 1, None, 1, 1, "2025-07-01", 77, None, None, None, None)):
        db.execute("INSERT INTO hr.employees (full_name, department_id, profession_id, nationality_id, employment_type_id, "
                   "status_id, hire_date, employee_no, status_text, residence_expiry_date, passport_expiry_date, phone, "
                   "basic_salary) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, 1000)",
                   [name, dept, prof, nat, typ, status, hire, no, status_text, res_exp, pass_exp, phone])


def service(db) -> EmployeeDataService:  # noqa: ANN001
    return EmployeeDataService(db, today=TODAY)


def names(db, group=None, **kw) -> list[str]:  # noqa: ANN001
    return [r["employee_name"] for r in service(db).listing(EmployeeDataFilters(**kw), group)]


# ---- القائمة والصلاحيات ---------------------------------------------------------------------------
def test_report_is_its_own_menu_button():
    t = reg.find_target("rep", "rep_employee_data")
    assert t.kind == "report" and t.menu and t.action_codes() == ("view", "preview", "print", "export")
    assert "rep_employee_data" in SCREEN_FACTORIES
    assert find_item(menu_tree(), "rep_employee_data")["title"] == t.name_ar
    assert find_item(menu_tree(lambda code: code != "rep.rep_employee_data.view"), "rep_employee_data") is None


def test_permissions(env):
    db = env["db"]
    login_with(db, ["rep.rep_employee_data.view"])
    assert service(db).listing(EmployeeDataFilters())
    for action in ("preview", "print", "export"):
        with pytest.raises(PermissionDenied):
            service(db).full_rows(action, EmployeeDataFilters())
    with pytest.raises(ValueError):
        service(db).full_rows("delete", EmployeeDataFilters())
    screen = EmployeeDataScreen(today=TODAY)
    assert not any(b.isEnabled() for b in (screen.preview_button, screen.print_button, screen.pdf_button,
                                           screen.excel_button, screen.print_options_button))
    login_with(db, ["rep.rep_salaries.view"], "u2")
    with pytest.raises(PermissionDenied):
        service(db).listing(EmployeeDataFilters())
    login_with(db, ["rep.rep_employee_data.view", "rep.rep_employee_data.export"], "u3")
    assert service(db).full_rows("export", EmployeeDataFilters())


# ---- الفلاتر والترتيب والتجميع ------------------------------------------------------------------------
def test_filters_like_access_plus_department_and_undefined(env):
    db = env["db"]
    assert names(db) == ["حنيف الرحمن", "أحمد عبد السلام", "خالد مجمل", "سارة علي", "روهيل أحمد"]   # بالكود
    assert names(db, status_id=1) == ["حنيف الرحمن", "خالد مجمل", "روهيل أحمد"]
    assert names(db, status_id=2) == ["أحمد عبد السلام"]          # بالقائمة لا بالنصّ القديم «نشط»
    assert names(db, status_id=UNDEFINED) == ["سارة علي"]
    assert names(db, status_id=1, nationality_id=UNDEFINED) == ["روهيل أحمد"]
    assert names(db, profession_id=1, employment_type_id=2) == ["خالد مجمل"]            # «و» كالأكسس
    assert names(db, department_id=2) == ["أحمد عبد السلام"] and names(db, department_id=UNDEFINED) == ["سارة علي"]
    assert names(db, search="الرحمن") == ["حنيف الرحمن"] and names(db, search="77") == ["روهيل أحمد"]
    assert names(db, search="3") == ["خالد مجمل"]                                        # الكود
    assert service(db).default_filters().status_id == 1


def test_grouping_biggest_group_first(env):
    rows = service(env["db"]).listing(EmployeeDataFilters(), "profession")
    assert [(r["profession_name"], r["seq"]) for r in rows] == [("طباخ", 1), ("طباخ", 2), ("طباخ", 3), ("محاسب", 1), ("—", 1)]
    groups = groups_of(rows, "profession")
    assert [(g["label"], g["employees"]) for g in groups] == [("طباخ", 3), ("محاسب", 1), ("—", 1)]
    assert groups[0]["mix"] == [("الهند", 2)]
    rows = service(env["db"]).listing(EmployeeDataFilters(), "nationality")
    assert groups_of(rows, "nationality")[0]["mix"] == [("طباخ", 2)]              # تجميع الجنسية: أكثر المهن
    with pytest.raises(ValueError):
        service(env["db"]).listing(EmployeeDataFilters(), "month")


def test_totals_service_and_expiry():
    assert service_months(D(2024, 6, 13), TODAY) == 30 and service_text(30) == "2 س 6 ش"
    assert service_months(D(2026, 11, 14), TODAY) == 0 and service_text(0) == "0 ش" and service_text(24) == "2 س"
    assert service_months(None, TODAY) is None and service_text(None) == "—"
    assert service_months(D(2027, 1, 1), TODAY) == 0
    assert expiry_state(D(2026, 12, 1), TODAY) == "expired" and expiry_state(D(2027, 1, 20), TODAY) == "soon"
    assert expiry_state(D(2028, 1, 1), TODAY) == "valid" and expiry_state(None, TODAY) is None
    assert not is_landscape(9) and is_landscape(10)


def test_totals_of_rows(env):
    rows = service(env["db"]).listing(EmployeeDataFilters(status_id=1))
    t = totals_of(rows)
    assert t["employees"] == 3 and t["active"] == 3 and t["inactive"] == 0
    assert t["profession_name"] == ("طباخ", 3, 1) and t["nationality_name"] == ("الهند", 2, 1)   # «—» لا يُعدّ
    assert t["avg_service_years"] == round((30 + 0 + 17) / 3 / 12, 1)
    assert totals_of([])["avg_service_years"] == 0.0 and totals_of([])["profession_name"] == ("—", 0, 0)


def test_no_salary_in_report(env):
    rows = service(env["db"]).listing(EmployeeDataFilters())
    assert not any("salary" in key or "allowance" in key or "wage" in key for key in rows[0])


# ---- الشاشة -----------------------------------------------------------------------------------------------
def test_screen_defaults_and_access_columns(env):
    screen = EmployeeDataScreen(today=TODAY)
    assert screen.windowTitle().endswith("تقرير بيانات الموظفين") and screen.REPORT_KEY == "rep_employee_data"
    assert screen.combos["status"].currentText() == "نشط" and screen.group == "none"
    assert screen.combos["profession"].itemText(0) == "الكلّ"
    assert screen.combos["profession"].itemText(screen.combos["profession"].count() - 1) == "— غير محدّد"
    assert headers(screen) == TITLES
    first = table_texts(screen, 0)
    assert first == ["1", "1", "حنيف الرحمن", "المطبخ - K", "طباخ", "الهند", "13/06/2024", "دائم", "نشط"]
    assert table_texts(screen, 2)[5] == "—"                                     # روهيل بلا جنسية
    last = table_texts(screen, screen.table.rowCount() - 1)
    assert last[0] == "الإجمالي — 3 موظفًا"
    assert screen.cards["employees"].value.text() == "3" and screen.cards["profession"].value.text() == "طباخ"
    assert screen.cards["service"].value.text() == "1.3 سنة"
    screen.set_filter("status", None)
    assert screen.table.rowCount() == 6 and screen.count_label.text() == "5 موظفًا"
    inactive = table_texts(screen, 1)
    assert inactive[2] == "أحمد عبد السلام" and inactive[8] == "غير نشط"
    screen.set_filter("nationality", UNDEFINED)
    assert [table_texts(screen, r)[2] for r in range(screen.table.rowCount() - 1)] == ["سارة علي", "روهيل أحمد"]
    screen.reset_filters()
    assert screen.combos["status"].currentText() == "نشط" and screen.combos["nationality"].currentIndex() == 0


def test_screen_grouping_and_optional_columns(env):
    screen = EmployeeDataScreen(today=TODAY)
    screen.set_group("department")
    texts = [table_texts(screen, r) for r in range(screen.table.rowCount())]
    assert "القسم" not in headers(screen)
    assert texts[0][0].startswith("▾ المطبخ - K — 3 موظف") and "الهند 2" in texts[0][0]
    assert texts[4][0] == "عدد المطبخ - K: 3 موظف" and screen.count_label.text() == "3 موظفًا في 1 مجموعة"
    order, shown, printed = screen.prefs.defaults()
    screen.prefs.set(order, shown | {"residence_expiry_date", "service_text"}, printed)
    screen.set_group("none")
    cols = headers(screen)
    assert "انتهاء الإقامة" in cols and "مدة الخدمة" in cols
    row = table_texts(screen, 0)
    assert row[cols.index("انتهاء الإقامة")] == "01/12/2026" and row[cols.index("مدة الخدمة")] == "2 س 6 ش"
    cell = screen.table.item(0, cols.index("انتهاء الإقامة"))
    assert cell.background().color().name() == "#fee2e2"                      # منتهية بالأحمر


# ---- الطباعة وExcel -------------------------------------------------------------------------------------------
def test_print_portrait_then_landscape_with_more_columns(env):
    screen = EmployeeDataScreen(today=TODAY)
    html = screen.build_html("preview")
    assert "landscape" not in html and "تقرير بيانات الموظفين" in html and "الحالة: نشط" in html
    assert "الإجمالي — 3 موظفًا" in html and "ملخّص حسب" not in html and "<th>مدة الخدمة</th>" not in html
    order, shown, printed = screen.prefs.defaults()
    screen.prefs.set(order, shown, printed | {"residence_expiry_date"})        # 10 أعمدة ← بالعرض
    html = screen.build_html("print")
    assert "size: A4 landscape" in html and "<th>انتهاء الإقامة</th>" in html and "class='bad c'>01/12/2026" in html
    assert "انتهاء الإقامة" not in headers(screen)                              # اختيار الطباعة لا يغيّر الشاشة
    choices = screen.print_choices()
    choices.hidden = set()
    html = screen.build_html("preview", choices)
    assert "ملخّص حسب المهنة" in html and "ملخّص حسب نوع التعيين" in html
    screen.set_group("profession")
    assert "عدد طباخ: 3 موظف" in screen.build_html("print")


def test_print_empty(env):
    screen = EmployeeDataScreen(today=TODAY)
    empty = build_employee_data_html(EmployeeDataPrint(screen.prefs.print_columns(), [], totals_of([]), TODAY))
    assert "لا يوجد موظفون بهذا الفلتر" in empty


def test_excel_export(env):
    screen = EmployeeDataScreen(today=TODAY)
    path = env["tmp"] / "employee_data.xlsx"
    assert screen.export_to(path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["بيانات الموظفين", "ملخّص حسب القسم", "ملخّص حسب المهنة", "ملخّص حسب الجنسية",
                             "ملخّص حسب نوع التعيين"]
    ws = wb["بيانات الموظفين"]
    assert [ws.cell(6, c).value for c in range(1, 10)] == TITLES
    assert ws.cell(7, 3).value == "حنيف الرحمن" and ws.cell(9, 3).value == "روهيل أحمد" and ws.cell(10, 3).value is None
    assert env["shown"][-1] == "صُدِّر 3 موظفًا."
