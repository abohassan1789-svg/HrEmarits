"""خدمة «تقرير بيانات الموظفين» (المرحلة 6، القرار 37): **النموذج 1** من معرض ``design_review/reports/employee_data`` —
نفس تصميم «تقرير الوقت الإضافي» بأعمدة تقرير الأكسس ``data`` (شاشة ``FREPDATA``)، بصلاحيات ``rep.rep_employee_data.*``.

قرارات المستخدم (2026-12-13، الاقتراحات السبعة كلّها):

1. فلاتر الأكسس الأربعة (المهنة · الجنسية · نوع التعيين · الحالة) + **القسم** + بحث بالاسم/الكود، وفي كلّ قائمة «الكلّ»
   و«— غير محدّد» (لإيجاد الموظف الناقص بياناته).
2. **الحالة افتراضيًّا «نشط»** (وتُختار «غير نشط» أو «الكلّ»).
3. **الترتيب بالكود** (الأكسس بلا ترتيب — عيب)، وفي التجميع **المجموعة الأكبر أوّلًا** وداخلها بالكود؛ والعدد تحت الجدول
   وتحت كلّ مجموعة.
4. الأعمدة الافتراضية = أعمدة الأكسس + م · الكود · القسم (9)، والباقي اختياريّ من «⚙ الأعمدة» ويؤثّر في الطباعة وExcel.
5. **لا راتب** في هذا التقرير.
6. التقرير بالقوائم (لا بالنصّ القديم للحالة/نوع التعيين)، والناقص يظهر «—».
7. الطباعة بالقالب «ب»: **A4 بالطول** للأعمدة الافتراضية و**بالعرض تلقائيًّا** إن زادت أعمدة الطباعة عن 9؛ تفصيلي أو مجمّع.

مدّة الخدمة = الأشهر الكاملة من تاريخ التعيين حتى اليوم (``4 س 6 ش``)، وحالة تواريخ الانتهاء كشاشة الموظف: منتهية · خلال
60 يومًا · سارية.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from typing import Any

from app.database.db import Database, get_db
from app.repositories.employee_data_repository import (ACTIVE_STATUS, EMPTY, EmployeeDataFilters, EmployeeDataRepository,
                                                       LOOKUPS)
from app.services import permission_registry as reg
from app.services.permission_service import PermissionService

MODULE = "rep"
TARGET = "rep_employee_data"
TITLE = "تقرير بيانات الموظفين"
ACCESS_REPORT = "data"
NO_EXPORT = ("preview", "print", "export")
GROUP_NONE = "none"
GROUPS = (GROUP_NONE, "department", "profession", "nationality", "employment_type")
GROUP_TEXT = {GROUP_NONE: "بدون", "department": "القسم", "profession": "المهنة", "nationality": "الجنسية",
              "employment_type": "نوع التعيين"}
GROUP_KEY = {"department": "department_name", "profession": "profession_name", "nationality": "nationality_name",
             "employment_type": "employment_type_name"}
SOON_DAYS = 60                         # كشاشة الموظف والإشعارات
EXPIRY_KEYS = ("id_expiry_date", "residence_expiry_date", "passport_expiry_date", "contract_end_date")
EXPIRED, SOON, VALID = "expired", "soon", "valid"
PORTRAIT_MAX_COLUMNS = 9               # أكثر من ذلك ← A4 بالعرض


def service_months(hire: dt.date | None, today: dt.date) -> int | None:
    """الأشهر الكاملة من التعيين حتى اليوم (صفر قبل التعيين)."""
    if hire is None:
        return None
    if isinstance(hire, dt.datetime):
        hire = hire.date()
    months = (today.year - hire.year) * 12 + today.month - hire.month - (1 if today.day < hire.day else 0)
    return max(months, 0)


def service_text(months: int | None) -> str:
    """«4 س 6 ش» · «7 ش» · «—»."""
    if months is None:
        return EMPTY
    years, rest = divmod(months, 12)
    if not years:
        return f"{rest} ش"
    return f"{years} س {rest} ش" if rest else f"{years} س"


def expiry_state(day: dt.date | None, today: dt.date) -> str | None:
    if day is None:
        return None
    left = (day - today).days
    return EXPIRED if left < 0 else (SOON if left <= SOON_DAYS else VALID)


def compute(row: dict[str, Any], today: dt.date) -> dict[str, Any]:
    row["active"] = bool(row.get("active"))
    row["service_months"] = service_months(row.get("hire_date"), today)
    row["service_text"] = service_text(row["service_months"])
    return row


def top_of(rows: list[dict[str, Any]], key: str) -> tuple[str, int, int]:
    """(الأكثر، عدده، عدد القيم المختلفة) — «—» لا يُعدّ قيمة."""
    counts = Counter(r[key] for r in rows if r[key] != EMPTY)
    if not counts:
        return EMPTY, 0, 0
    name, n = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    return name, n, len(counts)


def totals_of(rows: list[dict[str, Any]]) -> dict[str, Any]:
    months = [r["service_months"] for r in rows if r["service_months"] is not None]
    out: dict[str, Any] = {"employees": len(rows), "active": sum(1 for r in rows if r["active"])}
    out["inactive"] = out["employees"] - out["active"]
    for key in ("profession_name", "nationality_name", "employment_type_name", "department_name"):
        out[key] = top_of(rows, key)
    out["avg_service_years"] = round(sum(months) / len(months) / 12, 1) if months else 0.0
    return out


def group_label(row: dict[str, Any], group: str) -> str:
    return row[GROUP_KEY[group]]


def sort_groups(rows: list[dict[str, Any]], group: str) -> list[dict[str, Any]]:
    """المجموعة الأكبر أوّلًا (ثمّ بالاسم، و«—» آخرًا)، وداخلها بالكود."""
    size = Counter(group_label(r, group) for r in rows)
    return sorted(rows, key=lambda r: (group_label(r, group) == EMPTY, -size[group_label(r, group)],
                                       group_label(r, group), r["employee_id"]))


def number_rows(rows: list[dict[str, Any]], group: str | None) -> list[dict[str, Any]]:
    """عمود «م»: متسلسل، وفي التجميع يبدأ من 1 لكلّ مجموعة."""
    last, seq = object(), 0
    for row in rows:
        key = group_label(row, group) if group else None
        seq = 1 if (group and key != last) else seq + 1
        row["seq"], last = seq, key
    return rows


def groups_of(rows: list[dict[str, Any]], group: str) -> list[dict[str, Any]]:
    """إجماليّ كلّ مجموعة بترتيب ظهورها، و``mix`` أكثر 3 جنسيات فيها (وفي تجميع الجنسية: أكثر 3 مهن)."""
    secondary = "profession_name" if group == "nationality" else "nationality_name"
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        buckets.setdefault(group_label(row, group), []).append(row)
    out = []
    for label, items in buckets.items():
        counts = Counter(r[secondary] for r in items if r[secondary] != EMPTY)
        mix = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        out.append({"label": label, **totals_of(items), "mix": mix})
    return out


def is_landscape(column_count: int) -> bool:
    return column_count > PORTRAIT_MAX_COLUMNS


class EmployeeDataService:
    def __init__(self, db: Database | None = None, repository: EmployeeDataRepository | None = None,
                 today: dt.date | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or EmployeeDataRepository(self.db)
        self.today = today or dt.date.today()

    # ---- الصلاحيات -----------------------------------------------------------------
    @staticmethod
    def code(action: str) -> str:
        return reg.permission_code(MODULE, TARGET, action)

    def can(self, action: str) -> bool:
        from app.security.session import SESSION

        return SESSION.can(self.code(action))

    def _require(self, action: str) -> None:
        PermissionService.require(self.code(action))

    # ---- القراءة -------------------------------------------------------------------
    @staticmethod
    def _group(group: str | None) -> str | None:
        if group in (None, "", GROUP_NONE):
            return None
        if group not in GROUP_KEY:
            raise ValueError(group)
        return group

    def _rows(self, f: EmployeeDataFilters, group: str | None) -> list[dict[str, Any]]:
        g = self._group(group)
        rows = [compute(r, self.today) for r in self.repository.rows(f)]
        return number_rows(sort_groups(rows, g) if g else rows, g)

    def listing(self, f: EmployeeDataFilters, group: str | None = None) -> list[dict[str, Any]]:
        """موظفو التقرير (سطر لكلّ موظف) — بصلاحية العرض."""
        self._require("view")
        return self._rows(f, group)

    def full_rows(self, action: str, f: EmployeeDataFilters, group: str | None = None) -> list[dict[str, Any]]:
        """التقرير كاملًا للمعاينة/الطباعة/PDF/Excel — بصلاحية العرض و``action``."""
        if action not in NO_EXPORT:
            raise ValueError(action)
        self._require("view")
        self._require(action)
        return self._rows(f, group)

    def lookup(self, key: str) -> list[dict[str, Any]]:
        if key not in LOOKUPS:
            raise ValueError(key)
        return self.repository.lookup(key)

    def default_status_id(self) -> int | None:
        """معرّف الحالة «نشط» (الافتراضي)، أو None (= الكلّ) إن لم توجد."""
        return next((r["id"] for r in self.lookup("status") if r["name"] == ACTIVE_STATUS), None)

    def default_filters(self) -> EmployeeDataFilters:
        return EmployeeDataFilters(status_id=self.default_status_id())


__all__ = ["EmployeeDataService", "EmployeeDataFilters", "TARGET", "TITLE", "ACCESS_REPORT", "GROUPS", "GROUP_NONE",
           "GROUP_TEXT", "GROUP_KEY", "EXPIRY_KEYS", "EXPIRED", "SOON", "VALID", "SOON_DAYS", "PORTRAIT_MAX_COLUMNS",
           "service_months", "service_text", "expiry_state", "compute", "totals_of", "top_of", "group_label", "sort_groups",
           "number_rows", "groups_of", "is_landscape"]
