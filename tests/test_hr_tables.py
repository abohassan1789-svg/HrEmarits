"""اختبارات جداول الموارد البشرية (المرحلة 4، السكريبت 0006) على قاعدة اختبار مؤقّتة:

* الجداول الستّة عشر موجودة (هي نفسها كيانات المرفقات)، ولكلّ عمود تعليق بالعربي واسمه في الأكسس.
* **الحسابات مطابقة لمعادلات الأكسس** (الحقول المحسوبة في data2.accdb): إجمالي الراتب، الأجر اليومي،
  أجر الساعة، إجمالي البدلات، قيمة الغياب، قيمة الإضافي، إجمالي السلفة، أيام الأجازة وقيمتها، الشهر/السنة.
* القيود: الأسماء والرقم الوظيفي ورقم الهوية فريدة، ولا يُحذف موظف له حركات، وتواريخ الأجازة.
* ``row_version``: يزيد مع التعديل الحقيقي فقط (الأعمدة المحسوبة لا تُحتسب تغييرًا).
* مصدر اختيار الموظف على الجدول الحقيقي (الكود / الرقم الوظيفي / الاسم + القسم).
"""

from __future__ import annotations

import datetime as dt

import psycopg
import pytest

from app.database import migrator
from app.services.attachment_service import TARGETS
from app.services.employee_lookup import employee_source

TABLES = {"departments", "professions", "employment_types", "nationalities", "employee_statuses", "leave_types",
          "employees", "absences", "overtime", "bonuses", "deductions", "advances", "leaves", "vehicles",
          "establishment_records", "company_contracts"}


@pytest.fixture()
def db(temp_db):
    migrator.migrate(temp_db)
    temp_db.execute_script("""
        INSERT INTO hr.departments (name) VALUES ('المحاسبة'), ('المخازن');
        INSERT INTO hr.leave_types (name, is_deducted, is_not_deducted) VALUES ('إجازة مدفوعة (براتب)', true, false);
    """)
    return temp_db


def add_employee(db, name="محمد أحمد", no=1001, basic=3000, housing=1000, transport=500, other=500, hours=8,
                 department="المحاسبة"):
    return db.fetch_value(
        "INSERT INTO hr.employees (serial_no, employee_no, full_name, basic_salary, housing_allowance, "
        "transport_allowance, other_allowance, work_hours, department_id, hire_date) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, (SELECT id FROM hr.departments WHERE name = %s), '2024-01-15') "
        "RETURNING id", [no - 1000, no, name, basic, housing, transport, other, hours, department])


def test_tables_exist_match_attachment_targets_and_are_commented(db):
    assert migrator.current_version(db) == 10
    found = {r["table_name"] for r in db.fetch_all(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'hr'")}
    # + سجلّ الراتب (0007) — جدول تابع لملف الموظف، لا شاشة له ولا مرفقات
    assert found == TABLES | {"salary_history"} and {f"hr.{t}" for t in TABLES} == set(TARGETS)
    missing = db.fetch_all(
        "SELECT c.relname, a.attname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'hr' AND c.relkind = 'r' "
        "AND a.attnum > 0 AND NOT a.attisdropped AND col_description(c.oid, a.attnum) IS NULL")
    assert missing == []
    # كلّ حقول الأكسس موجودة (قرار المستخدم) — أمثلة من الحقول غير المستعملة فيه
    comments = " ".join(r["d"] for r in db.fetch_all(
        "SELECT col_description(c.oid, a.attnum) AS d FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'hr' AND c.relkind = 'r' AND a.attnum > 0 "
        "AND NOT a.attisdropped"))
    for access_name in ("[ScanCode]", "[number1]", "[numberHiw]", "[balanve]", "[TypTa3in]", "[Halt]", "[h1]",
                        "[h2]", "[tamam]", "[CPATION]", "[dateFirestLAST]", "[Code_id + emp_id]"):
        assert access_name in comments, access_name


def test_employee_salary_calculations_match_access(db):
    emp = add_employee(db)
    row = db.fetch_one("SELECT total_salary, total_allowances, daily_wage, hourly_wage FROM hr.employees "
                       "WHERE id = %s", [emp])
    assert row["total_salary"] == 5000                                # TotalSal = الأساسي + السكن + المواصلات + أخرى
    assert row["total_allowances"] == 1500                            # totalBad = السكن + المواصلات
    assert row["daily_wage"] == pytest.approx(5000 / 30)              # aggrY = TotalSal / 30
    assert row["hourly_wage"] == pytest.approx(5000 / 30 / 8)         # aggarH = aggrY / Hour1
    db.execute("UPDATE hr.employees SET work_hours = 0 WHERE id = %s", [emp])
    assert db.fetch_value("SELECT hourly_wage FROM hr.employees WHERE id = %s", [emp]) is None
    db.execute("UPDATE hr.employees SET basic_salary = 6000 WHERE id = %s", [emp])
    assert db.fetch_value("SELECT daily_wage FROM hr.employees WHERE id = %s", [emp]) == pytest.approx(8000 / 30)
    assert db.fetch_value("SELECT work_hours FROM hr.employees WHERE id = %s",
                          [add_employee(db, "سالم", 1002)]) == 8   # الافتراضي كالأكسس


def test_transaction_calculations_and_month_year(db):
    emp = add_employee(db)
    db.execute("INSERT INTO hr.absences (entry_no, entry_date, employee_id, absence_days, daily_wage) "
               "VALUES (1, '2026-03-09', %s, 2.5, 150)", [emp])
    row = db.fetch_one("SELECT amount, month, year, month_year FROM hr.absences")
    assert row == {"amount": 375, "month": 3, "year": 2026, "month_year": "3-2026"}
    db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days, day_wage) "
               "VALUES ('2026-11-30', %s, 'إضافة للراتب', 3, 166.5)", [emp])
    assert db.fetch_value("SELECT amount FROM hr.overtime") == pytest.approx(499.5)
    assert db.fetch_value("SELECT month_year FROM hr.overtime") == "11-2026"
    db.execute("INSERT INTO hr.advances (entry_date, employee_id, amount, other_amount) "
               "VALUES ('2026-01-01', %s, 1000, 250)", [emp])
    assert db.fetch_value("SELECT total_amount FROM hr.advances") == 1250
    for table in ("bonuses", "deductions"):
        db.execute(f"INSERT INTO hr.{table} (entry_date, employee_id, amount) VALUES ('2026-12-11', %s, 75)", [emp])
        assert db.fetch_value(f"SELECT month_year FROM hr.{table}") == "12-2026"


def test_leave_days_and_amount(db):
    emp = add_employee(db)
    leave_type = db.fetch_value("SELECT id FROM hr.leave_types")
    db.execute("INSERT INTO hr.leaves (entry_date, employee_id, leave_type_id, start_date, end_date, daily_wage, "
               "salary_advance, ticket_obtained, ticket_status) "
               "VALUES ('2026-07-01', %s, %s, '2026-07-01', '2026-07-30', 100, true, true, "
               "'تم الحصول على تذكرة')", [emp, leave_type])
    row = db.fetch_one("SELECT days, deduction_amount, salary_advance, no_salary_advance FROM hr.leaves")
    assert row == {"days": 30, "deduction_amount": 3000, "salary_advance": True, "no_salary_advance": False}
    db.execute("UPDATE hr.leaves SET end_date = '2026-07-01'")                 # يوم واحد = (النهاية − البداية) + 1
    assert db.fetch_value("SELECT days FROM hr.leaves") == 1
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("UPDATE hr.leaves SET end_date = '2026-06-01'")


def test_unique_and_restrict_constraints(db):
    emp = add_employee(db)
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_employee(db, "محمد أحمد", 1002)                                  # الاسم فريد
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_employee(db, "اسم آخر", 1001)                                    # الرقم الوظيفي فريد
    db.execute("UPDATE hr.employees SET id_number = '784-1' WHERE id = %s", [emp])
    other = add_employee(db, "علي", 1003)
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("UPDATE hr.employees SET id_number = '784-1' WHERE id = %s", [other])
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("INSERT INTO hr.departments (name) VALUES ('المحاسبة')")
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type) "
                   "VALUES ('2026-01-01', %s, 'نوع آخر')", [emp])
    db.execute("INSERT INTO hr.bonuses (entry_date, employee_id, amount) VALUES ('2026-01-01', %s, 10)", [emp])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):                 # لا يُحذف موظف له حركات
        db.execute("DELETE FROM hr.employees WHERE id = %s", [emp])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):                 # ولا قسم عليه موظفون
        db.execute("DELETE FROM hr.departments WHERE name = 'المحاسبة'")


def test_row_version_bumps_only_on_real_change(db):
    emp = add_employee(db)
    version = lambda: db.fetch_value("SELECT row_version FROM hr.employees WHERE id = %s", [emp])  # noqa: E731
    assert version() == 1
    db.execute("UPDATE hr.employees SET basic_salary = basic_salary WHERE id = %s", [emp])
    assert version() == 1                                                  # بلا تغيير حقيقي
    db.execute("UPDATE hr.employees SET basic_salary = 3100 WHERE id = %s", [emp])
    assert version() == 2
    db.execute("INSERT INTO hr.leaves (entry_date, employee_id, start_date, end_date) "
               "VALUES ('2026-01-01', %s, '2026-01-01', '2026-01-05')", [emp])
    db.execute("UPDATE hr.leaves SET notes = notes")
    assert db.fetch_value("SELECT row_version FROM hr.leaves") == 1


def test_employee_lookup_source_on_real_table(db):
    first = add_employee(db, "محمد أحمد علي", 1001)
    add_employee(db, "سالم خالد", 1002, department="المخازن")
    source = employee_source(db)
    rows = source.fetch()
    assert [r["full_name"] for r in rows] == ["محمد أحمد علي", "سالم خالد"]
    assert rows[1]["department_name"] == "المخازن" and rows[0]["daily_wage"] == pytest.approx(5000 / 30)
    assert source.count("أحمد") == 1 and source.count("100", "employee_no") == 2
    assert source.count(str(first), "id") >= 1
    assert source.find_exact("employee_no", "1002")[0]["full_name"] == "سالم خالد"
    assert source.get(first)["hire_date"] == dt.date(2024, 1, 15)
    active = employee_source(db, where="e.department_id = (SELECT id FROM hr.departments WHERE name = %s)",
                             where_params=["المخازن"])
    assert active.count() == 1


def test_employee_field_on_real_table(qapp, db):
    from app.services.employee_lookup import employee_field

    emp = add_employee(db, "محمد أحمد علي", 1001)
    field = employee_field(db)
    field.key_edit.setText("1001")
    field.key_edit.returnPressed.emit()
    assert field.value() == emp and field.name_edit.text() == "محمد أحمد علي"
    dialog = field.make_dialog()
    assert [b.text() for b in dialog.scope_buttons.values()] == ["الكلّ", "الكود", "الرقم الوظيفي", "الاسم"]
    assert dialog.table.rowCount() == 1 and dialog.stretch_key == "full_name"
