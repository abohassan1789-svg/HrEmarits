"""طباعة التقارير — **التصميم 1 «الرسمي»** (اختيار المستخدم 2026-12-02) — قالب مشترك لكلّ التقارير:

* ورقة **A4 أفقية**، **بلا شعار**، والرأس فوق (الصفحة الأولى فقط): شريط أخضر بعنوان التقرير وعنوانه الفرعي وتاريخ الطباعة،
  وسطر الفلاتر المطبَّقة، والكروت، ثم الجدول (ورأسه يتكرّر في كلّ صفحة) وصفّ الإجمالي في آخره.
* **الجدول يُرسم مباشرةً** بـ``QPainter`` بحدوده والتفاف نصّه (:func:`layout_table`)، لا بـHTML: أسرع بكثير عند آلاف
  الصفوف (شكوى المستخدم 2026-12-02)؛ والرأس والكروت فقط بمستند ``QTextDocument`` صغير.
* **التذييل في كلّ صفحة:** «طُبع بواسطة: المستخدم — الوقت» · اسم البرنامج والتقرير · «صفحة n من N».
* المعاينة والطباعة وPDF من **المسار نفسه** (:func:`paint_pages`) فيتطابق الثلاثة.
* **«معاينة»** تفتح ملفّ PDF مباشرةً في قارئ PDF (:func:`preview_pdf`)، و**«PDF»** تسأل أين يُحفظ ثم **تفتح الملفّ** بعد الحفظ
  (:func:`save_pdf_dialog`) — قرار المستخدم 2026-12-02 لكلّ التقارير.
* التخطيط بإحداثيات 96 نقطة/بوصة (الورقة 1123×794) ثم يُكبَّر لدقّة الطابعة.
"""

from __future__ import annotations

import datetime as dt
import html
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPageLayout, QPageSize, QPainter, QPen, QTextDocument
from PySide6.QtPrintSupport import QPrinter

from app.ui.common.theme import FONT_FAMILY

PAGE_W, PAGE_H = 1123, 794           # A4 أفقي بإحداثيات 96 dpi
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = 32, 26, 44
GREEN, GREEN_DARK = "#137A38", "#0F6B30"
APP_NAME = "AH-CODE HR"


@dataclass
class PrintCard:
    title: str
    value: str
    sub: str = ""
    color: str = GREEN


@dataclass
class PrintColumn:
    title: str
    align: str = "center"            # right | center


@dataclass
class ReportDocument:
    """كلّ ما تحتاجه صفحة الطباعة: العنوان والفلاتر والكروت والأعمدة والسطور (نصوصًا جاهزة) وصفّ الإجمالي."""

    title: str
    subtitle: str = ""
    filter_text: str = ""
    cards: list[PrintCard] = field(default_factory=list)
    columns: list[PrintColumn] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    total_label: str = "الإجمالي"
    total_index: int | None = None   # رقم العمود الذي يحمل الإجمالي (None = بلا صفّ إجمالي)
    total_text: str = ""
    extra_totals: dict[int, str] = field(default_factory=dict)   # أعمدة إجمالي إضافية: رقم العمود ← نصّ الإجمالي
    # صفوف مميَّزة (التقارير المجمَّعة): رقم الصفّ ← "group" (سطر عنوان مجموعة يمتدّ على كلّ الأعمدة، ونصّه في العمود 0)
    # أو "subtotal" (إجمالي المجموعة: نصّه في العمود 0 ويمتدّ على ``subtotal_span`` عمودًا، والمبالغ تحت أعمدتها)
    row_styles: dict[int, str] = field(default_factory=dict)
    subtotal_span: int = 1
    user: str = ""
    printed_at: dt.datetime = field(default_factory=dt.datetime.now)

    @property
    def printed_text(self) -> str:
        return f"{self.printed_at:%d/%m/%Y} {self.printed_at:%I:%M} {'ص' if self.printed_at.hour < 12 else 'م'}"


def _esc(text: Any) -> str:
    return html.escape(str(text))


def _ltr(text: str) -> str:
    """الأرقام والتواريخ من اليسار لليمين داخل نصّ عربي."""
    return f"<span dir='ltr'>{_esc(text)}</span>"


GRID = "#9CA3AF"                      # لون حدود الجدول
CELL_PAD_X, CELL_PAD_Y = 5, 4         # هوامش الخليّة (بكسل 96 dpi)
BODY_PX, TOTAL_PX = 12, 13            # خطّ الجدول 9pt وصفّ الإجمالي 10pt
MIN_WRAP_WIDTH = 40


def _body_font(px: int = BODY_PX) -> QFont:
    font = QFont(FONT_FAMILY)
    font.setBold(True)
    font.setPixelSize(px)
    return font


def _counts_for_width(doc: ReportDocument, index: int, column: int) -> bool:
    """هل تدخل خليّة الصفّ في حساب عرض عمودها؟ سطر العنوان وخلايا نصّ الإجمالي الممتدّة لا تدخل."""
    style = doc.row_styles.get(index)
    return not (style == "group" or (style == "subtotal" and column < doc.subtotal_span))


def column_widths(doc: ReportDocument) -> list[float]:
    """عرض كلّ عمود بالبكسل (مجموعها عرض المحتوى): الأرقام والتواريخ بقدر محتواها (لا تلتفّ)، والنصّ الطويل يأخذ
    ما بقي بنسبة طول محتواه ويلتفّ داخل خليّته."""
    metrics = QFontMetricsF(_body_font())
    total_metrics = QFontMetricsF(_body_font(TOTAL_PX))
    content_w = PAGE_W - 2 * MARGIN_X
    needs: list[float] = []
    weights: list[float] = []
    for i, column in enumerate(doc.columns):
        header = metrics.horizontalAdvance(column.title) + 2 * CELL_PAD_X + 6
        texts = [row[i] for index, row in enumerate(doc.rows) if i < len(row) and _counts_for_width(doc, index, i)]
        longest = max(texts, key=len, default="")
        if column.align == "right":
            needs.append(header)                       # الحدّ الأدنى: العنوان لا يلتفّ
            weights.append(min(max(len(longest), len(column.title), 6), 40))
        else:
            total_text = doc.total_text if i == doc.total_index else doc.extra_totals.get(i, "")
            widest = max([metrics.horizontalAdvance(longest) + 2 * CELL_PAD_X + 6, header,
                          total_metrics.horizontalAdvance(total_text) + 2 * CELL_PAD_X + 6])   # صفّ الإجمالي بخطّ أكبر
            needs.append(widest)
            weights.append(0.0)
    fixed = sum(n for n, w in zip(needs, weights) if not w)
    flex = [i for i, w in enumerate(weights) if w]
    spare = content_w - fixed - sum(needs[i] for i in flex)
    widths = list(needs)
    if flex and spare > 0:
        total_w = sum(weights[i] for i in flex)
        for i in flex:
            widths[i] += spare * weights[i] / total_w
    total = sum(widths)
    if total > content_w:                              # أعمدة كثيرة: يُضغط الكلّ بالتناسب
        widths = [w * content_w / total for w in widths]
    elif not flex:                                     # لا عمود نصّي: يُوزَّع الفائض على الكلّ
        widths = [w * content_w / total for w in widths]
    return widths


def build_head_html(doc: ReportDocument) -> str:
    """رأس الصفحة الأولى (شريط العنوان وسطر الفلاتر والكروت) بمجموعة الوسوم التي يدعمها ``QTextDocument``.
    والجدول لا يُرسم بـ HTML (بطيء في التخطيط والرسم عند آلاف الصفوف) بل :func:`layout_table`."""
    head = (f"<table width='100%' cellspacing='0' cellpadding='9' style='background-color:{GREEN};'><tr>"
            f"<td align='left' valign='middle'><span style='font-size:9pt; color:#FFFFFF;'>تاريخ الطباعة: {_ltr(doc.printed_text)}</span></td>"
            f"<td align='right' valign='middle'><span style='font-size:21pt; font-weight:bold; color:#FFFFFF;'>{_esc(doc.title)}</span>"
            f"&nbsp;&nbsp;<span style='font-size:10pt; color:#E8F5EC;'>{_esc(doc.subtitle)}</span></td>"
            "</tr></table>")
    flt = f"<p style='font-size:9pt; color:#374151; margin-top:6px; margin-bottom:6px;'>{_esc(doc.filter_text)}</p>" \
        if doc.filter_text else "<p></p>"
    cards = ""
    if doc.cards:
        cells = "".join(
            f"<td width='{100 // len(doc.cards)}%' style='border:1px solid #D1D5DB; border-top:4px solid {c.color};' valign='top'>"
            f"<span style='font-size:8.5pt; color:#6B7280;'>{_esc(c.title)}</span><br>"
            f"<span style='font-size:15pt; font-weight:bold; color:{c.color};'>{_ltr_signed(c.value)}</span><br>"
            f"<span style='font-size:8pt; color:#6B7280;'>{_esc(c.sub)}</span></td>"
            for c in reversed(doc.cards))
        cards = f"<table width='100%' cellspacing='8' cellpadding='7'><tr>{cells}</tr></table><p></p>"
    return (f"<html dir='rtl'><body style=\"font-family:'{FONT_FAMILY}'; font-weight:bold;\">"
            f"{head}{flt}{cards}</body></html>")


def _ltr_signed(text: str) -> str:
    """مبلغ قد يكون سالبًا (المتبقّي): يُحاط بتضمين LRE فيبقى «-» في أوّل الرقم لا في آخره."""
    return f"<span dir='ltr'>\u202a{_esc(text)}\u202c</span>"


def make_head_document(doc: ReportDocument) -> QTextDocument:
    qdoc = QTextDocument()
    qdoc.setDocumentMargin(0)
    font = QFont(FONT_FAMILY)
    font.setBold(True)
    qdoc.setDefaultFont(font)
    qdoc.setUseDesignMetrics(True)
    option = qdoc.defaultTextOption()
    option.setTextDirection(Qt.RightToLeft)
    qdoc.setDefaultTextOption(option)
    qdoc.setHtml(build_head_html(doc))
    qdoc.setTextWidth(PAGE_W - 2 * MARGIN_X)
    return qdoc


@dataclass
class TableLayout:
    """تخطيط الجدول على الصفحات: أعمدته، وارتفاع كلّ صفّ، وصفوف كلّ صفحة، وهل صفّ الإجمالي في صفحتها."""

    widths: list[float]
    header_h: float
    total_h: float
    row_heights: list[float]
    pages: list[tuple[int, int]]            # لكلّ صفحة: (أوّل صفّ، آخر صفّ + 1)
    total_page: int | None                  # رقم صفحة صفّ الإجمالي (None = لا إجمالي)
    head_h: float                           # ارتفاع رأس الصفحة الأولى
    head_doc: QTextDocument


def _wrapped_height(metrics: QFontMetricsF, text: str, width: float) -> float:
    """ارتفاع النصّ بعد الالتفاف في ``width``: سطر واحد إن وسِع (الأغلب)، وإلّا بقياس الالتفاف الفعلي."""
    line = metrics.lineSpacing()
    if not text or metrics.horizontalAdvance(text) <= width:
        return line
    box = metrics.boundingRect(QRectF(0, 0, width, 100000), int(Qt.TextWordWrap), text)
    return max(line, box.height())


def _has_total(doc: ReportDocument) -> bool:
    return doc.total_index is not None or bool(doc.extra_totals)


def layout_table(doc: ReportDocument) -> TableLayout:
    """يحسب تخطيط الجدول (عرض الأعمدة، وارتفاع الصفوف بالالتفاف، وتوزيعها على الصفحات) دون أيّ رسم."""
    cached = getattr(doc, "_layout_cache", None)
    key = (id(doc.rows), len(doc.rows), tuple(c.title for c in doc.columns), doc.total_text,
           tuple(sorted(doc.extra_totals.items())), tuple(sorted(doc.row_styles.items())), doc.subtotal_span)
    if cached and cached[0] == key:
        return cached[1]
    metrics = QFontMetricsF(_body_font())
    widths = column_widths(doc)
    line = metrics.lineSpacing()
    header_h = line + 2 * CELL_PAD_Y + 2
    total_h = QFontMetricsF(_body_font(TOTAL_PX)).lineSpacing() + 2 * CELL_PAD_Y + 2
    wrap_cols = [i for i, c in enumerate(doc.columns) if c.align == "right"]
    inner = [max(MIN_WRAP_WIDTH, widths[i] - 2 * CELL_PAD_X - 2) for i in range(len(widths))]
    row_heights = []
    for index, row in enumerate(doc.rows):
        tallest = line
        if index not in doc.row_styles:                  # سطرا العنوان والإجمالي المميَّزان بسطر واحد
            for i in wrap_cols:
                if i < len(row):
                    tallest = max(tallest, _wrapped_height(metrics, row[i], inner[i]))
        row_heights.append(tallest + 2 * CELL_PAD_Y + 2)
    head_doc = make_head_document(doc)
    head_h = head_doc.size().height() + 4
    content_h = PAGE_H - MARGIN_TOP - MARGIN_BOTTOM
    pages: list[tuple[int, int]] = []
    start, used, first = 0, head_h + header_h, True
    for index, height in enumerate(row_heights):
        if used + height > content_h and index > start:
            cut = index
            if doc.row_styles.get(index - 1) == "group" and index - 1 > start:   # عنوان مجموعة لا يُترك وحيدًا آخر الصفحة
                cut = index - 1
            pages.append((start, cut))
            start, used, first = cut, header_h + sum(row_heights[cut:index]), False
        used += height
    pages.append((start, len(row_heights)))
    total_page = None
    if _has_total(doc):
        if used + total_h > content_h and len(pages) and pages[-1][1] > pages[-1][0]:
            pages.append((len(row_heights), len(row_heights)))     # صفحة للإجمالي وحده
        total_page = len(pages) - 1
    layout = TableLayout(widths, header_h, total_h, row_heights, pages, total_page, head_h, head_doc)
    doc._layout_cache = (key, layout)
    return layout


def page_count(doc: ReportDocument) -> int:
    return max(1, len(layout_table(doc).pages))


def _column_x(widths: list[float], index: int, content_w: float) -> float:
    """حافة العمود اليسرى: العمود الأوّل عند اليمين (RTL)."""
    return content_w - sum(widths[: index + 1])


def _draw_cell(painter: QPainter, rect: QRectF, text: str, align: str, *, fill: str | None = None,
               color: str = "#111827", px: int = BODY_PX) -> None:
    if fill:
        painter.fillRect(rect, QColor(fill))
    painter.setPen(QPen(QColor(GRID), 1))
    painter.drawRect(rect)
    if not text:
        return
    painter.setFont(_body_font(px))
    painter.setPen(QColor(color))
    inner = rect.adjusted(CELL_PAD_X, CELL_PAD_Y, -CELL_PAD_X, -CELL_PAD_Y)
    if align == "right":
        painter.setLayoutDirection(Qt.RightToLeft)
        painter.drawText(inner, int(Qt.AlignRight | Qt.AlignVCenter | Qt.TextWordWrap), text)
    else:
        painter.setLayoutDirection(Qt.LeftToRight)
        painter.drawText(inner, int(Qt.AlignHCenter | Qt.AlignVCenter), text)


def _draw_table_page(painter: QPainter, doc: ReportDocument, layout: TableLayout, page: int, top: float) -> None:
    content_w = PAGE_W - 2 * MARGIN_X
    widths = layout.widths
    y = top
    for i, column in enumerate(doc.columns):                     # صفّ العناوين (يتكرّر في كلّ صفحة)
        rect = QRectF(_column_x(widths, i, content_w), y, widths[i], layout.header_h)
        _draw_cell(painter, rect, column.title, "center", fill=GREEN, color="#FFFFFF")
    y += layout.header_h
    first, last = layout.pages[page]
    for index in range(first, last):
        height = layout.row_heights[index]
        row = doc.rows[index]
        style = doc.row_styles.get(index)
        if style == "group":                                      # سطر عنوان مجموعة: خليّة واحدة بعرض الجدول
            _draw_cell(painter, QRectF(0, y, content_w, height), row[0] if row else "", "right", fill="#DDF3E6",
                       color=GREEN_DARK)
        elif style == "subtotal":                                 # إجمالي المجموعة: النصّ ممتدّ، والمبالغ تحت أعمدتها
            span = max(1, min(doc.subtotal_span, len(doc.columns)))
            left = _column_x(widths, span - 1, content_w)
            _draw_cell(painter, QRectF(left, y, content_w - left, height), row[0] if row else "", "right",
                       fill="#E8F5EC", color=GREEN_DARK)
            for i in range(span, len(doc.columns)):
                text = row[i] if i < len(row) else ""
                _draw_cell(painter, QRectF(_column_x(widths, i, content_w), y, widths[i], height), text, "center",
                           fill="#E8F5EC", color=GREEN_DARK)
        else:
            for i, column in enumerate(doc.columns):
                text = row[i] if i < len(row) else ""
                _draw_cell(painter, QRectF(_column_x(widths, i, content_w), y, widths[i], height), text, column.align)
        y += height
    if layout.total_page == page:                                # صفّ الإجمالي
        for i in range(len(doc.columns)):
            if i == 0 and doc.total_index != 0:
                text, align = doc.total_label, "right"
            elif i == doc.total_index:
                text, align = doc.total_text, "center"
            elif i in doc.extra_totals:
                text, align = doc.extra_totals[i], "center"
            else:
                text, align = "", "center"
            _draw_cell(painter, QRectF(_column_x(widths, i, content_w), y, widths[i], layout.total_h), text, align,
                       fill=GREEN_DARK, color="#FFFFFF", px=TOTAL_PX)


def _draw_footer(painter: QPainter, doc: ReportDocument, number: int, pages: int) -> None:
    y = PAGE_H - MARGIN_BOTTOM + 8
    painter.setPen(QPen(QColor("#D1D5DB"), 1))
    painter.drawLine(MARGIN_X, y, PAGE_W - MARGIN_X, y)
    font = QFont(FONT_FAMILY)
    font.setBold(True)
    font.setPixelSize(11)
    painter.setFont(font)
    painter.setPen(QColor("#6B7280"))
    painter.setLayoutDirection(Qt.RightToLeft)
    box_h = 18
    width = PAGE_W - 2 * MARGIN_X
    painter.drawText(QRectF(MARGIN_X, y + 3, width, box_h), Qt.AlignRight | Qt.AlignVCenter,
                     f"طُبع بواسطة: {doc.user} — {doc.printed_text}")
    painter.drawText(QRectF(MARGIN_X, y + 3, width, box_h), Qt.AlignHCenter | Qt.AlignVCenter,
                     f"{APP_NAME} — {doc.title}")
    painter.drawText(QRectF(MARGIN_X, y + 3, width, box_h), Qt.AlignLeft | Qt.AlignVCenter,
                     f"صفحة {number} من {pages}")


def paint_pages(painter: QPainter, doc: ReportDocument, device_width: float,
                new_page: Callable[[], bool] | None = None, only: int | None = None) -> int:
    """يرسم صفحات التقرير على ``painter`` (طابعة أو PDF أو صورة) ويعيد عدد الصفحات.

    الرأس والكروت من ``QTextDocument`` صغير (الصفحة الأولى)، والجدول يُرسم مباشرةً بحدوده والتفاف نصّه
    (:func:`layout_table`) — أسرع بكثير من جدول HTML عند آلاف الصفوف. ``device_width`` عرض الورقة بنقاط الجهاز
    (للتكبير من إحداثيات 96 dpi)، و``new_page`` تُستدعى بين الصفحات، و``only`` رقم صفحة واحدة (من 0) للصور."""
    layout = layout_table(doc)
    pages = len(layout.pages)
    content_h = PAGE_H - MARGIN_TOP - MARGIN_BOTTOM
    content_w = PAGE_W - 2 * MARGIN_X
    scale = device_width / PAGE_W
    for index in range(pages):
        if only is not None and index != only:
            continue
        if new_page is not None and index > (0 if only is None else only):
            new_page()
        painter.save()
        painter.scale(scale, scale)
        painter.save()
        painter.translate(MARGIN_X, MARGIN_TOP)
        painter.setClipRect(QRectF(0, 0, content_w, content_h))
        top = 0.0
        if index == 0:
            layout.head_doc.drawContents(painter, QRectF(0, 0, content_w, layout.head_h))
            top = layout.head_h
        _draw_table_page(painter, doc, layout, index, top)
        painter.restore()
        _draw_footer(painter, doc, index + 1, pages)
        painter.restore()
    return pages


def configure_printer(printer: QPrinter) -> None:
    printer.setPageSize(QPageSize(QPageSize.A4))
    printer.setPageOrientation(QPageLayout.Landscape)
    printer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)


def paint_on_printer(printer: QPrinter, doc: ReportDocument) -> int:
    """الطباعة الفعلية على ``printer`` (أو ملفّ PDF) — صفحة بعد أخرى."""
    configure_printer(printer)
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("تعذّر بدء الطباعة على الطابعة المختارة.")
    try:
        width = printer.pageRect(QPrinter.DevicePixel).width()
        return paint_pages(painter, doc, width, new_page=printer.newPage)
    finally:
        painter.end()


def write_pdf(doc: ReportDocument, path: Path) -> int:
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(path))
    return paint_on_printer(printer, doc)


def render_page_image(doc: ReportDocument, page: int = 0, width: int = PAGE_W) -> QImage:
    """صورة صفحة واحدة (للمراجعة والاختبار)."""
    height = round(width * PAGE_H / PAGE_W)
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(QColor("#FFFFFF"))
    painter = QPainter(image)
    try:
        paint_pages(painter, doc, width, only=page)
    finally:
        painter.end()
    return image


def open_file(path: Path) -> bool:
    """يفتح الملفّ ببرنامجه الافتراضي (قارئ PDF)؛ وتُستبدل في الاختبارات."""
    import os

    try:
        os.startfile(str(path))                     # noqa: S606 - ويندوز: البرنامج الافتراضي للملفّ
        return True
    except (AttributeError, OSError):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def preview_dir() -> Path:
    import tempfile

    folder = Path(tempfile.gettempdir()) / "AHHR_Reports"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _safe_name(text: str) -> str:
    return "".join(ch if ch not in '\\/:*?"<>|' else "_" for ch in text).strip() or "تقرير"


def preview_pdf(doc: ReportDocument) -> Path:
    """«معاينة»: يكتب التقرير ملفّ PDF مؤقّتًا ويفتحه **مباشرةً** في قارئ PDF (دون نافذة معاينة داخل البرنامج).
    وتُحذف ملفّات المعاينة الأقدم من يوم."""
    folder = preview_dir()
    cutoff = dt.datetime.now().timestamp() - 86400
    for old in folder.glob("*.pdf"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass
    path = folder / f"{_safe_name(doc.title)}_{dt.datetime.now():%Y%m%d_%H%M%S}.pdf"
    write_pdf(doc, path)
    open_file(path)
    return path


def save_pdf_dialog(parent, doc: ReportDocument) -> Path | None:  # noqa: ANN001
    """زرّ «PDF»: نافذة «حفظ باسم» (يختار المستخدم أين يحفظ)، وبعد الحفظ يُفتح الملفّ على الفور."""
    from PySide6.QtWidgets import QFileDialog

    default = f"{_safe_name(doc.title)}_{dt.datetime.now():%Y%m%d}.pdf"
    chosen, _ = QFileDialog.getSaveFileName(parent, "حفظ PDF", default, "PDF (*.pdf)")
    if not chosen:
        return None
    path = Path(chosen)
    if path.suffix.lower() != ".pdf":
        path = path.with_suffix(".pdf")
    write_pdf(doc, path)
    open_file(path)
    return path


def print_dialog(parent, doc: ReportDocument) -> bool:  # noqa: ANN001
    """«طباعة»: نافذة اختيار الطابعة ثم الطباعة."""
    from PySide6.QtPrintSupport import QPrintDialog

    printer = QPrinter(QPrinter.HighResolution)
    configure_printer(printer)
    dialog = QPrintDialog(printer, parent)
    dialog.setWindowTitle(f"طباعة — {doc.title}")
    if dialog.exec() != QPrintDialog.Accepted:
        return False
    paint_on_printer(printer, doc)
    return True


__all__ = ["APP_NAME", "PAGE_H", "PAGE_W", "PrintCard", "PrintColumn", "ReportDocument", "TableLayout",
           "build_head_html", "column_widths", "layout_table", "open_file", "page_count", "paint_on_printer", "paint_pages", "preview_pdf",
           "print_dialog", "render_page_image", "save_pdf_dialog", "write_pdf"]
