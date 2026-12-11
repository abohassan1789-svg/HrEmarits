"""حقل اختيار بأيقونة بحث 🔍 (المرحلة 3-ب) — لاختيار الموظف في كلّ الشاشات بدل القائمة المنسدلة (القرار 2).

الشكل: ``[الرقم] [الاسم — للقراءة فقط] [🔍] [✖]``

* **الرقم** (مثل الرقم الوظيفي) يُكتب يدويًّا ثم Enter: إن طابق سجلًّا واحدًا بالضبط اختير، وإلا فُتحت نافذة البحث
  وفيها النصّ المكتوب. وعند مغادرة الخانة دون Enter: يُختار إن طابق تمامًا، وإلا يرجع الرقم السابق.
* **🔍** (أو F2 داخل الحقل) يفتح نافذة البحث (``LookupDialog``) على مصدر البيانات نفسه: أوّل 300 + «عرض المزيد»،
  والبحث بالكود أو الرقم أو الاسم — أيّ جزء من النصّ — والاختيار بالنقر المزدوج أو Enter.
* **✖** يمسح الاختيار.
* ``value()`` رقم السجلّ (id) أو ``None``؛ و``record()`` الصفّ كاملًا؛ والإشارة ``changed`` عند تغيّر الاختيار.

مكوّن عامّ يأخذ مصدر بيانات (``LookupSource``)، فيُربط بجدول ``hr.employees`` عند إنشائه في المرحلة 4
(وبأيّ جدول آخر يُختار منه بالطريقة نفسها).
"""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QToolButton, QWidget

from app.services.lookup_source import LookupSource
from app.ui.common import messages
from app.ui.common.data_table import Column, Formatter
from app.ui.common.theme import BG_READONLY, BORDER_INPUT, GREEN, GREEN_DARK


class LookupField(QWidget):
    changed = Signal(object)                           # رقم السجلّ المختار (أو None)

    def __init__(self, source: LookupSource, title: str, columns: Sequence[Column], key_field: str,
                 display_field: str, formatter: Formatter | None = None, parent: QWidget | None = None,
                 key_placeholder: str = "الرقم", display_placeholder: str = "اضغط 🔍 للبحث",
                 key_width: int = 90) -> None:
        super().__init__(parent)
        self.source = source
        self.title = title
        self.columns = list(columns)
        self.key_field = key_field
        self.display_field = display_field
        self.formatter = formatter
        self._value: Any = None
        self._record: dict | None = None
        self.dialog = None
        self.setLayoutDirection(Qt.RightToLeft)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText(key_placeholder)
        self.key_edit.setFixedWidth(key_width)
        self.key_edit.setAlignment(Qt.AlignCenter)
        self.name_edit = QLineEdit()
        self.name_edit.setReadOnly(True)
        self.name_edit.setFocusPolicy(Qt.NoFocus)
        self.name_edit.setPlaceholderText(display_placeholder)
        self.name_edit.setStyleSheet(f"QLineEdit {{ background:{BG_READONLY}; }}")
        self.search_button = QToolButton()
        self.search_button.setText("🔍")
        self.search_button.setToolTip(f"بحث — {title} (F2)")
        self.search_button.setCursor(Qt.PointingHandCursor)
        self.search_button.setStyleSheet(
            f"QToolButton {{ background:{GREEN}; color:#FFFFFF; border:1px solid {GREEN}; border-radius:6px; "
            f"padding:4px 9px; }} QToolButton:hover {{ background:{GREEN_DARK}; }}"
            f"QToolButton:disabled {{ background:{BORDER_INPUT}; border-color:{BORDER_INPUT}; }}")
        self.clear_button = QToolButton()
        self.clear_button.setText("✖")
        self.clear_button.setToolTip("مسح الاختيار")
        self.clear_button.setCursor(Qt.PointingHandCursor)
        layout.addWidget(self.key_edit)
        layout.addWidget(self.name_edit, 1)
        layout.addWidget(self.search_button)
        layout.addWidget(self.clear_button)

        self.key_edit.returnPressed.connect(self._on_return)
        self.key_edit.editingFinished.connect(self._on_editing_finished)
        self.search_button.clicked.connect(lambda: self.open_dialog())
        self.clear_button.clicked.connect(lambda: self.set_value(None))
        self.shortcut = QShortcut(QKeySequence("F2"), self)
        self.shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.shortcut.activated.connect(lambda: self.open_dialog(self._typed_text()))

    # ---- القيمة ---------------------------------------------------------------
    def value(self) -> Any:
        return self._value

    def record(self) -> dict | None:
        return self._record

    def set_value(self, record_id: Any, record: dict | None = None) -> bool:
        """يختار السجلّ برقمه (``record`` إن كان الصفّ جاهزًا فلا يُجلب من جديد). يُعيد هل وُجد."""
        if record_id is not None and record is None:
            try:
                record = self.source.get(record_id)
            except Exception as exc:  # noqa: BLE001
                messages.show_error(self, "تعذّر تحميل السجلّ", exc)
                record = None
        if record_id is None or record is None:
            changed = self._value is not None
            self._value, self._record = None, None
            self.key_edit.clear()
            self.name_edit.clear()
            if changed:
                self.changed.emit(None)
            return record_id is None
        changed = record_id != self._value
        self._value, self._record = record_id, record
        self._show(record)
        if changed:
            self.changed.emit(record_id)
        return True

    def _text_of(self, key: str, record: dict) -> str:
        value = record.get(key)
        if self.formatter is not None:
            return str(self.formatter(key, value, record))
        return "" if value is None else str(value)

    def _show(self, record: dict) -> None:
        self.key_edit.setText(self._text_of(self.key_field, record))
        self.name_edit.setText(self._text_of(self.display_field, record))
        self.name_edit.setCursorPosition(0)

    def _typed_text(self) -> str:
        text = self.key_edit.text().strip()
        current = self._text_of(self.key_field, self._record) if self._record else ""
        return "" if text == current else text

    # ---- الكتابة اليدوية --------------------------------------------------------
    def _exact(self, text: str) -> dict | None:
        try:
            rows = self.source.find_exact(self.key_field, text)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر البحث", exc)
            return None
        return rows[0] if len(rows) == 1 else None

    def _on_return(self) -> None:
        text = self.key_edit.text().strip()
        if not text:
            self.set_value(None)
            return
        if self._record is not None and text == self._text_of(self.key_field, self._record):
            return
        row = self._exact(text)
        if row is not None:
            self.set_value(row.get(self.source.id_key), row)
        else:
            self.open_dialog(text)

    def _on_editing_finished(self) -> None:
        """مغادرة الخانة دون Enter: يُختار إن طابق تمامًا، وإلا يرجع ما كان (لا نافذة عند مجرّد الانتقال)."""
        if self.dialog is not None and self.dialog.isVisible():
            return
        text = self.key_edit.text().strip()
        if not text:
            self.set_value(None)
            return
        if self._record is not None and text == self._text_of(self.key_field, self._record):
            return
        row = self._exact(text)
        if row is not None:
            self.set_value(row.get(self.source.id_key), row)
        elif self._record is not None:
            self._show(self._record)
        else:
            self.key_edit.clear()

    # ---- نافذة البحث -----------------------------------------------------------
    def make_dialog(self, text: str = ""):  # noqa: ANN201 - LookupDialog
        from app.ui.dialogs.lookup_dialog import LookupDialog

        return LookupDialog(self.title, self.columns, formatter=self.formatter, parent=self, source=self.source,
                            initial_text=text, stretch_key=self.display_field)   # الاسم أعرض، والقسم على قدره

    def open_dialog(self, text: str = "") -> bool:
        """يفتح نافذة البحث (وفيها ``text`` إن وُجد)؛ يُعيد هل اختير سجلّ."""
        if not self.isEnabled():
            return False
        self.dialog = self.make_dialog(text)
        try:
            if self.dialog.exec() and self.dialog.selected_id is not None:
                self.set_value(self.dialog.selected_id, self.dialog.selected_row)
                return True
            if self._record is not None:                  # أُغلقت دون اختيار: يرجع الرقم السابق
                self._show(self._record)
            elif self.key_edit.text().strip():
                self.key_edit.clear()
            return False
        finally:
            self.dialog = None


__all__ = ["LookupField"]
