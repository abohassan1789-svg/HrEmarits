"""جدول الشاشة في التقارير — **حدود بين كلّ عمود وعمود والتفاف النصّ الطويل** (طلب المستخدم 2026-12-02).

يُستعمل في شاشات التقارير كلّها: :func:`style_table` عند البناء، و:func:`fit_rows` بعد كلّ تعبئة.

**الأداء** (شكوى المستخدم من بطء فتح التقارير): ارتفاع الصفّ لا يُحسب لكلّ الصفوف (آلاف الصفوف × عدّة أعمدة)، بل
تُقاس الخلايا بسرعة بـ ``QFontMetrics`` فلا يُحسب الالتفاف الفعلي إلا للصفوف التي فيها نصّ أعرض من عمودها (قليلة)،
وباقي الصفوف بالارتفاع الأدنى. ويُعاد الضبط بعد تغيير حجم الجدول (تأخير قصير لتجميع الحركات المتتالية).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHeaderView, QTableWidget

GRID_COLOR = "#9CA3AF"
MAX_COLUMN_WIDTH = 300          # الأعمدة بالمحتوى لا تتجاوز هذا العرض، فيلتفّ نصّها بدل أن يوسّع الجدول
MIN_ROW_HEIGHT = 26
CONTENTS_PRECISION = 200        # عدد الصفوف التي يقيسها الرأس لضبط عرض العمود (الافتراضي 1000)
RESIZE_DELAY_MS = 60
WRAP_TOLERANCE = 1.0            # (الأعمدة بالمحتوى عرضها = النصّ + هامش، فلا تُعدّ ملتفّة)


class _ResizeFitter(QObject):
    """يعيد ضبط ارتفاع الصفوف بعد تغيّر عرض الجدول (تأخير قصير يجمّع الحركات المتتالية)."""

    def __init__(self, table: QTableWidget) -> None:
        super().__init__(table)
        self.table = table
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(RESIZE_DELAY_MS)
        self.timer.timeout.connect(self.fit)
        table.installEventFilter(self)

    def fit(self) -> None:
        if self.table.isVisible():                      # قبل العرض أعمدته بلا عرض حقيقي: القياس يكون هدرًا
            fit_heights(self.table)

    def eventFilter(self, obj, event) -> bool:  # noqa: ANN001, N802
        if obj is self.table and event.type() in (QEvent.Resize, QEvent.Show):
            self.timer.start()
        return False


def style_table(table: QTableWidget) -> None:
    table.setShowGrid(True)
    table.setWordWrap(True)
    table.setTextElideMode(Qt.ElideNone)
    table.setStyleSheet(f"QTableWidget {{ gridline-color:{GRID_COLOR}; }}")
    header = table.horizontalHeader()
    header.setMaximumSectionSize(MAX_COLUMN_WIDTH)
    header.setResizeContentsPrecision(CONTENTS_PRECISION)
    _ResizeFitter(table)


def begin_fill(table: QTableWidget) -> None:
    """قبل التعبئة: يُفرَّغ الجدول ويُوقَف قياس المحتوى (وإلا أعاد الرأس القياس مع كلّ إضافة)."""
    table.setUpdatesEnabled(False)
    table.clearSpans()
    table.setRowCount(0)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.Fixed)


def fit_heights(table: QTableWidget) -> None:
    """ارتفاع كلّ صفّ: الأدنى، وللصفوف التي فيها نصّ أعرض من عمودها القياس الفعلي بالالتفاف."""
    rows, cols = table.rowCount(), table.columnCount()
    if not rows or not cols:
        return
    metrics = QFontMetrics(table.fontMetrics())
    limits = [max(10, table.columnWidth(c) - 6) for c in range(cols)]
    table.setUpdatesEnabled(False)
    try:
        for row in range(rows):
            wide = False
            for col in range(cols):
                item = table.item(row, col)
                if item is not None:
                    text = item.text()
                    if text and metrics.horizontalAdvance(text) * WRAP_TOLERANCE > limits[col]:
                        wide = True
                        break
            if wide:
                table.resizeRowToContents(row)
                if table.rowHeight(row) < MIN_ROW_HEIGHT:
                    table.setRowHeight(row, MIN_ROW_HEIGHT)
            elif table.rowHeight(row) != MIN_ROW_HEIGHT:
                table.setRowHeight(row, MIN_ROW_HEIGHT)
    finally:
        table.setUpdatesEnabled(True)


def fit_rows(table: QTableWidget, stretch_column: int | None = None) -> None:
    """يلائم عرض الأعمدة (العمود النصّي يتمدّد) ثم ارتفاع الصفوف مع التفاف النصّ."""
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeToContents)
    if stretch_column is not None and 0 <= stretch_column < table.columnCount():
        header.setSectionResizeMode(stretch_column, QHeaderView.Stretch)
    if table.isVisible():
        fit_heights(table)
    else:                                               # أوّل فتح: يُضبط عند ظهور الجدول بعرضه الحقيقي (أسرع)
        for child in table.children():
            if isinstance(child, _ResizeFitter):
                child.timer.start()
