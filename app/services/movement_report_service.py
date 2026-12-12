"""خدمة تقارير الحركات الخمسة (المرحلة 6، القرار 34) **بتصميم «تقرير الوقت الإضافي» وسلوكه** (القرار 33):

=================  ==============  ======================  ==========================================================
التقرير            الأكسس          الجدول                  الأعمدة المطبوعة في الأكسس
=================  ==============  ======================  ==========================================================
الغيابات           ``Rep5iabat``   ``hr.absences``         التاريخ · رقم الموظف · الاسم · الأجر اليومي · الأيام · المبلغ · ملاحظات
الخصومات           ``RepDisc``     ``hr.deductions``       التاريخ · رقم الموظف · الاسم · المبلغ · ملاحظات
المكافآت           ``ReporTMoK``   ``hr.bonuses``          التاريخ · رقم الموظف · الاسم · المبلغ · ملاحظات
السلف              ``RepSOLF``     ``hr.advances``         «مبلغ السلفة» (و«أخرى» و«الإجمالي» اختياريّان — قرار شاشة السلف)
الأجازات           ``Repagaza``    ``hr.leaves``           التاريخ · الاسم · التعيين · النوع · من · إلى · الأيام · الرصيد · المتبقّي · التذكرة
=================  ==============  ======================  ==========================================================

الأكسس في كلّها فلاتر التاريخ من/إلى والموظف فقط وترتيب القيد وبلا إجماليات؛ وهنا فوقه ما اتُّفق عليه للإضافي: الفترة الافتراضية
**الشهر الحالي** · **كلّ الموظفين** (و«النشطون فقط») · القسم والجنسية والبحث · **التجميع** (الافتراضي «بدون») · كروت ملوّنة ·
أوّل 300 + «عرض المزيد» · ولكلّ تقرير صلاحياته المستقلّة ``rep.<التقرير>.view / preview / print / export`` (قراءة فقط).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.movement_report_repository import (DIMENSIONS, Metric, MovementFilters, MovementReportRepository,
                                                         SqlSpec)
from app.services import permission_registry as reg
from app.services.leave_service import TICKET_NO, TICKET_YES
from app.services.overtime_report_service import (FIRST_PAGE, GROUP_NONE, GROUP_TEXT, GROUPS, MORE_STEP, PERIOD_ALL,
                                                  PERIOD_CURRENT, PERIOD_PREVIOUS, PERIOD_TEXT, PERIOD_YEAR, group_label,
                                                  month_bounds, number_rows, period_range)
from app.services.permission_service import PermissionService

MODULE = "rep"
NO_EXPORT = ("preview", "print", "export")
SALARY_ADVANCE, NO_SALARY_ADVANCE = "راتب مقدم", "بدون راتب مقدم"

_DAYS = Metric("days", "m.absence_days", "qty", "يوم")
_AMOUNT = Metric("amount", "m.amount")
_SIMPLE = "m.amount, m.notes"


@dataclass(frozen=True)
class ReportSpec:
    target: str                  # هدف الصلاحيات (rep_absences …)
    title: str                   # عنوان الشاشة والطباعة
    access: str                  # اسم تقرير الأكسس
    sql: SqlSpec
    kind_label: str = ""         # عنوان فلتر «النوع» (للأجازات «نوع الأجازة»)


ABSENCES = ReportSpec("rep_absences", "تقرير الغيابات", "Rep5iabat", SqlSpec(
    "hr.absences", "m.daily_wage, m.absence_days AS days, m.amount, m.notes", (_DAYS, _AMOUNT)))
DEDUCTIONS = ReportSpec("rep_deductions", "تقرير الخصومات", "RepDisc", SqlSpec("hr.deductions", _SIMPLE, (_AMOUNT,)))
BONUSES = ReportSpec("rep_bonuses", "تقرير المكافآت", "ReporTMoK", SqlSpec("hr.bonuses", _SIMPLE, (_AMOUNT,)))
ADVANCES = ReportSpec("rep_advances", "تقرير السلف", "RepSOLF", SqlSpec(
    "hr.advances", "m.amount, m.other_amount, m.total_amount, m.notes",
    (_AMOUNT, Metric("other_amount", "m.other_amount", line=False), Metric("total_amount", "m.total_amount", line=False))))
LEAVES = ReportSpec("rep_leaves", "تقرير الأجازات", "Repagaza", SqlSpec(
    "hr.leaves",
    "COALESCE(m.hire_date, e.hire_date) AS hire_date, m.leave_type_id, COALESCE(t.name, m.leave_type_text, '') AS leave_type_name, "
    "m.start_date, m.end_date, m.days, m.balance_before, m.balance_after, m.ticket_obtained, "
    f"COALESCE(NULLIF(m.ticket_status, ''), CASE WHEN m.ticket_obtained THEN '{TICKET_YES}' ELSE '{TICKET_NO}' END) AS ticket_status, "
    "m.daily_wage, m.deduction_amount, "
    f"CASE WHEN m.salary_advance THEN '{SALARY_ADVANCE}' WHEN m.no_salary_advance THEN '{NO_SALARY_ADVANCE}' ELSE '' END "
    "AS advance_text, m.notes",
    (Metric("days", "m.days", "qty", "يوم"), Metric("deduction_amount", "m.deduction_amount", line=False)),
    joins=" LEFT JOIN hr.leave_types t ON t.id = m.leave_type_id",
    extras=(("advance_days", "COALESCE(sum(m.days) FILTER (WHERE m.salary_advance), 0)"),
            ("tickets", "count(*) FILTER (WHERE m.ticket_obtained)")),
    kind_column="m.leave_type_id", search=("m.notes", "e.full_name", "COALESCE(t.name, '')")), "نوع الأجازة")

SPECS: dict[str, ReportSpec] = {s.target: s for s in (ABSENCES, DEDUCTIONS, BONUSES, ADVANCES, LEAVES)}


def default_filters(today=None) -> MovementFilters:  # noqa: ANN001
    import datetime as dt

    first, last = period_range(PERIOD_CURRENT, today or dt.date.today())
    return MovementFilters(date_from=first, date_to=last)


class MovementReportService:
    def __init__(self, spec: ReportSpec, db: Database | None = None,
                 repository: MovementReportRepository | None = None) -> None:
        self.spec = spec
        self.db = db or get_db()
        self.repository = repository or MovementReportRepository(spec.sql, self.db)

    # ---- الصلاحيات ------------------------------------------------------------
    def code(self, action: str) -> str:
        return reg.permission_code(MODULE, self.spec.target, action)

    def can(self, action: str) -> bool:
        from app.security.session import SESSION

        return SESSION.can(self.code(action))

    def _require(self, action: str) -> None:
        PermissionService.require(self.code(action))

    # ---- القراءة -------------------------------------------------------------
    @staticmethod
    def _group(group: str | None) -> str | None:
        if group in (None, "", GROUP_NONE):
            return None
        if group not in DIMENSIONS:
            raise ValueError(group)
        return group

    def totals(self, f: MovementFilters) -> dict[str, Any]:
        self._require("view")
        return self.repository.totals(f)

    def listing(self, f: MovementFilters, group: str | None = None, offset: int = 0,
                limit: int | None = FIRST_PAGE) -> list[dict[str, Any]]:
        self._require("view")
        g = self._group(group)
        rows = self.repository.listing(f, g, offset, limit)
        return number_rows(rows, g) if offset == 0 else rows

    def groups(self, f: MovementFilters, group: str, by_main: bool = False) -> list[dict[str, Any]]:
        """إجماليّ كلّ مجموعة (للتجميع على الشاشة وفي الطباعة)."""
        self._require("view")
        return self.repository.groups(f, self._group(group) or "employee", by_main)

    def _require_output(self, action: str) -> None:
        if action not in NO_EXPORT:
            raise ValueError(action)
        self._require("view")
        self._require(action)

    def full_rows(self, action: str, f: MovementFilters, group: str | None = None) -> list[dict[str, Any]]:
        """كلّ الحركات بفلتر الشاشة (لا المعروض فقط) للمعاينة/الطباعة/PDF/Excel — بصلاحية ``action``."""
        self._require_output(action)
        g = self._group(group)
        return number_rows(self.repository.listing(f, g), g)

    def summary(self, action: str, f: MovementFilters, group: str) -> list[dict[str, Any]]:
        """مجموعات الملخّص المطبوع / أوراق Excel بترتيب المجموع الرئيسي الأكثر (بصلاحية الإجراء)."""
        self._require_output(action)
        return self.repository.groups(f, self._group(group) or "employee", by_main=True)

    def departments(self) -> list[dict[str, Any]]:
        return self.repository.departments()

    def nationalities(self) -> list[dict[str, Any]]:
        return self.repository.nationalities()

    def kinds(self) -> list[dict[str, Any]]:
        """خيارات فلتر «النوع» (أنواع الأجازات) — فارغة لبقية التقارير."""
        return self.repository.leave_types() if self.spec.sql.kind_column else []


__all__ = ["MovementReportService", "MovementFilters", "ReportSpec", "SPECS", "ABSENCES", "DEDUCTIONS", "BONUSES", "ADVANCES",
           "LEAVES", "MODULE", "FIRST_PAGE", "MORE_STEP", "GROUPS", "GROUP_NONE", "GROUP_TEXT", "PERIOD_ALL", "PERIOD_CURRENT",
           "PERIOD_PREVIOUS", "PERIOD_TEXT", "PERIOD_YEAR", "period_range", "default_filters", "month_bounds", "number_rows",
           "group_label", "SALARY_ADVANCE", "NO_SALARY_ADVANCE"]
