"""مكوّنات «لوحات تأشيرية» (القرار 38): كرت المؤشّر · لوحة الرسم · اللوحة الجانبية للتفاصيل · قالب الطباعة.

* **كرت المؤشّر**: حافّة علوية بلون المؤشّر + أيقونة وعنوان و«‹» + رقم كبير بلون النصّ + سطر صغير (+ خطّ صغير اختياري)؛
  الكرت كلّه يُضغط فيفتح تفاصيله.
* **اللوحة الجانبية** (سلوك النموذج 6): عنوان وملخّص وجدول الأسماء + «فتح التقرير» (يفتح التقرير المبني بنفس الفلاتر) و«إغلاق».
* **الطباعة**: القالب «ب» الكحلي بشعار المنشأة، **A4 بالعرض**؛ كلّ صفّ من اللوحة صورة (لا ينقسم بين صفحتين).
"""

from __future__ import annotations

import base64
import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from app.ui.common.theme import BORDER_CARD, GREEN, TEXT_MUTED, toolbar_button_style

INK = "#191919"
DRAWER_WIDTH = 470


class KpiCard(QFrame):
    """كرت مؤشّر قابل للضغط."""

    clicked = Signal()

    def __init__(self, key: str, title: str, value: str, sub: str, color: str, icon: str,
                 extra: QWidget | None = None, small: bool = False, tip: str = "") -> None:
        super().__init__()
        self.key = key
        self.setObjectName("kpi")
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            f"QFrame#kpi {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-top:3px solid {color}; "
            "border-radius:10px; } QFrame#kpi:hover { background:#F8FAFC; } QLabel { background:transparent; }")
        self.setToolTip(tip or f"{title} — اضغط لعرض التفاصيل")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 7, 11, 7)
        layout.setSpacing(1)
        head = QHBoxLayout()
        head.setSpacing(6)
        badge = QLabel(icon)
        badge.setStyleSheet(f"color:{color}; font-size:{15 if small else 17}px;")
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color:#374151; font-size:{12 if small else 13}px; font-weight:900;")
        go = QLabel("‹")
        go.setStyleSheet(f"color:{TEXT_MUTED}; font-size:16px; font-weight:900;")
        head.addWidget(badge)
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(go)
        layout.addLayout(head)
        self.value = QLabel(value)
        self.value.setStyleSheet(f"color:{INK}; font-size:{20 if small else 24}px; font-weight:900;")
        self.sub = QLabel(sub)
        self.sub.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px; font-weight:700;")
        self.sub.setToolTip(sub)
        self.sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        for label in (self.value, self.sub):
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            layout.addWidget(label)
        if extra is not None:
            layout.addWidget(extra)

    def mousePressEvent(self, event) -> None:  # noqa: ANN001, N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()


class Panel(QFrame):
    """لوحة بعنوان (و«التفاصيل ‹» اختياريًّا) وجسم وتعليق صغير تحتها."""

    more = Signal()

    def __init__(self, title: str, icon: str = "📊", more: str = "", caption: str = "") -> None:
        super().__init__()
        self.setObjectName("panel")
        self.setStyleSheet(f"QFrame#panel {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:10px; }}"
                           " QLabel { background:transparent; }")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(6)
        head = QHBoxLayout()
        self.title = QLabel(f"{icon}  {title}")
        self.title.setStyleSheet(f"color:{INK}; font-size:14px; font-weight:900;")
        head.addWidget(self.title)
        head.addStretch(1)
        self.more_button: QPushButton | None = None
        if more:
            self.more_button = QPushButton(f"{more} ‹")
            self.more_button.setCursor(Qt.PointingHandCursor)
            self.more_button.setFlat(True)
            self.more_button.setStyleSheet(f"QPushButton {{ color:{GREEN}; border:none; font-weight:900; font-size:12px; }}"
                                           "QPushButton:hover { text-decoration: underline; }")
            self.more_button.clicked.connect(self.more.emit)
            head.addWidget(self.more_button)
        outer.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(4)
        outer.addLayout(self.body)
        self.caption = QLabel(caption)
        self.caption.setWordWrap(True)
        self.caption.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px; font-weight:700;")
        self.caption.setVisible(bool(caption))
        outer.addWidget(self.caption)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def set_caption(self, text: str) -> None:
        self.caption.setText(text)
        self.caption.setVisible(bool(text))


@dataclass
class DetailColumn:
    key: str
    title: str
    kind: str = "text"                     # text · money · qty · date · num
    width: int = 0                         # 0 = حسب المحتوى
    color: Callable[[dict[str, Any]], str | None] | None = None   # لون نصّ الخلية (الحالة) أو None
    text: Callable[[dict[str, Any]], str] | None = None           # نصّ محسوب بدل القيمة


def detail_text(column: DetailColumn, row: dict[str, Any]) -> str:
    if column.text is not None:
        return column.text(row)
    value = row.get(column.key)
    if value is None or value == "":
        return "—"
    if column.kind == "money":
        return f"{float(value):,.2f}"
    if column.kind == "qty":
        v = float(value)
        return f"{v:,.0f}" if v.is_integer() else f"{v:,.2f}"
    if column.kind == "date" and isinstance(value, (dt.date, dt.datetime)):
        return f"{value:%d/%m/%Y}"
    return str(value)


class DetailDrawer(QFrame):
    """اللوحة الجانبية: تظهر يسار اللوحة (البرنامج RTL) عند الضغط على أيّ كرت أو رسم."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("drawer")
        self.setFixedWidth(DRAWER_WIDTH)
        self.setStyleSheet(f"QFrame#drawer {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:10px; }}"
                           " QLabel { background:transparent; }")
        self.open_action: Callable[[], None] | None = None
        self.rows: list[dict[str, Any]] = []
        self.columns: list[DetailColumn] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)
        head = QHBoxLayout()
        self.title = QLabel("")
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"color:{GREEN}; font-size:15px; font-weight:900;")
        self.close_button = QPushButton("✕")
        self.close_button.setFixedSize(30, 30)
        self.close_button.setCursor(Qt.PointingHandCursor)
        self.close_button.setToolTip("إغلاق")
        self.close_button.setStyleSheet("QPushButton { border:none; font-size:16px; color:#64748B; font-weight:900; }"
                                        "QPushButton:hover { color:#B91C1C; }")
        self.close_button.clicked.connect(self.hide)
        head.addWidget(self.title, 1)
        head.addWidget(self.close_button)
        layout.addLayout(head)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.RichText)
        self.summary.setStyleSheet(f"color:#374151; font-size:12px; font-weight:800; background:#F8FAFC; "
                                   f"border:1px solid {BORDER_CARD}; border-radius:8px; padding:6px 8px;")
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 0)
        self.table.setLayoutDirection(Qt.RightToLeft)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setStyleSheet(f"QHeaderView::section {{ background:{GREEN}; color:#FFFFFF; font-weight:900; padding:5px; }}")
        layout.addWidget(self.table, 1)
        self.count = QLabel("")
        self.count.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        layout.addWidget(self.count)
        buttons = QHBoxLayout()
        self.open_button = QPushButton("↗ فتح التقرير")
        self.open_button.setStyleSheet(toolbar_button_style("primary"))
        self.open_button.setCursor(Qt.PointingHandCursor)
        self.open_button.clicked.connect(self._open)
        self.hide_button = QPushButton("إغلاق")
        self.hide_button.setStyleSheet(toolbar_button_style("exit"))
        self.hide_button.clicked.connect(self.hide)
        buttons.addWidget(self.open_button, 1)
        buttons.addWidget(self.hide_button)
        layout.addLayout(buttons)
        self.hide()

    def _open(self) -> None:
        if self.open_action is not None:
            self.open_action()

    def show_rows(self, title: str, summary: str, columns: Sequence[DetailColumn], rows: list[dict[str, Any]],
                  open_action: Callable[[], None] | None = None, open_text: str = "فتح التقرير",
                  limit_note: int | None = None) -> None:
        self.title.setText(title)
        self.summary.setText(summary)
        self.summary.setVisible(bool(summary))
        self.columns, self.rows = list(columns), rows
        self.table.clear()
        self.table.setColumnCount(len(columns))
        self.table.setRowCount(len(rows))
        self.table.setHorizontalHeaderLabels([c.title for c in columns])
        for r, row in enumerate(rows):
            for c, column in enumerate(columns):
                item = QTableWidgetItem(detail_text(column, row))
                align = Qt.AlignRight if column.kind == "text" else Qt.AlignCenter
                item.setTextAlignment(align | Qt.AlignVCenter)
                if column.color is not None:
                    color = column.color(row)
                    if color:
                        item.setForeground(QBrush(QColor(color)))
                self.table.setItem(r, c, item)
        header = self.table.horizontalHeader()
        for c, column in enumerate(columns):
            header.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        if columns:
            stretch = next((i for i, col in enumerate(columns) if col.key in ("employee_name", "owner", "label")), 0)
            header.setSectionResizeMode(stretch, QHeaderView.Stretch)
        extra = f" (أوّل {limit_note})" if limit_note and len(rows) >= limit_note else ""
        self.count.setText(f"{len(rows)} سطر{extra}")
        self.open_action = open_action
        self.open_button.setText(f"↗ {open_text}")
        self.open_button.setVisible(open_action is not None)
        self.show()

    def texts(self) -> list[list[str]]:
        """نصوص الجدول (للاختبارات)."""
        return [[self.table.item(r, c).text() for c in range(self.table.columnCount())]
                for r in range(self.table.rowCount())]


# ---- الطباعة ---------------------------------------------------------------------------------------------
BOARD_CSS = """
.flt { border: 1px solid #D6DEE8; border-right: 4px solid #FF6B57; border-radius: 8px; padding: 6px 12px;
  margin-bottom: 4mm; font-size: 12px; }
.flt span { color: #64748B; font-size: 10.5px; margin-left: 6px; }
img.row { display: block; width: 100%; margin: 0 0 3mm; break-inside: avoid; page-break-inside: avoid; }
"""


def png_uri(widget: QWidget) -> str:
    """صورة الودجت (كما يظهر) بصيغة PNG مدمجة."""
    pixmap = widget.grab()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    pixmap.save(buffer, "PNG")
    buffer.close()
    return "data:image/png;base64," + base64.b64encode(bytes(data)).decode("ascii")


@dataclass
class BoardPrint:
    title: str
    subtitle: str
    filters: list[tuple[str, str]]
    images: list[str] = field(default_factory=list)
    printed_by: str = ""
    printed_at: dt.datetime | None = None


def build_board_html(doc: BoardPrint) -> str:
    from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
    from app.ui.common.leave_print import company_logo_uri
    from app.ui.common.movement_report_print import LANDSCAPE_CSS
    from app.ui.common.overtime_report_print import EXTRA_CSS

    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {BRAND} — {doc.title}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    sub = " — ".join(p for p in (doc.subtitle, BRAND) if p)
    head = f"<div class=hd>{img}<div><h1>{esc(doc.title)}</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    flt = "<div class=flt>" + " · ".join(f"<span>{esc(a)}</span>{esc(b)}" for a, b in doc.filters) + "</div>"
    rows = "".join(f"<img class=row src='{uri}' alt=''>" for uri in doc.images)
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS + BOARD_CSS + LANDSCAPE_CSS
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(doc.title)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{flt}{rows}</div></body></html>")


__all__ = ["KpiCard", "Panel", "DetailDrawer", "DetailColumn", "detail_text", "BoardPrint", "build_board_html", "png_uri",
           "DRAWER_WIDTH"]
