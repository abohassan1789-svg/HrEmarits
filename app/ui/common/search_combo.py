"""قائمة منسدلة فيها بحث (طلب المستخدم 2026-12-05) — للمشروع والوحدة والصنف في نافذة الأصناف وجدول البنود.

* قائمة قابلة للكتابة: تكتب جزءًا من النصّ فتظهر الخيارات التي **تحتويه** (لا التي تبدأ به فقط)، وتختار بالنقر أو
  بـ Enter؛ والسهم يعرض القائمة كاملةً.
* لكلّ خيار «نصّ بحث» قد يزيد على النصّ الظاهر (مثلًا اسم عميل المشروع)، فيُبحث به ولا يظهر في الخانة.
* ``value()`` قيمة الخيار المطابق للنصّ المكتوب، أو ``MISSING`` إن لم يطابق النصّ أيّ خيار.
"""

from __future__ import annotations

from typing import Any, Iterable

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import QComboBox, QCompleter, QWidget

SEARCH_ROLE = Qt.UserRole + 1
MISSING = object()                                     # النصّ المكتوب لا يطابق أيّ خيار


class _SearchCompleter(QCompleter):
    """يبحث بـ ``SEARCH_ROLE`` ويكتب في الخانة النصَّ الظاهر لا نصَّ البحث."""

    def pathFromIndex(self, index: QModelIndex) -> str:  # noqa: N802 - اسم Qt
        return str(index.data(Qt.DisplayRole) or "")


class SearchCombo(QComboBox):
    def __init__(self, parent: QWidget | None = None, placeholder: str = "🔍 اكتب للبحث…") -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setMaxVisibleItems(14)
        self.lineEdit().setPlaceholderText(placeholder)
        completer = _SearchCompleter(self.model(), self)
        completer.setCompletionRole(SEARCH_ROLE)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setMaxVisibleItems(12)
        self.setCompleter(completer)

    def set_items(self, items: Iterable[tuple[Any, str, str]]) -> None:
        """``(القيمة، النصّ الظاهر، نصّ البحث)`` لكلّ خيار؛ ويبقى الخيار المختار إن وُجد."""
        current = self.value()
        self.blockSignals(True)
        self.clear()
        for value, text, search in items:
            self.addItem(text, value)
            self.setItemData(self.count() - 1, f"{text} {search or ''}", SEARCH_ROLE)
        self.blockSignals(False)
        if current is not MISSING:
            self.set_value(current)

    def set_value(self, value: Any) -> None:
        index = self.findData(value)
        self.setCurrentIndex(index)
        if index < 0:
            self.setEditText("")

    def value(self) -> Any:
        text = self.currentText().strip()
        index = self.currentIndex()
        if index >= 0 and self.itemText(index).strip() == text:
            return self.itemData(index)
        index = self.findText(text, Qt.MatchFixedString)
        return self.itemData(index) if index >= 0 else MISSING


__all__ = ["MISSING", "SEARCH_ROLE", "SearchCombo"]
