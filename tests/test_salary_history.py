"""اختبارات «سجلّ الراتب الأساسي بتاريخ سريان» (قرار المستخدم 27 — السكريبت 0007، النموذج 5 في ملف الموظفين).

* الدوالّ: «الشهر الحالي / القادم» ← أوّل الشهر، والحالة (سابق / ساري / قادم) والفرق.
* القاعدة: ``hr.basic_salary_on`` و``hr.daily_wage_on`` بمثال المستخدم (5,000 ← 7,000 من 1/2027 ← 8,000 من 4/2027)،
  وأوّل سجلّ للبيانات المنقولة من 01/01/2020، ومزامنة الراتب الساري اليوم.
* الخدمة: تغيير الأساسي يحتاج اختيار الشهر، والزيادة القادمة لا تغيّر الملف حتى يأتي شهرها، وتصحيح الشهر نفسه، والحذف
  (لا يُحذف آخر سجلّ)، وسجلّ التعديلات.
* الأجر اليومي للغياب والإضافي والأجازة والغياب الجماعي **من راتب تاريخ القيد**، والقيد المحفوظ يبقى بأجره.
* الشاشة: الرسالة («الشهر الحالي / القادم / إلغاء»)، والبطاقتان، وتبويب «سجلّ الراتب»، وحذف سجلّ.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.database import db as dbm
from app.database import migrator
from app.repositories.salary_history_repository import SalaryHistoryRepository
from app.security.session import SESSION
from app.services.absence_service import AbsenceService, same_month
from app.services.auth_service import AuthService
from app.services.employee_service import (APPLY_CURRENT, APPLY_NEXT, SALARY_CURRENT, SALARY_OLD, SALARY_UPCOMING,
                                           EmployeeService, effective_month, month_start, next_month_start,
                                           salary_rows)
from app.services.errors import BusinessError
from app.services.leave_service import LeaveService
from app.services.overtime_service import TYPE_SALARY, OvertimeService
from app.services.permissions_sync_service import PermissionsSyncService
from app.ui.common import messages
from app.ui.screens import employees_screen as es
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

TODAY = dt.date(2026, 12, 11)
ALLOWANCES = 1500 + 500 + 500                 # السكن + المواصلات + أخرى


@pytest.fixture()
def env(qapp, temp_db, monkeypatch):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)
    shown: list[str] = []
    monkeypatch.setattr(messages, "ask_save", lambda _p: True)
    monkeypatch.setattr(messages, "ask_yes_no", lambda _p, _t, _text: True)
    monkeypatch.setattr(messages, "show_saved", lambda _p: shown.append("saved"))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    temp_db.execute("INSERT INTO hr.departments (id, name) VALUES (1, 'الإدارة - M')")
    temp_db.execute("INSERT INTO hr.leave_types (id, name, is_deducted, is_not_deducted) "
                    "VALUES (1, 'سنوية', true, false)")
    yield {"db": temp_db, "shown": shown}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def person(name: str = "خالد مجمل سعيد", basic: float = 5000, **extra) -> dict:
    out = {"full_name": name, "basic_salary": basic, "housing_allowance": 1500, "transport_allowance": 500,
           "other_allowance": 500, "work_hours": 8, "hire_date": dt.date(2022, 6, 13), "department_id": 1,
           "salary_effective_date": dt.date(2026, 11, 3)}
    out.update(extra)
    return out


def raised(service: EmployeeService, eid: int, basic: float, typed: dt.date, apply: str,
           today: dt.date = TODAY) -> dt.date | None:
    row = service.get(eid, today)
    return service.update(eid, person(row["full_name"], basic, salary_effective_date=typed),
                          expected_version=row["row_version"], salary_apply=apply, today=today)


# ---- الدوالّ ---------------------------------------------------------------------------------------
def test_effective_month_and_rows():
    assert month_start(dt.date(2026, 12, 11)) == dt.date(2026, 12, 1)
    assert next_month_start(dt.date(2026, 12, 11)) == dt.date(2027, 1, 1)          # ديسمبر ← يناير
    assert next_month_start(dt.date(2027, 1, 31)) == dt.date(2027, 2, 1)
    assert effective_month(dt.date(2026, 12, 11), APPLY_CURRENT) == dt.date(2026, 12, 1)
    assert effective_month(dt.date(2026, 12, 11), APPLY_NEXT) == dt.date(2027, 1, 1)
    with pytest.raises(BusinessError, match="الشهر الحالي أو الشهر القادم"):
        effective_month(dt.date(2026, 12, 11), "")
    assert same_month(dt.date(2026, 12, 1), dt.date(2026, 12, 31)) and not same_month(dt.date(2026, 12, 1), None)
    history = [{"effective_from": dt.date(2020, 1, 1), "basic_salary": 5000},
               {"effective_from": dt.date(2027, 4, 1), "basic_salary": 8000},
               {"effective_from": dt.date(2027, 1, 1), "basic_salary": 7000}]
    rows = salary_rows(history, TODAY)
    assert [r["effective_from"].month for r in rows] == [4, 1, 1]                        # الأحدث أوّلًا
    assert [r["status"] for r in rows] == [SALARY_UPCOMING, SALARY_UPCOMING, SALARY_CURRENT]
    assert [r["difference"] for r in rows] == [1000, 2000, None]
    rows = salary_rows(history, dt.date(2027, 2, 1))
    assert [r["status"] for r in rows] == [SALARY_UPCOMING, SALARY_CURRENT, SALARY_OLD]
    assert rows[1]["status_text"] == "ساري"


# ---- القاعدة ---------------------------------------------------------------------------------------
def test_month_salary_functions_with_user_example(env):
    db = env["db"]
    eid = db.fetch_value("INSERT INTO hr.employees (full_name, basic_salary, housing_allowance, transport_allowance, "
                         "other_allowance) VALUES ('منقول', 5000, 1500, 500, 500) RETURNING id")
    repo = SalaryHistoryRepository(db)
    assert repo.count(eid) == 0 and repo.basic_on(eid, TODAY) == 5000                 # بلا سجلّ ← ملف الموظف
    assert repo.seed_missing() == 1 and repo.seed_missing() == 0                     # البيانات المنقولة
    first = repo.history(eid)[0]
    assert first["effective_from"] == dt.date(2020, 1, 1) and first["basic_salary"] == 5000
    repo.upsert(eid, dt.date(2027, 1, 1), 7000, None)
    repo.upsert(eid, dt.date(2027, 4, 1), 8000, None)
    on = lambda d: repo.basic_on(eid, d)  # noqa: E731
    assert (on(dt.date(2026, 11, 15)), on(dt.date(2026, 12, 31))) == (5000, 5000)     # تقرير 11/2026 و12/2026
    assert (on(dt.date(2027, 1, 1)), on(dt.date(2027, 3, 31))) == (7000, 7000)        # من 1/2027 حتى يتغيّر
    assert (on(dt.date(2027, 4, 1)), on(dt.date(2030, 1, 1))) == (8000, 8000)
    assert on(dt.date(2019, 5, 1)) == 5000                                            # قبل أوّل سجلّ = أوّله
    assert repo.daily_wage_on(eid, dt.date(2027, 2, 10)) == pytest.approx((7000 + ALLOWANCES) / 30)
    with pytest.raises(Exception):                                                    # يسري من أوّل الشهر فقط
        repo.upsert(eid, dt.date(2027, 5, 2), 9000, None)


def test_sync_current_salaries(env):
    db = env["db"]
    service = EmployeeService(db)
    eid = service.create(person(), today=TODAY)
    raised(service, eid, 7000, TODAY, APPLY_NEXT)
    repo = SalaryHistoryRepository(db)
    assert repo.sync_current(TODAY) == 0 and service.get(eid, TODAY)["basic_salary"] == 5000
    assert repo.sync_current(dt.date(2027, 1, 2)) == 1                              # فتح البرنامج في يناير
    row = db.fetch_one("SELECT basic_salary, total_salary, daily_wage FROM hr.employees WHERE id = %s", [eid])
    assert (row["basic_salary"], row["total_salary"]) == (7000, 7000 + ALLOWANCES)
    assert row["daily_wage"] == pytest.approx((7000 + ALLOWANCES) / 30)


# ---- الخدمة ---------------------------------------------------------------------------------------
def test_raise_next_month_keeps_current_salary_until_it_comes(env):
    db = env["db"]
    service = EmployeeService(db)
    eid = service.create(person(), today=TODAY)
    row = service.get(eid, TODAY)
    assert [(h["effective_from"], h["basic_salary"]) for h in row["salary_history"]] == [(dt.date(2026, 11, 1), 5000)]
    with pytest.raises(BusinessError, match="الشهر الحالي أو الشهر القادم"):
        service.update(eid, person(basic=7000), expected_version=row["row_version"], today=TODAY)
    assert raised(service, eid, 7000, TODAY, APPLY_NEXT) == dt.date(2027, 1, 1)
    row = service.get(eid, TODAY)
    assert row["basic_salary"] == 5000 and row["total_salary"] == 5000 + ALLOWANCES     # الملف = الساري اليوم
    assert row["current_salary"]["effective_from"] == dt.date(2026, 11, 1)
    upcoming = row["upcoming_salary"]
    assert (upcoming["effective_from"], upcoming["basic_salary"], upcoming["difference"]) == (dt.date(2027, 1, 1),
                                                                                            7000, 2000)
    assert service.basic_salary_on(eid, dt.date(2026, 12, 15)) == 5000
    assert service.basic_salary_on(eid, dt.date(2027, 1, 15)) == 7000
    # نفس الشهر مرّة أخرى = تصحيح (لا سجلّ جديد)
    raised(service, eid, 7200, dt.date(2026, 12, 30), APPLY_NEXT)
    assert len(service.salary_history(eid, TODAY)) == 2 and service.basic_salary_on(eid, dt.date(2027, 1, 1)) == 7200
    # الراتب نفسه = لا سؤال ولا سجلّ
    service.update(eid, person(basic="5,000.00"), expected_version=service.get(eid)["row_version"], today=TODAY)
    assert len(service.salary_history(eid, TODAY)) == 2
    audit = db.fetch_all("SELECT details FROM sec.audit_log WHERE entity = 'hr.employees' ORDER BY id")
    assert "7,000.00 يسري من 01/01/2027 (الشهر القادم)" in str(audit[1]["details"])


def test_raise_current_month_changes_file_now(env):
    service = EmployeeService(env["db"])
    eid = service.create(person(), today=TODAY)
    assert raised(service, eid, 6000, dt.date(2026, 12, 20), APPLY_CURRENT) == dt.date(2026, 12, 1)
    row = service.get(eid, TODAY)
    assert row["basic_salary"] == 6000 and row["daily_wage"] == pytest.approx((6000 + ALLOWANCES) / 30)
    assert row["upcoming_salary"] is None and row["salary_history"][0]["status"] == SALARY_CURRENT
    assert row["salary_history"][0]["notes"] == f"الشهر الحالي — {SESSION.username} 11/12/2026"


def test_delete_salary_entry(env):
    db = env["db"]
    service = EmployeeService(db)
    eid = service.create(person(), today=TODAY)
    only = service.salary_history(eid, TODAY)[0]
    with pytest.raises(BusinessError, match="لا يُحذف آخر سجلّ"):
        service.delete_salary_entry(eid, only["id"], today=TODAY)
    raised(service, eid, 6000, TODAY, APPLY_CURRENT)
    newest = service.salary_history(eid, TODAY)[0]
    other = service.create(person("آخر"), today=TODAY)
    with pytest.raises(BusinessError, match="غير موجود"):
        service.delete_salary_entry(other, newest["id"], today=TODAY)
    service.delete_salary_entry(eid, newest["id"], today=TODAY)
    row = service.get(eid, TODAY)
    assert row["basic_salary"] == 5000 and len(row["salary_history"]) == 1               # يعود الساري
    assert "salary_history_deleted" in str(db.fetch_all(
        "SELECT details FROM sec.audit_log WHERE entity = 'hr.employees' ORDER BY id DESC LIMIT 1")[0]["details"])
    service.delete(other)                                                                # سجلّه يُحذف معه
    assert db.fetch_value("SELECT count(*) FROM hr.salary_history WHERE employee_id = %s", [other]) == 0


# ---- الأجر اليومي من راتب تاريخ القيد ------------------------------------------------------------------
def test_daily_wage_follows_entry_date_salary(env):
    db = env["db"]
    service = EmployeeService(db)
    eid = service.create(person(), today=TODAY)
    raised(service, eid, 7000, TODAY, APPLY_NEXT)
    old, new = (5000 + ALLOWANCES) / 30, (7000 + ALLOWANCES) / 30
    absences = AbsenceService(db)
    dec = absences.create({"entry_date": dt.date(2026, 12, 6), "employee_id": eid, "absence_days": 2})
    jan = absences.create({"entry_date": dt.date(2027, 1, 6), "employee_id": eid, "absence_days": 2})
    assert absences.get(dec)["daily_wage"] == pytest.approx(old) and absences.get(jan)["daily_wage"] == pytest.approx(new)
    assert absences.employee(eid, dt.date(2027, 1, 6))["daily_wage"] == pytest.approx(new)   # ما تعرضه الشاشة
    # تعديل في الشهر نفسه ← الأجر كما سُجِّل؛ وإلى شهر آخر ← أجر ذلك الشهر
    db.execute("UPDATE hr.absences SET daily_wage = 99 WHERE id = %s", [dec])
    rec = absences.get(dec)
    absences.update(dec, {"entry_date": dt.date(2026, 12, 20), "employee_id": eid, "absence_days": 2},
                    expected_version=rec["row_version"])
    assert absences.get(dec)["daily_wage"] == 99
    rec = absences.get(dec)
    absences.update(dec, {"entry_date": dt.date(2027, 2, 1), "employee_id": eid, "absence_days": 2},
                    expected_version=rec["row_version"])
    assert absences.get(dec)["daily_wage"] == pytest.approx(new)
    bulk = absences.create_bulk(dt.date(2026, 12, 1), [(eid, 1)])
    assert absences.get(bulk[0])["daily_wage"] == pytest.approx(old)
    overtime = OvertimeService(db)
    ot = overtime.create({"entry_date": dt.date(2027, 3, 1), "employee_id": eid, "overtime_type": TYPE_SALARY,
                          "days": 1})
    assert overtime.get(ot)["day_wage"] == pytest.approx(new)
    assert overtime.recent(eid)[0]["employee_daily_wage"] == pytest.approx(new)            # لتغيير النوع في التعديل
    leaves = LeaveService(db)
    leave = leaves.create({"employee_id": eid, "entry_date": dt.date(2026, 12, 5), "leave_type_id": 1,
                           "start_date": dt.date(2027, 1, 10), "end_date": dt.date(2027, 1, 12),
                           "ticket_obtained": False})
    assert leaves.get(leave)["daily_wage"] == pytest.approx(old)                          # بتاريخ القيد لا البداية
    assert leaves.get(leave)["deduction_amount"] == pytest.approx(3 * old)


# ---- الشاشة (النموذج 5) ------------------------------------------------------------------------------
def test_screen_asks_month_and_shows_cards_and_history(env, monkeypatch):
    db, shown = env["db"], env["shown"]
    service = EmployeeService(db)
    eid = service.create(person(), today=TODAY)
    screen = es.EmployeesScreen(service, today=TODAY)
    assert screen.current_id == eid and screen.salary_date.value() == dt.date(2026, 11, 1)
    assert screen.current_card.value.text() == "5,000.00" and screen.upcoming_card.value.text() == "—"
    assert screen.current_card.title.text() == "الراتب الأساسي الساري (من 11/2026)"
    asked: list[tuple] = []
    answers = iter([None, APPLY_NEXT])
    monkeypatch.setattr(screen, "choose_salary_month",
                        lambda old, new, typed: asked.append((old, new, typed)) or next(answers))
    screen.edit_record()
    assert screen.salary_date.value() == TODAY
    screen.money["basic_salary"].setText("7000")
    screen.save()                                                                  # «إلغاء» ← لا حفظ
    assert screen.mode == "edit" and len(service.salary_history(eid, TODAY)) == 1
    screen.save()                                                                  # «الشهر القادم»
    assert asked == [(5000, 7000, TODAY)] * 2 and screen.mode == "view" and "saved" in shown
    assert screen.money["basic_salary"].text() == "5,000.00"                       # الساري اليوم
    assert screen.upcoming_card.title.text() == "الراتب الأساسي القادم (من 01/2027)"
    assert screen.upcoming_card.value.text() == "7,000.00  (+2,000.00)"
    assert screen.upcoming_card.note.text() == f"إجمالي الراتب {7000 + ALLOWANCES:,.2f} · اليومي {(7000 + ALLOWANCES) / 30:,.2f}"
    assert screen.bottom_tabs.tabText(1) == "📜 سجلّ الراتب (2)"
    table = screen.history_table
    assert table.rowCount() == 2 and table.item(0, 0).text() == "01/01/2027" and table.item(0, 3).text() == "قادم"
    assert table.item(0, 2).text() == "+2,000.00" and table.item(1, 3).text() == "ساري"
    # تعديل بلا تغيير في الأساسي ← لا رسالة
    screen.edit_record()
    screen.full_name.setText("خالد مجمل")
    screen.save()
    assert len(asked) == 2 and service.get(eid)["full_name"] == "خالد مجمل"
    # حذف السجلّ القادم
    assert not screen.history_delete_button.isEnabled()
    table.setCurrentCell(0, 0)                                                     # اختيار السجلّ القادم
    assert screen.history_delete_button.isEnabled()
    screen.delete_salary_entry()
    assert screen.history_table.rowCount() == 1 and screen.upcoming_card.value.text() == "—"
    screen.close()


def test_screen_month_dialog_buttons(env, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    screen = es.EmployeesScreen(EmployeeService(env["db"]), today=TODAY)
    seen: dict = {}

    def fake_exec(box):  # noqa: ANN001
        seen["text"] = box.text()
        seen["buttons"] = [b.text() for b in box.buttons()]
        next(b for b in box.buttons() if "الشهر القادم" in b.text()).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    choice = screen.choose_salary_month(5000, 7000, dt.date(2026, 12, 11))
    assert "هل تريد تطبيق الزيادة في الشهر الحالي أم الشهر القادم؟" in seen["text"]
    assert "📅 الشهر الحالي — من 01/12/2026" in seen["buttons"]
    assert "⏭ الشهر القادم — من 01/01/2027" in seen["buttons"] and "إلغاء" in seen["buttons"]
    assert choice == APPLY_NEXT
    screen.close()
