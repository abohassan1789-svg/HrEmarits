"""خدمة تقرير «الرواتب» (المرحلة 6، القرار 35): **النموذج 2** من معرض ``design_review/reports/salaries`` — «مسيّر الرواتب»
برأس بمجموعتين (الاستحقاقات | الاستقطاعات) ثمّ الصافي، بنفس فلاتر «تقرير الوقت الإضافي» وكروته وتجميعه.

تقرير الأكسس ``reteb2`` «حساب رواتب الموظفين» (استعلام ``Rateb``) لشهر واحد::

    صافي الراتب = الأساسي + السكن + المواصلات + أخرى + الإضافي «إضافة للراتب» + المكافآت
                 − الغيابات − الخصومات − السلف (الإجمالي) − الأجازات «راتب مقدم»

وقرارات المستخدم (2026-12-12):

* **الأساسي من سجلّ الراتب** للشهر (زي إيصال الراتب) — لا الراتب الحالي لكلّ الشهور كالأكسس.
* **شهر واحد إلزامي، والافتراضي الشهر الحالي** (الأكسس لو الشهر فاضي يجمع كلّ الشهور ويكرّر الموظف — لا يُنقل).
* **«النشطون فقط» معلَّمة افتراضيًّا**، وأيّ موظف «غير نشط» عليه حركة في الشهر **يظهر برضه** بعلامة «غير نشط».
* البنود زي الأكسس بالظبط · الأعمدة الافتراضية أعمدة الأكسس + الكود والقسم · الطباعة بالقالب «ب» **A4 بالعرض**.
* الصلاحيات المستقلّة ``rep.rep_salaries.view / preview / print / export`` (قراءة فقط).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.database.db import Database, get_db
from app.repositories.overtime_report_repository import MONTHS
from app.repositories.salary_report_repository import DIMENSIONS, SalaryFilters, SalaryReportRepository
from app.services import permission_registry as reg
from app.services.permission_service import PermissionService

MODULE, TARGET = "rep", "rep_salaries"
TITLE = "تقرير الرواتب"
NO_EXPORT = ("preview", "print", "export")
GROUP_NONE = "none"
GROUPS = (GROUP_NONE, "department", "nationality")
GROUP_TEXT = {GROUP_NONE: "بدون", "department": "القسم", "nationality": "الجنسية"}
GROUP_KEY = {"department": "department_name", "nationality": "nationality_name"}
PERIOD_CURRENT, PERIOD_PREVIOUS = "current", "previous"
PERIOD_TEXT = {PERIOD_CURRENT: "الشهر الحالي", PERIOD_PREVIOUS: "الشهر السابق"}

EARNINGS = ("basic_salary", "housing_allowance", "transport_allowance", "other_allowance", "overtime", "bonuses")
DEDUCTIONS = ("absences", "deductions", "advances", "leaves")
# كلّ المبالغ التي تُجمع في الإجمالي وسطور المجموعات
AMOUNTS = (*EARNINGS[:4], "salary", "overtime", "bonuses", "earnings_total", *DEDUCTIONS, "deductions_total", "net_salary")


def month_label(month: dt.date) -> str:
    return f"{MONTHS[month.month - 1]} {month.year}"


def period_month(kind: str, today: dt.date) -> dt.date:
    """أوّل يوم في الشهر الحالي أو السابق."""
    first = today.replace(day=1)
    if kind == PERIOD_PREVIOUS:
        return (first - dt.timedelta(days=1)).replace(day=1)
    return first


def default_filters(today: dt.date | None = None) -> SalaryFilters:
    return SalaryFilters(month=period_month(PERIOD_CURRENT, today or dt.date.today()))


def compute(row: dict[str, Any]) -> dict[str, Any]:
    """يكمل سطر الموظف: الراتب (الثابت) · إجمالي الاستحقاقات · إجمالي الاستقطاعات · الصافي (معادلة ``Rateb``)."""
    for key in (*EARNINGS, *DEDUCTIONS):
        row[key] = float(row.get(key) or 0)
    row["salary"] = sum(row[k] for k in EARNINGS[:4])
    row["earnings_total"] = row["salary"] + row["overtime"] + row["bonuses"]
    row["deductions_total"] = sum(row[k] for k in DEDUCTIONS)
    row["net_salary"] = row["earnings_total"] - row["deductions_total"]
    row["inactive"] = bool(row.get("inactive"))
    return row


def totals_of(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {key: sum(r[key] for r in rows) for key in AMOUNTS}
    out["employees"] = len(rows)
    out["inactive"] = sum(1 for r in rows if r["inactive"])
    out["negative"] = sum(1 for r in rows if r["net_salary"] < 0)
    return out


def group_label(row: dict[str, Any], group: str) -> str:
    return row[GROUP_KEY[group]]


def number_rows(rows: list[dict[str, Any]], group: str | None) -> list[dict[str, Any]]:
    """عمود «م»: متسلسل، وفي التجميع يبدأ من 1 لكلّ مجموعة."""
    last, seq = object(), 0
    for row in rows:
        key = group_label(row, group) if group else None
        seq = 1 if (group and key != last) else seq + 1
        row["seq"], last = seq, key
    return rows


def groups_of(rows: list[dict[str, Any]], group: str, by_net: bool = False) -> list[dict[str, Any]]:
    """إجماليّ كلّ مجموعة (بترتيب ظهورها، أو بالصافي الأكبر للملخّص)."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        buckets.setdefault(group_label(row, group), []).append(row)
    out = [{"label": label, **totals_of(items)} for label, items in buckets.items()]
    if by_net:
        out.sort(key=lambda g: (-g["net_salary"], g["label"]))
    return out


class SalaryReportService:
    def __init__(self, db: Database | None = None, repository: SalaryReportRepository | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or SalaryReportRepository(self.db)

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

    def _rows(self, f: SalaryFilters, group: str | None) -> list[dict[str, Any]]:
        g = self._group(group)
        return number_rows([compute(r) for r in self.repository.rows(f, g)], g)

    def listing(self, f: SalaryFilters, group: str | None = None) -> list[dict[str, Any]]:
        """كلّ موظفي الكشف (لا صفحات: سطر لكلّ موظف) — بصلاحية العرض."""
        self._require("view")
        return self._rows(f, group)

    def full_rows(self, action: str, f: SalaryFilters, group: str | None = None) -> list[dict[str, Any]]:
        """الكشف كاملًا للمعاينة/الطباعة/PDF/Excel — بصلاحية العرض و``action``."""
        if action not in NO_EXPORT:
            raise ValueError(action)
        self._require("view")
        self._require(action)
        return self._rows(f, group)

    def departments(self) -> list[dict[str, Any]]:
        return self.repository.departments()

    def nationalities(self) -> list[dict[str, Any]]:
        return self.repository.nationalities()


__all__ = ["SalaryReportService", "SalaryFilters", "MODULE", "TARGET", "TITLE", "GROUPS", "GROUP_NONE", "GROUP_TEXT",
           "PERIOD_CURRENT", "PERIOD_PREVIOUS", "PERIOD_TEXT", "EARNINGS", "DEDUCTIONS", "AMOUNTS", "compute", "totals_of",
           "groups_of", "group_label", "number_rows", "period_month", "default_filters", "month_label"]
