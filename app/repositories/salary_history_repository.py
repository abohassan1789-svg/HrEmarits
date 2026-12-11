"""أوامر SQL لـ«سجلّ الراتب الأساسي» (``hr.salary_history`` — السكريبت 0007، قرار المستخدم 27).

* راتب أيّ تاريخ = ``hr.basic_salary_on(الموظف، التاريخ)``، والأجر اليومي فيه = ``hr.daily_wage_on(...)``.
* ``hr.employees.basic_salary`` = الراتب الساري اليوم، تُحدِّثه ``hr.sync_current_salaries`` بعد كلّ تغيير.
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة؛ وقيم المستخدم بارامترات دائمًا.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.database.db import Database, Executor, get_db

COLUMNS = ("id", "employee_id", "effective_from", "basic_salary", "notes", "created_at", "row_version")


class SalaryHistoryRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def history(self, employee_id: int, ex: Executor | None = None) -> list[dict[str, Any]]:
        """سجلّ الموظف، الأحدث أوّلًا."""
        return self._x(ex).fetch_all(
            f"SELECT {', '.join(COLUMNS)} FROM hr.salary_history WHERE employee_id = %s "
            "ORDER BY effective_from DESC", [employee_id])

    def get(self, entry_id: int, ex: Executor | None = None, for_update: bool = False) -> dict[str, Any] | None:
        lock = " FOR UPDATE" if for_update else ""
        return self._x(ex).fetch_one(
            f"SELECT {', '.join(COLUMNS)} FROM hr.salary_history WHERE id = %s{lock}", [entry_id])

    def find(self, employee_id: int, effective_from: dt.date, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(
            f"SELECT {', '.join(COLUMNS)} FROM hr.salary_history WHERE employee_id = %s AND effective_from = %s",
            [employee_id, effective_from])

    def count(self, employee_id: int, ex: Executor | None = None) -> int:
        return int(self._x(ex).fetch_value(
            "SELECT count(*) FROM hr.salary_history WHERE employee_id = %s", [employee_id]))

    def basic_on(self, employee_id: int, on_date: dt.date, ex: Executor | None = None) -> float:
        return float(self._x(ex).fetch_value("SELECT hr.basic_salary_on(%s, %s)", [employee_id, on_date]) or 0)

    def daily_wage_on(self, employee_id: int, on_date: dt.date, ex: Executor | None = None) -> float | None:
        value = self._x(ex).fetch_value("SELECT hr.daily_wage_on(%s, %s)", [employee_id, on_date])
        return None if value is None else float(value)

    # ---- الكتابة -------------------------------------------------------------
    def upsert(self, employee_id: int, effective_from: dt.date, basic_salary: float, notes: str | None,
               ex: Executor | None = None) -> int:
        """سجلّ جديد للشهر، أو تصحيح سجلّ الشهر نفسه إن وُجد."""
        return int(self._x(ex).fetch_value(
            "INSERT INTO hr.salary_history (employee_id, effective_from, basic_salary, notes) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (employee_id, effective_from) "
            "DO UPDATE SET basic_salary = EXCLUDED.basic_salary, notes = EXCLUDED.notes RETURNING id",
            [employee_id, effective_from, basic_salary, notes]))

    def delete(self, entry_id: int, ex: Executor | None = None) -> int:
        return self._x(ex).execute("DELETE FROM hr.salary_history WHERE id = %s", [entry_id])

    def sync_current(self, today: dt.date, ex: Executor | None = None) -> int:
        """``hr.employees.basic_salary`` = الساري في ``today`` لكلّ موظف — يعيد عدد المحدَّثين."""
        return int(self._x(ex).fetch_value("SELECT hr.sync_current_salaries(%s)", [today]) or 0)

    def sync_employee(self, employee_id: int, today: dt.date, ex: Executor | None = None) -> int:
        """الراتب الساري في ``today`` في ملف موظف واحد (بعد تغيير سجلّه)."""
        return self._x(ex).execute(
            "UPDATE hr.employees SET basic_salary = hr.basic_salary_on(id, %s) WHERE id = %s "
            "AND EXISTS (SELECT 1 FROM hr.salary_history h WHERE h.employee_id = %s) "
            "AND basic_salary IS DISTINCT FROM hr.basic_salary_on(id, %s)", [today, employee_id, employee_id, today])

    def seed_missing(self, ex: Executor | None = None) -> int:
        """أوّل سجلّ (الراتب الحالي من 01/01/2020) لكلّ موظف ليس له سجلّ — للبيانات المنقولة."""
        return int(self._x(ex).fetch_value("SELECT hr.seed_salary_history()") or 0)


__all__ = ["SalaryHistoryRepository", "COLUMNS"]
