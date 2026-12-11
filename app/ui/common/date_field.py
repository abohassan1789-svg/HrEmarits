"""خانة تاريخ تقبل الفراغ (كحقول التاريخ في الأكسس) — منقولة من أحمد نور (``projects_screen.NullableDateEdit``).

* أدنى تاريخ (1/1/1900) يظهر خانةً فارغة، وDelete / Backspace تفرّغها.
* الكتابة اليدوية (``7/12/2026`` أو ``07122026`` …) مع الاختيار من التقويم.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDateEdit

NULL_DATE = QDate(1900, 1, 1)          # التاريخ الفارغ (يظهر خانةً فارغة)
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
TYPED_DATE_CHARS = set("0123456789/-.\\٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")


def parse_typed_date(text: str, today: dt.date | None = None) -> dt.date | None:
    """يفهم التاريخ المكتوب يدويًّا (طلب المستخدم 2026-12-07)، اليوم ثمّ الشهر ثمّ السنة:

    ``7/12/2026`` · ``07-12-26`` · ``7.12`` (السنة الحالية) · ``7`` (الشهر والسنة الحاليّان) · ``07122026`` ·
    ``071226`` · ``0712`` — والأرقام العربية مقبولة. يُعيد ``None`` إن لم يكن تاريخًا صحيحًا.
    """
    today = today or dt.date.today()
    raw = (text or "").strip().translate(_ARABIC_DIGITS)
    for sep in "-.\\":
        raw = raw.replace(sep, "/")
    if not raw:
        return None
    if "/" in raw:
        parts = [part for part in raw.split("/") if part]
        if not parts or len(parts) > 3 or not all(part.isdigit() for part in parts):
            return None
    elif raw.isdigit() and len(raw) in (1, 2, 4, 6, 8):
        parts = [raw[:2], raw[2:4], raw[4:]] if len(raw) > 2 else [raw]
        parts = [part for part in parts if part]
    else:
        return None
    day = int(parts[0])
    month = int(parts[1]) if len(parts) > 1 else today.month
    year = int(parts[2]) if len(parts) > 2 else today.year
    if len(parts) > 2 and len(parts[2]) <= 2:
        year += 2000                                        # 26 ← 2026
    try:
        value = dt.date(year, month, day)
    except ValueError:
        return None
    return value if value > NULL_DATE.toPython() else None


class NullableDateEdit(QDateEdit):
    """تاريخ يقبل الفراغ (كحقول التاريخ في الأكسس): أدنى تاريخ يظهر خانةً فارغة، وDelete/Backspace تفرّغه.

    **الكتابة اليدوية** (طلب المستخدم 2026-12-07) مع الاختيار من التقويم: الأرقام والفواصل تُكتب كنصّ حرّ
    (``7/12/2026`` أو ``07122026`` أو ``7/12`` …، انظر :func:`parse_typed_date`)، ويُعتمد التاريخ عند Enter أو Tab أو
    مغادرة الخانة أو قراءة :meth:`value`؛ وEsc تلغي الكتابة، والنصّ غير الصحيح يُعيد التاريخ السابق.
    """

    def __init__(self, today: bool = False) -> None:
        super().__init__()
        self._typed: str | None = None                       # النصّ المكتوب يدويًّا ولم يُعتمد بعد
        # الاتجاه من اليسار قبل صيغة العرض: في الاتجاه من اليمين يعكس Qt ترتيب الأقسام (سنة/شهر/يوم).
        self.setLayoutDirection(Qt.LeftToRight)
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd/MM/yyyy")
        self.setMinimumDate(NULL_DATE)
        self.setSpecialValueText(" ")
        self.setDate(NULL_DATE)
        self.lineEdit().setAlignment(Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter)
        self.setToolTip("اكتب التاريخ (يوم/شهر/سنة) أو اختره من القائمة")
        if today:
            self.set_today()

    # ---- الكتابة اليدوية ---------------------------------------------------------------------
    def is_typing(self) -> bool:
        return self._typed is not None

    def _show_typed(self) -> None:
        self.lineEdit().setText(self._typed or "")
        self.lineEdit().setCursorPosition(len(self._typed or ""))

    def commit_typed(self) -> bool:
        """يعتمد النصّ المكتوب: تاريخ صحيح ← يُضبط؛ وغير ذلك ← يعود التاريخ السابق. يُعيد نجاح الاعتماد."""
        if self._typed is None:
            return True
        typed, self._typed = self._typed, None
        value = parse_typed_date(typed) if typed.strip() else None
        if value is None and typed.strip():
            current = self.date()
            self.setDate(current)                             # يُعيد عرض التاريخ السابق
            self.lineEdit().setText(self.textFromDateTime(self.dateTime()) if current != NULL_DATE else " ")
            return False
        self.set_value(value)
        if value is None:
            self.lineEdit().setText(" ")
        return True

    def cancel_typed(self) -> None:
        if self._typed is not None:
            self._typed = None
            current = self.date()
            self.lineEdit().setText(self.textFromDateTime(self.dateTime()) if current != NULL_DATE else " ")

    def validate(self, text: str, pos: int):  # noqa: ANN201 - Qt
        if self._typed is not None:                       # أثناء الكتابة لا يفسّر Qt النصّ ولا يعيد كتابته
            return QValidator.Intermediate, text, pos
        return super().validate(text, pos)

    def keyPressEvent(self, event) -> None:  # noqa: ANN001 - Qt
        key, text = event.key(), event.text()
        if self.isReadOnly() or not self.isEnabled():
            super().keyPressEvent(event)
            return
        if self._typed is None and key in (Qt.Key_Delete, Qt.Key_Backspace) \
                and self.lineEdit().selectedText() == self.text():
            self.setDate(NULL_DATE)
            return
        if text and text in TYPED_DATE_CHARS and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self._typed = (self._typed or "") + text
            self._show_typed()
            return
        if self._typed is not None:
            if key == Qt.Key_Backspace:
                self._typed = self._typed[:-1]
                self._show_typed()
                return
            if key == Qt.Key_Escape:
                self.cancel_typed()
                return
            self.commit_typed()
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: ANN001 - Qt
        self.commit_typed()
        super().focusOutEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: ANN001 - Qt
        self.commit_typed()                                   # قبل فتح التقويم
        super().mousePressEvent(event)

    # ---- القيمة ------------------------------------------------------------------------------
    def value(self) -> dt.date | None:
        self.commit_typed()                                   # ما كُتب ولم يُعتمد بعد (زرّ بلا تركيز مثلًا)
        return None if self.date() == NULL_DATE else self.date().toPython()

    def set_value(self, value: Any) -> None:
        self._typed = None
        if value is None:
            self.setDate(NULL_DATE)
        else:
            value = value.date() if isinstance(value, dt.datetime) else value
            self.setDate(QDate(value.year, value.month, value.day))

    def set_today(self) -> None:
        """التاريخ الافتراضي في البرنامج كلّه = اليوم (طلب المستخدم 2026-12-07)."""
        self.set_value(dt.date.today())


__all__ = ["NULL_DATE", "NullableDateEdit", "parse_typed_date"]
