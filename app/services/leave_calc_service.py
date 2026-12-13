"""خدمة «حاسبتي الأجازات» (المرحلة 6، القرار 36): **النموذج 1** من معرض ``design_review/reports/leave_calculators`` —
نفس تصميم «تقرير الوقت الإضافي» بأعمدة تقرير الأكسس. حاسبتان **مستقلّتان** (شاشة وزرّ وصلاحيات لكلّ واحدة):

* «حاسبة الأجازات بالشهر» (``HissapAgaza``) — ``rep.rep_leave_calc_month.*``::

      إجمالي الرصيد = DateDiff("m", تاريخ التعيين، تاريخ الاستحقاق) × 2.5

  (نفس معادلة شاشة «الأجازات» وملف الموظف: حدود الشهور، فمن عُيِّن آخر الشهر يأخذ 2.5 يومًا أوّل الشهر التالي).
* «حاسبة الأجازات بالأيام» (``HissapAgaza1``) — ``rep.rep_leave_calc_days.*``::

      إجمالي الرصيد = ((تاريخ الاستحقاق − تاريخ التعيين + 1) × 30) ÷ 365        (بكسرين عشريين)

وفي الاثنتين::

      الرصيد المستحق = إجمالي الرصيد + أيام الإضافي «إضافة للرصيد» − أيام الأجازات «راتب مقدم» (أجازة برصيد)

و«أجازة بدون رصيد» (بدون راتب مقدم) عمود للعلم لا يُخصم — كالأكسس.

قرارات المستخدم (2026-12-13): **الحركات حتى تاريخ الاستحقاق فقط** (الأكسس يجمع الكلّ — عيب) · **تاريخ الاستحقاق الافتراضي
اليوم** (وأزرار اليوم · آخر الشهر · آخر السنة) · **«النشطون فقط» معلَّمة افتراضيًّا** (وإلغاؤها يُظهر غير النشط) · الطريقتان
**كالأكسس** · الأعمدة الافتراضية أعمدة الأكسس + م · الكود · القسم · الأشهر/الأيام · الطباعة بالقالب «ب» **A4 بالعرض**.
ومن لا تاريخ تعيين له يظهر «بلا تاريخ» ورصيده فارغ (كملف الموظف)، ومن عُيِّن بعد تاريخ الاستحقاق رصيده المكتسب صفر.
"""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.leave_calc_repository import LeaveCalcFilters, LeaveCalcRepository
from app.repositories.salary_report_repository import DIMENSIONS
from app.services import permission_registry as reg
from app.services.employee_service import MONTHLY_LEAVE_DAYS, months_diff
from app.services.permission_service import PermissionService

MODULE = "rep"
METHOD_MONTH, METHOD_DAYS = "month", "days"
METHODS = (METHOD_MONTH, METHOD_DAYS)
DAYS_PER_YEAR, LEAVE_DAYS_PER_YEAR = 365, 30          # الأكسس: (الأيام × 30) ÷ 365
NO_EXPORT = ("preview", "print", "export")
GROUP_NONE = "none"
GROUPS = (GROUP_NONE, "department", "nationality")
GROUP_TEXT = {GROUP_NONE: "بدون", "department": "القسم", "nationality": "الجنسية"}
GROUP_KEY = {"department": "department_name", "nationality": "nationality_name"}
DUE_TODAY, DUE_MONTH_END, DUE_YEAR_END = "today", "month_end", "year_end"
DUE_KEYS = (DUE_TODAY, DUE_MONTH_END, DUE_YEAR_END)
DUE_TEXT = {DUE_TODAY: "اليوم", DUE_MONTH_END: "آخر الشهر", DUE_YEAR_END: "آخر السنة"}
DAY_FIELDS = ("earned", "overtime_days", "paid_days", "balance", "unpaid_days")


@dataclass(frozen=True)
class MethodSpec:
    method: str
    target: str                  # هدف الصلاحيات في قسم التقارير
    title: str
    access_report: str
    period_key: str              # عمود المدّة: الأشهر أو الأيام
    period_title: str
    decimals: int                # منازل «إجمالي الرصيد» و«الرصيد المستحق» (0 = بلا كسور لازمة: 135 / 105.5)
    earned_text: str             # معادلة إجمالي الرصيد (للكرت والطباعة)


SPECS: dict[str, MethodSpec] = {
    METHOD_MONTH: MethodSpec(METHOD_MONTH, "rep_leave_calc_month", "حاسبة الأجازات بالشهر", "HissapAgaza", "months", "الأشهر",
                             0, "الأشهر من التعيين × 2.5"),
    METHOD_DAYS: MethodSpec(METHOD_DAYS, "rep_leave_calc_days", "حاسبة الأجازات بالأيام", "HissapAgaza1", "days", "الأيام",
                            2, "(الأيام من التعيين × 30) ÷ 365"),
}


def due_date(kind: str, today: dt.date) -> dt.date:
    """تاريخ الاستحقاق السريع: اليوم · آخر يوم في الشهر · 31/12."""
    if kind == DUE_MONTH_END:
        return today.replace(day=calendar.monthrange(today.year, today.month)[1])
    if kind == DUE_YEAR_END:
        return dt.date(today.year, 12, 31)
    return today


def default_filters(today: dt.date | None = None) -> LeaveCalcFilters:
    return LeaveCalcFilters(due_date=today or dt.date.today())


def earned_days(method: str, hire: dt.date, due: dt.date) -> tuple[int, float]:
    """(المدّة، إجمالي الرصيد): بالشهر (الأشهر، الأشهر × 2.5) أو بالأيام (الأيام، الأيام × 30 ÷ 365) — صفر قبل التعيين."""
    if method == METHOD_MONTH:
        months = max(months_diff(hire, due) or 0, 0)
        return months, months * MONTHLY_LEAVE_DAYS
    days = max((due - hire).days + 1, 0)
    return days, round(days * LEAVE_DAYS_PER_YEAR / DAYS_PER_YEAR, 2)


def compute(row: dict[str, Any], method: str, due: dt.date) -> dict[str, Any]:
    """يكمل سطر الموظف: المدّة · إجمالي الرصيد · الرصيد المستحق (وبلا تاريخ تعيين: فارغة)."""
    spec = SPECS[method]
    for key in ("overtime_days", "paid_days", "unpaid_days"):
        row[key] = float(row.get(key) or 0)
    row["inactive"] = bool(row.get("inactive"))
    hire = row.get("hire_date")
    if isinstance(hire, dt.datetime):
        hire = hire.date()
    if hire is None:
        row[spec.period_key] = row["earned"] = row["balance"] = None
    else:
        period, earned = earned_days(method, hire, due)
        row[spec.period_key], row["earned"] = period, earned
        row["balance"] = round(earned + row["overtime_days"] - row["paid_days"], 2)
    return row


def totals_of(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {key: round(sum(r[key] or 0 for r in rows), 2) for key in DAY_FIELDS}
    out["employees"] = len(rows)
    out["inactive"] = sum(1 for r in rows if r["inactive"])
    out["no_hire"] = sum(1 for r in rows if r["balance"] is None)
    out["negative"] = sum(1 for r in rows if r["balance"] is not None and r["balance"] < 0)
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


def groups_of(rows: list[dict[str, Any]], group: str, by_balance: bool = False) -> list[dict[str, Any]]:
    """إجماليّ كلّ مجموعة (بترتيب ظهورها، أو بالرصيد المستحق الأكبر للملخّص)."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        buckets.setdefault(group_label(row, group), []).append(row)
    out = [{"label": label, **totals_of(items)} for label, items in buckets.items()]
    if by_balance:
        out.sort(key=lambda g: (-g["balance"], g["label"]))
    return out


class LeaveCalcService:
    def __init__(self, method: str = METHOD_MONTH, db: Database | None = None,
                 repository: LeaveCalcRepository | None = None) -> None:
        if method not in SPECS:
            raise ValueError(method)
        self.spec = SPECS[method]
        self.method = method
        self.db = db or get_db()
        self.repository = repository or LeaveCalcRepository(self.db)

    # ---- الصلاحيات (لكلّ حاسبة هدفها) ---------------------------------------------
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

    def _rows(self, f: LeaveCalcFilters, group: str | None) -> list[dict[str, Any]]:
        g = self._group(group)
        return number_rows([compute(r, self.method, f.due_date) for r in self.repository.rows(f, g)], g)

    def listing(self, f: LeaveCalcFilters, group: str | None = None) -> list[dict[str, Any]]:
        """كلّ موظفي الحاسبة (سطر لكلّ موظف) — بصلاحية العرض."""
        self._require("view")
        return self._rows(f, group)

    def full_rows(self, action: str, f: LeaveCalcFilters, group: str | None = None) -> list[dict[str, Any]]:
        """الحاسبة كاملةً للمعاينة/الطباعة/PDF/Excel — بصلاحية العرض و``action``."""
        if action not in NO_EXPORT:
            raise ValueError(action)
        self._require("view")
        self._require(action)
        return self._rows(f, group)

    def departments(self) -> list[dict[str, Any]]:
        return self.repository.departments()

    def nationalities(self) -> list[dict[str, Any]]:
        return self.repository.nationalities()


__all__ = ["LeaveCalcService", "LeaveCalcFilters", "MethodSpec", "SPECS", "METHODS", "METHOD_MONTH", "METHOD_DAYS", "GROUPS",
           "GROUP_NONE", "GROUP_TEXT", "DUE_KEYS", "DUE_TEXT", "DUE_TODAY", "due_date", "default_filters", "earned_days",
           "compute", "totals_of", "groups_of", "group_label", "number_rows"]
