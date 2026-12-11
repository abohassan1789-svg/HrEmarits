"""اختبارات شاشة «الإضافي» (المرحلة 5 — نفس تصميم «الغيابات» + «إضافي جماعي» البديل أ، القرار 24).

* الخدمة: رقم القيد المقترح والفريد، و**النوع**: «إضافة للرصيد» ← أجر اليوم 0، و«إضافة للراتب» ← الأجر اليومي من ملف
  الموظف (وثباته بعد تغيّر الراتب، وإعادة حسابه بتغيير الموظف أو النوع)، والقيمة = عدد الأيام × أجر اليوم، والتحقّق،
  وسجلّ التعديلات و``row_version``، والحذف مع المرفقات، والصلاحيات.
* القائمة: آخر 100 حركة (الأحدث أوّلًا) و«عرض المزيد» +20، وفلتر الموظف والتاريخ؛ والبطاقات الأربع.
* الإضافي الجماعي: قيود متتالية بالنوع المختار، وكلّه أو لا شيء؛ والنافذة.
* النقل من الأكسس (TBOverTime ← hr.overtime) بالمطابقة، والحركة لموظف محذوف أو بلا موظف لا تُنقل وتُذكر في التقرير.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from PySide6.QtCore import Qt

from app.data_import.access_source import MemorySource
from app.data_import.table_import import OVERTIME_MAP, DataImportError, run_import
from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.overtime_service import (TYPE_BALANCE, TYPE_SALARY, OvertimeService, days_text, overtime_amount,
                                           type_wage)
from app.services.attachment_service import AttachmentService
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, ConcurrentEditError, PermissionDenied
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.dialogs import bulk_overtime_dialog as bd
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import overtime_screen as ab
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_attachments import png_bytes

TODAY = dt.date(2026, 12, 11)
# (الكود، الاسم، القسم، المهنة، الراتب الأساسي) — الأجر اليومي = الراتب ÷ 30
EMPLOYEES = [(1, "خالد مجمل", 1, 1, 3000), (4, "مشاهد خان ريحان", 2, 2, 3000), (5, "حسنين راجا", 2, 2, 2000),
             (7, "اختر خان", 2, 3, 1750), (9, "دلجان خان", 3, 3, 1700)]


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
    for table, names in (("hr.departments", ["الإدارة - M", "المطبخ - K", "الخدمات - S"]),
                         ("hr.professions", ["محاسب", "طباخ", "سائق"])):
        for i, name in enumerate(names, start=1):
            db.execute(f"INSERT INTO {table} (id, name) VALUES (%s, %s)", [i, name])
    for eid, name, dept, prof, salary in EMPLOYEES:
        db.execute("INSERT INTO hr.employees (id, serial_no, full_name, department_id, profession_id, basic_salary) "
                   "VALUES (%s, %s, %s, %s, %s, %s)", [eid, eid, name, dept, prof, salary])


def entry(employee_id: int = 4, days: float = 2, date: dt.date = dt.date(2026, 12, 6), kind: str = TYPE_SALARY,
          **extra) -> dict:
    out = {"employee_id": employee_id, "days": days, "entry_date": date, "overtime_type": kind,
           "notes": "عمل يوم الجمعة"}
    out.update(extra)
    return out


def many(service: OvertimeService, count: int) -> list[int]:
    """قيود متتالية التواريخ على موظفين بالتناوب (الأحدث = الأخير)."""
    ids = []
    start = dt.date(2026, 1, 1)
    for i in range(count):
        ids.append(service.create(entry(EMPLOYEES[i % len(EMPLOYEES)][0], 1, start + dt.timedelta(days=i), notes="")))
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


def screen_for(service: OvertimeService | None = None) -> ab.OvertimeScreen:
    return ab.OvertimeScreen(service, today=TODAY)


# ---- دوالّ خالصة ---------------------------------------------------------------------------------------
def test_formulas_and_registration():
    assert overtime_amount(100, 2) == 200 and overtime_amount(3500 / 30, 1.5) == pytest.approx(175)
    assert overtime_amount(None, 3) == 0
    assert type_wage(TYPE_BALANCE, 100) == 0 and type_wage(TYPE_SALARY, 100) == 100 and type_wage(TYPE_SALARY, None) == 0
    assert [days_text(x) for x in (1, 2, 3, 10, 11, 1.5)] == ["يوم واحد", "يومان", "3 أيام", "10 أيام", "11 يومًا",
                                                             "1.5 يوم"]
    assert "overtime" in SCREEN_FACTORIES
    assert (ab.OvertimeScreen.MODULE, ab.OvertimeScreen.TARGET) == ("trx", "overtime")
    assert ab.OvertimeScreen.ATTACH_ENTITY == "hr.overtime"
    assert set(reg.find_target("trx", "overtime").action_codes()) >= {"view", "create", "edit", "save", "delete",
                                                                      "print", "export", "attach", "bulk"}
    assert bd.parse_days("2") == 2 and bd.parse_days("0") is None and bd.parse_days("x") is None


# ---- الخدمة --------------------------------------------------------------------------------------------
def test_create_copies_wage_computes_amount_audit_and_version(env):
    db = env["db"]
    service = OvertimeService(db)
    assert service.next_entry_no() == 1
    aid = service.create(entry(4, 2))
    row = service.get(aid)
    assert row["entry_no"] == 1 and row["day_wage"] == pytest.approx(100) and row["amount"] == pytest.approx(200)
    assert row["overtime_type"] == TYPE_SALARY
    assert row["employee_name"] == "مشاهد خان ريحان" and row["department_name"] == "المطبخ - K"
    assert (row["month"], row["year"], row["month_year"]) == (12, 2026, "12-2026") and row["row_version"] == 1
    # الأجر يبقى كما سُجِّل ولو تغيّر الراتب بعده
    db.execute("UPDATE hr.employees SET basic_salary = 6000 WHERE id = 4")
    service.update(aid, entry(4, 3, notes="  عمل   إضافي "), expected_version=1)
    row = service.get(aid)
    assert row["day_wage"] == pytest.approx(100) and row["amount"] == pytest.approx(300)
    assert row["notes"] == "عمل إضافي" and row["row_version"] == 2
    # تغيير الموظف ← أجر الموظف الجديد
    service.update(aid, entry(5, 3), expected_version=2)
    row = service.get(aid)
    assert row["employee_id"] == 5 and row["day_wage"] == pytest.approx(2000 / 30)
    assert row["amount"] == pytest.approx(200)
    # تغيير النوع إلى «إضافة للرصيد» ← أجر اليوم 0 والقيمة 0، والعودة «للراتب» ← أجر الموظف الآن
    service.update(aid, entry(5, 3, kind=TYPE_BALANCE), expected_version=3)
    row = service.get(aid)
    assert (row["overtime_type"], row["day_wage"], row["amount"]) == (TYPE_BALANCE, 0, 0)
    service.update(aid, entry(5, 3), expected_version=4)
    assert service.get(aid)["day_wage"] == pytest.approx(2000 / 30)
    with pytest.raises(ConcurrentEditError):
        service.update(aid, entry(5, 1), expected_version=1)
    audit = db.fetch_all("SELECT action, record_label, details FROM sec.audit_log WHERE entity = 'hr.overtime' "
                         "ORDER BY id")
    assert [a["action"] for a in audit] == ["create"] + ["update"] * 4
    assert "مشاهد خان ريحان" in audit[0]["record_label"] and "days" in audit[1]["details"]["changed"]


def test_balance_type_has_zero_wage(env):
    service = OvertimeService(env["db"])
    oid = service.create(entry(4, 2, kind=TYPE_BALANCE))
    row = service.get(oid)
    assert (row["overtime_type"], row["day_wage"], row["amount"], row["days"]) == (TYPE_BALANCE, 0, 0, 2)
    t = service.totals(4)
    assert (t.emp_days, t.emp_amount) == (2, 0)


def test_entry_number_suggested_manual_and_unique(env):
    service = OvertimeService(env["db"])
    a = service.create(entry(4, 1))
    b = service.create(entry(5, 1, entry_no="20"))
    assert service.get(a)["entry_no"] == 1 and service.get(b)["entry_no"] == 20 and service.next_entry_no() == 21
    with pytest.raises(BusinessError, match="رقم القيد 20 مسجَّل"):
        service.create(entry(7, 1, entry_no=20))
    service.update(b, entry(5, 2, entry_no=20), expected_version=1)          # رقمه نفسه في التعديل مسموح
    with pytest.raises(BusinessError, match="رقمًا صحيحًا"):
        service.create(entry(7, 1, entry_no="x"))


@pytest.mark.parametrize("bad, message", [
    ({"days": 0}, "أكبر من صفر"), ({"days": ""}, "مطلوب"), ({"days": "ب"}, "رقمًا"),
    ({"overtime_type": None}, "اختر النوع"), ({"overtime_type": "أخرى"}, "النوع يجب"),
    ({"employee_id": None}, "اختر الموظف"), ({"entry_date": None}, "التاريخ مطلوب"),
    ({"notes": "س" * 151}, "أطول من المسموح"), ({"employee_id": 999}, "غير موجود"),
])
def test_validation(env, bad, message):
    with pytest.raises(BusinessError, match=message):
        OvertimeService(env["db"]).create({**entry(), **bad})


def test_delete_with_attachments(env):
    db = env["db"]
    service = OvertimeService(db)
    aid = service.create(entry(4, 1))
    AttachmentService("hr.overtime", db=db).add_data(aid, [("كشف.png", png_bytes())])
    service.delete(aid, expected_version=1)
    assert service.get(aid) is None
    assert db.fetch_value("SELECT count(*) FROM core.attachments WHERE entity = 'hr.overtime'") == 0
    assert db.fetch_value("SELECT count(*) FROM sec.audit_log WHERE entity = 'hr.overtime' AND action = 'delete'") == 1


def test_recent_paging_filters_and_totals(env):
    service = OvertimeService(env["db"])
    ids = many(service, 130)
    recent = service.recent()
    assert len(recent) == 100 and recent[0]["id"] == ids[-1]                       # الأحدث أوّلًا
    assert [r["entry_date"] for r in recent] == sorted((r["entry_date"] for r in recent), reverse=True)
    assert len(service.recent(limit=120)) == 120 and service.count() == 130
    mine = service.recent(4)
    assert len(mine) == 26 and {r["employee_id"] for r in mine} == {4} and service.count(4) == 26
    day = dt.date(2026, 1, 1)
    assert [r["id"] for r in service.recent(on_date=day)] == [ids[0]] and service.count(1, day) == 1
    t = service.totals(4)
    assert (t.employees, t.entries, t.days) == (5, 130, 130)
    assert t.amount == pytest.approx(26 * (100 + 100 + 2000 / 30 + 1750 / 30 + 1700 / 30))
    assert (t.emp_entries, t.emp_days, t.emp_amount) == (26, 26, pytest.approx(2600))
    none = service.totals(None)
    assert none.emp_days == 0 and none.employees == 5


def test_bulk_sequential_wages_and_all_or_nothing(env):
    db = env["db"]
    service = OvertimeService(db)
    service.create(entry(1, 1, entry_no=7))
    ids = service.create_bulk(dt.date(2026, 12, 10), [(4, 2), (5, "2"), (7, 1.5)], "إضافي جماعي", TYPE_SALARY)
    rows = [service.get(i) for i in ids]
    assert [r["entry_no"] for r in rows] == [8, 9, 10]
    assert [r["employee_id"] for r in rows] == [4, 5, 7]
    assert [r["amount"] for r in rows] == [pytest.approx(200), pytest.approx(2000 / 30 * 2), pytest.approx(1750 / 30 * 1.5)]
    assert {r["notes"] for r in rows} == {"إضافي جماعي"} and {r["entry_date"] for r in rows} == {dt.date(2026, 12, 10)}
    assert {r["overtime_type"] for r in rows} == {TYPE_SALARY}
    sources = db.fetch_all("SELECT details FROM sec.audit_log WHERE entity = 'hr.overtime' ORDER BY id")
    assert [(s["details"].get("extra") or {}).get("source") for s in sources] == [None] + ["إضافي جماعي"] * 3
    balance = service.create_bulk(dt.date(2026, 12, 9), [(4, 1)])                  # الافتراضي «إضافة للرصيد»
    assert (service.get(balance[0])["overtime_type"], service.get(balance[0])["amount"]) == (TYPE_BALANCE, 0)
    with pytest.raises(BusinessError, match="النوع يجب"):
        service.create_bulk(TODAY, [(4, 1)], None, "أخرى")
    before = service.count()
    with pytest.raises(BusinessError, match="غير موجودين"):
        service.create_bulk(TODAY, [(4, 1), (999, 1)])
    with pytest.raises(BusinessError, match="الموظف كود 5"):
        service.create_bulk(TODAY, [(4, 1), (5, 0)])
    with pytest.raises(BusinessError, match="مكرَّر"):
        service.create_bulk(TODAY, [(4, 1), (4, 2)])
    with pytest.raises(BusinessError, match="موظفًا واحدًا"):
        service.create_bulk(TODAY, [])
    assert service.count() == before                                              # لا شيء من المحاولات الفاشلة
    assert service.overtime_on(dt.date(2026, 12, 10)) == {4: 2, 5: 2, 7: 1.5}


def test_permissions(env):
    db = env["db"]
    OvertimeService(db).create(entry(4, 1))
    login_with(db, ["trx.overtime.view"])
    service = OvertimeService(db)
    assert service.count() == 1
    with pytest.raises(PermissionDenied):
        service.create(entry(5, 1))
    with pytest.raises(PermissionDenied):
        service.create_bulk(TODAY, [(5, 1)])
    screen = screen_for(service)
    assert screen.new_button.isHidden() is False and not screen.new_button.isEnabled()
    assert not screen.bulk_button.isEnabled() and not screen.delete_button.isEnabled()
    assert not screen.export_button.isEnabled() and screen.lookup_button.isEnabled()
    assert not screen.attach_button.isEnabled() and "صلاحية «المرفقات»" in screen.attach_button.toolTip()
    screen.close()
    # «إضافة» و«حفظ» لا تكفيان للإضافي الجماعي: صلاحية «تسجيل جماعي» مستقلّة (قرار المستخدم 2026-12-11)
    login_with(db, ["trx.overtime.view", "trx.overtime.create", "trx.overtime.save"], "u2")
    service = OvertimeService(db)
    service.create(entry(5, 1))
    with pytest.raises(PermissionDenied):
        service.create_bulk(TODAY, [(7, 1)])
    screen = screen_for(service)
    assert screen.new_button.isEnabled() and not screen.bulk_button.isEnabled()
    screen.open_bulk()
    assert not hasattr(screen, "bulk_dialog")
    screen.close()
    login_with(db, ["trx.overtime.view", "trx.overtime.bulk", "trx.overtime.attach"], "u3")
    service = OvertimeService(db)
    assert len(service.create_bulk(TODAY, [(7, 1)])) == 1
    screen = screen_for(service)
    assert screen.bulk_button.isEnabled() and not screen.new_button.isEnabled() and screen.attach_button.isEnabled()
    screen.close()


# ---- الشاشة --------------------------------------------------------------------------------------------
def test_screen_last_100_more_20_and_cards(env):
    service = OvertimeService(env["db"])
    ids = many(service, 130)
    screen = screen_for(service)
    assert len(screen.table.rows) == 100 and screen.current_id == ids[-1]
    assert screen.count_label.text() == "المعروض 100 من 130" and screen.more_button.isEnabled()
    assert "آخر 100 حركة" in screen.list_info.text()
    assert screen.position_label.text() == "1 من 100"
    screen.show_more()
    assert len(screen.table.rows) == 120 and screen.current_id == ids[-1]
    screen.show_more()
    assert len(screen.table.rows) == 130 and not screen.more_button.isEnabled()
    # البطاقات: الموظف المختار = موظف القيد المعروض (الأحدث: قيد رقم 130 ← الموظف 9)
    assert screen.card_employees.value.text() == "5 موظفًا"
    assert screen.card_amount.value.text() == f"{service.totals().amount:,.2f}"
    assert screen.card_my_days.value.text() == days_text(26) and "دلجان خان" in screen.card_my_days.sub.text()
    assert screen.card_my_amount.value.text() == f"{26 * 1700 / 30:,.2f}"
    # فلتر الموظف: حركاته وحده، والبطاقتان له، و«عرض الكلّ» يرجع لآخر 100
    screen.filter_employee.set_value(4)
    assert {r["employee_id"] for r in screen.table.rows} == {4} and len(screen.table.rows) == 26
    assert "مشاهد خان ريحان" in screen.list_info.text() and screen.current_record["employee_id"] == 4
    assert screen.card_my_amount.value.text() == "2,600.00" and screen.card_my_days.value.text() == "26 يومًا"
    screen.go_next()
    assert screen.position_label.text() == "2 من 26"
    screen.show_all()
    assert len(screen.table.rows) == 100 and screen.filter_employee.value() is None
    screen.filter_date.set_value(dt.date(2026, 1, 1))
    assert [r["id"] for r in screen.table.rows] == [ids[0]]
    screen.close()


def test_screen_new_picks_employee_filters_and_saves(env):
    service = OvertimeService(env["db"])
    many(service, 6)
    screen = screen_for(service)
    screen.new_record()
    assert screen.mode == "new" and screen.entry_no.text() == "7" and screen.entry_date.value() == TODAY
    assert screen.days.text() == "1" and screen.overtime_type.currentText() == TYPE_BALANCE
    screen.employee.set_value(4)                                      # كأنّه اختير من 🔍
    assert screen.day_wage.text() == "0.00" and screen.department.text() == "المطبخ - K"   # «للرصيد» ← 0
    screen.overtime_type.setCurrentText(TYPE_SALARY)
    assert screen.day_wage.text() == "100.00"
    assert screen.filter_employee.value() == 4 and {r["employee_id"] for r in screen.table.rows} == {4}
    screen.days.setText("2.5")
    assert screen.amount.text() == "250.00" and "250.00" in screen.calc_label.text()
    assert screen.card_my_days.value.text() == days_text(service.totals(4).emp_days)
    screen.save()
    assert env["shown"][-1] == "saved" and screen.mode == "view"
    row = service.get(screen.current_id)
    assert (row["entry_no"], row["employee_id"], row["days"], row["amount"]) == (7, 4, 2.5, 250)
    assert row["overtime_type"] == TYPE_SALARY
    assert screen.table.rows[0]["id"] == screen.current_id                       # الأحدث أوّلًا في قائمة الموظف
    # تكرار نفس اليوم ← تنبيه لا يمنع
    screen.new_record()
    assert screen.employee.value() == 4                                           # القائمة مفلترة ← الموظف مقترح
    assert "إضافي مسجَّل" in screen.warning.text() and not screen.warning.isHidden()
    screen.cancel()
    assert screen.mode == "view" and screen.current_id is not None
    screen.close()


def test_screen_edit_delete_export_print_lookup(env):
    service = OvertimeService(env["db"])
    aid = service.create(entry(4, 2))
    other = service.create(entry(5, 1, date=dt.date(2026, 11, 1)))
    screen = screen_for(service)
    assert screen.current_id == aid
    screen.edit_record()
    screen.days.setText("3")
    assert screen.day_wage.text() == "100.00"                                    # أجر القيد كما سُجِّل
    screen.save()
    assert service.get(aid)["amount"] == pytest.approx(300)
    screen.edit_record()                                                         # النوع في التعديل يعيد الأجر
    screen.overtime_type.setCurrentText(TYPE_BALANCE)
    assert screen.day_wage.text() == "0.00" and screen.amount.text() == "0.00"
    screen.overtime_type.setCurrentText(TYPE_SALARY)
    assert screen.day_wage.text() == "100.00"
    screen.cancel()
    path = env["tmp"] / "إضافي.xlsx"
    assert screen.export_to(path) and path.exists()
    from openpyxl import load_workbook

    sheet = load_workbook(path).active
    assert [c.value for c in sheet[1]][:4] == ["رقم القيد", "التاريخ", "الكود", "اسم الموظف"]
    assert sheet.max_row == 3 and sheet["J2"].value == 300 and sheet["G2"].value == TYPE_SALARY
    page = screen.print_html()
    assert "إشعار إضافي" in page and TYPE_SALARY in page and "مشاهد خان ريحان" in page and "300.00" in page and "ثلاثمائة" in page
    dialog = screen.make_lookup_dialog()
    assert dialog.total == 2
    dialog.close()
    screen.delete()
    assert service.get(aid) is None and screen.current_id == other
    screen.close()


def test_bulk_dialog_select_edit_totals_and_save(env):
    service = OvertimeService(env["db"])
    service.create(entry(5, 1, date=TODAY))                                         # له إضافي في التاريخ نفسه
    dialog = bd.BulkOvertimeDialog(service, today=TODAY, search_delay_ms=0)
    assert dialog.total == 5 and dialog.table.rowCount() == 5
    assert "⚠" in dialog.table.item(dialog.row_of(5), bd.NAME).text()
    dialog.department.set_value(2)                                                   # المطبخ
    dialog.reload()
    assert {int(r["id"]) for r in dialog.loaded} == {4, 5, 7}
    dialog.default_days.setText("2")
    dialog.select_all.setChecked(True)
    dialog._on_select_all(True)
    assert dialog.selected == {4: 2, 5: 2, 7: 2}
    dialog.set_checked(5, False)                                                     # المكرَّر لا يُسجَّل
    assert dialog.set_days(7, "1") and 7 in dialog.edited
    assert dialog.table.item(dialog.row_of(7), bd.DAYS).background().color().name() == "#eff6ff"
    assert not dialog.set_days(4, "0") and dialog.selected[4] == 2
    count, days, value = dialog.totals()
    assert (count, days, value) == (2, 3, 0)                                         # «للرصيد» ← القيمة 0
    assert dialog.table.item(dialog.row_of(4), bd.WAGE).text() == "0.00"
    dialog.overtime_type.setCurrentText(TYPE_SALARY)
    count, days, value = dialog.totals()
    assert (count, days) == (2, 3) and value == pytest.approx(200 + 1750 / 30)
    assert dialog.table.item(dialog.row_of(4), bd.WAGE).text() == "100.00"
    assert dialog.save_button.text() == "💾 حفظ الإضافي (2 قيدًا)"
    dialog.search.setText("حسنين")                                                  # فلتر بالاسم: التحديد يبقى
    dialog.reload()
    assert [int(r["id"]) for r in dialog.loaded] == [5] and len(dialog.selected) == 2
    dialog.search.setText("")
    dialog.only_selected.setChecked(True)
    assert {int(r["id"]) for r in dialog.loaded} == {4, 7}
    dialog.apply_default()
    assert dialog.selected == {4: 2, 7: 2} and not dialog.edited
    dialog.notes.setText("جرد")
    dialog.save()
    assert len(dialog.created_ids) == 2 and "2 قيدًا" in env["asked"][-1]
    rows = [service.get(i) for i in dialog.created_ids]
    assert [(r["employee_id"], r["days"], r["notes"], r["overtime_type"]) for r in rows] == [
        (4, 2, "جرد", TYPE_SALARY), (7, 2, "جرد", TYPE_SALARY)]
    assert TYPE_SALARY in env["asked"][-1]
    dialog.close()


def test_screen_opens_bulk_and_refreshes(env, monkeypatch):
    service = OvertimeService(env["db"])
    screen = screen_for(service)
    assert screen.table.rows == [] and screen.card_my_days.value.text() == "—"
    ids = service.create_bulk(TODAY, [(4, 1), (5, 1)])
    screen.after_bulk(ids)
    assert len(screen.table.rows) == 2 and screen.current_id == ids[-1]
    assert screen.card_employees.value.text() == "2 موظفًا"
    screen.close()


# ---- النقل من الأكسس --------------------------------------------------------------------------------------
def overtime_source(rows: list[tuple]) -> MemorySource:
    cols = ["id"] + [f.access for f in OVERTIME_MAP.fields] + [a for a, _c in OVERTIME_MAP.computed]
    return MemorySource({"TBOverTime": (cols, rows)})


def test_import_overtime_reconciles_and_skips_orphans(env, tmp_path):
    db = env["db"]
    wage = 2000 / 30
    rows = [(8, 1, dt.datetime(2024, 7, 17), 4, TYPE_BALANCE, 1.0, 0.0, "بدل إجازة", 0.0, 7, 2024, "7-2024"),
            (238, 185, dt.datetime(2025, 12, 8), 5, TYPE_BALANCE, 2.0, wage, None, wage * 2, 12, 2025, "12-2025"),
            (264, 211, dt.datetime(2025, 12, 8), 7, None, 0.0, 58.33, None, 0.0, 12, 2025, "12-2025"),
            (34, 18, dt.datetime(2024, 12, 3), 12, TYPE_BALANCE, 1.0, 0.0, None, 0.0, 12, 2024, "12-2024"),  # محذوف
            (284, 228, dt.datetime(2025, 12, 11), None, None, 0.0, 0.0, None, 0.0, 12, 2025, "12-2025")]  # بلا موظف
    result = run_import(db, overtime_source(rows), (OVERTIME_MAP,), report_dir=tmp_path)
    table = result.tables[0]
    assert result.committed and table.ok and table.access_count == 5 and table.inserted == 3
    assert len(table.skipped) == 2 and "emp_id = 12" in table.skipped[0] and "بلا موظف" in table.skipped[1]
    stored = db.fetch_all("SELECT id, employee_id, overtime_type, days, day_wage, amount FROM hr.overtime ORDER BY id")
    assert [(r["id"], r["overtime_type"], r["amount"]) for r in stored] == [
        (8, TYPE_BALANCE, 0), (238, TYPE_BALANCE, pytest.approx(wage * 2)), (264, None, 0)]
    report = result.report_path.read_text(encoding="utf-8")
    assert "لم يُنقل: السجلّ 34" in report and "| 5 | 3 | 0 | 0 | 2 | ✓ |" in report
    assert OvertimeService(db).next_entry_no() == 212                               # العدّاد بعد أكبر رقم
    again = run_import(db, overtime_source(rows), (OVERTIME_MAP,))                  # إعادة النقل: كما هو
    assert again.committed and again.tables[0].unchanged == 3


def test_import_overtime_detects_amount_mismatch(env):
    rows = [(1, 1, dt.datetime(2024, 5, 10), 4, TYPE_SALARY, 2.0, 100.0, None, 999.0, 5, 2024, "5-2024")]
    with pytest.raises(DataImportError, match="المطابقة"):
        run_import(env["db"], overtime_source(rows), (OVERTIME_MAP,))
    assert env["db"].fetch_value("SELECT count(*) FROM hr.overtime") == 0
