"""أوامر SQL لشاشة «الأجازات» (المرحلة 5) — الجدول ``hr.leaves`` (الأكسس: ``TBAgazaNOTPaid``، الشاشة
``FAGAZANOTPaid``).

* عدد الأيام ``days`` = (النهاية − البداية) + 1، وقيمة الأجازة ``deduction_amount`` = الأيام × الأجر اليومي، والشهر
  والسنة و«شهر-سنة» أعمدة محسوبة في القاعدة — كالأكسس.
* القائمة: **الأحدث أوّلًا** (التاريخ ثم رقم القيد)، وفلتر الموظف و/أو التاريخ، و``LIMIT/OFFSET`` لعرض آخر 100 حركة
  ثم «عرض المزيد» (+20) — كالغيابات.
* أجزاء الرصيد: أيام الأجازات «راتب مقدم» للموظف (استعلام الأكسس ``Agaza1``: ``t6`` = نعم) عدا القيد نفسه، وأيام
  الإضافي «إضافة للرصيد» (``countAdd``).
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة؛ وقيم المستخدم بارامترات دائمًا.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.versioning import version_clause

WRITABLE = ("entry_no", "entry_date", "employee_id", "leave_type_id", "start_date", "end_date", "return_date",
            "phone_during_leave", "notes", "salary_advance", "no_salary_advance", "type_is_deducted",
            "type_is_not_deducted", "ticket_obtained", "ticket_status", "daily_wage", "hire_date", "balance_before",
            "balance_after", "overtime_balance_days")
# حقول من الأكسس لا تكتبها الشاشة (مخفيّة أو غير مستعملة فيه) — تبقى كما نُقلت.
KEPT = ("previous_start_date", "previous_return_date", "notes_2", "leave_type_text", "cpation_value")
COMPUTED = ("days", "deduction_amount", "month", "year", "month_year")
PLAIN_COLUMNS: tuple[str, ...] = ("id", *WRITABLE, *KEPT, *COMPUTED, "row_version")
OVERTIME_BALANCE_TYPE = "إضافة للرصيد"

_SELECT = ("SELECT a.id, a.entry_no, a.entry_date, a.employee_id, a.leave_type_id, a.start_date, a.end_date, a.days, "
           "a.return_date, a.phone_during_leave, a.notes, a.salary_advance, a.no_salary_advance, a.type_is_deducted, "
           "a.type_is_not_deducted, a.ticket_obtained, a.ticket_status, a.daily_wage, a.deduction_amount, a.hire_date, "
           "a.balance_before, a.balance_after, a.overtime_balance_days, a.month, a.year, a.month_year, a.row_version, "
           "t.name AS leave_type_name, e.full_name AS employee_name, e.employee_no, e.id_number, "
           "e.hire_date AS employee_hire_date, hr.daily_wage_on(e.id, a.entry_date) AS employee_daily_wage, "
           "d.name AS department_name, p.name AS profession_name, n.name AS nationality_name")
_JOINS = (" FROM hr.leaves a JOIN hr.employees e ON e.id = a.employee_id"
          " LEFT JOIN hr.leave_types t ON t.id = a.leave_type_id"
          " LEFT JOIN hr.departments d ON d.id = e.department_id"
          " LEFT JOIN hr.professions p ON p.id = e.profession_id"
          " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id")
NEWEST_FIRST = " ORDER BY a.entry_date DESC, a.entry_no DESC, a.id DESC"


def list_filter(employee_id: int | None = None, on_date: dt.date | None = None) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    if employee_id is not None:
        parts.append("a.employee_id = %s")
        params.append(int(employee_id))
    if on_date is not None:
        parts.append("a.entry_date = %s")
        params.append(on_date)
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


class LeaveRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def get(self, leave_id: int, ex: Executor | None = None, for_update: bool = False) -> dict[str, Any] | None:
        if for_update:
            self._x(ex).fetch_one("SELECT id FROM hr.leaves WHERE id = %s FOR UPDATE", [leave_id])
        return self._x(ex).fetch_one(f"{_SELECT}{_JOINS} WHERE a.id = %s", [leave_id])

    def snapshot(self, leave_id: int, ex: Executor | None = None) -> dict[str, Any] | None:
        cols = ", ".join(PLAIN_COLUMNS)
        return self._x(ex).fetch_one(f"SELECT {cols} FROM hr.leaves WHERE id = %s", [leave_id])

    def recent(self, employee_id: int | None = None, on_date: dt.date | None = None, offset: int = 0,
               limit: int | None = None, ex: Executor | None = None) -> list[dict[str, Any]]:
        where, params = list_filter(employee_id, on_date)
        sql = f"{_SELECT}{_JOINS}{where}{NEWEST_FIRST}"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def count(self, employee_id: int | None = None, on_date: dt.date | None = None,
              ex: Executor | None = None) -> int:
        where, params = list_filter(employee_id, on_date)
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM hr.leaves a{where}", params))

    def totals(self, employee_id: int | None = None, ex: Executor | None = None) -> dict[str, Any]:
        """البطاقات: الكلّ (الموظفون بلا تكرار، والقيود، والأيام، وأيام «راتب مقدم») والموظف المختار."""
        return self._x(ex).fetch_one(
            "SELECT count(DISTINCT employee_id) AS employees, count(*) AS entries, "
            "COALESCE(sum(days), 0) AS days, COALESCE(sum(days) FILTER (WHERE salary_advance), 0) AS paid_days, "
            "count(*) FILTER (WHERE employee_id = %s) AS emp_entries, "
            "COALESCE(sum(days) FILTER (WHERE employee_id = %s), 0) AS emp_days, "
            "COALESCE(sum(days) FILTER (WHERE employee_id = %s AND salary_advance), 0) AS emp_paid_days "
            "FROM hr.leaves", [employee_id] * 3)

    def next_entry_no(self, ex: Executor | None = None) -> int:
        """أكبر رقم + 1 (أو 1) — كقيمة الأكسس الافتراضية ``DMax("[number]","TBAgazaNOTPaid") + 1``."""
        return int(self._x(ex).fetch_value("SELECT COALESCE(max(entry_no), 0) + 1 FROM hr.leaves"))

    def find_by_entry_no(self, entry_no: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one("SELECT id FROM hr.leaves WHERE entry_no = %s LIMIT 1", [entry_no])

    def overlapping(self, employee_id: int, start: dt.date, end: dt.date, exclude_id: int | None = None,
                    ex: Executor | None = None) -> list[dict[str, Any]]:
        """أجازات الموظف المتداخلة مع الفترة (لتنبيه التكرار)."""
        return self._x(ex).fetch_all(
            "SELECT id, entry_no, start_date, end_date FROM hr.leaves WHERE employee_id = %s "
            "AND start_date IS NOT NULL AND end_date IS NOT NULL AND start_date <= %s AND end_date >= %s "
            "AND id <> COALESCE(%s, -1) ORDER BY start_date", [employee_id, end, start, exclude_id])

    def previous_leave(self, employee_id: int, start: dt.date | None, leave_id: int | None,
                       ex: Executor | None = None) -> dict[str, Any] | None:
        """الأجازة السابقة لهذه للموظف نفسه (بتاريخ البداية) — «تاريخ آخر أجازة» في الطلب المطبوع (قرار المستخدم)."""
        if start is None:
            return self._x(ex).fetch_one(
                "SELECT id, start_date, end_date FROM hr.leaves WHERE employee_id = %s AND start_date IS NOT NULL "
                "AND id < COALESCE(%s, 2147483647) ORDER BY id DESC LIMIT 1", [employee_id, leave_id])
        return self._x(ex).fetch_one(
            "SELECT id, start_date, end_date FROM hr.leaves WHERE employee_id = %s AND start_date IS NOT NULL "
            "AND id <> COALESCE(%s, -1) AND (start_date < %s OR (start_date = %s AND id < COALESCE(%s, 2147483647))) "
            "ORDER BY start_date DESC, id DESC LIMIT 1", [employee_id, leave_id, start, start, leave_id])

    def employee(self, employee_id: int, ex: Executor | None = None,
                 on_date: dt.date | None = None) -> dict[str, Any] | None:
        """والأجر اليومي في ``on_date`` (تاريخ القيد — سجلّ الراتب) إن أُعطي، وإلا الساري اليوم."""
        wage, params = ("hr.daily_wage_on(e.id, %s::date) AS daily_wage", [on_date]) if on_date else ("e.daily_wage", [])
        return self._x(ex).fetch_one(
            f"SELECT e.id, e.employee_no, e.full_name, {wage}, e.hire_date, e.id_number, "
            "d.name AS department_name, p.name AS profession_name, n.name AS nationality_name "
            "FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id "
            "LEFT JOIN hr.professions p ON p.id = e.profession_id "
            "LEFT JOIN hr.nationalities n ON n.id = e.nationality_id WHERE e.id = %s", [*params, employee_id])

    def leave_types(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all(
            "SELECT id, name, is_deducted, is_not_deducted FROM hr.leave_types ORDER BY id")

    def leave_type(self, type_id: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(
            "SELECT id, name, is_deducted, is_not_deducted FROM hr.leave_types WHERE id = %s", [type_id])

    def paid_days(self, employee_id: int, exclude_id: int | None = None, ex: Executor | None = None) -> float:
        """أيام الأجازات «راتب مقدم» للموظف عدا القيد نفسه — ``DSum([count], [Agaza1], [Code_id] = …)`` في الأكسس."""
        return float(self._x(ex).fetch_value(
            "SELECT COALESCE(sum(days), 0) FROM hr.leaves WHERE employee_id = %s AND salary_advance "
            "AND id <> COALESCE(%s, -1)", [employee_id, exclude_id]))

    def overtime_balance_days(self, employee_id: int, ex: Executor | None = None) -> float:
        """أيام الإضافي «إضافة للرصيد» للموظف — ``countAdd`` في الأكسس."""
        return float(self._x(ex).fetch_value(
            "SELECT COALESCE(sum(days), 0) FROM hr.overtime WHERE employee_id = %s AND overtime_type = %s",
            [employee_id, OVERTIME_BALANCE_TYPE]))

    # ---- الكتابة -------------------------------------------------------------
    def create(self, data: dict[str, Any], ex: Executor | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        sql = (f"INSERT INTO hr.leaves ({', '.join(columns)}) "
               f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id")
        return int(self._x(ex).fetch_value(sql, [data[c] for c in columns]))

    def update(self, leave_id: int, data: dict[str, Any], ex: Executor | None = None,
               expected_version: int | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        clause, extra = version_clause(expected_version)
        sql = f"UPDATE hr.leaves SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s{clause}"
        return self._x(ex).execute(sql, [data[c] for c in columns] + [leave_id] + extra)

    def delete(self, leave_id: int, ex: Executor | None = None, expected_version: int | None = None) -> int:
        clause, extra = version_clause(expected_version)
        return self._x(ex).execute(f"DELETE FROM hr.leaves WHERE id = %s{clause}", [leave_id] + extra)


__all__ = ["LeaveRepository", "WRITABLE", "PLAIN_COLUMNS", "NEWEST_FIRST", "list_filter", "OVERTIME_BALANCE_TYPE"]
