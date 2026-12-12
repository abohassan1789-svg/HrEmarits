"""خدمة تقرير «الوقت الإضافي» (المرحلة 6 — الحركات، القرار 33): النموذج 1 من معرض ``design_review/reports/overtime``.

شاشة الأكسس ``Reports`` ← «تقرير الوقت الإضافي» (``RepOverTIME`` من استعلام ``reportOverTime``): كلّ حركات الإضافي بفلتر التاريخ
والموظف، بلا إجماليات. هنا (باختيار المستخدم) فوقه: **كروت ملوّنة** وفلاتر القسم والجنسية و**النوع** («إضافة للرصيد» أو
«إضافة للراتب») وبحث، و**تجميع** بالموظف أو القسم أو الجنسية أو الشهر (الافتراضي «بدون» كالأكسس)، وعمود «النوع».

* الصلاحيات المستقلّة ``rep.rep_overtime.view / preview / print / export`` (قراءة فقط، لا سجلّ تعديلات).
* **الفترة الافتراضية: الشهر الحالي** (الأكسس كان بلا فترة = كلّ التواريخ، وأزرار «الكلّ / الشهر السابق / السنة» سريعة).
* **كلّ الموظفين افتراضيًّا** (حتى «غير نشط» — الحركات تاريخ) وعلامة «النشطون فقط».
* أوّل 300 حركة + «عرض المزيد» (300).
"""

from __future__ import annotations

import calendar
import datetime as dt
from typing import Any

from app.database.db import Database, get_db
from app.repositories.overtime_report_repository import (DIMENSIONS, TYPE_BALANCE, TYPE_SALARY, OvertimeFilters,
                                                         OvertimeReportRepository, month_label)
from app.services import permission_registry as reg
from app.services.permission_service import PermissionService

MODULE, TARGET = "rep", "rep_overtime"
FIRST_PAGE = 300
MORE_STEP = 300
TYPES = (TYPE_SALARY, TYPE_BALANCE)
GROUP_NONE = "none"
GROUPS = (GROUP_NONE, "employee", "department", "nationality", "month")
GROUP_TEXT = {GROUP_NONE: "بدون", "employee": "الموظف", "department": "القسم", "nationality": "الجنسية", "month": "الشهر"}
PERIOD_ALL, PERIOD_CURRENT, PERIOD_PREVIOUS, PERIOD_YEAR = "all", "current", "previous", "year"
PERIOD_TEXT = {PERIOD_ALL: "الكلّ", PERIOD_CURRENT: "الشهر الحالي", PERIOD_PREVIOUS: "الشهر السابق", PERIOD_YEAR: "السنة"}
PRINT_TITLE = "تقرير الوقت الإضافي"
NO_EXPORT = ("preview", "print", "export")


def month_bounds(year: int, month: int) -> tuple[dt.date, dt.date]:
    return dt.date(year, month, 1), dt.date(year, month, calendar.monthrange(year, month)[1])


def period_range(kind: str, today: dt.date) -> tuple[dt.date | None, dt.date | None]:
    """نطاق الفترة السريعة: الكلّ (بلا تاريخ) · الشهر الحالي · الشهر السابق · السنة الحالية."""
    if kind == PERIOD_CURRENT:
        return month_bounds(today.year, today.month)
    if kind == PERIOD_PREVIOUS:
        year, month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        return month_bounds(year, month)
    if kind == PERIOD_YEAR:
        return dt.date(today.year, 1, 1), dt.date(today.year, 12, 31)
    return None, None


def default_filters(today: dt.date | None = None) -> OvertimeFilters:
    first, last = period_range(PERIOD_CURRENT, today or dt.date.today())
    return OvertimeFilters(date_from=first, date_to=last)


def group_label(row: dict[str, Any], group: str) -> str:
    if group == "month":
        return month_label(row["year"], row["month"])
    return row[{"employee": "employee_name", "department": "department_name", "nationality": "nationality_name"}[group]]


def number_rows(rows: list[dict[str, Any]], group: str | None) -> list[dict[str, Any]]:
    """عمود «م»: متسلسل، وفي التجميع يبدأ من 1 لكلّ مجموعة."""
    last, seq = object(), 0
    for row in rows:
        key = group_label(row, group) if group else None
        seq = 1 if (group and key != last) else seq + 1
        row["seq"], last = seq, key
    return rows


class OvertimeReportService:
    def __init__(self, db: Database | None = None, repository: OvertimeReportRepository | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or OvertimeReportRepository(self.db)

    # ---- الصلاحيات ------------------------------------------------------------
    @staticmethod
    def code(action: str) -> str:
        return reg.permission_code(MODULE, TARGET, action)

    @classmethod
    def can(cls, action: str) -> bool:
        from app.security.session import SESSION

        return SESSION.can(cls.code(action))

    @classmethod
    def _require(cls, action: str) -> None:
        PermissionService.require(cls.code(action))

    # ---- القراءة -------------------------------------------------------------
    @staticmethod
    def _group(group: str | None) -> str | None:
        if group in (None, "", GROUP_NONE):
            return None
        if group not in DIMENSIONS:
            raise ValueError(group)
        return group

    def totals(self, f: OvertimeFilters) -> dict[str, Any]:
        self._require("view")
        return self.repository.totals(f)

    def listing(self, f: OvertimeFilters, group: str | None = None, offset: int = 0,
                limit: int | None = FIRST_PAGE) -> list[dict[str, Any]]:
        self._require("view")
        g = self._group(group)
        rows = self.repository.listing(f, g, offset, limit)
        return number_rows(rows, g) if offset == 0 else rows

    def groups(self, f: OvertimeFilters, group: str, by_days: bool = False) -> list[dict[str, Any]]:
        """إجماليّ كلّ مجموعة (للتجميع على الشاشة وفي الطباعة والملخّص)."""
        self._require("view")
        return self.repository.groups(f, self._group(group) or "employee", by_days)

    def full_rows(self, action: str, f: OvertimeFilters, group: str | None = None) -> list[dict[str, Any]]:
        """كلّ الحركات بفلتر الشاشة (لا المعروض فقط) للمعاينة/الطباعة/PDF/Excel — بصلاحية ``action``."""
        if action not in NO_EXPORT:
            raise ValueError(action)
        self._require("view")
        self._require(action)
        g = self._group(group)
        return number_rows(self.repository.listing(f, g), g)

    def summary(self, action: str, f: OvertimeFilters, group: str) -> list[dict[str, Any]]:
        """مجموعات للملخّص المطبوع / أوراق Excel بترتيب الأيام الأكثر (بصلاحية الإجراء)."""
        if action not in NO_EXPORT:
            raise ValueError(action)
        self._require("view")
        self._require(action)
        return self.repository.groups(f, self._group(group) or "employee", by_days=True)

    def departments(self) -> list[dict[str, Any]]:
        return self.repository.departments()

    def nationalities(self) -> list[dict[str, Any]]:
        return self.repository.nationalities()


__all__ = ["OvertimeReportService", "OvertimeFilters", "MODULE", "TARGET", "FIRST_PAGE", "MORE_STEP", "TYPES", "TYPE_BALANCE",
           "TYPE_SALARY", "GROUPS", "GROUP_NONE", "GROUP_TEXT", "PERIOD_ALL", "PERIOD_CURRENT", "PERIOD_PREVIOUS", "PERIOD_YEAR",
           "PERIOD_TEXT", "PRINT_TITLE", "period_range", "default_filters", "month_bounds", "number_rows", "group_label"]
