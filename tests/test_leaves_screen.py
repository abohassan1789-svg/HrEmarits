"""اختبارات شاشة «الأجازات» (المرحلة 5 — النموذج 1 = تصميم «الغيابات» + معادلة الرصيد + «طلب أجازة»، القرار 25).

* الحسابات كالأكسس: عدد الأيام = (النهاية − البداية) + 1، و«راتب مقدم / بدون» من نوع الأجازة، و**الرصيد السابق** =
  ``DateDiff('m', التعيين، تاريخ القيد) × 2.5 + الإضافي «إضافة للرصيد» − أيام «راتب مقدم» السابقة``، و**الرصيد حتى
  تاريخه** = السابق − الأيام (إلا النوع «لا تخصم» وحدها) — بأرقام حقيقية من الأكسس.
* الخدمة: نسخ الأجر وتاريخ التعيين، وإعادة حساب الرصيد عند تغيّر ما يُبنى عليه فقط، والتحقّق، ورقم القيد، وسجلّ
  التعديلات و``row_version``، والحذف مع المرفقات، والصلاحيات (ولا «تسجيل جماعي»).
* الشاشة: آخر 100 + «عرض المزيد» 20، والبطاقات الأربع (④ رصيد الموظف حتى اليوم)، والنموذج والمعادلة والتنبيه،
  والتصدير، و«طلب أجازة» المطبوع (الرصيد حتى تاريخه وبداية الأجازة **السابقة**)، والبحث F1.
* النقل من الأكسس (TBAgazaNOTPaid ← hr.leaves) بالمطابقة، والحركة لموظف محذوف أو بلا موظف لا تُنقل.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.data_import.access_source import MemorySource
from app.data_import.table_import import LEAVES_MAP, DataImportError, run_import
from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.attachment_service import AttachmentService
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, ConcurrentEditError, PermissionDenied
from app.services.leave_service import (TICKET_NO, TICKET_YES, LeaveService, compute_balance, days_text,
                                        deducts_balance, leave_days, salary_flags)
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import leaves_screen as ls
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_attachments import png_bytes

TODAY = dt.date(2026, 12, 11)
PAID, SICK, OTHER = 1, 2, 3            # راتب مقدم · لا تخصم · بلا اختيار (اختياري في الإعدادات كالأكسس)
# (الكود، الاسم، القسم، الراتب الأساسي، تاريخ التعيين) — الأجر اليومي = الراتب ÷ 30
EMPLOYEES = [(11, "محمد جيشان محمد شهيم", 1, 1500, dt.date(2023, 7, 16)),
             (4, "مشاهد خان ريحان", 1, 3000, dt.date(2021, 12, 20)),
             (5, "حسنين راجا", 2, 2000, dt.date(2022, 1, 10)),
             (9, "دلجان خان", 2, 1700, None)]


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
    seed(temp_db)
    yield {"db": temp_db, "shown": shown, "asked": asked, "tmp": tmp_path}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def seed(db) -> None:  # noqa: ANN001
    for i, name in enumerate(["المطبخ - K", "الإدارة - M"], start=1):
        db.execute("INSERT INTO hr.departments (id, name) VALUES (%s, %s)", [i, name])
    db.execute("INSERT INTO hr.nationalities (id, name) VALUES (1, 'الهند')")
    for tid, name, ded, not_ded in ((PAID, "إجازة مدفوعة (براتب)", True, False), (SICK, "مرضية", False, True),
                                    (OTHER, "إدارية", False, False)):
        db.execute("INSERT INTO hr.leave_types (id, name, is_deducted, is_not_deducted) VALUES (%s, %s, %s, %s)",
                   [tid, name, ded, not_ded])
    for eid, name, dept, salary, hire in EMPLOYEES:
        db.execute("INSERT INTO hr.employees (id, serial_no, full_name, department_id, basic_salary, hire_date, "
                   "nationality_id, id_number) VALUES (%s, %s, %s, %s, %s, %s, 1, %s)",
                   [eid, eid, name, dept, salary, hire, f"78419{eid:04d}"])
    # الإضافي «إضافة للرصيد» يُضاف لرصيد الأجازات، و«إضافة للراتب» لا
    for eid, kind, days in ((11, "إضافة للرصيد", 10), (11, "إضافة للرصيد", 6), (11, "إضافة للراتب", 5),
                            (4, "إضافة للرصيد", 3)):
        db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days) VALUES (%s, %s, %s, %s)",
                   [dt.date(2026, 1, 1), eid, kind, days])


def entry(employee_id: int = 11, start: dt.date = dt.date(2026, 9, 14), end: dt.date = dt.date(2026, 9, 16),
          date: dt.date = dt.date(2026, 9, 12), kind: int = PAID, **extra) -> dict:
    out = {"employee_id": employee_id, "entry_date": date, "leave_type_id": kind, "start_date": start,
           "end_date": end, "return_date": end + dt.timedelta(days=1), "phone_during_leave": "0501234567",
           "notes": "إجازة لزيارة عمان", "ticket_obtained": False}
    out.update(extra)
    return out


def many(service: LeaveService, count: int) -> list[int]:
    """أجازات يوم واحد متتالية التواريخ على الموظفين بالتناوب (الأحدث = الأخير)."""
    ids = []
    start = dt.date(2025, 1, 1)
    for i in range(count):
        day = start + dt.timedelta(days=i)
        ids.append(service.create(entry(EMPLOYEES[i % 3][0], day, day, day, kind=SICK, notes="")))
    return ids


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


def screen_for(service: LeaveService | None = None) -> ls.LeavesScreen:
    return ls.LeavesScreen(service, today=TODAY)


# ---- دوالّ خالصة ---------------------------------------------------------------------------------------
def test_formulas_match_access_and_registration():
    assert leave_days(dt.date(2026, 9, 14), dt.date(2026, 9, 16)) == 3 and leave_days(None, TODAY) is None
    assert leave_days(dt.date(2026, 7, 1), dt.date(2026, 7, 30)) == 30
    paid = {"is_deducted": True, "is_not_deducted": False}
    sick = {"is_deducted": False, "is_not_deducted": True}
    neither = {"is_deducted": False, "is_not_deducted": False}
    assert salary_flags(paid) == (True, False) and salary_flags(sick) == (False, True)
    assert salary_flags(neither) == (False, True) and salary_flags(None) == (False, False)
    assert deducts_balance(paid) and not deducts_balance(sick) and deducts_balance(neither)    # كالأكسس (t9_Exit)
    # حركة الأكسس 317: التعيين 16/07/2023 · التاريخ 12/09/2026 · إضافي 16 · مستهلك 30 · 3 أيام ← 81 ثم 78
    b = compute_balance(dt.date(2023, 7, 16), dt.date(2026, 9, 12), 16, 30, 3, True)
    assert (b.months, b.earned, b.before, b.after) == (38, 95, 81, 78)
    # حركة الأكسس 226: التعيين 28/08/2024 · 15/06/2025 · إضافي 6 · لا مستهلك ← 31؛ ومرضية ← لا تُخصم
    b = compute_balance(dt.date(2024, 8, 28), dt.date(2025, 6, 15), 6, 0, 10, False)
    assert (b.months, b.before, b.after) == (10, 31, 31)
    assert compute_balance(None, TODAY, 5, 0, 2, True).before == 0                 # دون تاريخ تعيين: 0
    assert [days_text(x) for x in (1, 2, 3, 11, 1.5)] == ["يوم واحد", "يومان", "3 أيام", "11 يومًا", "1.5 يوم"]
    assert "leaves" in SCREEN_FACTORIES
    assert (ls.LeavesScreen.MODULE, ls.LeavesScreen.TARGET, ls.LeavesScreen.ATTACH_ENTITY) == (
        "trx", "leaves", "hr.leaves")
    actions = set(reg.find_target("trx", "leaves").action_codes())
    assert actions >= {"view", "create", "edit", "save", "delete", "print", "export", "attach"}
    assert "bulk" not in actions                                                    # لا أجازة جماعية (قرار المستخدم)


# ---- الخدمة --------------------------------------------------------------------------------------------
def test_create_copies_employee_type_flags_and_balance(env):
    db = env["db"]
    service = LeaveService(db)
    assert service.next_entry_no() == 1
    first = service.create(entry(11, dt.date(2026, 7, 1), dt.date(2026, 7, 30), dt.date(2026, 7, 4)))
    row = service.get(first)
    assert (row["entry_no"], row["days"], row["daily_wage"], row["hire_date"]) == (1, 30, 50, dt.date(2023, 7, 16))
    assert row["deduction_amount"] == pytest.approx(1500)
    assert (row["salary_advance"], row["no_salary_advance"], row["type_is_deducted"], row["type_is_not_deducted"]) == (
        True, False, True, False)
    # 36 شهرًا × 2.5 = 90 + إضافي للرصيد 16 (لا «للراتب») − 0 = 106 ← − 30 = 76
    assert (row["overtime_balance_days"], row["balance_before"], row["balance_after"]) == (16, 106, 76)
    assert row["ticket_status"] == TICKET_NO and row["leave_type_name"] == "إجازة مدفوعة (براتب)"
    assert (row["month_year"], row["nationality_name"], row["row_version"]) == ("7-2026", "الهند", 1)
    second = service.create(entry(ticket_obtained=True))                           # 38 × 2.5 + 16 − 30 = 81 ← 78
    row = service.get(second)
    assert (row["balance_before"], row["balance_after"], row["ticket_status"]) == (81, 78, TICKET_YES)
    sick = service.create(entry(start=dt.date(2026, 10, 1), end=dt.date(2026, 10, 5), date=dt.date(2026, 10, 1),
                                kind=SICK))
    row = service.get(sick)                                                         # 39 × 2.5 + 16 − 33 = 80.5
    assert (row["salary_advance"], row["no_salary_advance"]) == (False, True)
    assert (row["balance_before"], row["balance_after"]) == (80.5, 80.5)          # المرضية لا تُخصم
    other = service.create(entry(start=dt.date(2026, 11, 1), end=dt.date(2026, 11, 2), date=dt.date(2026, 11, 1),
                                 kind=OTHER))
    row = service.get(other)                                                        # بلا اختيار: تُخصم كالأكسس
    assert (row["salary_advance"], row["balance_before"], row["balance_after"]) == (False, 83, 81)
    no_hire = service.get(service.create(entry(9)))
    assert (no_hire["balance_before"], no_hire["balance_after"], no_hire["hire_date"]) == (0, -3, None)
    audit = db.fetch_all("SELECT action, record_label FROM sec.audit_log WHERE entity = 'hr.leaves' ORDER BY id")
    assert [a["action"] for a in audit] == ["create"] * 5 and "محمد جيشان" in audit[0]["record_label"]


def test_update_keeps_or_recomputes_balance(env):
    db = env["db"]
    service = LeaveService(db)
    service.create(entry(11, dt.date(2026, 7, 1), dt.date(2026, 7, 30), dt.date(2026, 7, 4)))
    lid = service.create(entry())
    assert service.get(lid)["balance_before"] == 81
    # تغيّر الإضافي والراتب بعد التسجيل: تعديل الملاحظات لا يمسّ الرصيد ولا الأجر
    db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days) "
               "VALUES ('2026-10-01', 11, 'إضافة للرصيد', 4)")
    db.execute("UPDATE hr.employees SET basic_salary = 3000 WHERE id = 11")
    service.update(lid, entry(notes="  تعديل   الملاحظة "), expected_version=1)
    row = service.get(lid)
    assert (row["notes"], row["balance_before"], row["balance_after"], row["daily_wage"]) == (
        "تعديل الملاحظة", 81, 78, 50)
    # تغيير الفترة ← يُعاد الحساب (دون القيد نفسه): 95 + 20 − 30 = 85 ← − 5 = 80؛ والأجر كما سُجِّل
    service.update(lid, entry(end=dt.date(2026, 9, 18)), expected_version=2)
    row = service.get(lid)
    assert (row["days"], row["balance_before"], row["balance_after"], row["daily_wage"]) == (5, 85, 80, 50)
    # تغيير الموظف ← أجره وتاريخ تعيينه: 4 = 57 شهرًا × 2.5 + 3 = 145.5
    service.update(lid, entry(4, end=dt.date(2026, 9, 18)), expected_version=3)
    row = service.get(lid)
    assert (row["employee_id"], row["daily_wage"], row["hire_date"]) == (4, 100, dt.date(2021, 12, 20))
    assert (row["balance_before"], row["balance_after"]) == (145.5, 140.5)
    with pytest.raises(ConcurrentEditError):
        service.update(lid, entry(4), expected_version=1)


def test_entry_number_suggested_manual_and_unique(env):
    service = LeaveService(env["db"])
    a = service.create(entry())
    b = service.create(entry(4, entry_no="20"))
    assert service.get(a)["entry_no"] == 1 and service.get(b)["entry_no"] == 20 and service.next_entry_no() == 21
    with pytest.raises(BusinessError, match="رقم القيد 20 مسجَّل"):
        service.create(entry(5, entry_no=20))
    service.update(b, entry(4, entry_no=20, notes="x"), expected_version=1)
    with pytest.raises(BusinessError, match="رقمًا صحيحًا"):
        service.create(entry(5, entry_no="x"))


@pytest.mark.parametrize("bad, message", [
    ({"employee_id": None}, "اختر الموظف"), ({"leave_type_id": None}, "اختر نوع الأجازة"),
    ({"start_date": None}, "بداية الأجازة مطلوب"), ({"end_date": None}, "نهاية الأجازة مطلوب"),
    ({"end_date": dt.date(2026, 9, 1)}, "قبل بدايتها"), ({"entry_date": None}, "التاريخ مطلوب"),
    ({"end_date": dt.date(2027, 12, 31)}, "أكبر من المسموح"), ({"notes": "س" * 101}, "أطول من المسموح"),
    ({"phone_during_leave": "1" * 26}, "أطول من المسموح"), ({"employee_id": 999}, "غير موجود"),
    ({"leave_type_id": 77}, "غير موجود"),
])
def test_validation(env, bad, message):
    with pytest.raises(BusinessError, match=message):
        LeaveService(env["db"]).create({**entry(), **bad})


def test_delete_with_attachments_and_overlaps(env):
    db = env["db"]
    service = LeaveService(db)
    lid = service.create(entry())
    assert [o["id"] for o in service.overlapping(11, dt.date(2026, 9, 16), dt.date(2026, 9, 20))] == [lid]
    assert service.overlapping(11, dt.date(2026, 9, 17), dt.date(2026, 9, 20)) == []
    assert service.overlapping(11, dt.date(2026, 9, 14), dt.date(2026, 9, 14), exclude_id=lid) == []
    AttachmentService("hr.leaves", db=db).add_data(lid, [("تذكرة.png", png_bytes())])
    service.delete(lid, expected_version=1)
    assert service.get(lid) is None
    assert db.fetch_value("SELECT count(*) FROM core.attachments WHERE entity = 'hr.leaves'") == 0
    assert db.fetch_value("SELECT count(*) FROM sec.audit_log WHERE entity = 'hr.leaves' AND action = 'delete'") == 1


def test_recent_paging_filters_and_totals(env):
    service = LeaveService(env["db"])
    ids = many(service, 130)
    recent = service.recent()
    assert len(recent) == 100 and recent[0]["id"] == ids[-1]
    assert len(service.recent(limit=120)) == 120 and service.count() == 130
    assert service.count(11) == 44 and {r["employee_id"] for r in service.recent(11)} == {11}
    assert [r["id"] for r in service.recent(on_date=dt.date(2025, 1, 1))] == [ids[0]]
    service.create(entry(11, dt.date(2026, 7, 1), dt.date(2026, 7, 30), dt.date(2026, 7, 4)))
    t = service.totals(11, TODAY)
    assert (t.employees, t.entries, t.days, t.paid_days) == (3, 131, 160, 30)
    assert (t.emp_entries, t.emp_days, t.emp_paid_days, t.emp_overtime, t.emp_months) == (45, 74, 30, 16, 41)
    assert t.emp_balance == pytest.approx(41 * 2.5 + 16 - 30)                     # 88.5 — حتى اليوم
    assert service.totals(9, TODAY).emp_balance is None and service.totals(None).emp_balance is None


def test_permissions_view_only(env):
    db = env["db"]
    LeaveService(db).create(entry())
    login_with(db, ["trx.leaves.view"])
    service = LeaveService(db)
    assert service.count() == 1
    with pytest.raises(PermissionDenied):
        service.create(entry(4))
    with pytest.raises(PermissionDenied):
        service.export_rows()
    screen = screen_for(service)
    assert not screen.new_button.isEnabled() and not screen.delete_button.isEnabled()
    assert not screen.export_button.isEnabled() and not screen.print_button.isEnabled()
    assert screen.lookup_button.isEnabled() and not screen.attach_button.isEnabled()
    screen.close()


# ---- الشاشة --------------------------------------------------------------------------------------------
def test_screen_last_100_more_20_and_cards(env):
    service = LeaveService(env["db"])
    ids = many(service, 130)
    screen = screen_for(service)
    assert len(screen.table.rows) == 100 and screen.current_id == ids[-1]
    assert screen.count_label.text() == "المعروض 100 من 130" and "آخر 100 حركة" in screen.list_info.text()
    screen.show_more()
    assert len(screen.table.rows) == 120
    screen.show_more()
    assert len(screen.table.rows) == 130 and not screen.more_button.isEnabled()
    # الأحدث: القيد 130 ← الموظف 11 (130 = 3 × 43 + 1)
    assert screen.card_employees.value.text() == "3 موظفًا" and screen.card_days.value.text() == "130 يومًا"
    assert screen.card_my_days.value.text() == "44 يومًا" and "محمد جيشان" in screen.card_my_days.sub.text()
    assert screen.card_balance.value.text() == "118.5 يومًا"                       # 41 × 2.5 + 16 − 0
    assert "41 شهرًا × 2.5" in screen.card_balance.sub.text()
    screen.filter_employee.set_value(4)
    assert {r["employee_id"] for r in screen.table.rows} == {4} and screen.current_record["employee_id"] == 4
    assert screen.card_balance.value.text() == "153 يومًا"                           # 60 × 2.5 + 3
    screen.show_all()
    assert len(screen.table.rows) == 100 and screen.filter_employee.value() is None
    screen.close()


def test_screen_new_type_dates_balance_and_save(env):
    service = LeaveService(env["db"])
    service.create(entry(11, dt.date(2026, 7, 1), dt.date(2026, 7, 30), dt.date(2026, 7, 4)))
    screen = screen_for(service)
    screen.new_record()
    assert screen.mode == "new" and screen.entry_no.text() == "2" and screen.entry_date.value() == TODAY
    assert screen.leave_type.currentIndex() == -1 and screen.ticket.text() == TICKET_NO
    screen.employee.set_value(11)
    assert screen.hire_date.text() == "16/07/2023" and screen.daily_wage.text() == "50.00"
    assert screen.department.text() == "المطبخ - K" and screen.filter_employee.value() == 11
    screen.leave_type.setCurrentIndex(screen.leave_type.findData(PAID))
    assert screen.salary_advance.isChecked() and not screen.no_salary_advance.isChecked()
    screen.start_date.set_value(dt.date(2026, 12, 20))
    screen.end_date.set_value(dt.date(2026, 12, 29))
    assert screen.days.text() == "10"
    # 41 × 2.5 = 102.5 + 16 − 30 = 88.5 ← − 10 = 78.5
    text = screen.balance_label.text()
    assert "41 شهرًا" in text and "88.5" in text and "78.5" in text
    assert "500.00" in screen.amount_label.text()
    screen.leave_type.setCurrentIndex(screen.leave_type.findData(SICK))
    assert screen.no_salary_advance.isChecked() and "لا تُخصم" in screen.balance_label.text()
    screen.leave_type.setCurrentIndex(screen.leave_type.findData(PAID))
    screen.start_date.set_value(dt.date(2026, 7, 25))                                # تداخل ← تنبيه
    assert "متداخلة" in screen.warning.text() and not screen.warning.isHidden()
    screen.start_date.set_value(dt.date(2026, 12, 20))
    assert screen.warning.isHidden()
    screen.ticket.setChecked(True)
    assert screen.ticket.text() == TICKET_YES
    screen.phone.setText("0509999999")
    screen.save()
    assert env["shown"][-1] == "saved" and screen.mode == "view"
    row = service.get(screen.current_id)
    assert (row["entry_no"], row["days"], row["balance_before"], row["balance_after"]) == (2, 10, 88.5, 78.5)
    assert (row["ticket_obtained"], row["ticket_status"], row["phone_during_leave"]) == (True, TICKET_YES,
                                                                                         "0509999999")
    assert "78.5" in screen.balance_label.text()                                    # المحفوظ في وضع العرض
    screen.close()


def test_screen_edit_export_print_lookup_delete(env):
    service = LeaveService(env["db"])
    first = service.create(entry(11, dt.date(2026, 7, 1), dt.date(2026, 7, 30), dt.date(2026, 7, 4)))
    lid = service.create(entry())
    screen = screen_for(service)
    assert screen.current_id == lid and screen.salary_advance.isChecked()
    screen.edit_record()
    assert "81" in screen.balance_label.text()                                      # كما حُفظ
    screen.notes.setText("ملاحظة جديدة")
    screen.save()
    assert service.get(lid)["notes"] == "ملاحظة جديدة" and service.get(lid)["balance_after"] == 78
    path = env["tmp"] / "أجازات.xlsx"
    assert screen.export_to(path) and path.exists()
    from openpyxl import load_workbook

    sheet = load_workbook(path).active
    assert [c.value for c in sheet[1]][:4] == ["رقم القيد", "التاريخ", "الكود", "اسم الموظف"]
    head = [c.value for c in sheet[1]]
    assert sheet.max_row == 3 and sheet.cell(2, head.index("رصيد الأجازات حتى تاريخه") + 1).value == 78
    assert sheet.cell(2, head.index("راتب مقدم") + 1).value == "نعم"
    page = screen.print_html()
    assert "طلب أجازة" in page and "محمد جيشان محمد شهيم" in page and "784190011" in page and "الهند" in page
    assert "يعبأ من قبل الرئيس المباشر" in page and "اعتماد السيد المدير العام" in page
    assert "class=co src='data:image/png;base64," in page                          # شعار المنشأة في الترويسة
    doc = screen.print_document()
    assert (doc.balance, doc.last_leave, doc.granted_days, doc.actual_start, doc.hire_date) == (
        "78", "01/07/2026", "3", "14/09/2026", "16/07/2023")                       # آخر أجازة = السابقة
    assert service.previous_leave(service.get(first)) is None
    dialog = screen.make_lookup_dialog()
    assert dialog.total == 2
    dialog.close()
    screen.delete()
    assert service.get(lid) is None and screen.current_id == first
    screen.close()


# ---- النقل من الأكسس --------------------------------------------------------------------------------------
def leaves_source(rows: list[dict]) -> MemorySource:
    cols = ["id"] + [f.access for f in LEAVES_MAP.fields] + [a for a, _c in LEAVES_MAP.computed]
    return MemorySource({"TBAgazaNOTPaid": (cols, [tuple(r.get(c) for c in cols) for r in rows])})


def access_row(rid: int, number: int, emp: int | None, start: dt.datetime | None, end: dt.datetime | None,
               **extra) -> dict:
    days = None if start is None else float((end - start).days + 1)
    row = {"id": rid, "number": number, "date123": dt.datetime(2026, 9, 12), "emp_id": emp, "type_id": PAID,
           "dateFirest": start, "dateFinish": end, "Mopash": None, "Phone": None, "dateFirestLAST": None,
           "dateFinishLAST": None, "Adress": "إجازة لزيارة عمان", "Notes": None, "t6": True, "t7": False, "h1": True,
           "h2": False, "t8": False, "tamam": "لم يتم الحصول على تذكرة ", "aggrday": 50.0,
           "DateeTaa": dt.datetime(2023, 7, 16), "leaveBa": 81.0, "leaveNew1": 78.0, "countAdd": 16.0, "type": None,
           "CPATION": 0.0, "count": days, "safTo": None if days is None else days * 50.0, "month123": 9,
           "year123": 2026, "TMY": "9-2026"}
    row.update(extra)
    return row


def test_import_leaves_reconciles_and_skips_orphans(env, tmp_path):
    db = env["db"]
    rows = [access_row(317, 124, 11, dt.datetime(2026, 9, 14), dt.datetime(2026, 9, 16)),
            access_row(326, 130, 4, None, None, type_id=None, t6=False, h1=False, aggrday=100.0, leaveBa=13.0,
                       leaveNew1=0.0),                                               # مسودّة بلا تواريخ ولا نوع
            access_row(150, 9, 18, dt.datetime(2023, 9, 1), dt.datetime(2023, 9, 30)),   # موظف محذوف
            access_row(219, 48, None, None, None)]                                      # بلا موظف
    result = run_import(db, leaves_source(rows), (LEAVES_MAP,), report_dir=tmp_path)
    table = result.tables[0]
    assert result.committed and table.ok and table.access_count == 4 and table.inserted == 2
    assert len(table.skipped) == 2 and "emp_id = 18" in table.skipped[0] and "بلا موظف" in table.skipped[1]
    row = LeaveService(db).get(317)
    assert (row["days"], row["deduction_amount"], row["balance_before"], row["balance_after"]) == (3, 150, 81, 78)
    assert (row["ticket_status"], row["salary_advance"], row["overtime_balance_days"]) == (TICKET_NO, True, 16)
    draft = LeaveService(db).get(326)
    assert (draft["days"], draft["deduction_amount"], draft["leave_type_id"]) == (None, None, None)
    report = result.report_path.read_text(encoding="utf-8")
    assert "لم يُنقل: السجلّ 150" in report
    assert LeaveService(db).next_entry_no() == 131
    again = run_import(db, leaves_source(rows), (LEAVES_MAP,))
    assert again.committed and again.tables[0].unchanged == 2


def test_import_leaves_detects_days_mismatch(env):
    rows = [access_row(1, 1, 11, dt.datetime(2026, 9, 14), dt.datetime(2026, 9, 16), count=4.0)]
    with pytest.raises(DataImportError, match="المطابقة"):
        run_import(env["db"], leaves_source(rows), (LEAVES_MAP,))
    assert env["db"].fetch_value("SELECT count(*) FROM hr.leaves") == 0
