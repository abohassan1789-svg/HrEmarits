"""تصدير التقارير إلى Excel — الشكل المعتمد (2026-12-02) لكلّ التقارير:

**ورقة «التقرير»:** العنوان (مدمج) · سطر الفلاتر · سطر الكروت (اسم وقيمة) · «طُبع بواسطة» · رأس الجدول الأخضر ثم السطور
(**أرقام وتواريخ حقيقية** لا نصوصًا، بتنسيق الفواصل والمنزلتين) · صفّ الإجمالي بصيغة ``SUBTOTAL`` فيتغيّر مع التصفية؛
والصفّ الأوّل للجدول مثبَّت، وأزرار التصفية (AutoFilter) على كلّ عمود، والورقة من اليمين لليسار، وعرض الأعمدة تلقائي.
**وبعدها أوراق ملخّص** (بالمشروع والصنف والمورد…): الاسم · عدد الفواتير · عدد السطور · الإجمالي · النسبة.
الأعمدة = ما اختاره المستخدم في «الطباعة / PDF / Excel».
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.ui.common.report_columns import ReportColumn

GREEN, GREEN_DARK, TINT = "137A38", "0F6B30", "F0FDF4"
NUMBER_FORMATS = {"money": "#,##0.00", "int": "#,##0", "qty": "#,##0.##", "date": "dd/mm/yyyy"}   # qty: كمية عشرية


@dataclass
class SummarySheet:
    """ورقة ملخّص: صفوفها ``(الاسم، عدد الفواتير، عدد السطور، الإجمالي)``."""

    title: str                       # عنوان الورقة (≤ 31 حرفًا)
    first_column: str                # «المشروع» / «الصنف» / «المورد»
    rows: list[tuple[str, int, int, float]] = field(default_factory=list)
    # عنوانا عمودي العدد (افتراضيًّا للفواتير؛ ولتقارير العقارات مثلًا «عدد العقود» و«عدد الشيكات»)
    count_titles: tuple[str, str] = ("عدد الفواتير", "عدد السطور")


def _safe_title(text: str) -> str:
    for ch in '[]:*?/\\':
        text = text.replace(ch, " ")
    return text[:31] or "Sheet"


def write_report_workbook(path: Path, title: str, filter_text: str, cards: Sequence[tuple[str, Any]],
                          columns: Sequence[ReportColumn], rows: Sequence[dict], user: str,
                          printed_at: dt.datetime | None = None, total_key: str | None = "total",
                          total_label: str = "الإجمالي", summaries: Sequence[SummarySheet] = (),
                          extra_total_keys: Sequence[str] = (),
                          sheet_title: str = "التقرير",
                          total_values: Mapping[str, Any] | None = None) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    printed_at = printed_at or dt.datetime.now()
    wb = Workbook()
    ws = wb.active
    ws.title = _safe_title(sheet_title)
    ws.sheet_view.rightToLeft = True
    n = max(len(columns), 4, 2 * len(cards) - 1)           # ولكلّ كرت عمودان (اسمه وقيمته)
    head_fill = PatternFill("solid", fgColor=GREEN)
    tint_fill = PatternFill("solid", fgColor=TINT)
    thin = Side(style="thin", color="D4D4D4")
    boxed = Border(left=thin, right=thin, top=thin, bottom=thin)

    # 1) العنوان والفلاتر
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
    ws.cell(1, 1, title).font = Font(bold=True, size=18, color=GREEN_DARK)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    ws.row_dimensions[1].height = 28
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n)
    ws.cell(2, 1, filter_text).alignment = Alignment(horizontal="center")
    # 2) الكروت: اسم (بخلفية) ثم قيمته
    col = 1
    for name, value in cards:
        if col + 1 > n + 1:
            break
        label = ws.cell(3, col, name)
        label.font, label.fill, label.border = Font(bold=True), tint_fill, boxed
        label.alignment = Alignment(horizontal="center")
        cell = ws.cell(3, col + 1, value)
        cell.font, cell.border = Font(bold=True, color=GREEN_DARK), boxed
        cell.alignment = Alignment(horizontal="center")
        if isinstance(value, float):
            cell.number_format = NUMBER_FORMATS["money"]
        elif isinstance(value, int):
            cell.number_format = NUMBER_FORMATS["int"]
        col += 2
    ws.merge_cells(start_row=4, start_column=1, end_row=4, end_column=n)
    ws.cell(4, 1, f"طُبع بواسطة: {user} — {printed_at:%d/%m/%Y %H:%M}").alignment = Alignment(horizontal="center")

    # 3) الجدول
    header_row = 6
    for i, c in enumerate(columns, start=1):
        cell = ws.cell(header_row, i, c.title)
        cell.font, cell.fill, cell.border = Font(bold=True, color="FFFFFF"), head_fill, boxed
        cell.alignment = Alignment(horizontal="center")
    widths = [len(c.title) for c in columns]
    for r, row in enumerate(rows, start=header_row + 1):
        for i, c in enumerate(columns, start=1):
            value = row.get(c.key)
            if c.kind == "date" and isinstance(value, dt.datetime):
                value = value.date()
            if c.kind in ("money", "int", "qty") and value is not None:
                value = int(value) if c.kind == "int" else round(float(value), 2)
            if value is None:
                value = ""
            cell = ws.cell(r, i, value)
            cell.border = boxed
            if c.kind in NUMBER_FORMATS:
                cell.number_format = NUMBER_FORMATS[c.kind]
                cell.alignment = Alignment(horizontal="center")
            shown = ("00/00/0000" if c.kind == "date" else
                     (f"{value:,.2f}" if c.kind == "money" and value != "" else str(value)))
            widths[i - 1] = max(widths[i - 1], len(shown))
    last = header_row + len(rows)
    if len(rows) > 0:
        ws.auto_filter.ref = f"A{header_row}:{get_column_letter(len(columns))}{last}"
    ws.freeze_panes = ws.cell(header_row + 1, 1)
    # 4) صفّ الإجمالي بصيغة SUBTOTAL (109 = مجموع يتجاهل الصفوف المصفّاة)
    keys = [c.key for c in columns]
    total_values = {k: v for k, v in (total_values or {}).items() if k in keys}   # قيم ثابتة (كآخر رصيد تراكمي)
    if (total_key and total_key in keys) or any(k in keys for k in extra_total_keys) or total_values:
        total_row = last + 1
        t_col = keys.index(total_key) + 1 if total_key in keys else None
        for i in range(1, len(columns) + 1):
            cell = ws.cell(total_row, i)
            cell.fill, cell.font, cell.border = tint_fill, Font(bold=True, color=GREEN_DARK), Border(
                left=thin, right=thin, top=Side(style="medium", color=GREEN), bottom=thin)
        ws.cell(total_row, 1, total_label)
        for key in ([total_key] if t_col else []) + [k for k in extra_total_keys if k in keys]:
            col = keys.index(key) + 1
            letter = get_column_letter(col)
            total_cell = ws.cell(total_row, col,
                                 f"=SUBTOTAL(109,{letter}{header_row + 1}:{letter}{max(last, header_row + 1)})")
            total_cell.number_format = NUMBER_FORMATS["money"]
            total_cell.alignment = Alignment(horizontal="center")
        for key, value in total_values.items():
            fixed = ws.cell(total_row, keys.index(key) + 1, round(float(value or 0), 2))
            fixed.number_format = NUMBER_FORMATS["money"]
            fixed.alignment = Alignment(horizontal="center")
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = min(max(11, w + 3), 46)

    # 5) أوراق الملخّص
    for s in summaries:
        sw = wb.create_sheet(_safe_title(s.title))
        sw.sheet_view.rightToLeft = True
        sw.merge_cells("A1:E1")
        sw.cell(1, 1, f"{title} — {s.title}").font = Font(bold=True, size=16, color=GREEN_DARK)
        sw.cell(1, 1).alignment = Alignment(horizontal="center")
        sw.row_dimensions[1].height = 26
        sw.merge_cells("A2:E2")
        sw.cell(2, 1, filter_text).alignment = Alignment(horizontal="center")
        for i, text in enumerate((s.first_column, *s.count_titles, "الإجمالي", "النسبة"), start=1):
            cell = sw.cell(3, i, text)
            cell.font, cell.fill, cell.border = Font(bold=True, color="FFFFFF"), head_fill, boxed
            cell.alignment = Alignment(horizontal="center")
        total = sum(r[3] for r in s.rows) or 0
        for r, (name, invoices, lines, amount) in enumerate(s.rows, start=4):
            values = (name, invoices, lines, round(amount, 2), (amount / total) if total else 0)
            for i, v in enumerate(values, start=1):
                cell = sw.cell(r, i, v)
                cell.border = boxed
                if i in (2, 3):
                    cell.number_format, cell.alignment = NUMBER_FORMATS["int"], Alignment(horizontal="center")
                elif i == 4:
                    cell.number_format, cell.alignment = NUMBER_FORMATS["money"], Alignment(horizontal="center")
                elif i == 5:
                    cell.number_format, cell.alignment = "0.0%", Alignment(horizontal="center")
        end = 3 + len(s.rows)
        trow = end + 1
        for i in range(1, 6):
            cell = sw.cell(trow, i)
            cell.fill, cell.font = tint_fill, Font(bold=True, color=GREEN_DARK)
            cell.border = Border(left=thin, right=thin, top=Side(style="medium", color=GREEN), bottom=thin)
            cell.alignment = Alignment(horizontal="center")
        sw.cell(trow, 1, total_label)
        for i, letter in ((2, "B"), (3, "C"), (4, "D")):
            c = sw.cell(trow, i, f"=SUM({letter}4:{letter}{max(end, 4)})")
            c.number_format = NUMBER_FORMATS["money" if i == 4 else "int"]
        sw.freeze_panes = "A4"
        for i, w in enumerate((38, 14, 14, 18, 10), start=1):
            sw.column_dimensions[get_column_letter(i)].width = w
    wb.save(path)


__all__ = ["NUMBER_FORMATS", "SummarySheet", "write_report_workbook"]
