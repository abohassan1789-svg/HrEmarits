"""أوامر SQL لـ«حاسبتي الأجازات» (المرحلة 6، القرار 36) — تقريرا الأكسس ``HissapAgaza`` (بالشهر) و``HissapAgaza1`` (بالأيام).

**قراءة فقط**: سطر لكلّ موظف بأجزاء رصيده **حتى تاريخ الاستحقاق**:

* تاريخ التعيين من ملف الموظف (الحساب نفسه في الخدمة).
* أيام الإضافي «إضافة للرصيد» (الأكسس: ``DSum(TBOverTime.countHour)`` بالنوع نفسه).
* أيام الأجازات «راتب مقدم» = «أجازة برصيد» (الأكسس: استعلام ``Agaza1`` حيث ``t6``) — تُخصم.
* أيام الأجازات «بدون راتب مقدم» = «أجازة بدون رصيد» (الأكسس: ``Agaza2`` حيث ``t7``) — للعلم ولا تُخصم.

**الإصلاح على الأكسس (قرار المستخدم):** الأكسس يجمع كلّ الإضافي وكلّ الأجازات مهما كان تاريخها؛ هنا تُحسب **الحركات التي تاريخ
قيدها ≤ تاريخ الاستحقاق** فقط (والأجازة بلا تاريخ قيد بتاريخ بدايتها).

الفلاتر: الموظف · القسم · الجنسية · بحث «يحتوي» بالاسم/الكود/الرقم الوظيفي · و«النشطون فقط» (حالته ليست «غير نشط»).
القيم بارامترات دائمًا؛ وأسماء الأعمدة والتعبيرات ثابتة هنا (لا تأتي من المستخدم).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.overtime_report_repository import INACTIVE_STATUS, NO_DEPARTMENT, NO_NATIONALITY
from app.repositories.salary_report_repository import DIMENSIONS
from app.services.lookup_source import like_pattern

OVERTIME_BALANCE_TYPE = "إضافة للرصيد"
ORDER = "e.id"                       # ترتيب الأكسس (ORDER BY tbInformation.id)

_SELECT = ("SELECT e.id AS employee_id, e.employee_no, e.full_name AS employee_name, e.hire_date, "
           f"COALESCE(d.name, '{NO_DEPARTMENT}') AS department_name, COALESCE(n.name, '{NO_NATIONALITY}') AS nationality_name, "
           f"(COALESCE(s.name, '') = '{INACTIVE_STATUS}') AS inactive, "
           "COALESCE(ot.v, 0) AS overtime_days, COALESCE(lv.paid, 0) AS paid_days, COALESCE(lv.unpaid, 0) AS unpaid_days")
_FROM = (" FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id"
         " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id"
         " LEFT JOIN hr.employee_statuses s ON s.id = e.status_id"
         " LEFT JOIN (SELECT employee_id, sum(days) AS v FROM hr.overtime"
         "  WHERE overtime_type = %(ot)s AND entry_date <= %(due)s GROUP BY employee_id) ot ON ot.employee_id = e.id"
         " LEFT JOIN (SELECT employee_id, sum(CASE WHEN salary_advance THEN COALESCE(days, 0) ELSE 0 END) AS paid,"
         "  sum(CASE WHEN no_salary_advance THEN COALESCE(days, 0) ELSE 0 END) AS unpaid FROM hr.leaves"
         "  WHERE COALESCE(entry_date, start_date) <= %(due)s GROUP BY employee_id) lv ON lv.employee_id = e.id")


@dataclass
class LeaveCalcFilters:
    """فلاتر الحاسبة: ``due_date`` تاريخ الاستحقاق (إلزامي)، والباقي الفاضي = الكلّ."""

    due_date: dt.date
    employee_id: int | None = None
    department_id: int | None = None
    nationality_id: int | None = None
    search: str = ""
    active_only: bool = True


def where_clause(f: LeaveCalcFilters) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {"due": f.due_date, "ot": OVERTIME_BALANCE_TYPE}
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
        parts.append(f"COALESCE(s.name, '') <> '{INACTIVE_STATUS}'")
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


@dataclass
class LeaveCalcRepository:
    _db: Database | None = field(default=None)

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    def rows(self, f: LeaveCalcFilters, group: str | None = None, ex: Executor | None = None) -> list[dict[str, Any]]:
        """سطر لكلّ موظف بأجزاء رصيده — بترتيب الكود (وفي التجميع: المجموعة ثم الكود)."""
        where, params = where_clause(f)
        order = f"{DIMENSIONS[group]}, {ORDER}" if group else ORDER
        return self._x(ex).fetch_all(f"{_SELECT}{_FROM}{where} ORDER BY {order}", params)

    def departments(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.departments ORDER BY name")

    def nationalities(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.nationalities ORDER BY name")


__all__ = ["LeaveCalcRepository", "LeaveCalcFilters", "OVERTIME_BALANCE_TYPE", "where_clause"]
