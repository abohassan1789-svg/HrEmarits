"""أعمدة وكروت «تقرير بيانات الموظفين» (القرار 37) — للشاشة والطباعة وPDF وExcel بـ``ColumnPrefs`` (اختيار المستخدم يؤثّر
في الشاشة والطباعة كلٍّ باختياره).

الظاهر افتراضيًّا (9 أعمدة) = أعمدة تقرير الأكسس ``data`` + م · الكود · القسم:
م · الكود · إسم الموظف · القسم · المهنة · الجنسية · تاريخ التعيين · نوع التعيين · حالة الموظف؛
واختياريًّا من «⚙ الأعمدة»: الرقم الوظيفي · مدة الخدمة · الهاتف · رقم الهوية/انتهاؤها · رقم الإقامة/انتهاؤها · رقم الجواز/
انتهاؤه · نهاية العقد. ولا راتب (قرار المستخدم).
"""

from __future__ import annotations

from typing import Any

from app.repositories.employee_data_repository import EMPTY
from app.services.employee_data_service import EXPIRY_KEYS
from app.ui.common.movement_report_columns import BLUE, GREEN, ORANGE, PURPLE, Card
from app.ui.common.overtime_report_print import fmt_date
from app.ui.common.report_columns import ReportColumn

SEQ = "seq"
NAVY = ("#1E3A8A", "#F5F8FF")
DIMENSION_COLUMN = {"department": "department_name", "profession": "profession_name", "nationality": "nationality_name",
                    "employment_type": "employment_type_name"}
NUMBER_KEYS = ("phone", "id_number", "residence_no", "passport_no")      # أرقام تُعرض من اليسار لليمين


def employee_data_columns() -> list[ReportColumn]:
    hidden = {"screen": False, "print": False}
    return [ReportColumn(SEQ, "م", "int"), ReportColumn("employee_id", "الكود", "int"),
            ReportColumn("employee_name", "إسم الموظف", "text"), ReportColumn("department_name", "القسم", "text"),
            ReportColumn("profession_name", "المهنة", "text"), ReportColumn("nationality_name", "الجنسية", "text"),
            ReportColumn("hire_date", "تاريخ التعيين", "date"),
            ReportColumn("employment_type_name", "نوع التعيين", "text"), ReportColumn("status_name", "حالة الموظف", "text"),
            ReportColumn("employee_no", "الرقم الوظيفي", "int", **hidden),
            ReportColumn("service_text", "مدة الخدمة", "text", **hidden),
            ReportColumn("phone", "الهاتف", "text", **hidden),
            ReportColumn("id_number", "رقم الهوية", "text", **hidden),
            ReportColumn("id_expiry_date", "انتهاء الهوية", "date", **hidden),
            ReportColumn("residence_no", "رقم الإقامة", "text", **hidden),
            ReportColumn("residence_expiry_date", "انتهاء الإقامة", "date", **hidden),
            ReportColumn("passport_no", "رقم الجواز", "text", **hidden),
            ReportColumn("passport_expiry_date", "انتهاء الجواز", "date", **hidden),
            ReportColumn("contract_end_date", "نهاية العقد", "date", **hidden)]


def visible(columns: list[ReportColumn], group: str | None) -> list[ReportColumn]:
    """الأعمدة بعد إخفاء عمود بُعد التجميع (اسمه في سطر المجموعة)."""
    hide = DIMENSION_COLUMN.get(group or "")
    return [c for c in columns if c.key != hide]


def cell_text(column: ReportColumn, value: Any) -> str:
    """نصّ الخلية: التاريخ dd/mm/yyyy، والفارغ «—»."""
    if value is None or value == "":
        return EMPTY
    if column.kind == "date":
        return fmt_date(value)
    return str(value)


def _top(t: dict, key: str) -> str:
    return t[key][0]


def _top_sub(t: dict, key: str, unit: str) -> str:
    name, n, distinct = t[key]
    return f"{n} موظف · {distinct} {unit}" if n else "لا بيانات"


def cards() -> tuple[Card, ...]:
    def employees_sub(t: dict) -> str:
        if not t["employees"]:
            return "لا يوجد موظفون بهذا الفلتر"
        if t["inactive"]:
            return f"منهم {t['active']} نشط و{t['inactive']} غير نشط/بلا حالة"
        return "كلّهم نشطون"

    return (
        Card("employees", "الموظفون", "👥", GREEN, lambda t: str(t["employees"]), employees_sub, lambda t: t["employees"]),
        Card("profession", "أكثر مهنة", "💼", BLUE, lambda t: _top(t, "profession_name"),
             lambda t: _top_sub(t, "profession_name", "مهنة")),
        Card("nationality", "أكثر جنسية", "🏳", PURPLE, lambda t: _top(t, "nationality_name"),
             lambda t: _top_sub(t, "nationality_name", "جنسيات")),
        Card("employment_type", "أكثر نوع تعيين", "📝", ORANGE, lambda t: _top(t, "employment_type_name"),
             lambda t: _top_sub(t, "employment_type_name", "أنواع")),
        Card("service", "متوسط مدة الخدمة", "⏳", NAVY, lambda t: f"{t['avg_service_years']:.1f} سنة",
             lambda _t: "من تاريخ التعيين حتى اليوم", lambda t: t["avg_service_years"]),
    )


def group_tail(t: dict | None) -> str:
    """«— 15 موظف · الهند 10 · أثيوبيا 3» لسطر المجموعة (أكثر جنسية، وفي تجميع الجنسية أكثر مهنة)."""
    if not t:
        return ""
    mix = " · ".join(f"{name} {n}" for name, n in t.get("mix", ()))
    return f" — {t['employees']} موظف" + (f"  ·  {mix}" if mix else "")


def note_text() -> str:
    return ("أعمدة تقرير الأكسس (الموظف · المهنة · الجنسية · تاريخ التعيين · الحالة · نوع التعيين) + م · الكود · القسم — "
            "والباقي من «⚙ الأعمدة» · التواريخ: الأحمر منتهي · البرتقالي خلال 60 يومًا")


__all__ = ["employee_data_columns", "visible", "cell_text", "cards", "group_tail", "note_text", "SEQ", "DIMENSION_COLUMN",
           "NUMBER_KEYS", "EXPIRY_KEYS"]
