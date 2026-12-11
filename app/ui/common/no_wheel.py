"""لا تغيّر عجلة الفأرة قيمة القوائم المنسدلة والتواريخ والأرقام (كما في Itec): إذا كان المؤشر فوقها
انتقلت حركة العجلة إلى ما خلفها (الصفحة / الجدول) فيتحرّك هو. مرشِّح واحد على البرنامج كلّه.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QComboBox

_NO_WHEEL = (QComboBox, QAbstractSpinBox)   # QAbstractSpinBox = تاريخ / وقت / أرقام
_FILTER: QObject | None = None


class _NoWheelFilter(QObject):
    def eventFilter(self, obj, event) -> bool:  # noqa: ANN001, N802 - Qt API
        if event.type() != QEvent.Wheel or not isinstance(obj, _NO_WHEEL):
            return False
        widget = obj
        while not widget.isWindow() and widget.parentWidget() is not None:
            parent = widget.parentWidget()
            forwarded = QWheelEvent(
                obj.mapTo(parent, event.position()), event.globalPosition(), event.pixelDelta(),
                event.angleDelta(), event.buttons(), event.modifiers(), event.phase(), event.inverted())
            forwarded.ignore()
            QApplication.sendEvent(parent, forwarded)
            if forwarded.isAccepted():
                break
            widget = parent
        return True


def install(app: QApplication) -> None:
    """يُثبَّت مرّة واحدة على البرنامج (run_app)."""
    global _FILTER
    if _FILTER is None:
        _FILTER = _NoWheelFilter(app)
        app.installEventFilter(_FILTER)
