"""أوامر SQL لـ«لوحة المؤشرات» (القرار 38) — **قراءة فقط** ولا جداول جديدة: كلّ رقم يُحسب من مصدر التقرير الذي يفتحه.

* **الموظفون**: ``hr.employees`` بفلتر القسم والجنسية و«النشطون فقط» (= حالته ليست «غير نشط»، كباقي التقارير).
* **الإشعارات**: استعلامات تقارير الإشعارات الأربعة عشر نفسها (``notification_repository.SOURCES``) **بحالتها اليوم**
  (الفترة لا تؤثّر)، بشرائح: منتهية · خلال 15 · 16–30 · 31–60 · سارية · بلا تاريخ؛ والقسم والجنسية و«النشطون» تفلتر وثائق
  الموظفين فقط.
* **الحركات**: نفس ``FROM`` و``WHERE`` تقارير الحركات (``movement_report_repository``) — فرقم الكرت = رقم التقرير بالفلاتر نفسها.
* **الرواتب**: لا SQL هنا — الخدمة تجمع «مسيّر الرواتب» (``salary_report_repository``) لكلّ شهر في الفترة.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.movement_report_repository import Metric, MovementFilters, SqlSpec, _from, where_clause
from app.repositories.notification_repository import INACTIVE_STATUS, SOURCES
from app.repositories.overtime_report_repository import TYPE_SALARY

UNDEFINED = -1                       # «— غير محدّد» (الحقل فارغ في ملف الموظف) — نفس قيمة تقرير بيانات الموظفين
UNDEFINED_TEXT = "— غير محدّد"

# شرائح الانتهاء: (المفتاح، أوّل يوم، آخر يوم) بالأيام المتبقّية — None = بلا حدّ
BANDS: tuple[tuple[str, int | None, int | None], ...] = (
    ("expired", None, -1), ("d15", 0, 15), ("d30", 16, 30), ("d60", 31, 60), ("ok", 61, None))
BAND_KEYS = ("expired", "d15", "d30", "d60", "ok", "none")
SOON_PAST_DAYS = 30                  # «أقرب الانتهاءات»: المنتهية خلال آخر 30 يومًا + القادمة حتى 60 يومًا

# البُعد ← (عمود ملف الموظف، تعبير الاسم)
DIMENSIONS: dict[str, tuple[str, str]] = {
    "nationality": ("e.nationality_id", "n.name"),
    "department": ("e.department_id", "d.name"),
    "employment_type": ("e.employment_type_id", "t.name"),
    "profession": ("e.profession_id", "p.name"),
}
_EMP_FROM = (" FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id"
             " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id"
             " LEFT JOIN hr.professions p ON p.id = e.profession_id"
             " LEFT JOIN hr.employment_types t ON t.id = e.employment_type_id"
             " LEFT JOIN hr.employee_statuses s ON s.id = e.status_id")
_EMP_SELECT = ("SELECT e.id AS employee_id, e.employee_no, e.full_name AS employee_name, e.hire_date, "
               f"COALESCE(d.name, '{UNDEFINED_TEXT}') AS department_name, "
               f"COALESCE(n.name, '{UNDEFINED_TEXT}') AS nationality_name, "
               f"COALESCE(p.name, '{UNDEFINED_TEXT}') AS profession_name, "
               f"COALESCE(t.name, '{UNDEFINED_TEXT}') AS employment_type_name, "
               f"COALESCE(s.name, '{UNDEFINED_TEXT}') AS status_name, "
               f"(COALESCE(s.name, '') <> '{INACTIVE_STATUS}') AS active")

# وصفات الحركات الستّ (الجدول بالاسم المستعار m) — الخمس من تقارير الحركات، والإضافي بوصفة بنفس الشكل.
OVERTIME_SQL = SqlSpec("hr.overtime", "m.overtime_type, m.days, m.amount, m.notes",
                       (Metric("days", "m.days", "qty", "يوم"), Metric("amount", "m.amount")))


def movement_specs() -> dict[str, SqlSpec]:
    from app.services.movement_report_service import SPECS

    return {"absences": SPECS["rep_absences"].sql, "overtime": OVERTIME_SQL, "bonuses": SPECS["rep_bonuses"].sql,
            "deductions": SPECS["rep_deductions"].sql, "advances": SPECS["rep_advances"].sql,
            "leaves": SPECS["rep_leaves"].sql}


# لكلّ حركة: (تعبير الأيام أو None، تعبير المبلغ الرئيسي، مجموع إضافي للسطر الصغير أو None)
# الإضافي: قيمة «إضافة للراتب» · الأجازات: قيمة أجازات «راتب مقدم» (هي ما يُخصم في مسيّر الرواتب).
MOVE_SUMS: dict[str, tuple[str | None, str, str | None]] = {
    "absences": ("m.absence_days", "m.amount", None),
    "overtime": ("m.days", "m.amount", f"sum(m.amount) FILTER (WHERE m.overtime_type = '{TYPE_SALARY}')"),
    "bonuses": (None, "m.amount", None),
    "deductions": (None, "m.amount", None),
    "advances": (None, "m.amount", None),
    "leaves": ("m.days", "m.deduction_amount", "sum(m.deduction_amount) FILTER (WHERE m.salary_advance)"),
}


@dataclass
class DashFilters:
    """فلاتر اللوحة (سطر واحد): الفترة · القسم · الجنسية · «النشطون فقط» (معلَّمة افتراضيًّا)."""

    date_from: dt.date | None = None
    date_to: dt.date | None = None
    department_id: int | None = None
    nationality_id: int | None = None
    active_only: bool = True

    def movement(self, **extra: Any) -> MovementFilters:
        return MovementFilters(date_from=self.date_from, date_to=self.date_to, department_id=self.department_id,
                               nationality_id=self.nationality_id, active_only=self.active_only, **extra)


def employee_where(f: DashFilters, active: bool | None = None, alias: str = "e",
                   status_alias: str = "s") -> tuple[list[str], list[Any]]:
    """شروط نطاق الموظفين: القسم · الجنسية · «النشطون فقط» (``active`` يتجاوز فلتر اللوحة)."""
    parts: list[str] = []
    params: list[Any] = []
    if f.department_id is not None:
        parts.append(f"{alias}.department_id = %s")
        params.append(int(f.department_id))
    if f.nationality_id is not None:
        parts.append(f"{alias}.nationality_id = %s")
        params.append(int(f.nationality_id))
    if f.active_only if active is None else active:
        parts.append(f"COALESCE({status_alias}.name, '') <> '{INACTIVE_STATUS}'")
    return parts, params


def _where(parts: list[str]) -> str:
    return (" WHERE " + " AND ".join(parts)) if parts else ""


def band_bounds(band: str, today: dt.date) -> tuple[dt.date | None, dt.date | None]:
    for key, lo, hi in BANDS:
        if key == band:
            return (None if lo is None else today + dt.timedelta(days=lo),
                    None if hi is None else today + dt.timedelta(days=hi))
    raise KeyError(band)


@dataclass
class DashboardRepository:
    _db: Database | None = field(default=None)

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- الموظفون -------------------------------------------------------------------
    def employee_counts(self, f: DashFilters, today: dt.date, ex: Executor | None = None) -> dict[str, Any]:
        """الإجمالي في النطاق ونشط/غير نشط/بلا حالة (القسم والجنسية فقط) ومتوسط الخدمة وعدد الجنسيات والتعيينات في الفترة."""
        parts, params = employee_where(f, active=False)
        row = self._x(ex).fetch_one(
            "SELECT count(*) AS all_count, "
            f"count(*) FILTER (WHERE COALESCE(s.name, '') <> '{INACTIVE_STATUS}') AS active, "
            f"count(*) FILTER (WHERE s.name = '{INACTIVE_STATUS}') AS inactive, "
            "count(*) FILTER (WHERE s.name IS NULL) AS no_status"
            f"{_EMP_FROM}{_where(parts)}", params)
        parts, params = employee_where(f)
        hire_parts = list(parts)
        hire_params = list(params)
        if f.date_from is not None:
            hire_parts.append("e.hire_date >= %s")
            hire_params.append(f.date_from)
        if f.date_to is not None:
            hire_parts.append("e.hire_date <= %s")
            hire_params.append(f.date_to)
        scope = self._x(ex).fetch_one(
            "SELECT count(*) AS total, count(DISTINCT e.nationality_id) AS nationalities, "
            "avg((%s::date - e.hire_date) / 365.25) FILTER (WHERE e.hire_date IS NOT NULL AND e.hire_date <= %s) AS service"
            f"{_EMP_FROM}{_where(parts)}", [today, today, *params])
        hires = self._x(ex).fetch_value(
            f"SELECT count(*){_EMP_FROM}{_where(hire_parts + ['e.hire_date IS NOT NULL'])}", hire_params)
        return {"total": int(scope["total"]), "all": int(row["all_count"]), "active": int(row["active"]),
                "inactive": int(row["inactive"]), "no_status": int(row["no_status"]),
                "nationalities": int(scope["nationalities"] or 0),
                "service_years": float(scope["service"]) if scope["service"] is not None else None,
                "hires": int(hires or 0)}

    def employee_groups(self, f: DashFilters, dim: str, ex: Executor | None = None) -> list[dict[str, Any]]:
        """عدد الموظفين لكلّ عنصر في البُعد (الأكثر أوّلًا)؛ الفارغ = «— غير محدّد» بمفتاح ``UNDEFINED``."""
        column, name = DIMENSIONS[dim]
        parts, params = employee_where(f)
        rows = self._x(ex).fetch_all(
            f"SELECT {column} AS key, COALESCE({name}, '{UNDEFINED_TEXT}') AS label, count(*) AS n"
            f"{_EMP_FROM}{_where(parts)} GROUP BY {column}, {name} ORDER BY n DESC, label", params)
        return [{"key": UNDEFINED if r["key"] is None else int(r["key"]), "label": r["label"], "value": int(r["n"])}
                for r in rows]

    def hires_by_year(self, f: DashFilters, ex: Executor | None = None) -> list[dict[str, Any]]:
        parts, params = employee_where(f)
        rows = self._x(ex).fetch_all(
            f"SELECT extract(year FROM e.hire_date)::int AS y, count(*) AS n{_EMP_FROM}"
            f"{_where(parts + ['e.hire_date IS NOT NULL'])} GROUP BY 1 ORDER BY 1", params)
        return [{"key": int(r["y"]), "label": str(r["y"]), "value": int(r["n"])} for r in rows]

    def employees(self, f: DashFilters, dim: str | None = None, key: int | None = None, hire_year: int | None = None,
                  hired_in_period: bool = False, status: str | None = None, limit: int = 1000,
                  ex: Executor | None = None) -> list[dict[str, Any]]:
        """قائمة الموظفين للوحة التفاصيل: بُعد وقيمته · سنة التعيين · المعيَّنون في الفترة · الحالة (inactive/no_status)."""
        parts, params = employee_where(f, active=False if status else None)
        if dim is not None:
            column = DIMENSIONS[dim][0]
            if key == UNDEFINED or key is None:
                parts.append(f"{column} IS NULL")
            else:
                parts.append(f"{column} = %s")
                params.append(int(key))
        if hire_year is not None:
            parts.append("extract(year FROM e.hire_date) = %s")
            params.append(int(hire_year))
        if hired_in_period:
            parts.append("e.hire_date IS NOT NULL")
            if f.date_from is not None:
                parts.append("e.hire_date >= %s")
                params.append(f.date_from)
            if f.date_to is not None:
                parts.append("e.hire_date <= %s")
                params.append(f.date_to)
        if status == "inactive":
            parts.append(f"s.name = '{INACTIVE_STATUS}'")
        elif status == "no_status":
            parts.append("s.name IS NULL")
        elif status == "not_active":
            parts.append(f"(s.name IS NULL OR s.name = '{INACTIVE_STATUS}')")
        return self._x(ex).fetch_all(f"{_EMP_SELECT}{_EMP_FROM}{_where(parts)} ORDER BY e.id LIMIT %s",
                                     [*params, int(limit)])

    # ---- الإشعارات (بحالتها اليوم) ------------------------------------------------------
    def _notify_from(self, key: str, f: DashFilters) -> tuple[str, list[str], list[Any]]:
        source = SOURCES[key]
        sql = f" FROM ({source.sql}) x"
        parts: list[str] = []
        params: list[Any] = []
        if source.employees:
            sql += " JOIN hr.employees e2 ON e2.id = x.id LEFT JOIN hr.employee_statuses s2 ON s2.id = e2.status_id"
            parts, params = employee_where(f, alias="e2", status_alias="s2")
        return sql, parts, params

    def notification_bands(self, key: str, f: DashFilters, today: dt.date, ex: Executor | None = None) -> dict[str, int]:
        sql, parts, params = self._notify_from(key, f)
        sums = []
        args: list[Any] = []
        for band, lo, hi in BANDS:
            cond = []
            if lo is not None:
                cond.append("x.end_date >= %s")
                args.append(today + dt.timedelta(days=lo))
            if hi is not None:
                cond.append("x.end_date <= %s")
                args.append(today + dt.timedelta(days=hi))
            sums.append(f"count(*) FILTER (WHERE {' AND '.join(cond)}) AS {band}")
        row = self._x(ex).fetch_one(
            f"SELECT count(*) AS total, {', '.join(sums)}, count(*) FILTER (WHERE x.end_date IS NULL) AS none"
            f"{sql}{_where(parts)}", [*args, *params])
        return {k: int(row[k] or 0) for k in ("total", *BAND_KEYS)}

    def notification_rows(self, key: str, band: str | None, f: DashFilters, today: dt.date, limit: int = 1000,
                          ex: Executor | None = None) -> list[dict[str, Any]]:
        """وثائق إشعار في شريحة (None = الكلّ) — الأقرب انتهاءً أوّلًا."""
        sql, parts, params = self._notify_from(key, f)
        parts, params = list(parts), list(params)
        if band == "none":
            parts.append("x.end_date IS NULL")
        elif band is not None:
            lo, hi = band_bounds(band, today)
            if lo is not None:
                parts.append("x.end_date >= %s")
                params.append(lo)
            if hi is not None:
                parts.append("x.end_date <= %s")
                params.append(hi)
        return self._x(ex).fetch_all(
            f"SELECT x.id, x.owner, x.sub, x.number, x.end_date{sql}{_where(parts)}"
            " ORDER BY x.end_date NULLS LAST, x.owner, x.id LIMIT %s", [*params, int(limit)])

    def soonest(self, keys: list[str], f: DashFilters, today: dt.date, limit: int = 20,
                ex: Executor | None = None) -> list[dict[str, Any]]:
        """«أقرب الانتهاءات»: المنتهية خلال آخر 30 يومًا والقادمة حتى 60 يومًا في كلّ الإشعارات المسموحة — بالأقرب تاريخًا."""
        if not keys:
            return []
        selects, params = [], []
        for key in keys:
            sql, parts, p = self._notify_from(key, f)
            parts = [*parts, "x.end_date >= %s", "x.end_date <= %s"]
            selects.append(f"SELECT '{key}' AS key, x.id, x.owner, x.sub, x.end_date{sql}{_where(parts)}")
            params += [*p, today - dt.timedelta(days=SOON_PAST_DAYS), today + dt.timedelta(days=60)]
        return self._x(ex).fetch_all(" UNION ALL ".join(selects) + " ORDER BY end_date, owner LIMIT %s",
                                     [*params, int(limit)])

    # ---- الحركات ---------------------------------------------------------------------
    def movement_totals(self, key: str, f: DashFilters, ex: Executor | None = None) -> dict[str, Any]:
        spec = movement_specs()[key]
        days, amount, extra = MOVE_SUMS[key]
        where, params = where_clause(spec, f.movement())
        row = self._x(ex).fetch_one(
            "SELECT count(*) AS entries, count(DISTINCT m.employee_id) AS employees, "
            f"COALESCE(sum({days or '0'}), 0) AS days, COALESCE(sum({amount}), 0) AS amount, "
            f"COALESCE({extra or '0'}, 0) AS extra{_from(spec)}{where}", params)
        return {"entries": int(row["entries"]), "employees": int(row["employees"]), "days": float(row["days"]),
                "amount": float(row["amount"]), "extra": float(row["extra"])}

    def movement_monthly(self, key: str, f: DashFilters, ex: Executor | None = None) -> dict[dt.date, dict[str, float]]:
        """لكلّ شهر (أوّل يومه): عدد الحركات والأيام والمبلغ."""
        spec = movement_specs()[key]
        days, amount, _extra = MOVE_SUMS[key]
        where, params = where_clause(spec, f.movement())
        rows = self._x(ex).fetch_all(
            "SELECT date_trunc('month', m.entry_date)::date AS mon, count(*) AS entries, "
            f"COALESCE(sum({days or '0'}), 0) AS days, COALESCE(sum({amount}), 0) AS amount"
            f"{_from(spec)}{where} GROUP BY 1 ORDER BY 1", params)
        return {r["mon"]: {"entries": int(r["entries"]), "days": float(r["days"]), "amount": float(r["amount"])}
                for r in rows}

    def leave_days_by_type(self, f: DashFilters, ex: Executor | None = None) -> list[dict[str, Any]]:
        spec = movement_specs()["leaves"]
        where, params = where_clause(spec, f.movement())
        rows = self._x(ex).fetch_all(
            f"SELECT m.leave_type_id AS key, COALESCE(t.name, NULLIF(m.leave_type_text, ''), '{UNDEFINED_TEXT}') AS label, "
            f"COALESCE(sum(m.days), 0) AS v, count(*) AS n{_from(spec)}{where} GROUP BY 1, 2 ORDER BY v DESC, label", params)
        return [{"key": r["key"], "label": r["label"], "value": float(r["v"]), "entries": int(r["n"])} for r in rows]

    def top_leave_employees(self, f: DashFilters, limit: int = 5, ex: Executor | None = None) -> list[dict[str, Any]]:
        spec = movement_specs()["leaves"]
        where, params = where_clause(spec, f.movement())
        rows = self._x(ex).fetch_all(
            f"SELECT e.id AS key, e.full_name AS label, COALESCE(sum(m.days), 0) AS v, count(*) AS n{_from(spec)}{where}"
            " GROUP BY e.id, e.full_name ORDER BY v DESC, label LIMIT %s", [*params, int(limit)])
        return [{"key": int(r["key"]), "label": r["label"], "value": float(r["v"]), "entries": int(r["n"])} for r in rows]

    def data_months(self, ex: Executor | None = None) -> tuple[dt.date | None, dt.date | None]:
        """أوّل وآخر شهر فيه حركة (لـ«كل الفترة» في الرسوم الشهرية والرواتب)."""
        union = " UNION ALL ".join(f"SELECT min(entry_date) AS a, max(entry_date) AS b FROM {spec.table}"
                                   for spec in movement_specs().values())
        row = self._x(ex).fetch_one(f"SELECT min(a) AS a, max(b) AS b FROM ({union}) u")
        first = row["a"].replace(day=1) if row and row["a"] else None
        last = row["b"].replace(day=1) if row and row["b"] else None
        return first, last

    def departments(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.departments ORDER BY name")

    def nationalities(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        return self._x(ex).fetch_all("SELECT id, name FROM hr.nationalities ORDER BY name")


__all__ = ["DashboardRepository", "DashFilters", "BANDS", "BAND_KEYS", "DIMENSIONS", "MOVE_SUMS", "OVERTIME_SQL",
           "UNDEFINED", "UNDEFINED_TEXT", "SOON_PAST_DAYS", "band_bounds", "employee_where", "movement_specs"]
