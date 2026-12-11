"""أوامر SQL لشاشة «الإضافي» (المرحلة 5) — الجدول ``hr.overtime`` (الأكسس: ``TBOverTime``، الشاشة ``FOverTime``).

* القيمة ``amount`` والشهر والسنة و«شهر-سنة» أعمدة محسوبة في القاعدة (``days × day_wage``) — كالأكسس.
* النوع ``overtime_type``: «إضافة للرصيد» (أجر اليوم 0) أو «إضافة للراتب» (أجر اليوم من ملف الموظف).
* القائمة: **الأحدث أوّلًا** (التاريخ ثم رقم القيد)، وفلتر الموظف و/أو التاريخ، و``LIMIT/OFFSET`` لعرض آخر 100 حركة
  ثم «عرض المزيد» (+20) — قرار المستخدم 2026-12-11.
* الإجماليات للبطاقات الأربع: عدد الموظفين الذين لهم إضافي (بلا تكرار)، وإجمالي القيمة؛ وأيام الموظف المختار وقيمته.
* الإضافي الجماعي: مرشّحو النافذة (الموظفون بفلاتر القسم والمهنة والبحث) ومن له إضافي في التاريخ نفسه.
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة؛ وقيم المستخدم بارامترات دائمًا.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Iterable

from app.database.db import Database, Executor, get_db
from app.repositories.versioning import version_clause
from app.services.lookup_source import like_pattern

WRITABLE = ("entry_no", "entry_date", "employee_id", "overtime_type", "days", "day_wage", "notes")
COMPUTED = ("amount", "month", "year", "month_year")
PLAIN_COLUMNS: tuple[str, ...] = ("id", *WRITABLE, *COMPUTED, "row_version")

_SELECT = ("SELECT a.id, a.entry_no, a.entry_date, a.employee_id, a.overtime_type, a.days, a.day_wage, a.amount, a.notes, "
           "a.month, a.year, a.month_year, a.row_version, e.full_name AS employee_name, e.employee_no, "
           "hr.daily_wage_on(e.id, a.entry_date) AS employee_daily_wage, "
           "d.name AS department_name, p.name AS profession_name")
_JOINS = (" FROM hr.overtime a JOIN hr.employees e ON e.id = a.employee_id"
          " LEFT JOIN hr.departments d ON d.id = e.department_id"
          " LEFT JOIN hr.professions p ON p.id = e.profession_id")
NEWEST_FIRST = " ORDER BY a.entry_date DESC, a.entry_no DESC, a.id DESC"


def wage_select(on_date) -> tuple[str, list]:  # noqa: ANN001
    """الأجر اليومي للموظف ``e``: في تاريخ القيد (سجلّ الراتب — قرار المستخدم 27) أو الساري اليوم في ملفه."""
    if on_date is None:
        return "e.daily_wage", []
    return "hr.daily_wage_on(e.id, %s::date) AS daily_wage", [on_date]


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


class OvertimeRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def get(self, overtime_id: int, ex: Executor | None = None, for_update: bool = False) -> dict[str, Any] | None:
        if for_update:
            self._x(ex).fetch_one("SELECT id FROM hr.overtime WHERE id = %s FOR UPDATE", [overtime_id])
        return self._x(ex).fetch_one(f"{_SELECT}{_JOINS} WHERE a.id = %s", [overtime_id])

    def snapshot(self, overtime_id: int, ex: Executor | None = None) -> dict[str, Any] | None:
        cols = ", ".join(PLAIN_COLUMNS)
        return self._x(ex).fetch_one(f"SELECT {cols} FROM hr.overtime WHERE id = %s", [overtime_id])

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
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM hr.overtime a{where}", params))

    def totals(self, employee_id: int | None = None, ex: Executor | None = None) -> dict[str, Any]:
        """البطاقات الأربع في استعلام واحد: الكلّ (عدد الموظفين بلا تكرار، والقيود، والأيام، والقيمة)، والموظف."""
        return self._x(ex).fetch_one(
            "SELECT count(DISTINCT employee_id) AS employees, count(*) AS entries, "
            "COALESCE(sum(days), 0) AS days, COALESCE(sum(amount), 0) AS amount, "
            "count(*) FILTER (WHERE employee_id = %s) AS emp_entries, "
            "COALESCE(sum(days) FILTER (WHERE employee_id = %s), 0) AS emp_days, "
            "COALESCE(sum(amount) FILTER (WHERE employee_id = %s), 0) AS emp_amount "
            "FROM hr.overtime", [employee_id] * 3)

    def next_entry_no(self, ex: Executor | None = None) -> int:
        """أكبر رقم + 1 (أو 1) — كقيمة الأكسس الافتراضية ``DMax("[number]","TBOverTime") + 1``."""
        return int(self._x(ex).fetch_value("SELECT COALESCE(max(entry_no), 0) + 1 FROM hr.overtime"))

    def find_by_entry_no(self, entry_no: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one("SELECT id FROM hr.overtime WHERE entry_no = %s LIMIT 1", [entry_no])

    def on_date(self, employee_ids: Iterable[int] | None, on_date: dt.date,
                ex: Executor | None = None) -> dict[int, float]:
        """أيام إضافي كلّ موظف مسجَّلة في التاريخ نفسه (لتحذير التكرار)."""
        sql = "SELECT employee_id, sum(days) AS days FROM hr.overtime WHERE entry_date = %s"
        params: list[Any] = [on_date]
        if employee_ids is not None:
            ids = [int(i) for i in employee_ids]
            if not ids:
                return {}
            sql += " AND employee_id = ANY(%s)"
            params.append(ids)
        rows = self._x(ex).fetch_all(sql + " GROUP BY employee_id", params)
        return {int(r["employee_id"]): float(r["days"] or 0) for r in rows}

    def employee(self, employee_id: int, ex: Executor | None = None,
                 on_date: dt.date | None = None) -> dict[str, Any] | None:
        """والأجر اليومي في ``on_date`` (تاريخ القيد) إن أُعطي، وإلا الساري اليوم."""
        wage, params = wage_select(on_date)
        return self._x(ex).fetch_one(
            f"SELECT e.id, e.employee_no, e.full_name, {wage}, d.name AS department_name, "
            "p.name AS profession_name FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id "
            "LEFT JOIN hr.professions p ON p.id = e.profession_id WHERE e.id = %s", [*params, employee_id])

    def employees(self, ids: Iterable[int], ex: Executor | None = None,
                  on_date: dt.date | None = None) -> dict[int, dict[str, Any]]:
        ids = [int(i) for i in ids]
        if not ids:
            return {}
        wage, params = wage_select(on_date)
        rows = self._x(ex).fetch_all(f"SELECT e.id, e.full_name, {wage} FROM hr.employees e WHERE e.id = ANY(%s)",
                                     [*params, ids])
        return {int(r["id"]): r for r in rows}

    # ---- مرشّحو الإضافي الجماعي ------------------------------------------------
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
                   ex: Executor | None = None, on_date: dt.date | None = None) -> list[dict[str, Any]]:
        where, params = self._candidate_filter(filters)
        wage, wage_params = wage_select(on_date)
        params = [*wage_params, *params]
        sql = (f"SELECT e.id, e.employee_no, e.full_name, {wage}, e.department_id, e.profession_id, "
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
        sql = (f"INSERT INTO hr.overtime ({', '.join(columns)}) "
               f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id")
        return int(self._x(ex).fetch_value(sql, [data[c] for c in columns]))

    def update(self, overtime_id: int, data: dict[str, Any], ex: Executor | None = None,
               expected_version: int | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        clause, extra = version_clause(expected_version)
        sql = f"UPDATE hr.overtime SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s{clause}"
        return self._x(ex).execute(sql, [data[c] for c in columns] + [overtime_id] + extra)

    def delete(self, overtime_id: int, ex: Executor | None = None, expected_version: int | None = None) -> int:
        clause, extra = version_clause(expected_version)
        return self._x(ex).execute(f"DELETE FROM hr.overtime WHERE id = %s{clause}", [overtime_id] + extra)


__all__ = ["OvertimeRepository", "WRITABLE", "PLAIN_COLUMNS", "NEWEST_FIRST", "list_filter"]
