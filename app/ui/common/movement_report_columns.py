"""أعمدة وكروت تقارير الحركات الخمسة (القرار 34) — للشاشة والطباعة وPDF وExcel بـ``ColumnPrefs`` (اختيار المستخدم لكلّ تقرير).

الأعمدة الظاهرة افتراضيًّا = أعمدة تقرير الأكسس + «م» والقسم والجنسية (كتقرير الإضافي)، والباقي اختياريّ من «⚙ الأعمدة».
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.services.movement_report_service import ABSENCES, ADVANCES, BONUSES, DEDUCTIONS, LEAVES, ReportSpec
from app.ui.common.overtime_report_columns import DIMENSION_COLUMN, SEQ, visible
from app.ui.common.overtime_report_print import money, num
from app.ui.common.report_columns import ReportColumn

# (أيقونة، حافّة/رقم، خلفية) — ألوان كروت الإضافي
BLUE, PURPLE, ORANGE, TEAL, GREEN, RED = (("#2563EB", "#F5F9FF"), ("#7C3AED", "#FAF7FF"), ("#EA580C", "#FFF8F3"),
                                         ("#0F766E", "#F2FBF9"), ("#16A34A", "#F3FCF6"), ("#DC2626", "#FEF5F5"))


@dataclass(frozen=True)
class Card:
    """كرت ملوّن: العنوان والأيقونة واللون، والقيمة والسطر الصغير من إجماليات التقرير."""

    key: str
    title: str
    icon: str
    color: tuple[str, str]
    value: Callable[[dict[str, Any]], str]
    sub: Callable[[dict[str, Any]], str]
    raw: Callable[[dict[str, Any]], Any] | None = None     # القيمة الرقمية لورقة Excel (وإلا نصّ الكرت)

    def excel(self, t: dict[str, Any]) -> Any:
        return self.raw(t) if self.raw else self.value(t)


@dataclass(frozen=True)
class UiSpec:
    report: ReportSpec
    icon: str
    header_sub: str
    columns: Callable[[], list[ReportColumn]]
    cards: tuple[Card, ...]
    entry_word: str = "حركة"                 # «3 حركة» في سطر المجموعة والإجمالي
    landscape: bool = False                  # A4 بالعرض في الطباعة
    colored: tuple[str, ...] = ()            # أعمدة نصّها ملوّن غامق (النوع / التذكرة)

    @property
    def title(self) -> str:
        return self.report.title


def _base(*middle: ReportColumn, code: bool = True) -> list[ReportColumn]:
    """م · التاريخ · [الكود] · الموظف · القسم · الجنسية · … · ملاحظات (+ الرقم الوظيفي ورقم القيد مخفيّان)."""
    return [ReportColumn(SEQ, "م", "int"), ReportColumn("entry_date", "التاريخ", "date"),
            ReportColumn("employee_id", "الكود", "int", screen=code, print=code),
            ReportColumn("employee_name", "الموظف", "text"), ReportColumn("department_name", "القسم", "text"),
            ReportColumn("nationality_name", "الجنسية", "text"), *middle, ReportColumn("notes", "ملاحظات", "text"),
            ReportColumn("employee_no", "الرقم الوظيفي", "int", screen=False, print=False),
            ReportColumn("entry_no", "رقم القيد", "int", screen=False, print=False)]


def absences_columns() -> list[ReportColumn]:
    return _base(ReportColumn("daily_wage", "الأجر اليومي", "money"), ReportColumn("days", "عدد الأيام", "qty"),
                 ReportColumn("amount", "المبلغ", "money"))


def amount_columns() -> list[ReportColumn]:
    """الخصومات والمكافآت: التاريخ · الكود · الاسم · المبلغ · ملاحظات (كالأكسس) + م والقسم والجنسية."""
    return _base(ReportColumn("amount", "المبلغ", "money"))


def advances_columns() -> list[ReportColumn]:
    """«مبلغ السلفة» وحده افتراضيًّا (قرار شاشة السلف)؛ و«أخرى» و«إجمالي السلفة» اختياريّان."""
    return _base(ReportColumn("amount", "مبلغ السلفة", "money"),
                 ReportColumn("other_amount", "أخرى", "money", screen=False, print=False),
                 ReportColumn("total_amount", "إجمالي السلفة", "money", screen=False, print=False))


def leaves_columns() -> list[ReportColumn]:
    """أعمدة الأكسس ``Repagaza`` (التاريخ · الاسم · التعيين · النوع · من · إلى · الأيام · الرصيد · المتبقّي · التذكرة)؛
    والكود والقسم والجنسية وقيمة الأجازة و«راتب مقدم / بدون» والملاحظات اختيارية."""
    hidden = {"screen": False, "print": False}
    return [ReportColumn(SEQ, "م", "int"), ReportColumn("entry_date", "التاريخ", "date"),
            ReportColumn("employee_id", "الكود", "int", **hidden), ReportColumn("employee_name", "الموظف", "text"),
            ReportColumn("department_name", "القسم", "text", **hidden),
            ReportColumn("nationality_name", "الجنسية", "text", **hidden),
            ReportColumn("hire_date", "تاريخ التعيين", "date"), ReportColumn("leave_type_name", "نوع الأجازة", "text"),
            ReportColumn("start_date", "من", "date"), ReportColumn("end_date", "إلى", "date"),
            ReportColumn("days", "عدد الأيام", "qty"), ReportColumn("balance_before", "الرصيد", "qty"),
            ReportColumn("balance_after", "المتبقّي", "qty"), ReportColumn("ticket_status", "التذكرة", "text"),
            ReportColumn("advance_text", "راتب مقدم / بدون", "text", **hidden),
            ReportColumn("deduction_amount", "قيمة الأجازة", "money", **hidden),
            ReportColumn("notes", "ملاحظات", "text", **hidden),
            ReportColumn("employee_no", "الرقم الوظيفي", "int", **hidden),
            ReportColumn("entry_no", "رقم القيد", "int", **hidden)]


def _entries(word: str) -> Card:
    return Card("entries", "عدد الحركات", "🧮", BLUE, lambda t: str(t["entries"]), lambda _t: word, lambda t: t["entries"])


EMPLOYEES = Card("employees", "الموظفون", "👥", PURPLE, lambda t: str(t["employees"]), lambda _t: "موظفًا",
                 lambda t: t["employees"])


def _average(t: dict[str, Any]) -> str:
    return money(t["amount"] / t["entries"]) if t["entries"] else money(0)


def _top(title: str, kind: str = "money") -> Card:
    show = money if kind == "money" else num
    return Card("top", title, "🏅", TEAL, lambda t: show(t["top_value"]) if t["top_name"] else "—",
                lambda t: t["top_name"] or "لا يوجد",
                lambda t: f"{t['top_name']} ({show(t['top_value'])})" if t["top_name"] else "—")


def _amount_cards(word: str, total_title: str, top_title: str, color: tuple[str, str]) -> tuple[Card, ...]:
    return (_entries(word), EMPLOYEES,
            Card("amount", total_title, "💰", color, lambda t: money(t["amount"]), lambda _t: "درهم", lambda t: t["amount"]),
            Card("average", "متوسّط الحركة", "📊", ORANGE, _average, lambda _t: "درهم للحركة",
                 lambda t: round(t["amount"] / t["entries"], 2) if t["entries"] else 0.0),
            _top(top_title))


UI_SPECS: dict[str, UiSpec] = {
    ABSENCES.target: UiSpec(
        ABSENCES, "🚫", "حركات الغياب بالأيام والمبلغ — مع تجميع بالموظف والقسم والجنسية والشهر", absences_columns,
        (_entries("حركة غياب"), EMPLOYEES,
         Card("days", "إجمالي الأيام", "📅", ORANGE, lambda t: num(t["days"]), lambda _t: "يوم غياب", lambda t: t["days"]),
         Card("amount", "إجمالي المبلغ", "💰", RED, lambda t: money(t["amount"]), lambda _t: "درهم يُخصم",
              lambda t: t["amount"]),
         _top("الأكثر غيابًا", "qty"))),
    DEDUCTIONS.target: UiSpec(
        DEDUCTIONS, "➖", "حركات الخصم بالمبلغ — مع تجميع بالموظف والقسم والجنسية والشهر", amount_columns,
        _amount_cards("حركة خصم", "إجمالي الخصومات", "الأعلى خصمًا", RED)),
    BONUSES.target: UiSpec(
        BONUSES, "🎁", "حركات المكافآت بالمبلغ — مع تجميع بالموظف والقسم والجنسية والشهر", amount_columns,
        _amount_cards("حركة مكافأة", "إجمالي المكافآت", "الأعلى مكافأةً", GREEN)),
    ADVANCES.target: UiSpec(
        ADVANCES, "💵", "حركات السلف بالمبلغ — مع تجميع بالموظف والقسم والجنسية والشهر", advances_columns,
        _amount_cards("سلفة", "إجمالي السلف", "الأعلى سلفةً", GREEN)),
    LEAVES.target: UiSpec(
        LEAVES, "🏖", "الأجازات بالأيام والرصيد — مع تجميع بالموظف والقسم والجنسية والشهر", leaves_columns,
        (Card("entries", "عدد الأجازات", "🧮", BLUE, lambda t: str(t["entries"]), lambda _t: "أجازة", lambda t: t["entries"]),
         EMPLOYEES,
         Card("days", "إجمالي الأيام", "📅", ORANGE, lambda t: num(t["days"]), lambda _t: "يوم أجازة", lambda t: t["days"]),
         Card("advance", "أيام «راتب مقدم»", "🏦", TEAL, lambda t: num(t["advance_days"]),
              lambda t: f"و«بدون راتب مقدم» {num(t['days'] - t['advance_days'])} يوم", lambda t: t["advance_days"]),
         Card("tickets", "التذاكر", "🎫", GREEN, lambda t: str(t["tickets"]), lambda _t: "تم الحصول على تذكرة",
              lambda t: t["tickets"])),
        entry_word="أجازة", landscape=True, colored=("leave_type_name", "ticket_status")),
}


__all__ = ["UI_SPECS", "UiSpec", "Card", "visible", "DIMENSION_COLUMN", "SEQ", "absences_columns", "amount_columns",
           "advances_columns", "leaves_columns"]
