"""رسوم «لوحات تأشيرية» (القرار 38) مرسومة بـQPainter — بلا مكتبات رسوم.

قواعد الرسم (من مواصفات المعرض المعتمد):
* علامات رفيعة: أعمدة ≤ 14px بطرف مستدير 4px مثبَّت على خطّ الأساس · خطوط 2px · نقاط ≥ 8px بحلقة بيضاء 2px ·
  فاصل 2px بين أجزاء الشريط المقسَّم.
* الشبكة والمحاور باهتة؛ والنصوص (القيم والتسميات) بلون النصّ لا بلون السلسلة — اللون للعلامة فقط.
* تسميات انتقائية (أعلى قيمة / آخر نقطة)، و**تلميح عند المرور** على كلّ علامة بمساحة ضغط أكبر من العلامة، والضغط يرسل
  ``clicked(المفتاح)`` لفتح التفاصيل.
* الزمن من اليمين لليسار (يناير يمين) لأنّ البرنامج RTL؛ والأشرطة الأفقية: الاسم يمينًا والعمود يمتدّ لليسار.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

INK, INK2, GRID, AXIS, SURFACE = "#191919", "#666666", "#E7E7E7", "#C2C2C2", "#FFFFFF"
EMPTY_TEXT = "لا توجد بيانات في هذه الفترة"
Fmt = Callable[[float], str]


def plain(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"


def _font(px: float = 11.5, weight: int = QFont.Bold) -> QFont:
    font = QFont("Segoe UI")
    font.setPixelSize(int(round(px)))
    font.setWeight(QFont.Weight(weight))
    return font


def inside(label: QRectF, rect: QRectF) -> QRectF:
    """يزيح مستطيل التسمية أفقيًّا ليبقى داخل الرسم (لا تُقصّ القيمة عند الحافّة)."""
    if label.left() < rect.left():
        label.moveLeft(rect.left())
    if label.right() > rect.right():
        label.moveRight(rect.right())
    return label


def rounded_bar(rect: QRectF, radius: float, side: str) -> QPainterPath:
    """عمود بطرف بيانات مستدير (``side``: top للأعمدة الرأسية · left للأفقية في RTL) وقاعدة مستقيمة."""
    path = QPainterPath()
    r = max(0.0, min(radius, rect.width() / 2, rect.height() / 2))
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    if side == "top":
        path.moveTo(x, y + h)
        path.lineTo(x, y + r)
        path.quadTo(x, y, x + r, y)
        path.lineTo(x + w - r, y)
        path.quadTo(x + w, y, x + w, y + r)
        path.lineTo(x + w, y + h)
    else:  # left
        path.moveTo(x + w, y)
        path.lineTo(x + r, y)
        path.quadTo(x, y, x, y + r)
        path.lineTo(x, y + h - r)
        path.quadTo(x, y + h, x + r, y + h)
        path.lineTo(x + w, y + h)
    path.closeSubpath()
    return path


class ChartBase(QWidget):
    """أساس الرسوم: مناطق المرور (مستطيل ← نصّ التلميح، المفتاح) وإشارة الضغط."""

    clicked = Signal(object)

    def __init__(self, parent: QWidget | None = None, clickable: bool = True) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setLayoutDirection(Qt.RightToLeft)
        self.clickable = clickable
        self.regions: list[tuple[QRectF, str, Any]] = []
        self.hover: int | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def region_at(self, pos: QPointF) -> int | None:
        for index, (rect, _tip, _key) in enumerate(self.regions):
            if rect.contains(pos):
                return index
        return None

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001, N802
        index = self.region_at(event.position())
        if index != self.hover:
            self.hover = index
            self.update()
        if index is None:
            QToolTip.hideText()
            self.unsetCursor()
        else:
            QToolTip.showText(event.globalPosition().toPoint(), self.regions[index][1], self)
            if self.clickable:
                self.setCursor(Qt.PointingHandCursor)

    def leaveEvent(self, event) -> None:  # noqa: ANN001, N802
        self.hover = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: ANN001, N802
        index = self.region_at(event.position())
        if index is not None and self.clickable and event.button() == Qt.LeftButton:
            self.clicked.emit(self.regions[index][2])

    def click_region(self, index: int) -> None:
        """للاختبارات: كأنّ المستخدم ضغط العلامة رقم ``index``."""
        self.clicked.emit(self.regions[index][2])

    def paint_empty(self, painter: QPainter) -> None:
        painter.setPen(QColor(INK2))
        painter.setFont(_font(12))
        painter.drawText(self.rect(), Qt.AlignCenter, EMPTY_TEXT)

    def paintEvent(self, _event) -> None:  # noqa: ANN001, N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        self.regions = []
        self.draw(painter, QRectF(self.rect()))
        painter.end()

    def draw(self, painter: QPainter, rect: QRectF) -> None:
        raise NotImplementedError


class HBarChart(ChartBase):
    """أشرطة أفقية: ``items`` = [{"label", "value", "key"}]؛ الاسم يمينًا، والقيمة (و% من ``total``) عند طرف العمود."""

    ROW = 24
    BAR = 12

    def __init__(self, items: Sequence[dict[str, Any]], color: str, fmt: Fmt = plain, total: float | None = None,
                 tip_unit: str = "", parent: QWidget | None = None, max_label: int = 170) -> None:
        super().__init__(parent)
        self.items = list(items)
        self.color = color
        self.fmt = fmt
        self.total = total
        self.tip_unit = tip_unit
        self.max_label = max_label
        self.setFixedHeight(max(self.ROW * len(self.items) + 6, 60))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, self.height())

    def _value_text(self, value: float) -> str:
        pct = f" ({value / self.total:.0%})" if self.total else ""
        return f"{self.fmt(value)}{pct}"

    def draw(self, painter: QPainter, rect: QRectF) -> None:
        if not self.items or not any(i["value"] for i in self.items):
            self.paint_empty(painter)
            return
        label_font, value_font = _font(12), _font(11.5)
        lm, vm = QFontMetricsF(label_font), QFontMetricsF(value_font)
        label_w = min(max(lm.horizontalAdvance(str(i["label"])) for i in self.items) + 10, self.max_label,
                      rect.width() * 0.45)
        value_w = max(vm.horizontalAdvance(self._value_text(i["value"])) for i in self.items) + 10
        x0 = rect.right() - label_w - 6                      # خطّ الأساس (بين الأسماء والأعمدة)
        span = max(10.0, x0 - rect.left() - value_w)
        top_value = max(i["value"] for i in self.items) or 1
        for index, item in enumerate(self.items):
            y = rect.top() + 3 + index * self.ROW
            row = QRectF(rect.left(), y, rect.width(), self.ROW)
            if self.hover == index:
                painter.fillRect(row, QColor("#F1F5F9"))
            painter.setFont(label_font)
            painter.setPen(QColor(INK))
            text = lm.elidedText(str(item["label"]), Qt.ElideLeft, label_w - 6)
            painter.drawText(QRectF(x0 + 6, y, label_w, self.ROW), Qt.AlignRight | Qt.AlignVCenter, text)
            length = max(2.0, span * float(item["value"]) / top_value) if item["value"] else 0.0
            if length:
                bar = QRectF(x0 - length, y + (self.ROW - self.BAR) / 2, length, self.BAR)
                painter.fillPath(rounded_bar(bar, 4, "left"), QColor(self.color))
            painter.setFont(value_font)
            painter.setPen(QColor(INK2))
            painter.drawText(QRectF(rect.left(), y, x0 - length - 5 - rect.left(), self.ROW),
                             Qt.AlignRight | Qt.AlignVCenter, self._value_text(item["value"]))
            tip = f"{item['label']}: {self._value_text(item['value'])}{self.tip_unit}"
            self.regions.append((row, tip, item.get("key", item["label"])))
        painter.setPen(QPen(QColor(AXIS), 1))
        painter.drawLine(QPointF(x0, rect.top()), QPointF(x0, rect.top() + 3 + len(self.items) * self.ROW))


class ColumnChart(ChartBase):
    """أعمدة رأسية (الزمن من اليمين لليسار): ``values`` و``labels`` تحت كلّ عمود و``tips`` للتلميح و``keys`` للضغط."""

    PAD_T, PAD_B = 16, 22

    def __init__(self, values: Sequence[float], labels: Sequence[str], color: str, fmt: Fmt = plain,
                 tips: Sequence[str] | None = None, keys: Sequence[Any] | None = None, height: int = 150,
                 label_max: bool = True, tip_extra: Sequence[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.values = [float(v or 0) for v in values]
        self.labels = list(labels)
        self.tips = list(tips or labels)
        self.keys = list(keys) if keys is not None else list(range(len(self.values)))
        self.tip_extra = list(tip_extra) if tip_extra is not None else None
        self.color = color
        self.fmt = fmt
        self.label_max = label_max
        self.setFixedHeight(height)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(360, self.height())

    def draw(self, painter: QPainter, rect: QRectF) -> None:
        n = len(self.values)
        if not n or not any(self.values):
            self.paint_empty(painter)
            return
        plot_h = rect.height() - self.PAD_T - self.PAD_B
        base = rect.top() + self.PAD_T + plot_h
        painter.setPen(QPen(QColor(GRID), 1))
        for g in (0.5, 1.0):
            y = base - plot_h * g
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        slot = rect.width() / n
        width = max(3.0, min(14.0, slot * 0.6))
        top_value = max(self.values) or 1
        i_max = self.values.index(max(self.values))
        small = _font(10.5)
        fm = QFontMetricsF(small)
        every = max(1, math.ceil(max(fm.horizontalAdvance(t) for t in self.labels) * 1.3 / slot)) if self.labels else 1
        for i, value in enumerate(self.values):
            cx = rect.right() - slot * (i + 0.5)
            hit = QRectF(cx - slot / 2, rect.top(), slot, rect.height())
            if self.hover == i:
                painter.fillRect(hit, QColor("#F1F5F9"))
            if value:
                h = max(1.5, plot_h * value / top_value)
                bar = QRectF(cx - width / 2, base - h, width, h)
                painter.fillPath(rounded_bar(bar, 4 if h > 6 else 0, "top"), QColor(self.color))
                if self.label_max and i == i_max:
                    painter.setFont(_font(11))
                    painter.setPen(QColor(INK))
                    painter.drawText(inside(QRectF(cx - 60, base - h - 16, 120, 15), rect), Qt.AlignHCenter | Qt.AlignBottom,
                                     self.fmt(value))
            if self.labels and (i % every == 0):
                painter.setFont(small)
                painter.setPen(QColor(INK2))
                painter.drawText(QRectF(cx - slot * every / 2, base + 3, slot * every, self.PAD_B - 3),
                                 Qt.AlignHCenter | Qt.AlignTop, self.labels[i])
            tip = f"{self.tips[i]}: {self.fmt(value)}"
            if self.tip_extra is not None and self.tip_extra[i]:
                tip += f"\n{self.tip_extra[i]}"
            self.regions.append((hit, tip, self.keys[i]))
        painter.setPen(QPen(QColor(AXIS), 1))
        painter.drawLine(QPointF(rect.left(), base), QPointF(rect.right(), base))


class LineChart(ChartBase):
    """خطّ زمني (من اليمين لليسار) بمساحة باهتة تحته، ونقطة أكبر عند أقلّ قيمة وآخر قيمة بتسمية."""

    PAD_T, PAD_B, PAD_X = 18, 22, 14

    def __init__(self, values: Sequence[float], labels: Sequence[str], color: str, fmt: Fmt = plain,
                 tips: Sequence[str] | None = None, keys: Sequence[Any] | None = None, height: int = 170,
                 axis_fmt: Fmt | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.values = [float(v or 0) for v in values]
        self.labels = list(labels)
        self.tips = list(tips or labels)
        self.keys = list(keys) if keys is not None else list(range(len(self.values)))
        self.color = color
        self.fmt = fmt
        self.axis_fmt = axis_fmt or fmt
        self.setFixedHeight(height)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(380, self.height())

    def draw(self, painter: QPainter, rect: QRectF) -> None:
        n = len(self.values)
        if not n or not any(self.values):
            self.paint_empty(painter)
            return
        lo = min(self.values)
        hi = max(self.values)
        lo = 0.0 if lo >= 0 and (hi - lo) > hi * 0.6 else lo * 0.85
        hi = hi * 1.06 if hi > 0 else 1.0
        if hi == lo:
            hi = lo + 1
        plot_h = rect.height() - self.PAD_T - self.PAD_B
        base = rect.top() + self.PAD_T + plot_h
        small = _font(10.5)
        painter.setFont(small)
        for g in (0.0, 0.5, 1.0):
            y = base - plot_h * g
            painter.setPen(QPen(QColor(GRID), 1))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setPen(QColor(INK2))
            painter.drawText(QRectF(rect.left() + 2, y - 15, 90, 14), Qt.AlignLeft | Qt.AlignBottom,
                             self.axis_fmt(lo + (hi - lo) * g))
        width = rect.width() - 2 * self.PAD_X
        xs = [rect.right() - self.PAD_X - (width * i / (n - 1) if n > 1 else width / 2) for i in range(n)]
        ys = [base - plot_h * (v - lo) / (hi - lo) for v in self.values]
        path = QPainterPath(QPointF(xs[0], ys[0]))
        for x, y in zip(xs[1:], ys[1:]):
            path.lineTo(x, y)
        area = QPainterPath(path)
        area.lineTo(xs[-1], base)
        area.lineTo(xs[0], base)
        area.closeSubpath()
        fill = QColor(self.color)
        fill.setAlphaF(0.08)
        painter.fillPath(area, fill)
        painter.setPen(QPen(QColor(self.color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(path)
        slot = width / max(1, n - 1) if n > 1 else width
        fm = QFontMetricsF(small)
        every = max(1, math.ceil(max(fm.horizontalAdvance(t) for t in self.labels) * 1.3 / max(slot, 1))) if self.labels else 1
        i_min = self.values.index(min(self.values))
        for i, (x, y) in enumerate(zip(xs, ys)):
            hit = QRectF(x - max(slot, 16) / 2, rect.top(), max(slot, 16), rect.height())
            big = i in (i_min, n - 1) or self.hover == i
            r = 5.0 if big else 3.5
            painter.setPen(QPen(QColor(SURFACE), 2))
            painter.setBrush(QColor(self.color))
            painter.drawEllipse(QPointF(x, y), r, r)
            if self.labels and i % every == 0:
                painter.setPen(QColor(INK2))
                painter.setFont(small)
                painter.drawText(QRectF(x - 40, base + 3, 80, self.PAD_B - 3), Qt.AlignHCenter | Qt.AlignTop,
                                 self.labels[i])
            self.regions.append((hit, f"{self.tips[i]}: {self.fmt(self.values[i])}", self.keys[i]))
        painter.setFont(_font(11))
        painter.setPen(QColor(INK))
        for i in sorted({i_min, n - 1}):
            painter.drawText(inside(QRectF(xs[i] - 60, ys[i] - 22, 120, 15), rect), Qt.AlignHCenter | Qt.AlignBottom,
                             self.fmt(self.values[i]))


class Sparkline(ChartBase):
    """خطّ صغير داخل الكرت (بلا محاور)، ونقطة على آخر قيمة."""

    def __init__(self, values: Sequence[float], color: str, height: int = 26, tips: Sequence[str] | None = None,
                 fmt: Fmt = plain, parent: QWidget | None = None) -> None:
        super().__init__(parent, clickable=False)
        self.values = [float(v or 0) for v in values]
        self.color = color
        self.tips = list(tips or [])
        self.fmt = fmt
        self.setFixedHeight(height)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not self.tips)

    def draw(self, painter: QPainter, rect: QRectF) -> None:
        n = len(self.values)
        if n < 2:
            return
        top = max(self.values) or 1
        r = rect.adjusted(4, 4, -4, -4)
        xs = [r.right() - r.width() * i / (n - 1) for i in range(n)]
        ys = [r.bottom() - r.height() * v / top for v in self.values]
        path = QPainterPath(QPointF(xs[0], ys[0]))
        for x, y in zip(xs[1:], ys[1:]):
            path.lineTo(x, y)
        painter.setPen(QPen(QColor(self.color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
        painter.setPen(QPen(QColor(SURFACE), 1.5))
        painter.setBrush(QColor(self.color))
        painter.drawEllipse(QPointF(xs[-1], ys[-1]), 3.5, 3.5)
        if self.tips:
            slot = r.width() / (n - 1)
            for i, x in enumerate(xs):
                self.regions.append((QRectF(x - slot / 2, rect.top(), slot, rect.height()),
                                     f"{self.tips[i]}: {self.fmt(self.values[i])}", i))


class SegmentBar(ChartBase):
    """شريط مقسَّم (من اليمين): ``parts`` = [{"key", "label", "value", "color", "symbol"?}] بفاصل 2px بين الأجزاء؛
    والتلميح: الرمز + الاسم + العدد (الحالة لا تُعرف باللون وحده)."""

    def __init__(self, parts: Sequence[dict[str, Any]], height: int = 12, labels: bool = False, fmt: Fmt = plain,
                 total_text: Callable[[float], str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.parts = [p for p in parts if p["value"]]
        self.labels = labels
        self.fmt = fmt
        self.total_text = total_text
        self.bar_h = height
        self.setFixedHeight(height + 4)
        self.setMinimumWidth(60)

    def draw(self, painter: QPainter, rect: QRectF) -> None:
        total = sum(float(p["value"]) for p in self.parts)
        y = rect.top() + 2
        if not total:
            painter.fillPath(rounded_bar(QRectF(rect.left(), y, rect.width(), self.bar_h), 0, "top"), QColor(GRID))
            return
        gap = 2.0
        usable = rect.width() - gap * (len(self.parts) - 1)
        x = rect.right()
        for part in self.parts:
            w = max(2.0, usable * float(part["value"]) / total)
            seg = QRectF(x - w, y, w, self.bar_h)
            path = QPainterPath()
            path.addRoundedRect(seg, 3, 3)
            painter.fillPath(path, QColor(part["color"]))
            if self.labels and w > 34:
                painter.setFont(_font(11))
                painter.setPen(QColor("#FFFFFF") if QColor(part["color"]).lightnessF() < 0.62 else QColor(INK))
                text = f"{float(part['value']) / total:.0%}" if self.total_text is None else self.fmt(part["value"])
                painter.drawText(seg, Qt.AlignCenter, text)
            symbol = f"{part['symbol']} " if part.get("symbol") else ""
            pct = f" ({float(part['value']) / total:.0%})"
            self.regions.append((QRectF(seg.x(), rect.top(), seg.width(), rect.height()),
                                 f"{symbol}{part['label']}: {self.fmt(part['value'])}{pct}", part["key"]))
            x -= w + gap


__all__ = ["ChartBase", "HBarChart", "ColumnChart", "LineChart", "Sparkline", "SegmentBar", "plain", "rounded_bar",
           "INK", "INK2", "GRID", "AXIS", "EMPTY_TEXT"]
