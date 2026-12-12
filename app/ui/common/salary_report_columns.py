"""أعمدة وكروت «تقرير الرواتب» (القرار 35) — للشاشة والطباعة وPDF وExcel بـ``ColumnPrefs`` (اختيار المستخدم).

الظاهر افتراضيًّا (12 عمودًا) = أعمدة تقرير الأكسس ``reteb2`` + الكود والقسم:
م · الكود · الموظف · القسم ‖ الراتب · الإضافي · المكافآت ‖ الغيابات · الخصومات · السلف · الأجازات ‖ صافي الراتب؛
واختياريًّا من «⚙ الأعمدة»: الأساسي · السكن · المواصلات · أخرى · إجمالي الاستحقاقات · إجمالي الاستقطاعات · الجنسية · الرقم الوظيفي.

ولكلّ عمود مبلغ **مجموعته** في الرأس (النموذج 2): «الاستحقاقات» (أخضر) · «الاستقطاعات» (أحمر) · الصافي (كحلي).
"""

from __future__ import annotations

from app.services.salary_report_service import month_label
from app.ui.common.movement_report_columns import BLUE, GREEN, PURPLE, RED, Card
from app.ui.common.overtime_report_print import money
from app.ui.common.report_columns import ReportColumn

SEQ = "seq"
NET = "net_salary"
EARN, DED = "earn", "ded"
BAND_TITLE = {EARN: "الاستحقاقات", DED: "الاستقطاعات"}
# ألوان الرأس: (المجموعة، الأعمدة تحتها) — نفس ألوان المعرض
BAND_COLOR = {EARN: ("#0F6B30", "#2E8B57"), DED: ("#9F1239", "#BE3A4C")}
NET_COLOR = "#1E3A8A"
HEAD_COLOR = "#137A38"
NAVY = ("#1E3A8A", "#F5F8FF")
DIMENSION_COLUMN = {"department": "department_name", "nationality": "nationality_name"}


def salary_columns() -> list[ReportColumn]:
    hidden = {"screen": False, "print": False}
    return [ReportColumn(SEQ, "م", "int"), ReportColumn("employee_id", "الكود", "int"),
            ReportColumn("employee_name", "الموظف", "text"), ReportColumn("department_name", "القسم", "text"),
            ReportColumn("nationality_name", "الجنسية", "text", **hidden),
            ReportColumn("employee_no", "الرقم الوظيفي", "int", **hidden),
            ReportColumn("basic_salary", "الأساسي", "money", **hidden),
            ReportColumn("housing_allowance", "السكن", "money", **hidden),
            ReportColumn("transport_allowance", "المواصلات", "money", **hidden),
            ReportColumn("other_allowance", "أخرى", "money", **hidden),
            ReportColumn("salary", "الراتب", "money"), ReportColumn("overtime", "الإضافي", "money"),
            ReportColumn("bonuses", "المكافآت", "money"),
            ReportColumn("earnings_total", "إجمالي الاستحقاقات", "money", **hidden),
            ReportColumn("absences", "الغيابات", "money"), ReportColumn("deductions", "الخصومات", "money"),
            ReportColumn("advances", "السلف", "money"), ReportColumn("leaves", "الأجازات", "money"),
            ReportColumn("deductions_total", "إجمالي الاستقطاعات", "money", **hidden),
            ReportColumn(NET, "صافي الراتب", "money")]


BANDS: dict[str, str] = {**{k: EARN for k in ("basic_salary", "housing_allowance", "transport_allowance", "other_allowance",
                                               "salary", "overtime", "bonuses", "earnings_total")},
                         **{k: DED for k in ("absences", "deductions", "advances", "leaves", "deductions_total")}}
SUBTOTALS = ("earnings_total", "deductions_total")       # عمودا الإجمالي الفرعي (بخلفية فاتحة)


def band_of(key: str) -> str | None:
    return BANDS.get(key)


def visible(columns: list[ReportColumn], group: str | None) -> list[ReportColumn]:
    """الأعمدة بعد إخفاء عمود بُعد التجميع (اسمه في سطر المجموعة)."""
    hide = DIMENSION_COLUMN.get(group or "")
    return [c for c in columns if c.key != hide]


def band_runs(keys: list[str]) -> list[tuple[str | None, int, int]]:
    """تتابعات الأعمدة حسب المجموعة: (المجموعة أو None، أوّل فهرس، العدد) — لرسم رأس «الاستحقاقات | الاستقطاعات»."""
    runs: list[tuple[str | None, int, int]] = []
    for i, key in enumerate(keys):
        band = band_of(key)
        if runs and runs[-1][0] == band and band is not None:
            b, start, count = runs[-1]
            runs[-1] = (b, start, count + 1)
        else:
            runs.append((band, i, 1))
    return runs


def _plus(t: dict) -> float:
    return t["overtime"] + t["bonuses"]


CARDS: tuple[Card, ...] = (
    Card("employees", "الموظفون", "👥", PURPLE, lambda t: str(t["employees"]),
         lambda t: f"منهم {t['inactive']} غير نشط عليه حركة" if t["inactive"] else "في الكشف", lambda t: t["employees"]),
    Card("salary", "إجمالي الرواتب", "💼", GREEN, lambda t: money(t["salary"]), lambda _t: "أساسي + سكن + مواصلات + أخرى",
         lambda t: t["salary"]),
    Card("additions", "الإضافات", "➕", BLUE, lambda t: money(_plus(t)),
         lambda t: f"إضافي {money(t['overtime'])} · مكافآت {money(t['bonuses'])}", _plus),
    Card("deductions_total", "الاستقطاعات", "➖", RED, lambda t: money(t["deductions_total"]),
         lambda t: (f"غياب {money(t['absences'])} · خصم {money(t['deductions'])} · سلف {money(t['advances'])} · "
                    f"أجازات {money(t['leaves'])}"), lambda t: t["deductions_total"]),
    Card("net_salary", "صافي الرواتب", "💰", NAVY, lambda t: money(t["net_salary"]), lambda _t: "درهم — المطلوب صرفه",
         lambda t: t["net_salary"]),
)


def group_tail(t: dict | None) -> str:
    """«— 9 موظف · الرواتب … · الاستقطاعات … · الصافي … درهم» لسطر المجموعة."""
    if not t:
        return ""
    return (f" — {t['employees']} موظف · الرواتب {money(t['salary'])} · الاستقطاعات {money(t['deductions_total'])}"
            f" · الصافي {money(t['net_salary'])} درهم")


def month_title(month) -> str:  # noqa: ANN001
    return f"شهر {month_label(month)}"


__all__ = ["salary_columns", "visible", "band_of", "band_runs", "BANDS", "BAND_TITLE", "BAND_COLOR", "NET_COLOR", "HEAD_COLOR",
           "CARDS", "SEQ", "NET", "SUBTOTALS", "DIMENSION_COLUMN", "group_tail", "month_title"]
