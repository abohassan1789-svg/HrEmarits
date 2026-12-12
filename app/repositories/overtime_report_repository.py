"""أوامر SQL لتقرير «الوقت الإضافي» (المرحلة 6 — الحركات، القرار 33) — قراءة فقط على ``hr.overtime``.

تقرير الأكسس ``RepOverTIME`` (استعلام ``reportOverTime``): كلّ الحركات بفلاتر **التاريخ من/إلى والموظف** (الفاضي = الكلّ) وبترتيب
القيد، بلا إجماليات ولا تجميع. هنا فوقه: فلتر القسم والجنسية والنوع («إضافة للرصيد» / «إضافة للراتب») وبحث «يحتوي» (الملاحظات
والاسم)، و«النشطون فقط»، **وتجميع** بالموظف أو القسم أو الجنسية أو الشهر بإجمالي لكلّ مجموعة.

* الترتيب الافتراضي: التاريخ ثم رقم القيد؛ وفي التجميع: المجموعة ثم التاريخ.
* القيم بارامترات دائمًا، وأسماء الأعمدة المجمَّع بها ثابتة من قاموس ``DIMENSIONS`` (لا تأتي من المستخدم).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, Executor, get_db
from app.services.lookup_source import like_pattern

INACTIVE_STATUS = "غير نشط"
TYPE_BALANCE = "إضافة للرصيد"
TYPE_SALARY = "إضافة للراتب"
NO_DEPARTMENT = "بلا قسم"
NO_NATIONALITY = "غير محدّد"
MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")

# بُعد التجميع ← (تعبير التسمية، تعبير GROUP BY، تعبير الترتيب بين المجموعات)
DIMENSIONS: dict[str, tuple[str, str, str]] = {
    "employee": ("e.full_name", "e.id, e.full_name", "e.full_name, e.id"),
    "department": (f"COALESCE(d.name, '{NO_DEPARTMENT}')",) * 3,
    "nationality": (f"COALESCE(n.name, '{NO_NATIONALITY}')",) * 3,
    "month": ("(o.year * 100 + o.month)", "o.year, o.month", "o.year, o.month"),
}

_FROM = (" FROM hr.overtime o JOIN hr.employees e ON e.id = o.employee_id"
         " LEFT JOIN hr.departments d ON d.id = e.department_id"
         " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id"
         " LEFT JOIN hr.employee_statuses s ON s.id = e.status_id")
_SELECT = ("SELECT o.id, o.entry_no, o.entry_date, o.employee_id, e.employee_no, e.full_name AS employee_name, "
           f"COALESCE(d.name, '{NO_DEPARTMENT}') AS department_name, COALESCE(n.name, '{NO_NATIONALITY}') AS nationality_name, "
           "o.overtime_type, o.day_wage, o.days, o.amount, o.notes, o.month, o.year")
DETAIL_ORDER = "o.entry_date, o.entry_no, o.id"


@dataclass
class OvertimeFilters:
    """فلاتر التقرير: الفاضي = الكلّ (كالأكسس)."""

    date_from: dt.date | None = None
    date_to: dt.date | None = None
    employee_id: int | None = None
    department_id: int | None = None
    nationality_id: int | None = None
    overtime_type: str = ""            # فارغ = الكلّ
    search: str = ""
    active_only: bool = False          # الافتراضي كلّ الموظفين (الحركات تاريخ)


def month_label(year: int, month: int) -> str:
    return f"{MONTHS[int(month) - 1]} {int(year)}"


def where_clause(f: OvertimeFilters) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    if f.date_from is not None:
        parts.append("o.entry_date >= %s")
        params.append(f.date_from)
    if f.date_to is not None:
        parts.append("o.entry_date <= %s")
        params.append(f.date_to)
    if f.employee_id is not None:
        parts.append("o.employee_id = %s")
        params.append(int(f.employee_id))
    if f.department_id is not None:
        parts.append("e.department_id = %s")
        params.append(int(f.department_id))
    if f.nationality_id is not None:
        parts.append("e.nationality_id = %s")
        params.append(int(f.nationality_id))
    if f.overtime_type:
        parts.append("o.overtime_type = %s")
        params.append(f.overtime_type)
    text = " ".join((f.search or "").split())
    if text:
        pattern = like_pattern(text)
        parts.append("(o.notes ILIKE %s OR e.full_name ILIKE %s)")
        params += [pattern, pattern]
    if f.active_only:
        parts.append(f"COALESCE(s.name, '') <> '{INACTIVE_STATUS}'")
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


class OvertimeReportRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    def listing(self, f: OvertimeFilters, group: str | None = None, offset: int = 0, limit: int | None = None,
                ex: Executor | None = None) -> list[dict[str, Any]]:
        where, params = where_clause(f)
        order = f"{DIMENSIONS[group][2]}, {DETAIL_ORDER}" if group else DETAIL_ORDER
        sql = f"{_SELECT}{_FROM}{where} ORDER BY {order}"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def totals(self, f: OvertimeFilters, ex: Executor | None = None) -> dict[str, Any]:
        where, params = where_clause(f)
        row = self._x(ex).fetch_one(
            "SELECT count(*) AS entries, count(DISTINCT o.employee_id) AS employees, COALESCE(sum(o.days), 0) AS days, "
            "COALESCE(sum(o.days) FILTER (WHERE o.overtime_type = %s), 0) AS balance_days, "
            "COALESCE(sum(o.days) FILTER (WHERE o.overtime_type = %s), 0) AS salary_days, "
            f"COALESCE(sum(o.amount), 0) AS amount{_FROM}{where}", [TYPE_BALANCE, TYPE_SALARY, *params])
        return {"entries": int(row["entries"]), "employees": int(row["employees"]), "days": float(row["days"]),
                "balance_days": float(row["balance_days"]), "salary_days": float(row["salary_days"]),
                "amount": float(row["amount"])}

    def groups(self, f: OvertimeFilters, group: str, by_days: bool = False,
               ex: Executor | None = None) -> list[dict[str, Any]]:
        """إجماليّ كلّ مجموعة: الحركات · الموظفون · الأيام · «للرصيد» · «للراتب» · القيمة (بترتيب التسمية أو بالأيام)."""
        label, group_by, order = DIMENSIONS[group]
        where, params = where_clause(f)
        sql = (f"SELECT {label} AS label, count(*) AS entries, count(DISTINCT o.employee_id) AS employees, "
               "COALESCE(sum(o.days), 0) AS days, "
               "COALESCE(sum(o.days) FILTER (WHERE o.overtime_type = %s), 0) AS balance_days, "
               "COALESCE(sum(o.days) FILTER (WHERE o.overtime_type = %s), 0) AS salary_days, "
               f"COALESCE(sum(o.amount), 0) AS amount{_FROM}{where} GROUP BY {group_by}")
        sql += " ORDER BY days DESC, label" if by_days else f" ORDER BY {order}"
        rows = self._x(ex).fetch_all(sql, [TYPE_BALANCE, TYPE_SALARY, *params])
        out = []
        for r in rows:
            text = r["label"]
            if group == "month":
                text = month_label(int(text) // 100, int(text) % 100)
            out.append({"label": text, "entries": int(r["entries"]), "employees": int(r["employees"]), "days": float(r["days"]),
                        "balance_days": float(r["balance_days"]), "salary_days": float(r["salary_days"]),
                        "amount": float(r["amount"])})
        return out

    def departments(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.departments ORDER BY name")

    def nationalities(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.nationalities ORDER BY name")


__all__ = ["OvertimeReportRepository", "OvertimeFilters", "DIMENSIONS", "MONTHS", "TYPE_BALANCE", "TYPE_SALARY",
           "INACTIVE_STATUS", "NO_DEPARTMENT", "NO_NATIONALITY", "month_label", "where_clause", "DETAIL_ORDER"]
