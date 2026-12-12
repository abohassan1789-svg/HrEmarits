"""أوامر SQL المشتركة لتقارير الحركات (المرحلة 6، القرار 34): الغيابات · الخصومات · المكافآت · السلف · الأجازات.

كلّها **بتصميم «تقرير الوقت الإضافي» وسلوكه** (القرار 33) — قراءة فقط على جدول الحركة: فلاتر التاريخ من/إلى والموظف (كالأكسس،
الفاضي = الكلّ) وفوقها القسم والجنسية و(للأجازات) **نوع الأجازة** وبحث «يحتوي» و«النشطون فقط»، و**تجميع** بالموظف أو القسم أو
الجنسية أو الشهر بإجمالي لكلّ مجموعة. ولكلّ تقرير «وصفة» :class:`SqlSpec` (الجدول والأعمدة والمجاميع)، ومستودع واحد عامّ.

* الترتيب الافتراضي: التاريخ ثم رقم القيد؛ وفي التجميع: المجموعة ثم التاريخ.
* القيم بارامترات دائمًا، وأسماء الأعمدة والتعبيرات ثابتة من الوصفة (لا تأتي من المستخدم).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.overtime_report_repository import (INACTIVE_STATUS, MONTHS, NO_DEPARTMENT, NO_NATIONALITY,
                                                         month_label)
from app.services.lookup_source import like_pattern

DETAIL_ORDER = "m.entry_date, m.entry_no, m.id"
# بُعد التجميع ← (تعبير التسمية، تعبير GROUP BY، تعبير الترتيب بين المجموعات)
DIMENSIONS: dict[str, tuple[str, str, str]] = {
    "employee": ("e.full_name", "e.id, e.full_name", "e.full_name, e.id"),
    "department": (f"COALESCE(d.name, '{NO_DEPARTMENT}')",) * 3,
    "nationality": (f"COALESCE(n.name, '{NO_NATIONALITY}')",) * 3,
    "month": ("(m.year * 100 + m.month)", "m.year, m.month", "m.year, m.month"),
}


@dataclass(frozen=True)
class Metric:
    """مجموع يُحسب في الكروت وسطر المجموعة وصفّ الإجمالي والملخّص: ``key`` اسمه في السطر والإجمالي، و``expr`` تعبيره."""

    key: str
    expr: str
    kind: str = "money"              # money (درهم) · qty (يوم)
    unit: str = "درهم"
    line: bool = True                # يظهر في سطر المجموعة («— 3 حركة · 4 يوم · 120.00 درهم»)


@dataclass(frozen=True)
class SqlSpec:
    """وصفة تقرير حركة: الجدول (بالاسم المستعار ``m``) والأعمدة الإضافية والمجاميع وفلتر النوع (اختياري)."""

    table: str
    columns: str                                     # أعمدة السطر بعد الأعمدة المشتركة
    metrics: tuple[Metric, ...]
    joins: str = ""                                  # ربط إضافيّ (نوع الأجازة)
    extras: tuple[tuple[str, str], ...] = ()         # مجاميع إضافية للكروت: (المفتاح، تعبير التجميع)
    kind_column: str | None = None                   # عمود فلتر «النوع» (للأجازات: m.leave_type_id)
    search: tuple[str, ...] = ("m.notes", "e.full_name")

    @property
    def main(self) -> Metric:
        return self.metrics[0]


@dataclass
class MovementFilters:
    """فلاتر التقرير: الفاضي = الكلّ (كالأكسس)."""

    date_from: dt.date | None = None
    date_to: dt.date | None = None
    employee_id: int | None = None
    department_id: int | None = None
    nationality_id: int | None = None
    kind_id: int | None = None          # نوع الأجازة (None = الكلّ)
    search: str = ""
    active_only: bool = False           # الافتراضي كلّ الموظفين (الحركات تاريخ)


def _from(spec: SqlSpec) -> str:
    return (f" FROM {spec.table} m JOIN hr.employees e ON e.id = m.employee_id"
            " LEFT JOIN hr.departments d ON d.id = e.department_id"
            " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id"
            " LEFT JOIN hr.employee_statuses s ON s.id = e.status_id" + spec.joins)


def _select(spec: SqlSpec) -> str:
    return ("SELECT m.id, m.entry_no, m.entry_date, m.employee_id, e.employee_no, e.full_name AS employee_name, "
            f"COALESCE(d.name, '{NO_DEPARTMENT}') AS department_name, COALESCE(n.name, '{NO_NATIONALITY}') AS nationality_name, "
            f"m.month, m.year, {spec.columns}")


def where_clause(spec: SqlSpec, f: MovementFilters) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    if f.date_from is not None:
        parts.append("m.entry_date >= %s")
        params.append(f.date_from)
    if f.date_to is not None:
        parts.append("m.entry_date <= %s")
        params.append(f.date_to)
    if f.employee_id is not None:
        parts.append("m.employee_id = %s")
        params.append(int(f.employee_id))
    if f.department_id is not None:
        parts.append("e.department_id = %s")
        params.append(int(f.department_id))
    if f.nationality_id is not None:
        parts.append("e.nationality_id = %s")
        params.append(int(f.nationality_id))
    if f.kind_id is not None and spec.kind_column:
        parts.append(f"{spec.kind_column} = %s")
        params.append(int(f.kind_id))
    text = " ".join((f.search or "").split())
    if text:
        pattern = like_pattern(text)
        parts.append("(" + " OR ".join(f"{expr} ILIKE %s" for expr in spec.search) + ")")
        params += [pattern] * len(spec.search)
    if f.active_only:
        parts.append(f"COALESCE(s.name, '') <> '{INACTIVE_STATUS}'")
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


def _aggregates(spec: SqlSpec) -> str:
    sums = [f"COALESCE(sum({m.expr}), 0) AS {m.key}" for m in spec.metrics]
    sums += [f"{expr} AS {key}" for key, expr in spec.extras]
    return "count(*) AS entries, count(DISTINCT m.employee_id) AS employees, " + ", ".join(sums)


def _numbers(spec: SqlSpec, row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"entries": int(row["entries"]), "employees": int(row["employees"])}
    for m in spec.metrics:
        out[m.key] = float(row[m.key] or 0)
    for key, _expr in spec.extras:
        value = row[key] or 0
        out[key] = int(value) if isinstance(value, int) else float(value)
    return out


@dataclass
class MovementReportRepository:
    spec: SqlSpec
    _db: Database | None = field(default=None)

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    def listing(self, f: MovementFilters, group: str | None = None, offset: int = 0, limit: int | None = None,
                ex: Executor | None = None) -> list[dict[str, Any]]:
        where, params = where_clause(self.spec, f)
        order = f"{DIMENSIONS[group][2]}, {DETAIL_ORDER}" if group else DETAIL_ORDER
        sql = f"{_select(self.spec)}{_from(self.spec)}{where} ORDER BY {order}"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def totals(self, f: MovementFilters, ex: Executor | None = None) -> dict[str, Any]:
        where, params = where_clause(self.spec, f)
        row = self._x(ex).fetch_one(f"SELECT {_aggregates(self.spec)}{_from(self.spec)}{where}", params)
        out = _numbers(self.spec, row)
        top = self.groups(f, "employee", by_main=True, ex=ex)
        out["top_name"], out["top_value"] = (top[0]["label"], top[0][self.spec.main.key]) if top else ("", 0.0)
        return out

    def groups(self, f: MovementFilters, group: str, by_main: bool = False,
               ex: Executor | None = None) -> list[dict[str, Any]]:
        """إجماليّ كلّ مجموعة: الحركات · الموظفون · المجاميع (بترتيب التسمية أو بالمجموع الرئيسي الأكثر)."""
        label, group_by, order = DIMENSIONS[group]
        where, params = where_clause(self.spec, f)
        sql = f"SELECT {label} AS label, {_aggregates(self.spec)}{_from(self.spec)}{where} GROUP BY {group_by}"
        sql += f" ORDER BY {self.spec.main.key} DESC, label" if by_main else f" ORDER BY {order}"
        out = []
        for r in self._x(ex).fetch_all(sql, params):
            text = r["label"]
            if group == "month":
                text = month_label(int(text) // 100, int(text) % 100)
            out.append({"label": text, **_numbers(self.spec, r)})
        return out

    def departments(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.departments ORDER BY name")

    def nationalities(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.nationalities ORDER BY name")

    def leave_types(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.leave_types ORDER BY name")


__all__ = ["MovementReportRepository", "MovementFilters", "SqlSpec", "Metric", "DIMENSIONS", "MONTHS", "DETAIL_ORDER",
           "where_clause", "month_label"]
