"""أعمدة تقرير «الوقت الإضافي» — للشاشة والطباعة وPDF وExcel بـ``ColumnPrefs`` (اختيار المستخدم لكلّ تقرير)."""

from __future__ import annotations

from app.ui.common.report_columns import ReportColumn

SEQ = "seq"
# مفتاح العمود الذي يُخفى حين يكون التجميع به (فهو في سطر المجموعة)
DIMENSION_COLUMN = {"employee": "employee_name", "department": "department_name", "nationality": "nationality_name",
                    "month": "entry_date"}


def overtime_columns() -> list[ReportColumn]:
    """م · التاريخ · الموظف · القسم · الجنسية · النوع · أجر اليوم · الأيام · القيمة · ملاحظات (+ الكود والرقم الوظيفي ورقم القيد مخفيّة)."""
    return [ReportColumn(SEQ, "م", "int"), ReportColumn("entry_date", "التاريخ", "date"),
            ReportColumn("employee_name", "الموظف", "text"), ReportColumn("department_name", "القسم", "text"),
            ReportColumn("nationality_name", "الجنسية", "text"), ReportColumn("overtime_type", "النوع", "text"),
            ReportColumn("day_wage", "أجر اليوم", "money"), ReportColumn("days", "عدد الأيام", "qty"),
            ReportColumn("amount", "القيمة", "money"), ReportColumn("notes", "ملاحظات", "text"),
            ReportColumn("employee_id", "الكود", "int", screen=False, print=False),
            ReportColumn("employee_no", "الرقم الوظيفي", "int", screen=False, print=False),
            ReportColumn("entry_no", "رقم القيد", "int", screen=False, print=False)]


def visible(columns: list[ReportColumn], group: str | None) -> list[ReportColumn]:
    """الأعمدة بعد إخفاء عمود بُعد التجميع (يظهر اسمه في سطر المجموعة)."""
    hide = DIMENSION_COLUMN.get(group or "")
    return [c for c in columns if c.key != hide]


__all__ = ["overtime_columns", "visible", "SEQ", "DIMENSION_COLUMN"]
