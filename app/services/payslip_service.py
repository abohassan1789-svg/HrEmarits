"""خدمة شاشة «إيصال الراتب + كشف حساب موظف» (المرحلة 5، النموذج 1 من المعرض، القرار 28).

شاشة الأكسس ``FMO3amil`` «إيصال راتب»: لموظف في فترة «من – إلى» —

    الراتب = الأساسي (d1) + إجمالي البدلات (d2 = السكن + المواصلات) + أخرى (d3) + المكافآت (d4) + الإضافي (d5)
             − الغيابات (s1) − السلف (s2) − الخصومات (s3) − الأجازات (s4 = قيمة الأجازات «راتب مقدم»)

والحركات (d4…s4) مجموع الفترة **بتاريخ القيد** كالأكسس. وقرارات المستخدم (2026-12-12):

* **راتب لكلّ شهر في الفترة** (البديل «د»): الفترة تُقسَم على الشهور التي تمسّها، ولكلّ شهر **أساسيُّه من سجلّ الراتب**
  (``hr.basic_salary_on`` في أوّل الشهر، القرار 27)، و**البدلات و«أخرى» مرّة لكلّ شهر**. مثال: نوفمبر بـ 3,000
  وديسمبر بـ 7,000 والفترة 01/11 – 31/12 ← الأساسي 10,000. والفترة داخل شهر واحد = راتب واحد (كالأكسس).
* **الإضافي «إضافة للراتب» وحده** في الإيصال وكشف الحساب (الأكسس كان يجمع كلّ الإضافي في الإيصال و«للراتب» وحده
  في الكشف؛ و«إضافة للرصيد» أيامها لرصيد الأجازات).
* **لا مرفقات** في هذه الشاشة.

كشف الحساب = تقرير الأكسس ``HISSAPEMP`` (الحركات + الأساسي والبدلات وأخرى · إجمالي الاستحقاقات · إجمالي الراتب ·
الاستقطاعات · صافي الراتب). والعرض بصلاحية ``pay.payslip.view``، والطباعة ``print``، والتصدير ``export``.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.database.db import Database, get_db
from app.repositories.payslip_repository import PayslipRepository
from app.services.errors import BusinessError
from app.services.permission_service import PermissionService
from app.services.tafqit import amount_in_words

PERM = "pay.payslip"
MAX_MONTHS = 24                  # أطول فترة (شهرًا) — حماية من فترة مكتوبة خطأً
CURRENCY, SUB_CURRENCY = "درهم", "فلس"
MONTH_NAMES = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر",
               "نوفمبر", "ديسمبر")
DAY_NAMES = ("الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
EARNINGS = (("basic", "الراتب الأساسي"), ("allowances", "إجمالي البدلات"), ("other", "أخرى"),
            ("bonuses", "المكافآت"), ("overtime", "الإضافي"))
DEDUCTIONS = (("absences", "الغيابات"), ("advances", "السلف"), ("deductions", "الخصومات"), ("leaves", "الأجازات"))
LABELS = dict(EARNINGS + DEDUCTIONS)


def month_start(day: dt.date) -> dt.date:
    return day.replace(day=1)


def month_end(day: dt.date) -> dt.date:
    nxt = (day.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return nxt - dt.timedelta(days=1)


def period_months(start: dt.date, end: dt.date) -> list[dt.date]:
    """أوّل كلّ شهر تمسّه الفترة (من شهر «من» إلى شهر «إلى»)."""
    out, cur = [], month_start(start)
    while cur <= end:
        out.append(cur)
        cur = month_end(cur) + dt.timedelta(days=1)
    return out


def month_label(day: dt.date) -> str:
    return f"{MONTH_NAMES[day.month - 1]} {day.year}"


def day_name(day: dt.date) -> str:
    return DAY_NAMES[day.weekday()]


def months_text(count: int) -> str:
    """«شهر» · «شهران» · «3 أشهر» · «11 شهرًا»."""
    if count == 1:
        return "شهر"
    if count == 2:
        return "شهران"
    return f"{count} أشهر" if count <= 10 else f"{count} شهرًا"


def money_text(value: float) -> str:
    return f"{value:,.2f}"


@dataclass(frozen=True)
class SalaryMonth:
    """شهر من الفترة وراتبه الأساسي (من سجلّ الراتب)."""

    month: dt.date
    basic: float

    @property
    def label(self) -> str:
        return month_label(self.month)


@dataclass
class Payslip:
    """نتيجة الحساب: بيانات الموظف، والبنود التسعة (وعدد حركات كلّ بند)، والصافي، وحركات كشف الحساب."""

    employee: dict[str, Any]
    start: dt.date
    end: dt.date
    months: list[SalaryMonth]
    amounts: dict[str, float]
    counts: dict[str, int] = field(default_factory=dict)
    movements: list[dict[str, Any]] = field(default_factory=list)

    # ---- الإجماليات (معادلة الأكسس Text357، وتذييل HISSAPEMP) ----
    @property
    def earnings(self) -> float:
        return sum(self.amounts[k] for k, _ in EARNINGS)

    @property
    def deductions(self) -> float:
        return sum(self.amounts[k] for k, _ in DEDUCTIONS)

    @property
    def net(self) -> float:
        return round(self.earnings - self.deductions, 2)

    @property
    def fixed(self) -> float:
        """الراتب الأساسي + البدلات + أخرى (``t1`` في كشف الحساب)."""
        return self.amounts["basic"] + self.amounts["allowances"] + self.amounts["other"]

    @property
    def movement_earnings(self) -> float:
        """إجمالي الاستحقاقات (``t2`` = مجموع ``dr``)."""
        return sum(float(m["dr"] or 0) for m in self.movements)

    @property
    def movement_deductions(self) -> float:
        """الاستقطاعات (``z1`` = مجموع ``cr``)."""
        return sum(float(m["cr"] or 0) for m in self.movements)

    @property
    def gross(self) -> float:
        """إجمالي الراتب (``x1`` = t1 + t2)."""
        return self.fixed + self.movement_earnings

    @property
    def multi_month(self) -> bool:
        return len(self.months) > 1

    @property
    def salary_changes(self) -> bool:
        return len({m.basic for m in self.months}) > 1

    def words(self) -> str:
        if self.net < 0:
            return "سالب " + amount_in_words(round(-self.net, 2), CURRENCY, SUB_CURRENCY).strip()
        return amount_in_words(self.net, CURRENCY, SUB_CURRENCY).strip()

    def basic_note(self) -> str:
        """شرح الأساسي: «الساري في ديسمبر 2026» أو «نوفمبر 2026: 3,000.00 + ديسمبر 2026: 7,000.00»."""
        if not self.months:
            return ""
        if not self.multi_month:
            return f"الساري في {self.months[0].label} من «سجلّ الراتب»"
        parts = " + ".join(f"{m.label}: {money_text(m.basic)}" for m in self.months)
        return f"{months_text(len(self.months))} — {parts}"

    def summary_rows(self) -> list[tuple[str, float]]:
        """تذييل كشف الحساب كالأكسس."""
        return [("الراتب الأساسي + البدلات + أخرى", self.fixed), ("إجمالي الاستحقاقات", self.movement_earnings),
                ("إجمالي الراتب", self.gross), ("الاستقطاعات", self.movement_deductions),
                ("صافي الراتب", round(self.gross - self.movement_deductions, 2))]


class PayslipService:
    def __init__(self, db: Database | None = None, repository: PayslipRepository | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or PayslipRepository(self.db)

    @staticmethod
    def _require(action: str) -> None:
        PermissionService.require(f"{PERM}.{action}")

    def require_print(self) -> None:
        self._require("print")

    def require_export(self) -> None:
        self._require("export")

    @staticmethod
    def check_period(start: dt.date | None, end: dt.date | None) -> list[dt.date]:
        if start is None or end is None:
            raise BusinessError("اكتب الفترة: من تاريخ وإلى تاريخ.")
        if end < start:
            raise BusinessError("تاريخ «إلى» قبل تاريخ «من».")
        months = period_months(start, end)
        if len(months) > MAX_MONTHS:
            raise BusinessError(f"الفترة أطول من {MAX_MONTHS} شهرًا ({len(months)} شهرًا) — راجع التاريخين.")
        return months

    def employee(self, employee_id: int) -> dict[str, Any] | None:
        self._require("view")
        return self.repository.employee(employee_id)

    def compute(self, employee_id: int | None, start: dt.date | None, end: dt.date | None) -> Payslip:
        self._require("view")
        if employee_id is None:
            raise BusinessError("اختر الموظف.")
        months = self.check_period(start, end)
        employee = self.repository.employee(int(employee_id))
        if employee is None:
            raise BusinessError("الموظف غير موجود (ربّما حُذف).")
        basics = self.repository.basic_salaries(int(employee_id), months)
        salary_months = [SalaryMonth(m, b) for m, b in zip(months, basics)]
        n = len(months)
        allowances = float(employee["housing_allowance"]) + float(employee["transport_allowance"])
        sums = self.repository.sums(int(employee_id), start, end)
        amounts = {"basic": sum(basics), "allowances": allowances * n,
                   "other": float(employee["other_allowance"]) * n}
        counts: dict[str, int] = {}
        for key, _label in (*EARNINGS[3:], *DEDUCTIONS):
            amounts[key] = sums.get(key, {}).get("amount", 0.0)
            counts[key] = sums.get(key, {}).get("count", 0)
        moves = self.repository.movements(int(employee_id), start, end)
        for m in moves:
            m["day_name"] = day_name(m["entry_date"])
        return Payslip(employee, start, end, salary_months, amounts, counts, moves)


__all__ = ["DAY_NAMES", "DEDUCTIONS", "EARNINGS", "LABELS", "MAX_MONTHS", "MONTH_NAMES", "Payslip", "PayslipService",
           "SalaryMonth", "day_name", "month_end", "months_text", "month_label", "month_start", "money_text", "period_months"]
