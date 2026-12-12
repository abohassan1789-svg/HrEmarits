"""أوامر SQL لتقرير «الرواتب» (المرحلة 6، القرار 35) — تقرير الأكسس ``reteb2`` «حساب رواتب الموظفين» من استعلام ``Rateb``.

**قراءة فقط**: سطر لكلّ موظف في **شهر واحد** (بتاريخ القيد كـ ``TMY`` في الأكسس):

* الراتب الأساسي = ``hr.basic_salary_on(الموظف، أوّل الشهر)`` — **من سجلّ الراتب** (قرار المستخدم، زي إيصال الراتب؛ الأكسس كان
  يأخذ الراتب الحالي من ملف الموظف لأيّ شهر) · والسكن والمواصلات و«أخرى» من ملف الموظف.
* حركات الشهر (كالأكسس بالظبط): الإضافي «إضافة للراتب» وحده (``TOverT``) · المكافآت (``Totmokafaat``) · الغيابات (``Tot5iab``) ·
  الخصومات (``TotTairat``) · السلف = إجمالي السلفة ``total_amount`` (``TotaSolf``: ``TTsolfa``) · الأجازات = قيمة الأجازات
  «راتب مقدم» ``deduction_amount`` (``TagaPa``: ``safTo`` حيث ``t6``).
* الفلاتر: الموظف · القسم · الجنسية · بحث «يحتوي» بالاسم · و«النشطون فقط» = غير «غير نشط» **أو عليه حركة في الشهر**
  (قرار المستخدم: لا تنقص الإجماليات).
* القيم بارامترات دائمًا؛ وأسماء الأعمدة والتعبيرات ثابتة هنا (لا تأتي من المستخدم).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.overtime_report_repository import INACTIVE_STATUS, NO_DEPARTMENT, NO_NATIONALITY, TYPE_SALARY
from app.services.lookup_source import like_pattern

# (المفتاح، الجدول، عمود القيمة، شرط إضافي) — حركات الشهر لكلّ موظف
MOVEMENTS: tuple[tuple[str, str, str, str], ...] = (
    ("overtime", "hr.overtime", "amount", " AND overtime_type = %(ot)s"),
    ("bonuses", "hr.bonuses", "amount", ""),
    ("absences", "hr.absences", "amount", ""),
    ("deductions", "hr.deductions", "amount", ""),
    ("advances", "hr.advances", "total_amount", ""),
    ("leaves", "hr.leaves", "deduction_amount", " AND salary_advance"),
)
# بُعد التجميع ← تعبير الترتيب بين المجموعات
DIMENSIONS: dict[str, str] = {
    "department": f"COALESCE(d.name, '{NO_DEPARTMENT}')",
    "nationality": f"COALESCE(n.name, '{NO_NATIONALITY}')",
}
ORDER = "e.id"


@dataclass
class SalaryFilters:
    """فلاتر التقرير: ``month`` أوّل يوم في الشهر (إلزامي)، والباقي الفاضي = الكلّ."""

    month: dt.date
    employee_id: int | None = None
    department_id: int | None = None
    nationality_id: int | None = None
    search: str = ""
    active_only: bool = True            # النشطون + غير النشط الذي عليه حركة في الشهر


def _joins() -> str:
    parts = []
    for key, table, column, extra in MOVEMENTS:
        parts.append(f" LEFT JOIN (SELECT employee_id, sum({column}) AS v FROM {table}"
                     f" WHERE entry_date BETWEEN %(a)s AND %(b)s{extra} GROUP BY employee_id) {key[:3]}"
                     f" ON {key[:3]}.employee_id = e.id")
    return "".join(parts)


_HAS_MOVES = "(" + " OR ".join(f"{key[:3]}.employee_id IS NOT NULL" for key, *_ in MOVEMENTS) + ")"
_SELECT = ("SELECT e.id AS employee_id, e.employee_no, e.full_name AS employee_name, "
           f"COALESCE(d.name, '{NO_DEPARTMENT}') AS department_name, COALESCE(n.name, '{NO_NATIONALITY}') AS nationality_name, "
           f"(COALESCE(s.name, '') = '{INACTIVE_STATUS}') AS inactive, {_HAS_MOVES} AS has_movements, "
           "hr.basic_salary_on(e.id, %(a)s) AS basic_salary, COALESCE(e.housing_allowance, 0) AS housing_allowance, "
           "COALESCE(e.transport_allowance, 0) AS transport_allowance, COALESCE(e.other_allowance, 0) AS other_allowance, "
           + ", ".join(f"COALESCE({key[:3]}.v, 0) AS {key}" for key, *_ in MOVEMENTS))
_FROM = (" FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id"
         " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id"
         " LEFT JOIN hr.employee_statuses s ON s.id = e.status_id" + _joins())


def month_end(first: dt.date) -> dt.date:
    return (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def where_clause(f: SalaryFilters) -> tuple[str, dict[str, Any]]:
    first = f.month.replace(day=1)
    params: dict[str, Any] = {"a": first, "b": month_end(first), "ot": TYPE_SALARY}
    parts: list[str] = []
    if f.employee_id is not None:
        parts.append("e.id = %(emp)s")
        params["emp"] = int(f.employee_id)
    if f.department_id is not None:
        parts.append("e.department_id = %(dept)s")
        params["dept"] = int(f.department_id)
    if f.nationality_id is not None:
        parts.append("e.nationality_id = %(nat)s")
        params["nat"] = int(f.nationality_id)
    text = " ".join((f.search or "").split())
    if text:
        parts.append("(e.full_name ILIKE %(q)s OR e.id::text ILIKE %(q)s OR COALESCE(e.employee_no::text, '') ILIKE %(q)s)")
        params["q"] = like_pattern(text)
    if f.active_only:
        parts.append(f"(COALESCE(s.name, '') <> '{INACTIVE_STATUS}' OR {_HAS_MOVES})")
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


@dataclass
class SalaryReportRepository:
    _db: Database | None = field(default=None)

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    def rows(self, f: SalaryFilters, group: str | None = None, ex: Executor | None = None) -> list[dict[str, Any]]:
        """سطر لكلّ موظف بمكوّنات راتبه وحركات الشهر — بترتيب الكود (وفي التجميع: المجموعة ثم الكود)."""
        where, params = where_clause(f)
        order = f"{DIMENSIONS[group]}, {ORDER}" if group else ORDER
        return self._x(ex).fetch_all(f"{_SELECT}{_FROM}{where} ORDER BY {order}", params)

    def departments(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.departments ORDER BY name")

    def nationalities(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.nationalities ORDER BY name")


__all__ = ["SalaryReportRepository", "SalaryFilters", "MOVEMENTS", "DIMENSIONS", "where_clause", "month_end"]
