"""أوامر SQL لشاشة «الخصومات» (المرحلة 5) — الجدول ``hr.deductions`` (الأكسس: ``TbDISCOUNT``، الشاشة ``FDiscount``).

* الشهر والسنة و«شهر-سنة» أعمدة محسوبة في القاعدة من التاريخ — كالأكسس؛ والمبلغ يُكتب كما هو (لا حساب).
* القائمة: **الأحدث أوّلًا** (التاريخ ثم رقم القيد)، وفلتر الموظف و/أو التاريخ، و``LIMIT/OFFSET`` لعرض آخر 100 حركة
  ثم «عرض المزيد» (+20) — نفس تصميم «الغيابات» (قرار المستخدم 2026-12-11).
* الإجماليات للبطاقات الأربع: عدد الموظفين الذين لهم خصومات (بلا تكرار)، وإجمالي المبلغ؛ وعدد خصومات الموظف
  المختار ومبلغها.
* الخصم الجماعي: مرشّحو النافذة (الموظفون بفلاتر القسم والمهنة والبحث) ومن عليه خصم في التاريخ نفسه.
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة؛ وقيم المستخدم بارامترات دائمًا.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Iterable

from app.database.db import Database, Executor, get_db
from app.repositories.versioning import version_clause
from app.services.lookup_source import like_pattern

WRITABLE = ("entry_no", "entry_date", "employee_id", "amount", "notes")
COMPUTED = ("month", "year", "month_year")
PLAIN_COLUMNS: tuple[str, ...] = ("id", *WRITABLE, *COMPUTED, "row_version")

_SELECT = ("SELECT b.id, b.entry_no, b.entry_date, b.employee_id, b.amount, b.notes, "
           "b.month, b.year, b.month_year, b.row_version, e.full_name AS employee_name, e.employee_no, "
           "d.name AS department_name, p.name AS profession_name")
_JOINS = (" FROM hr.deductions b JOIN hr.employees e ON e.id = b.employee_id"
          " LEFT JOIN hr.departments d ON d.id = e.department_id"
          " LEFT JOIN hr.professions p ON p.id = e.profession_id")
NEWEST_FIRST = " ORDER BY b.entry_date DESC, b.entry_no DESC, b.id DESC"


def list_filter(employee_id: int | None = None, on_date: dt.date | None = None) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    if employee_id is not None:
        parts.append("b.employee_id = %s")
        params.append(int(employee_id))
    if on_date is not None:
        parts.append("b.entry_date = %s")
        params.append(on_date)
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


class DeductionRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def get(self, deduction_id: int, ex: Executor | None = None, for_update: bool = False) -> dict[str, Any] | None:
        if for_update:
            self._x(ex).fetch_one("SELECT id FROM hr.deductions WHERE id = %s FOR UPDATE", [deduction_id])
        return self._x(ex).fetch_one(f"{_SELECT}{_JOINS} WHERE b.id = %s", [deduction_id])

    def snapshot(self, deduction_id: int, ex: Executor | None = None) -> dict[str, Any] | None:
        cols = ", ".join(PLAIN_COLUMNS)
        return self._x(ex).fetch_one(f"SELECT {cols} FROM hr.deductions WHERE id = %s", [deduction_id])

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
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM hr.deductions b{where}", params))

    def totals(self, employee_id: int | None = None, ex: Executor | None = None) -> dict[str, Any]:
        """البطاقات الأربع في استعلام واحد: الكلّ (عدد الموظفين بلا تكرار، والقيود، والمبلغ)، والموظف."""
        return self._x(ex).fetch_one(
            "SELECT count(DISTINCT employee_id) AS employees, count(*) AS entries, "
            "COALESCE(sum(amount), 0) AS amount, "
            "count(*) FILTER (WHERE employee_id = %s) AS emp_entries, "
            "COALESCE(sum(amount) FILTER (WHERE employee_id = %s), 0) AS emp_amount "
            "FROM hr.deductions", [employee_id] * 2)

    def next_entry_no(self, ex: Executor | None = None) -> int:
        """أكبر رقم + 1 (أو 1) — كقيمة الأكسس الافتراضية ``DMax("[number]","TbDISCOUNT") + 1``."""
        return int(self._x(ex).fetch_value("SELECT COALESCE(max(entry_no), 0) + 1 FROM hr.deductions"))

    def find_by_entry_no(self, entry_no: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one("SELECT id FROM hr.deductions WHERE entry_no = %s LIMIT 1", [entry_no])

    def on_date(self, employee_ids: Iterable[int] | None, on_date: dt.date,
                ex: Executor | None = None) -> dict[int, float]:
        """مجموع خصومات كلّ موظف في التاريخ نفسه (لتحذير التكرار)."""
        sql = "SELECT employee_id, sum(amount) AS amount FROM hr.deductions WHERE entry_date = %s"
        params: list[Any] = [on_date]
        if employee_ids is not None:
            ids = [int(i) for i in employee_ids]
            if not ids:
                return {}
            sql += " AND employee_id = ANY(%s)"
            params.append(ids)
        rows = self._x(ex).fetch_all(sql + " GROUP BY employee_id", params)
        return {int(r["employee_id"]): float(r["amount"] or 0) for r in rows}

    def employee(self, employee_id: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(
            "SELECT e.id, e.employee_no, e.full_name, e.total_salary, d.name AS department_name, "
            "p.name AS profession_name FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id "
            "LEFT JOIN hr.professions p ON p.id = e.profession_id WHERE e.id = %s", [employee_id])

    def employees(self, ids: Iterable[int], ex: Executor | None = None) -> dict[int, dict[str, Any]]:
        ids = [int(i) for i in ids]
        if not ids:
            return {}
        rows = self._x(ex).fetch_all("SELECT id, full_name FROM hr.employees WHERE id = ANY(%s)", [ids])
        return {int(r["id"]): r for r in rows}

    # ---- مرشّحو الخصم الجماعي ------------------------------------------------
    @staticmethod
    def _candidate_filter(filters: dict[str, Any] | None) -> tuple[str, list[Any]]:
        filters = filters or {}
        parts: list[str] = []
        params: list[Any] = []
        for key in ("department_id", "profession_id"):
            if filters.get(key) not in (None, ""):
                parts.append(f"e.{key} = %s")
                params.append(int(filters[key]))
        text = " ".join(str(filters.get("text") or "").split())
        if text:
            parts.append("(e.id::text ILIKE %s OR e.employee_no::text ILIKE %s OR e.full_name ILIKE %s)")
            params += [like_pattern(text)] * 3
        if filters.get("ids") is not None:
            parts.append("e.id = ANY(%s)")
            params.append([int(i) for i in filters["ids"]])
        return (" WHERE " + " AND ".join(parts)) if parts else "", params

    def candidates(self, filters: dict[str, Any] | None = None, offset: int = 0, limit: int | None = None,
                   ex: Executor | None = None) -> list[dict[str, Any]]:
        where, params = self._candidate_filter(filters)
        sql = ("SELECT e.id, e.employee_no, e.full_name, e.total_salary, e.department_id, e.profession_id, "
               "d.name AS department_name, p.name AS profession_name FROM hr.employees e "
               "LEFT JOIN hr.departments d ON d.id = e.department_id "
               f"LEFT JOIN hr.professions p ON p.id = e.profession_id{where} ORDER BY e.id")
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def candidates_count(self, filters: dict[str, Any] | None = None, ex: Executor | None = None) -> int:
        where, params = self._candidate_filter(filters)
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM hr.employees e{where}", params))

    # ---- الكتابة -------------------------------------------------------------
    def create(self, data: dict[str, Any], ex: Executor | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        sql = (f"INSERT INTO hr.deductions ({', '.join(columns)}) "
               f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id")
        return int(self._x(ex).fetch_value(sql, [data[c] for c in columns]))

    def update(self, deduction_id: int, data: dict[str, Any], ex: Executor | None = None,
               expected_version: int | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        clause, extra = version_clause(expected_version)
        sql = f"UPDATE hr.deductions SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s{clause}"
        return self._x(ex).execute(sql, [data[c] for c in columns] + [deduction_id] + extra)

    def delete(self, deduction_id: int, ex: Executor | None = None, expected_version: int | None = None) -> int:
        clause, extra = version_clause(expected_version)
        return self._x(ex).execute(f"DELETE FROM hr.deductions WHERE id = %s{clause}", [deduction_id] + extra)


__all__ = ["DeductionRepository", "WRITABLE", "PLAIN_COLUMNS", "NEWEST_FIRST", "list_filter"]
