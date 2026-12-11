"""قائمة منسدلة فيها بحث — من أحمد نور (2026-12-05)، ومعها قاعدة «أوّل 300 + عرض المزيد» (المرحلة 3-ب).

* قائمة قابلة للكتابة: تكتب جزءًا من النصّ فتظهر الخيارات التي **تحتويه** (لا التي تبدأ به فقط)، وتختار بالنقر أو
  بـ Enter؛ والسهم يعرض القائمة.
* لكلّ خيار «نصّ بحث» قد يزيد على النصّ الظاهر، فيُبحث به ولا يظهر في الخانة.
* ``value()`` قيمة الخيار المطابق للنصّ المكتوب، أو ``MISSING`` إن لم يطابق النصّ أيّ خيار.

**طريقتان للتعبئة:**

1. ``set_items(...)`` قائمة صغيرة جاهزة (كأحمد نور) — البحث فيها محلّيّ.
2. ``set_source(source, ...)`` مصدر بيانات (``LookupSource``، جدول في القاعدة): تُعرض **أوّل 300** وآخر القائمة
   خيار **«⬇ عرض المزيد»** يجلب الـ 300 التالية؛ و**الكتابة تبحث في القاعدة كلّها** (بعد توقّف قصير عن
   الكتابة) فتظهر أوّل 300 مطابقة وتحتها «عرض المزيد» إن بقي غيرها. والخيار المختار يبقى ظاهرًا ولو لم يكن
   في الصفحة المعروضة.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable

from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtWidgets import QComboBox, QCompleter, QWidget

from app.services.lookup_source import LookupSource

SEARCH_ROLE = Qt.UserRole + 1
MISSING = object()                                     # النصّ المكتوب لا يطابق أيّ خيار


class _More:
    """قيمة خيار «عرض المزيد» (ليست قيمة سجلّ)."""

    def __repr__(self) -> str:
        return "<عرض المزيد>"


MORE = _More()
MORE_TEXT = "⬇ عرض المزيد ({n})"
SEARCH_DELAY_MS = 250


class _SearchCompleter(QCompleter):
    """يبحث بـ ``SEARCH_ROLE`` ويكتب في الخانة النصَّ الظاهر لا نصَّ البحث (و«عرض المزيد» لا يكتب شيئًا)."""

    def __init__(self, combo: "SearchCombo") -> None:
        super().__init__(combo.model(), combo)
        self.combo = combo

    def pathFromIndex(self, index: QModelIndex) -> str:  # noqa: N802 - اسم Qt
        if index.data(Qt.UserRole) is MORE:
            return self.combo.filter_text
        return str(index.data(Qt.DisplayRole) or "")


class SearchCombo(QComboBox):
    def __init__(self, parent: QWidget | None = None, placeholder: str = "🔍 اكتب للبحث…") -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setMaxVisibleItems(14)
        self.lineEdit().setPlaceholderText(placeholder)
        completer = _SearchCompleter(self)
        completer.setCompletionRole(SEARCH_ROLE)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setMaxVisibleItems(12)
        self.setCompleter(completer)
        # مصدر البيانات (الطريقة 2)
        self.source: LookupSource | None = None
        self._value_key = "id"
        self._text_fn: Callable[[dict], str] = lambda r: str(r)
        self._search_fn: Callable[[dict], str] = lambda _r: ""
        self.filter_text = ""                          # نصّ البحث الذي جُلبت به الصفحات المعروضة
        self.loaded = 0                                # عدد سجلّات المصدر المعروضة (دون «عرض المزيد»)
        self.total = 0
        self.search_delay_ms = SEARCH_DELAY_MS
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self.search(self.lineEdit().text()))
        self.lineEdit().textEdited.connect(self._on_text_edited)
        self._last_real_index = -1
        self.activated.connect(self._on_activated)
        self.currentIndexChanged.connect(self._remember_index)
        completer.activated[QModelIndex].connect(self._on_completer_activated)

    # ---- الطريقة 1: قائمة جاهزة -------------------------------------------------
    def set_items(self, items: Iterable[tuple[Any, str, str]]) -> None:
        """``(القيمة، النصّ الظاهر، نصّ البحث)`` لكلّ خيار؛ ويبقى الخيار المختار إن وُجد."""
        self.source = None
        current = self.value()
        self.blockSignals(True)
        self.clear()
        for value, text, search in items:
            self._add(value, text, search)
        self.blockSignals(False)
        if current is not MISSING:
            self.set_value(current)

    def _add(self, value: Any, text: str, search: str = "", row: int | None = None) -> None:
        if row is None:
            self.addItem(text, value)
            row = self.count() - 1
        else:
            self.insertItem(row, text, value)
        self.setItemData(row, f"{text} {search or ''}", SEARCH_ROLE)

    # ---- الطريقة 2: مصدر بيانات (أوّل 300 + عرض المزيد) ----------------------------
    def set_source(self, source: LookupSource, text_fn: Callable[[dict], str],
                   search_fn: Callable[[dict], str] | None = None, value_key: str | None = None) -> None:
        """``text_fn(row)`` النصّ الظاهر للخيار، و``search_fn(row)`` نصّ بحث إضافيّ (مثل الكود)."""
        current = self.value()
        self.source = source
        self._value_key = value_key or source.id_key
        self._text_fn = text_fn
        self._search_fn = search_fn or (lambda _r: "")
        self._fill_page("", keep_text=False)
        if current is not MISSING:
            self.set_value(current)

    def _row_value(self, row: dict) -> Any:
        return row.get(self._value_key)

    def _more_index(self) -> int:
        last = self.count() - 1
        return last if last >= 0 and self.itemData(last) is MORE else -1

    def _paint_more(self) -> None:
        index = self._more_index()
        left = max(0, self.total - self.loaded)
        if not left:
            if index >= 0:
                self.removeItem(index)
            return
        text = MORE_TEXT.format(n=min(left, self.source.page_size if self.source else left))
        if index < 0:
            self.addItem(text, MORE)
            index = self.count() - 1
        self.setItemText(index, text)
        self.setItemData(index, self.filter_text, SEARCH_ROLE)     # يظهر في قائمة الإكمال مع أيّ نصّ مكتوب

    def _fill_page(self, text: str, keep_text: bool) -> None:
        """الصفحة الأولى للنصّ ``text`` من القاعدة كلّها؛ ويبقى الخيار المختار (إن وُجد) أوّلَ القائمة."""
        if self.source is None:
            return
        typed, cursor = self.lineEdit().text(), self.lineEdit().cursorPosition()
        current = self.value() if not keep_text else MISSING
        current_row = None
        if current is not MISSING:
            index = self.findData(current)
            current_row = (self.itemText(index), self.itemData(index, SEARCH_ROLE)) if index >= 0 else None
        self.filter_text = text.strip()
        rows = self.source.fetch(self.filter_text, None, 0)
        self.total = self.source.count(self.filter_text) if len(rows) >= self.source.page_size else len(rows)
        self.loaded = len(rows)
        self.blockSignals(True)
        self.clear()
        for row in rows:
            self._add(self._row_value(row), self._text_fn(row), self._search_fn(row))
        if current_row is not None and self.findData(current) < 0:  # المختار خارج الصفحة: يبقى ظاهرًا
            self.insertItem(0, current_row[0], current)
            self.setItemData(0, current_row[1], SEARCH_ROLE)
        self._paint_more()
        if keep_text:
            self.setCurrentIndex(-1)
            self.setEditText(typed)
            self.lineEdit().setCursorPosition(cursor)
        elif current is not MISSING:
            self.setCurrentIndex(self.findData(current))
        else:
            self.setCurrentIndex(-1)
            self.setEditText("")
        self.blockSignals(False)

    def search(self, text: str) -> None:
        """بحث في القاعدة كلّها بالنصّ المكتوب (يُستدعى بعد توقّف قصير عن الكتابة)."""
        self._timer.stop()
        if self.source is None:
            return
        self._fill_page(text, keep_text=True)
        if text.strip() and self.isVisible():
            self.completer().setCompletionPrefix(text.strip())
            self.completer().complete()

    def load_more(self) -> int:
        """«عرض المزيد»: الـ 300 التالية للنصّ نفسه (قبل خيار «عرض المزيد»). يُعيد عدد ما أُضيف."""
        if self.source is None or self.loaded >= self.total:
            return 0
        rows = self.source.fetch(self.filter_text, None, self.loaded)
        self.blockSignals(True)
        typed = self.lineEdit().text()
        index = self.currentIndex()
        at = self._more_index() if self._more_index() >= 0 else self.count()
        known = {self.itemData(i) for i in range(self.count())}
        added = 0
        for row in rows:
            if self._row_value(row) in known:                   # المختار المُضاف أوّل القائمة
                continue
            self._add(self._row_value(row), self._text_fn(row), self._search_fn(row), row=at + added)
            added += 1
        self.loaded += len(rows)
        if not rows:
            self.total = self.loaded
        self._paint_more()
        self.setCurrentIndex(index if index != self._more_index() else -1)
        if index < 0 or self.itemData(index) is MORE:
            self.setEditText(typed if typed != self.itemText(self._more_index()) else "")
        self.blockSignals(False)
        return added

    def _on_text_edited(self, text: str) -> None:
        if self.source is None:
            return
        if self.search_delay_ms <= 0:
            self.search(text)
        else:
            self._timer.start(self.search_delay_ms)

    def _remember_index(self, index: int) -> None:
        if index < 0 or self.itemData(index) is not MORE:
            self._last_real_index = index

    def _on_activated(self, index: int) -> None:
        if self.itemData(index) is MORE:
            previous = self._last_real_index
            self.load_more()
            self.blockSignals(True)
            self.setCurrentIndex(previous if 0 <= previous < self.count() and self.itemData(previous)
                                 is not MORE else -1)
            if self.currentIndex() < 0:
                self.setEditText(self.filter_text)
            self.blockSignals(False)
            if self.isVisible():
                QTimer.singleShot(0, self.showPopup)

    def _on_completer_activated(self, index: QModelIndex) -> None:
        if index.data(Qt.UserRole) is MORE:
            self.load_more()
            self.setEditText(self.filter_text)
            if self.isVisible():
                self.completer().setCompletionPrefix(self.filter_text)
                QTimer.singleShot(0, self.completer().complete)

    # ---- القيمة ---------------------------------------------------------------------
    def set_value(self, value: Any) -> None:
        index = self.findData(value)
        if index < 0 and value is not None and self.source is not None:
            row = self.source.get(value)                     # المختار ليس في الصفحة المعروضة
            if row is not None:
                self.blockSignals(True)
                self._add(self._row_value(row), self._text_fn(row), self._search_fn(row), row=0)
                self.blockSignals(False)
                index = 0
        self.setCurrentIndex(index)
        self._last_real_index = index
        if index < 0:
            self.setEditText("")

    def value(self) -> Any:
        text = self.currentText().strip()
        index = self.currentIndex()
        if index >= 0 and self.itemData(index) is not MORE and self.itemText(index).strip() == text:
            return self.itemData(index)
        for i in range(self.count()):
            if text and self.itemData(i) is not MORE and self.itemText(i).strip().casefold() == text.casefold():
                return self.itemData(i)
        return MISSING


__all__ = ["MISSING", "MORE", "SEARCH_ROLE", "SearchCombo"]
