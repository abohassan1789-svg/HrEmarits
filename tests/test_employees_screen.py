"""اختبارات شاشة «ملف الموظفين» (المرحلة 5 — النموذج 1 دون قائمة «البحث والتسجيل») ونافذة البحث بالفلاتر.

* الخدمة: الحفظ والتعديل، ومنع تكرار الاسم ورقم الهوية والرقم الوظيفي، والترقيم التلقائي واليدوي، والحسابات
  (الإجمالي · الأجر اليومي · أجر الساعة) ورصيد الأجازات بمعادلة الأكسس، والصورة داخل القاعدة، ومنع حذف المستعمل،
  وسجلّ التعديلات و``row_version``، والصلاحيات، والمرفقات.
* نافذة البحث: الفلاتر (الكود · الاسم · القسم · المهنة · الجنسية) مجتمعة، وأوّل 300 + «عرض المزيد»، والعرض.
* الشاشة: الأزرار حسب الصلاحيات، والتنقّل، وجديد ← حفظ، وتعديل، وحذف، والتحقّق الفوري، والطباعة، والتصدير.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QHeaderView, QPushButton

from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services.attachment_service import AttachmentService
from app.services.auth_service import AuthService
from app.services.employee_service import (EXPIRED, NONE, OK, SOON, EmployeeSearchSource, EmployeeService,
                                           days_text, document_status, documents, leave_balance, months_diff)
from app.services.errors import BusinessError, ConcurrentEditError, PermissionDenied
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import employees_screen as es
from app.ui.dialogs import employee_search_dialog as sd
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_attachments import png_bytes

TODAY = dt.date(2026, 12, 11)


@pytest.fixture()
def env(qapp, temp_db, monkeypatch, tmp_path):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)
    shown: list[str] = []
    asked: list[str] = []
    monkeypatch.setattr(messages, "ask_save", lambda _p: True)
    monkeypatch.setattr(messages, "ask_yes_no", lambda _p, _t, text: asked.append(text) or True)
    monkeypatch.setattr(messages, "show_saved", lambda _p: shown.append("saved"))
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "warn", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    seed_settings(temp_db)
    yield {"db": temp_db, "shown": shown, "asked": asked, "tmp": tmp_path}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def seed_settings(db) -> None:  # noqa: ANN001
    for table, names in (("hr.departments", ["الإدارة - M", "المطبخ - K", "الخدمات - S"]),
                         ("hr.professions", ["محاسب", "طباخ", "سائق"]),
                         ("hr.nationalities", ["مصر", "الهند", "باكستان"]),
                         ("hr.employment_types", ["دائم", "مؤقت"]),
                         ("hr.employee_statuses", ["نشط", "غير نشط"])):
        for i, name in enumerate(names, start=1):
            db.execute(f"INSERT INTO {table} (id, name) VALUES (%s, %s)", [i, name])


def data(name: str = "خالد مجمل سعيد", **extra) -> dict:
    out = {"full_name": name, "basic_salary": 1000, "housing_allowance": 1500, "transport_allowance": 500,
           "other_allowance": 500, "work_hours": 10, "hire_date": dt.date(2022, 6, 13), "department_id": 1,
           "profession_id": 1, "nationality_id": 1, "employment_type_id": 1, "status_id": 1,
           "id_number": "784199717532933", "id_expiry_date": dt.date(2028, 6, 10)}
    out.update(extra)
    return out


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


def screen_for(service: EmployeeService | None = None) -> es.EmployeesScreen:
    screen = es.EmployeesScreen(service, today=TODAY)
    screen.search_delay_ms = 0
    return screen


# ---- الحسابات (دوالّ خالصة) ---------------------------------------------------------------------------
def test_access_formulas():
    assert months_diff(dt.date(2022, 6, 13), TODAY) == 54          # DateDiff('m') = حدود الأشهر لا الأشهر الكاملة
    assert months_diff(dt.date(2026, 11, 30), TODAY) == 1
    assert months_diff(None, TODAY) is None
    assert leave_balance(dt.date(2022, 6, 13), TODAY, 118, 0) == 17          # الموظف 1 في بيانات الأكسس
    assert leave_balance(dt.date(2026, 1, 1), TODAY, 10, 3.5) == 11 * 2.5 - 10 + 3.5
    assert leave_balance(None, TODAY, 5, 5) is None
    assert days_text(17.0) == "17 يومًا" and days_text(17.5) == "17.5 يومًا" and days_text(None) == "—"
    assert document_status(None, TODAY) == (NONE, "—")
    assert document_status(TODAY - dt.timedelta(days=3), TODAY) == (EXPIRED, "منتهية منذ 3 يومًا")
    assert document_status(TODAY + dt.timedelta(days=41), TODAY) == (SOON, "باقٍ 41 يومًا")
    assert document_status(TODAY + dt.timedelta(days=61), TODAY) == (OK, "سارية")
    rows = documents({"id_number": "1", "id_expiry_date": TODAY}, TODAY)
    assert [r["title"] for r in rows] == ["الهوية", "الإقامة", "الجواز", "بطاقة العمل", "التأمين الصحي",
                                          "البطاقة الصحية", "عقد العمل"]
    assert rows[0]["status_kind"] == SOON and rows[-1]["number"] is None


def test_registered_with_permissions():
    assert "employees" in SCREEN_FACTORIES
    assert es.EmployeesScreen.MODULE == "emp" and es.EmployeesScreen.TARGET == "employees"
    assert es.EmployeesScreen.ATTACH_ENTITY == "hr.employees"


# ---- الخدمة -----------------------------------------------------------------------------------------
def test_save_edit_with_calculations_audit_and_version(env):
    db = env["db"]
    service = EmployeeService(db)
    assert service.next_numbers() == {"serial_no": 1, "employee_no": 1}
    eid = service.create(data("  خالد   مجمل سعيد  ", employee_no=None))
    row = service.get(eid, TODAY)
    assert row["full_name"] == "خالد مجمل سعيد" and row["serial_no"] == 1 and row["employee_no"] is None
    assert (row["total_salary"], row["total_allowances"]) == (3500, 2000)
    assert row["daily_wage"] == pytest.approx(3500 / 30) and row["hourly_wage"] == pytest.approx(3500 / 30 / 10)
    assert row["department_name"] == "الإدارة - M" and row["status_name"] == "نشط"
    assert row["leave_balance_days"] == 135 and row["service_months"] == 54 and row["row_version"] == 1
    with pytest.raises(BusinessError, match="الشهر الحالي أو الشهر القادم"):          # تغيّر الأساسي دون اختيار الشهر
        service.update(eid, data("خالد مجمل", work_hours=0, basic_salary="1,200"), expected_version=1, today=TODAY)
    service.update(eid, data("خالد مجمل", work_hours=0, basic_salary="1,200"), expected_version=1,
                   salary_apply="current", today=TODAY)
    row = service.get(eid, TODAY)
    assert row["full_name"] == "خالد مجمل" and row["hourly_wage"] is None and row["row_version"] == 2
    assert row["basic_salary"] == 1200
    with pytest.raises(ConcurrentEditError):
        service.update(eid, data("قديم"), expected_version=1)
    audit = db.fetch_all("SELECT action, details FROM sec.audit_log WHERE entity = 'hr.employees' ORDER BY id")
    assert [a["action"] for a in audit] == ["create", "update"]
    assert "full_name" in audit[1]["details"]["changed"]


def test_numbering_automatic_and_manual(env):
    service = EmployeeService(env["db"])
    a = service.create(data("أ", id_number=None, serial_no=None, employee_no=7))
    b = service.create(data("ب", id_number=None, serial_no=20))
    assert service.get(a)["serial_no"] == 1 and service.get(a)["employee_no"] == 7
    assert service.get(b)["serial_no"] == 20 and service.get(b)["employee_no"] is None
    assert service.next_numbers() == {"serial_no": 21, "employee_no": 8}
    with pytest.raises(BusinessError, match="الرقم الوظيفي 7 مسجَّل"):
        service.create(data("ج", id_number=None, employee_no="7"))
    with pytest.raises(BusinessError, match="رقمًا صحيحًا"):
        service.create(data("ج", id_number=None, employee_no="x1"))
    with pytest.raises(BusinessError, match="موجبًا"):
        service.create(data("ج", id_number=None, serial_no=-3))
    assert service.employee_no_taken("7") and not service.employee_no_taken("7", exclude_id=a)


def test_name_and_id_number_are_unique(env):
    service = EmployeeService(env["db"])
    eid = service.create(data("أحمد السيد", id_number=" 784-1 "))
    with pytest.raises(BusinessError, match="موجود من قبل"):
        service.create(data("  أحمد   السيد ", id_number=None))
    with pytest.raises(BusinessError, match="رقم الهوية «784-1» مسجَّل للموظف «أحمد السيد»"):
        service.create(data("محمود", id_number="784-1"))
    with pytest.raises(BusinessError, match="اسم الموظف مطلوب"):
        service.create(data("   "))
    with pytest.raises(BusinessError, match="لا يكون سالبًا"):
        service.create(data("محمود", id_number=None, basic_salary=-1))
    with pytest.raises(BusinessError, match="القسم المختار غير موجود"):
        service.create(data("محمود", id_number=None, department_id=99))
    assert service.name_taken("أحمد  السيد") and not service.name_taken("أحمد السيد", exclude_id=eid)
    assert service.id_number_taken("784-1") and not service.id_number_taken("")
    service.update(eid, data("أحمد السيد", id_number="784-1"))           # نفسه: لا تكرار


def test_leave_balance_from_leaves_and_overtime(env):
    db = env["db"]
    service = EmployeeService(db)
    eid = service.create(data())
    db.execute("INSERT INTO hr.leave_types (id, name, is_deducted) VALUES (1, 'مدفوعة', true), (2, 'مرضية', false)")
    leaves = [(dt.date(2025, 1, 1), dt.date(2025, 1, 30), True), (dt.date(2025, 6, 1), dt.date(2025, 6, 10), True),
              (dt.date(2025, 8, 1), dt.date(2025, 8, 5), False)]                     # المرضية لا تُحسب
    for start, end, paid in leaves:
        db.execute("INSERT INTO hr.leaves (entry_date, employee_id, start_date, end_date, salary_advance) "
                   "VALUES (%s, %s, %s, %s, %s)", [start, eid, start, end, paid])
    for kind, days in (("إضافة للرصيد", 3), ("إضافة للرصيد", 1.5), ("إضافة للراتب", 9)):
        db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days) VALUES (%s, %s, %s, %s)",
                   [TODAY, eid, kind, days])
    row = service.get(eid, TODAY)
    assert (row["paid_leave_days"], row["overtime_balance_days"]) == (40, 4.5)
    assert row["leave_balance_days"] == 54 * 2.5 - 40 + 4.5


def test_photo_inside_database(env):
    db = env["db"]
    service = EmployeeService(db)
    image = png_bytes()
    eid = service.create(data(photo=image))
    row = service.get(eid)
    assert row["photo"] == image and row["photo_mime"] == "image/png" and row["photo_size"] == len(image)
    service.update(eid, {"full_name": "خالد مجمل سعيد"})                       # دون مفتاح الصورة: تبقى
    assert service.get(eid)["photo"] == image
    with pytest.raises(BusinessError, match="ملف الصورة غير صالح"):
        service.update(eid, {"photo": b"not an image"})
    service.update(eid, {"photo": None})
    assert service.get(eid)["photo"] is None and service.get(eid)["photo_mime"] is None
    audit = db.fetch_all("SELECT details FROM sec.audit_log WHERE entity = 'hr.employees' ORDER BY id")
    assert audit[0]["details"]["after"]["photo_info"].startswith("صورة (")              # حجمها لا محتواها


def test_used_employee_cannot_be_deleted(env):
    db = env["db"]
    service = EmployeeService(db)
    used = service.create(data("مستعمل", id_number=None))
    db.execute("INSERT INTO hr.bonuses (entry_date, employee_id, amount) VALUES (%s, %s, 100), (%s, %s, 50)",
               [TODAY, used, TODAY, used])
    db.execute("INSERT INTO hr.overtime (entry_date, employee_id, days) VALUES (%s, %s, 1)", [TODAY, used])
    with pytest.raises(BusinessError) as err:
        service.delete(used)
    assert "له حركات (3)" in str(err.value) and "المكافآت: 2" in str(err.value) and "الإضافي: 1" in str(err.value)
    free = service.create(data("حرّ", id_number=None))
    attachments = AttachmentService("hr.employees", db)
    path = env["tmp"] / "a.png"
    path.write_bytes(png_bytes())
    attachments.add_files(free, [path], "حرّ")
    service.delete(free, expected_version=1)
    assert service.get(free) is None and attachments.count(free) == 0
    actions = [r["action"] for r in db.fetch_all(
        "SELECT action FROM sec.audit_log WHERE entity = 'hr.employees' AND entity_id = %s ORDER BY id",
        [str(free)])]
    assert actions[0] == "create" and actions[-1] == "delete"               # وبينهما سطر إضافة المرفق


def test_permissions(env):
    db = env["db"]
    eid = EmployeeService(db).create(data())
    login_with(db, ["emp.employees.view"])
    service = EmployeeService(db)
    assert service.get(eid)["full_name"] == "خالد مجمل سعيد"
    for call in (lambda: service.create(data("جديد", id_number=None)), lambda: service.update(eid, data("م")),
                 lambda: service.delete(eid), lambda: service.export_rows()):
        with pytest.raises(PermissionDenied):
            call()
    screen = screen_for(service)
    assert screen.current_id == eid
    assert not screen.new_button.isEnabled() and not screen.edit_button.isEnabled()
    assert not screen.delete_button.isEnabled() and not screen.export_button.isEnabled()
    assert not screen.print_button.isEnabled()
    assert screen.lookup_button.isEnabled() and not screen.attach_button.isEnabled()     # بلا «المرفقات»
    screen.close()
    login_with(db, [], username="u2")
    with pytest.raises(PermissionDenied):
        EmployeeService(db).search()


# ---- نافذة البحث -------------------------------------------------------------------------------------
def seed_people(service: EmployeeService) -> dict[str, int]:
    people = {"خالد سعيد": (1, 1, 1), "أحمد السيد": (1, 2, 1), "مشاهد خان": (2, 2, 2), "حسنين خان": (2, 3, 3),
              "صلاح الدين": (3, 2, 2)}
    return {name: service.create(data(name, id_number=None, department_id=d, profession_id=p, nationality_id=n))
            for name, (d, p, n) in people.items()}


def test_search_filters_combine(env):
    service = EmployeeService(env["db"])
    ids = seed_people(service)
    names = lambda f: [r["full_name"] for r in service.search(f)]  # noqa: E731
    assert len(service.search()) == 5 and service.search_count() == 5
    assert names({"name": "خان"}) == ["مشاهد خان", "حسنين خان"]
    assert names({"name": "خان", "department_id": 2, "profession_id": 2}) == ["مشاهد خان"]
    assert names({"nationality_id": 2}) == ["مشاهد خان", "صلاح الدين"]
    assert names({"code": ids["أحمد السيد"]}) == ["أحمد السيد"]
    assert names({"code": ids["أحمد السيد"], "department_id": 2}) == []
    assert service.search_count({"name": "خان", "nationality_id": 3}) == 1
    row = service.search({"name": "حسنين"})[0]
    assert (row["department_name"], row["profession_name"], row["nationality_name"]) == ("المطبخ - K", "سائق",
                                                                                          "باكستان")


def test_search_dialog(env):
    service = EmployeeService(env["db"])
    ids = seed_people(service)
    dialog = sd.EmployeeSearchDialog(EmployeeSearchSource(service), search_delay_ms=0)
    assert dialog.width() >= 1200                                              # عريضة
    assert [t for _k, t in sd.COLUMNS] == ["الكود", "اسم الموظف", "القسم (الإدارة)", "المهنة", "الجنسية"]
    header = dialog.table.horizontalHeader()
    assert header.sectionResizeMode(sd.NAME_COLUMN) == QHeaderView.Stretch     # الاسم أعرض من غيره
    assert all(header.sectionResizeMode(i) == QHeaderView.Interactive for i in (0, 2, 3, 4))
    assert dialog.table.rowCount() == 5 and dialog.count.text() == "عدد السجلّات: 5"
    # القسم والمهنة والجنسية والكود قوائم منسدلة؛ والاسم خانة كتابة
    assert dialog.department.count() == 3 and dialog.code.count() == 5
    dialog.name.setText("خان")
    assert dialog.table.rowCount() == 2
    dialog.department.set_value(2)
    dialog.profession.set_value(3)
    assert [r["full_name"] for r in dialog.loaded] == ["حسنين خان"]
    dialog.nationality.setEditText("غير موجودة")
    dialog.run_search()
    assert dialog.table.rowCount() == 0                                        # قيمة ليست في القائمة = لا نتائج
    dialog.clear_filters()
    assert dialog.table.rowCount() == 5 and dialog.name.text() == ""
    dialog.code.set_value(ids["صلاح الدين"])
    assert [r["full_name"] for r in dialog.loaded] == ["صلاح الدين"]
    QTest.keyClick(dialog.name, Qt.Key_Return)                                # Enter = اختيار
    assert dialog.result() and dialog.selected_id == ids["صلاح الدين"]


def test_search_dialog_first_300_then_more(env):
    db = env["db"]
    db.execute("INSERT INTO hr.employees (full_name, department_id) "
               "SELECT 'موظف ' || g, 1 FROM generate_series(1, 305) g")
    service = EmployeeService(db)
    dialog = sd.EmployeeSearchDialog(EmployeeSearchSource(service), search_delay_ms=0)
    assert len(dialog.loaded) == 300 and dialog.count.text() == "المعروض 300 من 305"
    assert not dialog.more_button.isHidden() and dialog.more_button.text() == "عرض المزيد (5)"
    assert dialog.load_more() == 5 and dialog.table.rowCount() == 305 and dialog.more_button.isHidden()
    dialog.name.setText("موظف 30")                                             # البحث في القاعدة كلّها
    assert {r["full_name"] for r in dialog.loaded} == {"موظف 30", "موظف 300", "موظف 301", "موظف 302",
                                                       "موظف 303", "موظف 304", "موظف 305"}


# ---- الشاشة -----------------------------------------------------------------------------------------
def test_screen_navigation_and_display(env):
    service = EmployeeService(env["db"])
    ids = seed_people(service)
    screen = screen_for(service)
    assert screen.list_box.isHidden()                                          # لا قائمة «البحث والتسجيل»
    assert screen.current_id == ids["خالد سعيد"] and screen.position_label.text() == "1 من 5"
    assert not screen.first_button.isEnabled() and screen.next_button.isEnabled()
    screen.go_next()
    assert screen.full_name.text() == "أحمد السيد" and screen.position_label.text() == "2 من 5"
    screen.go_last()
    assert screen.full_name.text() == "صلاح الدين" and not screen.last_button.isEnabled()
    screen.go_prev()
    assert screen.full_name.text() == "حسنين خان"
    screen.go_first()
    assert screen.code_field.text() == str(ids["خالد سعيد"])
    assert screen.refs["department_id"].currentText() == "الإدارة - M"
    assert screen.current_card.value.text() == "1,000.00" and screen.total_field.text() == "3,500.00"
    assert screen.current_card.note.text() == "إجمالي الراتب 3,500.00 · اليومي 116.67"
    assert screen.current_card.title.text() == f"الراتب الأساسي الساري (من {dt.date.today():%m/%Y})"
    assert screen.upcoming_card.value.text() == "—" and screen.bottom_tabs.tabText(1) == "📜 سجلّ الراتب (1)"
    assert screen.hourly_card.value.text() == "11.67" and screen.balance_card.value.text() == "135 يومًا"
    status = screen.doc_fields["id"]["status"].text()
    assert "سارية" in status and screen.doc_fields["residence"]["status"].text() == "—"
    screen.close()


def test_screen_new_save_edit_and_live_checks(env):
    db, shown = env["db"], env["shown"]
    service = EmployeeService(db)
    first = service.create(data("موجود", employee_no=5))
    screen = screen_for(service)
    screen.new_record()
    assert screen.mode == "new" and screen.serial_no.text() == "2" and screen.employee_no.text() == "6"
    assert screen.code_field.placeholderText() == "تلقائي"
    screen.full_name.setText("موجود")
    assert "اسم الموظف موجود من قبل" in screen.warning.text()
    screen.doc_fields["id"]["number"].setText("784199717532933")
    assert "رقم الهوية مسجَّل لموظف آخر" in screen.warning.text()
    screen.full_name.setText("جديد تمامًا")
    screen.doc_fields["id"]["number"].clear()
    assert screen.warning.isHidden()
    screen.money["basic_salary"].setText("2000")
    screen.money["housing_allowance"].setText("1,000")
    assert screen.total_field.text() == "3,000.00" and "اليومي 100.00" in screen.current_card.note.text()
    screen.refs["department_id"].set_value(2)
    screen.hire_date.set_value(dt.date(2026, 10, 5))
    assert screen.balance_card.value.text() == "5 يومًا"
    screen.doc_fields["passport"]["number"].setText("A123")
    screen.doc_fields["passport"]["end"].set_value(TODAY + dt.timedelta(days=10))
    assert "باقٍ 10 يومًا" in screen.doc_fields["passport"]["status"].text()
    image = env["tmp"] / "p.png"
    image.write_bytes(png_bytes())
    assert screen.set_photo_file(image) and screen.photo_clear.isEnabled()
    screen.save()
    assert "saved" in shown and screen.mode == "view"
    new_id = screen.current_id
    row = service.get(new_id)
    assert (row["full_name"], row["serial_no"], row["employee_no"], row["department_id"]) == ("جديد تمامًا", 2, 6, 2)
    assert row["passport_no"] == "A123" and row["photo"] == png_bytes() and row["total_salary"] == 3000
    assert screen.position_label.text() == "2 من 2"
    # تعديل
    screen.edit_record()
    assert screen.mode == "edit"
    screen.full_name.setText("موجود")
    assert "اسم الموظف موجود من قبل" in screen.warning.text()
    screen.save()
    assert shown[-1].startswith("ERR") and screen.mode == "edit"               # لم يُحفظ المكرَّر
    screen.full_name.setText("جديد معدّل")
    screen.refs["profession_id"].setEditText("ليست في القائمة")
    screen.save()
    assert "غير موجود في القائمة" in shown[-1] and screen.mode == "edit"
    screen.refs["profession_id"].set_value(3)
    screen.clear_photo()
    screen.save()
    row = service.get(new_id)
    assert row["full_name"] == "جديد معدّل" and row["profession_id"] == 3 and row["photo"] is None
    assert row["row_version"] == 2
    screen.go_first()
    assert screen.current_id == first
    screen.close()


def test_screen_delete_used_and_unused(env):
    db, shown = env["db"], env["shown"]
    service = EmployeeService(db)
    used = service.create(data("مستعمل", id_number=None))
    free = service.create(data("حرّ", id_number=None))
    db.execute("INSERT INTO hr.deductions (entry_date, employee_id, amount) VALUES (%s, %s, 10)", [TODAY, used])
    screen = screen_for(service)
    assert screen.current_id == used
    screen.delete()
    assert "الخصومات: 1" in shown[-1] and service.get(used) is not None and not env["asked"]
    screen.go_next()
    screen.delete()
    assert service.get(free) is None and screen.current_id == used and screen.position_label.text() == "1 من 1"
    screen.close()


def test_screen_lookup_print_export_and_attachments(env, tmp_path):
    db = env["db"]
    service = EmployeeService(db)
    ids = seed_people(service)
    path = tmp_path / "a.png"
    path.write_bytes(png_bytes())
    AttachmentService("hr.employees", db).add_files(ids["مشاهد خان"], [path], "مشاهد")
    screen = screen_for(service)
    dialog = screen.make_lookup_dialog()
    assert dialog.table.current_id() == ids["خالد سعيد"]                       # الموظف الحالي محدَّد
    screen.select_employee(ids["مشاهد خان"])
    assert screen.full_name.text() == "مشاهد خان" and screen.position_label.text() == "3 من 5"
    assert screen.attach_button.text() == "📎 المرفقات 1"
    layout = screen.exit_button.parentWidget().layout()
    order = [layout.itemAt(i).widget() for i in range(layout.count())
             if isinstance(layout.itemAt(i).widget(), QPushButton)]
    assert order.index(screen.attach_button) == order.index(screen.exit_button) - 1
    assert order[:10] == [screen.new_button, screen.edit_button, screen.save_button, screen.cancel_button,
                          screen.delete_button, screen.refresh_button, screen.lookup_button, screen.print_button,
                          screen.export_button, screen.attach_button]
    page = screen.print_html()
    assert "مشاهد خان" in page and "بيانات الموظف" in page and "الوثائق والعقد" in page and "3,500.00" in page
    assert "135 يومًا" in page
    target = tmp_path / "الموظفين.xlsx"
    assert screen.export_to(target)
    from openpyxl import load_workbook
    sheet = load_workbook(target).active
    assert sheet.max_row == 6 and sheet.cell(1, 4).value == "اسم الموظف" and sheet.cell(2, 4).value == "خالد سعيد"
    screen.close()


def test_prepare_photo_scales_big_images(qapp):
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage

    image = QImage(2000, 1000, QImage.Format_RGB32)
    image.fill(0x2E7D32)
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    out = es.prepare_photo(bytes(raw.data()))
    small = QImage()
    assert small.loadFromData(out) and max(small.width(), small.height()) == es.PHOTO_MAX_SIDE
    assert es.prepare_photo(png_bytes()) == png_bytes()                       # الصغيرة كما هي
    with pytest.raises(BusinessError):
        es.prepare_photo(b"abc")
