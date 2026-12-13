"""أوامر SQL لـ«تقرير بيانات الموظفين» (المرحلة 6، القرار 37) — شاشة الأكسس ``FREPDATA`` والتقرير ``data``.

**قراءة فقط**: سطر لكلّ موظف من ملف الموظف بأسماء القوائم (القسم · المهنة · الجنسية · نوع التعيين · الحالة) وبياناته
الاختيارية (الرقم الوظيفي · الهاتف · الهوية/الإقامة/الجواز وتواريخ انتهائها · نهاية العقد). **لا راتب** في هذا التقرير
(قرار المستخدم: للمرتّبات «تقرير الرواتب» بصلاحياته).

الفلاتر (استعلام الأكسس ``EmployeeData``: أربع قوائم اختيارية مجتمعة بـ«و» — الـ16 حالة):
المهنة · الجنسية · نوع التعيين · الحالة + **القسم** (أضافه المستخدم) + بحث «يحتوي» بالاسم/الكود/الرقم الوظيفي.
لكلّ قائمة: ``None`` = الكلّ، و``UNDEFINED`` = «— غير محدّد» (الحقل فارغ في ملف الموظف) لإيجاد الناقص وإكماله.

التقرير يمشي **بالقوائم** (``*_id``) كتقرير الأكسس — لا بالحقلين النصّيين القديمين ``employment_type_text`` / ``status_text``.
الترتيب بالكود (الأكسس بلا ORDER BY — عيب). القيم بارامترات دائمًا؛ والتعبيرات ثابتة هنا (لا تأتي من المستخدم).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.database.db import Database, Executor, get_db
from app.services.lookup_source import like_pattern

UNDEFINED = -1                       # «— غير محدّد» في القوائم (الحقل فارغ)
UNDEFINED_TEXT = "— غير محدّد"
EMPTY = "—"                          # اسم القائمة الفارغ في الجدول والطباعة
ACTIVE_STATUS = "نشط"
ORDER = "e.id"

# فلتر ← (عمود ملف الموظف، جدول القائمة)
LOOKUPS: dict[str, tuple[str, str]] = {
    "profession": ("profession_id", "hr.professions"),
    "nationality": ("nationality_id", "hr.nationalities"),
    "employment_type": ("employment_type_id", "hr.employment_types"),
    "status": ("status_id", "hr.employee_statuses"),
    "department": ("department_id", "hr.departments"),
}

_SELECT = ("SELECT e.id AS employee_id, e.employee_no, e.full_name AS employee_name, e.hire_date, e.phone, "
           "e.id_number, e.id_expiry_date, e.residence_no, e.residence_expiry_date, e.passport_no, e.passport_expiry_date, "
           "e.contract_end_date, "
           f"COALESCE(d.name, '{EMPTY}') AS department_name, COALESCE(p.name, '{EMPTY}') AS profession_name, "
           f"COALESCE(n.name, '{EMPTY}') AS nationality_name, COALESCE(t.name, '{EMPTY}') AS employment_type_name, "
           f"COALESCE(s.name, '{EMPTY}') AS status_name, (COALESCE(s.name, '') = '{ACTIVE_STATUS}') AS active")
_FROM = (" FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id"
         " LEFT JOIN hr.professions p ON p.id = e.profession_id"
         " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id"
         " LEFT JOIN hr.employment_types t ON t.id = e.employment_type_id"
         " LEFT JOIN hr.employee_statuses s ON s.id = e.status_id")


@dataclass
class EmployeeDataFilters:
    """فلاتر التقرير: لكلّ قائمة ``None`` = الكلّ و``UNDEFINED`` = غير محدّد؛ والحالة يضبطها الشاشة افتراضيًّا على «نشط»."""

    profession_id: int | None = None
    nationality_id: int | None = None
    employment_type_id: int | None = None
    status_id: int | None = None
    department_id: int | None = None
    search: str = ""

    def lookup_values(self) -> dict[str, int | None]:
        return {"profession": self.profession_id, "nationality": self.nationality_id,
                "employment_type": self.employment_type_id, "status": self.status_id, "department": self.department_id}


def where_clause(f: EmployeeDataFilters) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {}
    parts: list[str] = []
    for key, value in f.lookup_values().items():
        if value is None:
            continue
        column = f"e.{LOOKUPS[key][0]}"
        if int(value) == UNDEFINED:
            parts.append(f"{column} IS NULL")
        else:
            parts.append(f"{column} = %({key})s")
            params[key] = int(value)
    text = " ".join((f.search or "").split())
    if text:
        parts.append("(e.full_name ILIKE %(q)s OR e.id::text ILIKE %(q)s OR COALESCE(e.employee_no::text, '') ILIKE %(q)s)")
        params["q"] = like_pattern(text)
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


@dataclass
class EmployeeDataRepository:
    _db: Database | None = field(default=None)

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    def rows(self, f: EmployeeDataFilters, ex: Executor | None = None) -> list[dict[str, Any]]:
        """سطر لكلّ موظف بترتيب الكود (والتجميع يرتّبه الخدمة: المجموعة الأكبر أوّلًا)."""
        where, params = where_clause(f)
        return self._x(ex).fetch_all(f"{_SELECT}{_FROM}{where} ORDER BY {ORDER}", params)

    def lookup(self, key: str, ex: Executor | None = None) -> list[dict[str, Any]]:
        """عناصر قائمة فلتر (``LOOKUPS``) مرتّبة بالاسم."""
        table = LOOKUPS[key][1]
        return self._x(ex).fetch_all(f"SELECT id, name FROM {table} ORDER BY name")


__all__ = ["EmployeeDataRepository", "EmployeeDataFilters", "LOOKUPS", "UNDEFINED", "UNDEFINED_TEXT", "EMPTY",
           "ACTIVE_STATUS", "where_clause"]
