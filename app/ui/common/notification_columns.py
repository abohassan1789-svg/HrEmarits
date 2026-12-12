"""أعمدة تقارير الإشعارات (لكلّ تقرير من الأربعة عشر) — للشاشة والطباعة وPDF وExcel بـ``ColumnPrefs`` (اختيار المستخدم)."""

from __future__ import annotations

from app.services.notification_service import NotifyDef
from app.ui.common.report_columns import ReportColumn

SEQ = "seq"


def columns_for(d: NotifyDef) -> list[ReportColumn]:
    """م · الكود · صاحب الوثيقة · (القسم / السائق / السيارة) · رقمها · البداية · الانتهاء · المتبقّي · الحالة (+ إضافية مخفيّة)."""
    cols = [ReportColumn(SEQ, "م", "int"), ReportColumn("code", d.code_label or "الرقم", "int")]
    cols.append(ReportColumn("owner", d.owner_label, "text"))
    if d.sub_label:
        cols.append(ReportColumn("sub", d.sub_label, "text", screen=d.is_employees or d.key == "ntf_driving_license",
                                 print=d.is_employees or d.key == "ntf_driving_license"))
    if d.number_label:
        cols.append(ReportColumn("number", d.number_label, "text"))
    cols.append(ReportColumn("start_date", d.start_label, "date", screen=d.start_default, print=d.start_default))
    cols.append(ReportColumn("end_date", d.end_label, "date"))
    cols.append(ReportColumn("left", "المتبقّي (يوم)", "int"))
    cols.append(ReportColumn("state", "الحالة", "text"))
    if d.is_employees:                                          # حقول من ملف الموظف، مخفيّة افتراضيًّا
        cols += [ReportColumn("employee_no", "الرقم الوظيفي", "int", screen=False, print=False),
                 ReportColumn("nationality", "الجنسية", "text", screen=False, print=False),
                 ReportColumn("profession", "المهنة", "text", screen=False, print=False)]
    return cols


__all__ = ["columns_for", "SEQ"]
