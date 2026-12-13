"""أعمدة وكروت «حاسبتي الأجازات» (القرار 36) — للشاشة والطباعة وPDF وExcel بـ``ColumnPrefs`` (اختيار المستخدم يؤثّر في
الشاشة والطباعة كلٍّ باختياره).

الظاهر افتراضيًّا (11 عمودًا) = أعمدة تقرير الأكسس + م · الكود · القسم · المدّة:
م · الكود · الموظف · القسم · تاريخ التعيين · الأشهر (أو الأيام) · إجمالي الرصيد · إجمالي الإضافي · أجازة برصيد ·
الرصيد المستحق · أجازة بدون رصيد؛ واختياريًّا من «⚙ الأعمدة»: الجنسية · الرقم الوظيفي. و«تاريخ الاستحقاق» (كان يتكرّر في كلّ
سطر في الأكسس) فوق في الكروت والطباعة.
"""

from __future__ import annotations

from typing import Any

from app.services.leave_calc_service import MethodSpec
from app.ui.common.movement_report_columns import BLUE, GREEN, PURPLE, RED, Card
from app.ui.common.report_columns import ReportColumn

SEQ = "seq"
BALANCE = "balance"
NAVY = ("#1E3A8A", "#F5F8FF")
DIMENSION_COLUMN = {"department": "department_name", "nationality": "nationality_name"}
DAY_KEYS = ("earned", "overtime_days", "paid_days", BALANCE, "unpaid_days")
SPEC_DECIMAL_KEYS = ("earned", BALANCE)                 # بمنازل الحاسبة (بالأيام: كسران عشريّان)


def days_text(value: Any, decimals: int = 0) -> str:
    """أيام: «—» للفارغ · بمنازل ثابتة (``decimals``) أو بلا كسور لازمة (135 · 105.5 · 17.25)."""
    if value is None:
        return "—"
    x = round(float(value), 2)
    if decimals:
        return f"{x:,.{decimals}f}"
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}"
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def cell_text(key: str, value: Any, spec: MethodSpec) -> str:
    return days_text(value, spec.decimals if key in SPEC_DECIMAL_KEYS else 0)


def leave_calc_columns(spec: MethodSpec) -> list[ReportColumn]:
    hidden = {"screen": False, "print": False}
    return [ReportColumn(SEQ, "م", "int"), ReportColumn("employee_id", "الكود", "int"),
            ReportColumn("employee_name", "الموظف", "text"), ReportColumn("department_name", "القسم", "text"),
            ReportColumn("nationality_name", "الجنسية", "text", **hidden),
            ReportColumn("employee_no", "الرقم الوظيفي", "int", **hidden),
            ReportColumn("hire_date", "تاريخ التعيين", "date"),
            ReportColumn(spec.period_key, spec.period_title, "int"),
            ReportColumn("earned", "إجمالي الرصيد", "qty"), ReportColumn("overtime_days", "إجمالي الإضافي", "qty"),
            ReportColumn("paid_days", "أجازة برصيد", "qty"), ReportColumn(BALANCE, "الرصيد المستحق", "qty"),
            ReportColumn("unpaid_days", "أجازة بدون رصيد", "qty")]


def visible(columns: list[ReportColumn], group: str | None) -> list[ReportColumn]:
    """الأعمدة بعد إخفاء عمود بُعد التجميع (اسمه في سطر المجموعة)."""
    hide = DIMENSION_COLUMN.get(group or "")
    return [c for c in columns if c.key != hide]


def cards_for(spec: MethodSpec) -> tuple[Card, ...]:
    d = spec.decimals

    def employees_sub(t: dict) -> str:
        parts = []
        if t["inactive"]:
            parts.append(f"منهم {t['inactive']} غير نشط")
        if t["no_hire"]:
            parts.append(f"{t['no_hire']} بلا تاريخ تعيين")
        return " · ".join(parts) or "في الحاسبة"

    return (
        Card("employees", "الموظفون", "👥", PURPLE, lambda t: str(t["employees"]), employees_sub, lambda t: t["employees"]),
        Card("earned", "إجمالي الرصيد المكتسب", "📅", GREEN, lambda t: days_text(t["earned"], d),
             lambda _t: spec.earned_text, lambda t: t["earned"]),
        Card("overtime_days", "الإضافي «للرصيد»", "➕", BLUE, lambda t: days_text(t["overtime_days"]),
             lambda _t: "أيام إضافي «إضافة للرصيد»", lambda t: t["overtime_days"]),
        Card("paid_days", "أجازات برصيد", "➖", RED, lambda t: days_text(t["paid_days"]),
             lambda t: f"«راتب مقدم» · وبدون رصيد {days_text(t['unpaid_days'])} يومًا (لا تُخصم)", lambda t: t["paid_days"]),
        Card(BALANCE, "الرصيد المستحق", "⚖", NAVY, lambda t: days_text(t[BALANCE], d),
             lambda t: f"يومًا — منهم {t['negative']} بالسالب" if t["negative"] else "يومًا", lambda t: t[BALANCE]),
    )


def group_tail(t: dict | None, spec: MethodSpec) -> str:
    """«— 9 موظف · الإضافي … · أجازات برصيد … · الرصيد المستحق … يومًا» لسطر المجموعة."""
    if not t:
        return ""
    return (f" — {t['employees']} موظف · الإضافي {days_text(t['overtime_days'])} · أجازات برصيد {days_text(t['paid_days'])}"
            f" · الرصيد المستحق {days_text(t[BALANCE], spec.decimals)} يومًا")


def formula_text(spec: MethodSpec) -> str:
    return (f"الرصيد المستحق = إجمالي الرصيد ({spec.earned_text}) + الإضافي «للرصيد» − أجازة برصيد «راتب مقدم» · "
            "«أجازة بدون رصيد» للعلم ولا تُخصم · الحركات حتى تاريخ الاستحقاق")


__all__ = ["leave_calc_columns", "visible", "cards_for", "group_tail", "formula_text", "days_text", "cell_text", "SEQ",
           "BALANCE", "DAY_KEYS", "DIMENSION_COLUMN"]
