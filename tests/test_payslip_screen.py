"""اختبارات شاشة «إيصال الراتب + كشف حساب موظف» (المرحلة 5 — النموذج 1، القرار 28).

* المعادلة كالأكسس (``FMO3amil``): الأساسي + البدلات + أخرى + المكافآت + الإضافي − الغيابات − السلف − الخصومات −
  الأجازات «راتب مقدم»، والحركات بتاريخ القيد داخل الفترة.
* قرارات المستخدم: **راتب لكلّ شهر في الفترة** من سجلّ الراتب (والبدلات و«أخرى» مرّة لكلّ شهر)، و**الإضافي «إضافة
  للراتب» وحده**، ولا مرفقات.
* كشف الحساب (``HissapEmp``): الحركات بنصوص الأكسس وترتيبها، والخصومات الموجبة فقط، والتذييل.
* الشاشة: الفترة الافتراضية والأزرار السريعة، والحساب مع تغيّر الموظف أو الفترة، والطباعة، والتصدير، والصلاحيات.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, PermissionDenied
from app.services.payslip_service import (MAX_MONTHS, PayslipService, day_name, month_end, month_label,
                                          period_months)
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import payslip_screen as ps
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

TODAY = dt.date(2026, 12, 12)
DEC = (dt.date(2026, 12, 1), dt.date(2026, 12, 31))


@pytest.fixture()
def env(qapp, temp_db, monkeypatch, tmp_path):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)
    shown: list[str] = []
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    seed(temp_db)
    yield {"db": temp_db, "shown": shown, "tmp": tmp_path}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def seed(db) -> None:  # noqa: ANN001
    db.execute("INSERT INTO hr.departments (id, name) VALUES (1, 'الإدارة - M')")
    db.execute("INSERT INTO hr.professions (id, name) VALUES (1, 'مندوب مشتريات')")
    db.execute("INSERT INTO hr.employment_types (id, name) VALUES (1, 'دائم')")
    db.execute("INSERT INTO hr.leave_types (id, name, is_deducted, is_not_deducted) VALUES (1, 'مدفوعة', true, false)")
    # أحمد: الأساسي 1,000 + سكن 250 + مواصلات 250 + أخرى 1,500 (كبياناته الحقيقية)؛ وزيادة 3,000 من 01/01/2027.
    db.execute("INSERT INTO hr.employees (id, serial_no, full_name, department_id, profession_id, employment_type_id, "
               "basic_salary, housing_allowance, transport_allowance, other_allowance, hire_date) "
               "VALUES (2, 2, 'أحمد عبد السلام السيد', 1, 1, 1, 1000, 250, 250, 1500, '2022-10-21'), "
               "(4, 4, 'مشاهد خان ريحان', 1, 1, 1, 1500, 250, 250, 1000, '2021-12-20')")
    for eid, start, basic in ((2, "2020-01-01", 1000), (2, "2027-01-01", 3000), (4, "2020-01-01", 1500)):
        db.execute("INSERT INTO hr.salary_history (employee_id, effective_from, basic_salary) VALUES (%s, %s, %s)",
                   [eid, start, basic])
    ins = "INSERT INTO hr.{} (entry_no, entry_date, employee_id, {}) VALUES (%s, %s, %s, {})"
    db.execute(ins.format("bonuses", "amount, notes", "%s, %s"), [14, "2026-12-11", 2, 250, None])
    db.execute(ins.format("bonuses", "amount, notes", "%s, %s"), [15, "2026-12-20", 2, 100, "بدل إجازة أسبوعية"])
    db.execute(ins.format("bonuses", "amount, notes", "%s, %s"), [16, "2026-11-30", 2, 999, "خارج الفترة"])
    db.execute(ins.format("bonuses", "amount, notes", "%s, %s"), [17, "2026-12-11", 4, 250, None])
    db.execute(ins.format("absences", "absence_days, daily_wage", "%s, %s"), [7, "2026-12-11", 2, 3, 100])
    db.execute(ins.format("advances", "amount, other_amount", "%s, %s"), [1, "2026-12-05", 2, 300, 60])
    db.execute(ins.format("deductions", "amount, notes", "%s, %s"), [3, "2026-12-15", 2, 200, "خطأ في طلبية"])
    db.execute(ins.format("deductions", "amount, notes", "%s, %s"), [4, "2026-12-16", 2, 0, "صفر لا يظهر في الكشف"])
    # الإضافي: «للراتب» يدخل، و«للرصيد» (ولو له قيمة كما في 8 حركات من الأكسس) لا يدخل — قرار المستخدم.
    db.execute(ins.format("overtime", "overtime_type, days, day_wage, notes", "%s, %s, %s, %s"),
               [1, "2026-12-08", 2, "إضافة للراتب", 2, 100, "العيد الوطني"])
    db.execute(ins.format("overtime", "overtime_type, days, day_wage, notes", "%s, %s, %s, %s"),
               [2, "2026-12-08", 2, "إضافة للرصيد", 2, 100, None])
    # الأجازات: «راتب مقدم» تُخصم بقيمتها (الأيام × الأجر)، وغيرها لا.
    db.execute("INSERT INTO hr.leaves (entry_no, entry_date, employee_id, leave_type_id, start_date, end_date, "
               "daily_wage, salary_advance) VALUES (128, '2026-12-18', 2, 1, '2026-12-20', '2026-12-23', 100, true), "
               "(129, '2026-12-19', 2, 1, '2026-12-24', '2026-12-24', 100, false)")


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


# ---- دوالّ خالصة ---------------------------------------------------------------------------------------
def test_period_months_and_names():
    assert period_months(*DEC) == [dt.date(2026, 12, 1)]
    assert period_months(dt.date(2026, 12, 15), dt.date(2027, 1, 14)) == [dt.date(2026, 12, 1), dt.date(2027, 1, 1)]
    assert len(period_months(dt.date(2026, 1, 1), dt.date(2026, 12, 31))) == 12
    assert month_end(dt.date(2028, 2, 3)) == dt.date(2028, 2, 29) and month_end(dt.date(2026, 12, 9)).day == 31
    assert month_label(dt.date(2026, 11, 1)) == "نوفمبر 2026" and day_name(dt.date(2026, 12, 11)) == "الجمعة"
    assert ps.shift_month(dt.date(2026, 1, 1), -2) == dt.date(2025, 11, 1)


# ---- الحساب -----------------------------------------------------------------------------------------------
def test_month_matches_access_formula(env):
    slip = PayslipService(env["db"]).compute(2, *DEC)
    a = slip.amounts
    assert (a["basic"], a["allowances"], a["other"]) == (1000, 500, 1500)           # d1 · d2 · d3
    assert (a["bonuses"], a["overtime"]) == (350, 200)                              # d4 · d5 («للراتب» وحده)
    assert (a["absences"], a["advances"], a["deductions"], a["leaves"]) == (300, 360, 200, 400)   # s1..s4
    assert slip.earnings == 3550 and slip.deductions == 1260 and slip.net == 2290
    assert slip.counts == {"bonuses": 2, "overtime": 1, "absences": 1, "advances": 1, "deductions": 2, "leaves": 1}
    assert not slip.multi_month and slip.basic_note() == "الساري في ديسمبر 2026 من «سجلّ الراتب»"
    assert slip.words() == "ألفان ومائتان وتسعون درهم لا غير"


def test_salary_for_each_month_in_period(env):
    """قرار المستخدم: لكلّ شهر في الفترة راتبه (ديسمبر 1,000 + يناير 3,000 = 4,000)، والبدلات و«أخرى» × الشهور."""
    service = PayslipService(env["db"])
    slip = service.compute(2, dt.date(2026, 12, 15), dt.date(2027, 1, 14))
    assert [(m.month, m.basic) for m in slip.months] == [(dt.date(2026, 12, 1), 1000), (dt.date(2027, 1, 1), 3000)]
    assert (slip.amounts["basic"], slip.amounts["allowances"], slip.amounts["other"]) == (4000, 1000, 3000)
    assert slip.multi_month and slip.salary_changes
    assert slip.basic_note() == "شهران — ديسمبر 2026: 1,000.00 + يناير 2027: 3,000.00"
    assert service.compute(2, dt.date(2027, 1, 1), dt.date(2027, 1, 31)).amounts["basic"] == 3000
    three = service.compute(4, dt.date(2026, 10, 1), dt.date(2026, 12, 31))
    assert three.amounts["basic"] == 4500 and three.amounts["other"] == 3000 and three.basic_note().startswith("3 أشهر")


def test_statement_like_access_hissapemp(env):
    slip = PayslipService(env["db"]).compute(2, *DEC)
    moves = [(m["entry_date"].day, m["dr"], m["cr"], m["statement"]) for m in slip.movements]
    assert moves == [
        (5, 0, 360, "سلفة"),
        (8, 200, 0, "إضافي عن عدد أيام : 2 — العيد الوطني"),
        (11, 250, 0, "مكافأة"),
        (11, 0, 300, "غياب عن عدد أيام : 3"),
        (15, 0, 200, "خصومات نقدية عن : خطأ في طلبية"),
        (18, 0, 400, "أجازة تخصم من الراتب عن عدد أيام : 4"),
        (20, 100, 0, "مكافأة عن : بدل إجازة أسبوعية"),
    ]                                                   # الخصم الصفري و«للرصيد» والأجازة غير المقدّمة لا تظهر
    assert slip.movements[0]["day_name"] == "السبت"
    assert slip.summary_rows() == [("الراتب الأساسي + البدلات + أخرى", 3000), ("إجمالي الاستحقاقات", 550),
                                   ("إجمالي الراتب", 3550), ("الاستقطاعات", 1260), ("صافي الراتب", 2290)]


def test_validation(env):
    service = PayslipService(env["db"])
    with pytest.raises(BusinessError, match="اختر الموظف"):
        service.compute(None, *DEC)
    with pytest.raises(BusinessError, match="اكتب الفترة"):
        service.compute(2, None, DEC[1])
    with pytest.raises(BusinessError, match="قبل"):
        service.compute(2, DEC[1], DEC[0])
    with pytest.raises(BusinessError, match=str(MAX_MONTHS)):
        service.compute(2, dt.date(2024, 1, 1), dt.date(2026, 12, 31))
    with pytest.raises(BusinessError, match="غير موجود"):
        service.compute(999, *DEC)
    empty = service.compute(4, dt.date(2026, 6, 1), dt.date(2026, 6, 30))
    assert empty.movements == [] and empty.net == 3000


def test_permissions(env):
    db = env["db"]
    login_with(db, ["pay.payslip.view"])
    service = PayslipService(db)
    assert service.compute(2, *DEC).net == 2290
    with pytest.raises(PermissionDenied):
        service.require_print()
    with pytest.raises(PermissionDenied):
        service.require_export()
    screen = ps.PayslipScreen(service, today=TODAY)
    screen.employee.set_value(2)
    assert screen.slip is not None
    assert not screen.payslip_button.isEnabled() and not screen.export_button.isEnabled()
    assert screen.payslip_button.isHidden() is False                                # ظاهر ومعطَّل
    screen.close()
    login_with(db, ["trx.leaves.view"], "u2")
    with pytest.raises(PermissionDenied):
        PayslipService(db).compute(2, *DEC)


def slip_basic(screen) -> float:  # noqa: ANN001
    return screen.slip.amounts["basic"]


# ---- الشاشة -------------------------------------------------------------------------------------------------
def test_screen_defaults_and_recalculation(env):
    assert "payslip" in SCREEN_FACTORIES
    screen = ps.PayslipScreen(PayslipService(env["db"]), today=TODAY)
    assert (screen.start_date.value(), screen.end_date.value()) == DEC                # الشهر الحالي
    assert [c.text() for c, _a, _b in screen.chips] == ["ديسمبر 2026", "نوفمبر 2026", "أكتوبر 2026", "سنة 2026"]
    assert screen.chips[0][0].isChecked() and screen.slip is None
    assert "اختر الموظف" in screen.basic_note.text() and not screen.payslip_button.isEnabled()
    assert not hasattr(screen, "attach_button")                                     # لا مرفقات (قرار المستخدم)
    screen.employee.set_value(2)
    assert screen.slip.net == 2290 and screen.net_label.text() == "2,290.00"
    assert screen.earn_col.lines["bonuses"][1].text() == "350.00" and "(2 حركة)" in screen.earn_col.lines["bonuses"][0].text()
    assert screen.ded_col.lines["leaves"][1].text() == "400.00"
    assert screen.table.rowCount() == 7 and screen.table.item(0, 4).text() == "سلفة" and screen.table.item(0, 3).text() == "360.00"
    assert [b.value.text() for b in screen.sum_boxes] == ["3,000.00", "550.00", "3,550.00", "1,260.00", "2,290.00"]
    assert screen.payslip_button.isEnabled() and screen.statement_button.isEnabled()
    screen.chips[1][0].click()                                                     # نوفمبر
    assert screen.start_date.value() == dt.date(2026, 11, 1) and screen.slip.amounts["bonuses"] == 999
    assert screen.chips[1][0].isChecked() and not screen.chips[0][0].isChecked()
    screen.set_period(dt.date(2026, 12, 15), dt.date(2027, 1, 14))
    assert slip_basic(screen) == 4000 and "الفترة فيها <b>شهران</b>" in screen.basic_note.text()
    assert "يناير 2027: <b>3,000.00</b>" in screen.basic_note.text()
    assert screen.earn_col.lines["basic"][0].text() == "(شهران)"
    assert not any(c.isChecked() for c, _a, _b in screen.chips)
    screen.end_date.set_value(dt.date(2026, 12, 1))
    assert screen.slip is None and "قبل" in screen.basic_note.text()
    screen.close()


def test_screen_print_and_export(env):
    screen = ps.PayslipScreen(PayslipService(env["db"]), today=TODAY)
    screen.employee.set_value(2)
    page = screen.payslip_html()
    assert "إيصال راتب" in page and "أحمد عبد السلام السيد" in page and "مندوب مشتريات" in page
    assert "2,290.00" in page and "ألفان ومائتان وتسعون درهم لا غير" in page and "توقيع الموظف" in page
    assert "من 01/12/2026 إلى 31/12/2026" in page and "class=co src='data:image/png;base64," in page
    choices = screen.payslip_choices()
    choices.set_shown({"words"})
    bare = screen.payslip_html(choices)
    assert "المبلغ بالحروف" in bare and "توقيع الموظف" not in bare
    statement = screen.statement_html()
    assert "كشف حساب موظف" in statement and "حركات الفترة (7)" in statement and "خصومات نقدية عن : خطأ في طلبية" in statement
    assert "إجمالي الراتب" in statement and "3,550.00" in statement and "صافي الراتب" in statement
    screen.set_period(dt.date(2026, 12, 15), dt.date(2027, 1, 14))
    assert "شهران — ديسمبر 2026: 1,000.00 + يناير 2027: 3,000.00" in screen.payslip_html()
    screen.set_period(dt.date(2026, 6, 1), dt.date(2026, 6, 30))
    assert "لا توجد حركات" in screen.statement_html()
    screen.set_period(*DEC)
    path = env["tmp"] / "كشف.xlsx"
    assert screen.export_excel(path) and path.exists()
    from openpyxl import load_workbook

    sheet = load_workbook(path).active
    assert [c.value for c in sheet[1]] == ["التاريخ", "اليوم", "الاستحقاقات", "الاستقطاعات", "البيان"]
    values = [[c.value for c in row] for row in sheet.iter_rows(min_row=2)]
    assert values[0] == ["05/12/2026", "السبت", None, 360, "سلفة"]
    assert [None, None, 1000, None, "الراتب الأساسي"] in values and [None, None, 2290, None, "صافي الراتب"] in values
    assert [None, None, None, 400, "الأجازات"] in values
    screen.close()
