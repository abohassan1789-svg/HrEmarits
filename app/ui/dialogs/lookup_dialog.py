"""نافذة البحث — من نافذة F1 في أحمد نور، مطوَّرة للموارد البشرية (المرحلة 3-ب).

* **مصدر بيانات** (``LookupSource``): جدول في القاعدة أو قائمة في الذاكرة بالواجهة نفسها.
* **أوّل 300 + «عرض المزيد»** (قرار المستخدم 2026-12-11): تُعرض أوّل 300 سجلّ، وتحت الجدول «المعروض N من M»
  وزرّ «عرض المزيد» يجلب الـ 300 التالية؛ و**البحث بالكتابة يجري في القاعدة كلّها** لا في المعروض فقط.
* **أيّ جزء من النصّ** يُظهر كلّ ما يحتويه؛ و**مجال البحث** (البديل 2 الذي اختاره المستخدم): «الكلّ» أو حقل
  واحد (الكود / الرقم الوظيفي / الاسم…) بأزرار بجانب خانة البحث.
* الاختيار بالنقر المزدوج أو Enter؛ والسهمان ↑↓ في خانة البحث يتنقّلان في الجدول.

``multi=True``: اختيار أكثر من صفّ بـ **Ctrl + نقرة** (صفًّا صفًّا) أو **Shift + نقرة** (من صفّ إلى صفّ
وكلّ ما بينهما) ← ``selected_ids`` بترتيب الجدول (و``selected_id`` = أوّلها).

التوافق مع أحمد نور: ``LookupDialog(title, columns, rows, formatter, parent)`` ما زالت تعمل (قائمة في الذاكرة،
والبحث فوريّ دون أزرار مجال البحث).
"""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from app.services.lookup_source import ListLookupSource, LookupSource
from app.ui.common import messages
from app.ui.common.data_table import Column, DataTable, Formatter
from app.ui.common.theme import BORDER_INPUT, GREEN, TEXT, TEXT_MUTED, toolbar_button_style

ALL_FIELDS = ""                                       # مجال البحث «الكلّ»
DB_SEARCH_DELAY_MS = 250
DIALOG_SIZE = (1080, 620)                             # أعرض من نافذة أحمد نور (طلب المستخدم 2026-12-11)
COLUMN_PADDING = 28                              # انتظار بعد آخر حرف قبل الاستعلام (لا استعلام مع كلّ حرف)

_SCOPE_STYLE = (
    f"QPushButton {{ background:#FFFFFF; color:{TEXT}; border:1px solid {BORDER_INPUT}; border-radius:13px; "
    "padding:3px 12px; font-weight:700; }"
    f"QPushButton:checked {{ background:{GREEN}; color:#FFFFFF; border-color:{GREEN}; }}")


class LookupDialog(QDialog):
    def __init__(self, title: str, columns: Sequence[Column], rows: Sequence[dict] | None = None,
                 formatter: Formatter | None = None, parent: QWidget | None = None, multi: bool = False,
                 choose_text: str = "اختيار", table_class: type[DataTable] = DataTable,
                 source: LookupSource | None = None, show_scopes: bool | None = None,
                 search_delay_ms: int | None = None, initial_text: str = "",
                 stretch_key: str | None = None) -> None:
        """``rows`` قائمة جاهزة (كأحمد نور)، أو ``source`` مصدر بيانات (جدول في القاعدة) — أحدهما.
        ``stretch_key`` العمود الذي يأخذ بقيّة العرض (مثل الاسم)، والبقيّة على قدر محتواها؛ ودونه يتمدّد الأخير.
        ``choose_text`` نصّ زرّ الاختيار؛ وفي ``multi`` يُستبدل فيه ``{n}`` بعدد الصفوف المحدَّدة."""
        super().__init__(parent)
        explicit_source = source is not None
        self.source: LookupSource = source or ListLookupSource(
            rows or [], keys=[k for k, _t in columns], formatter=formatter)
        self.multi = multi
        self.selected_ids: list[Any] = []
        self.selected_id: Any = None
        self.selected_row: dict | None = None
        self.loaded: list[dict] = []
        self.total = 0
        self.setWindowTitle(f"بحث — {title}")
        self.setLayoutDirection(Qt.RightToLeft)
        self.stretch_key = stretch_key
        self.resize(*DIALOG_SIZE)
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 اكتب أيّ جزء للبحث…")
        top.addWidget(self.search, 1)
        self.scope_group = QButtonGroup(self)
        self.scope_group.setExclusive(True)
        self.scope_buttons: dict[str, QPushButton] = {}
        if show_scopes is None:
            show_scopes = explicit_source and len(self.source.search_fields) > 1
        if show_scopes:
            for key, label in [(ALL_FIELDS, "الكلّ")] + [(f.key, f.label) for f in self.source.search_fields]:
                button = QPushButton(label)
                button.setCheckable(True)
                button.setCursor(Qt.PointingHandCursor)
                button.setFocusPolicy(Qt.NoFocus)
                button.setStyleSheet(_SCOPE_STYLE)
                self.scope_group.addButton(button)
                self.scope_buttons[key] = button
                top.addWidget(button)
            self.scope_buttons[ALL_FIELDS].setChecked(True)
        layout.addLayout(top)

        self.table = table_class(columns, id_key=self.source.id_key, formatter=formatter)
        layout.addWidget(self.table, 1)
        if multi:
            self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)

        bottom = QHBoxLayout()
        self.count = QLabel("")
        self.count.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
        bottom.addWidget(self.count, 1)
        if multi:
            hint = QLabel("Ctrl + نقرة = صفًّا صفًّا · Shift + نقرة = من صفّ إلى صفّ")
            hint.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
            bottom.addWidget(hint)
        self.more_button = QPushButton("عرض المزيد")
        self.more_button.setStyleSheet(toolbar_button_style("refresh"))
        self.more_button.setCursor(Qt.PointingHandCursor)
        bottom.addWidget(self.more_button)
        self.choose_text = choose_text
        choose = QPushButton(choose_text.replace("{n}", "0"))
        choose.setStyleSheet(toolbar_button_style("primary"))
        close = QPushButton("إغلاق")
        close.setStyleSheet(toolbar_button_style("exit"))
        self.choose_button = choose
        bottom.addWidget(choose)
        bottom.addWidget(close)
        layout.addLayout(bottom)

        if search_delay_ms is None:
            search_delay_ms = DB_SEARCH_DELAY_MS if explicit_source else 0
        self.search_delay_ms = search_delay_ms
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.run_search)

        if multi:
            self.table.itemSelectionChanged.connect(self._update_choose_text)
        self.search.textChanged.connect(self._schedule_search)
        self.search.returnPressed.connect(self._choose)
        self.search.installEventFilter(self)
        self.scope_group.buttonClicked.connect(lambda _b: self.run_search())
        self.table.doubleClicked.connect(lambda _i: self._choose())
        self.more_button.clicked.connect(self.load_more)
        choose.clicked.connect(self._choose)
        close.clicked.connect(self.reject)
        if initial_text:
            self.search.blockSignals(True)
            self.search.setText(initial_text)
            self.search.blockSignals(False)
        self.run_search()
        self.search.setFocus()

    # ---- البحث والصفحات -----------------------------------------------------
    def current_field(self) -> str | None:
        """مفتاح مجال البحث المختار (``None`` = الكلّ)."""
        for key, button in self.scope_buttons.items():
            if button.isChecked():
                return key or None
        return None

    def set_field(self, key: str | None) -> None:
        button = self.scope_buttons.get(key or ALL_FIELDS)
        if button is not None:
            button.setChecked(True)
            self.run_search()

    def _schedule_search(self) -> None:
        if self.search_delay_ms <= 0:
            self.run_search()
        else:
            self._timer.start(self.search_delay_ms)

    def run_search(self) -> None:
        """الصفحة الأولى للنصّ المكتوب ومجال البحث (من القاعدة كلّها)."""
        self._timer.stop()
        text, field = self.search.text().strip(), self.current_field()
        try:
            rows = self.source.fetch(text, field, 0)
            total = self.source.count(text, field) if len(rows) >= self.source.page_size else len(rows)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر البحث", exc)
            rows, total = [], 0
        self.loaded, self.total = list(rows), total
        self.table.set_rows(self.loaded)
        self._fit_columns()
        if self.loaded:
            self.table.select_index(0)
        self._update_footer()

    def load_more(self) -> int:
        """«عرض المزيد»: الصفحة التالية تُضاف تحت المعروض، ويبقى الصفّ المختار. يُعيد عدد ما أُضيف."""
        if self._timer.isActive():
            self.run_search()
        if len(self.loaded) >= self.total:
            return 0
        current = self.table.selected_index()
        try:
            more = self.source.fetch(self.search.text().strip(), self.current_field(), len(self.loaded))
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر البحث", exc)
            return 0
        if not more:                                   # حُذفت سجلّات بعد العدّ
            self.total = len(self.loaded)
            self._update_footer()
            return 0
        first_new = len(self.loaded)
        self.loaded.extend(more)
        self.table.set_rows(self.loaded)
        self._fit_columns()
        self.table.select_index(max(0, current))
        self.table.scrollToItem(self.table.item(first_new, 0))
        self._update_footer()
        return len(more)

    def _fit_columns(self) -> None:
        """عمود ``stretch_key`` (الاسم) يأخذ بقيّة العرض، وكلّ عمود آخر (القسم…) على قدر محتواه فقط."""
        keys = [k for k, _t in self.table.columns]
        if self.stretch_key not in keys:
            return
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        for index, key in enumerate(keys):
            if key == self.stretch_key:
                header.setSectionResizeMode(index, QHeaderView.Stretch)
            else:
                header.setSectionResizeMode(index, QHeaderView.Interactive)
                self.table.resizeColumnToContents(index)
                self.table.setColumnWidth(index, self.table.columnWidth(index) + COLUMN_PADDING)

    def remaining(self) -> int:
        return max(0, self.total - len(self.loaded))

    def _update_footer(self) -> None:
        shown = len(self.loaded)
        self.count.setText(f"عدد السجلّات: {shown}" if shown >= self.total
                           else f"المعروض {shown} من {self.total}")
        left = self.remaining()
        self.more_button.setText(f"عرض المزيد ({min(left, self.source.page_size)})" if left else "عرض المزيد")
        self.more_button.setVisible(left > 0)

    # ---- لوحة المفاتيح -------------------------------------------------------
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 - اسم Qt
        if obj is self.search and event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Down, Qt.Key_Up):
            if self.table.rowCount():
                step = 1 if event.key() == Qt.Key_Down else -1
                row = min(max(0, self.table.selected_index() + step), self.table.rowCount() - 1)
                self.table.select_index(row)
            return True
        return super().eventFilter(obj, event)

    # ---- الاختيار ------------------------------------------------------------
    def selected_count(self) -> int:
        return len({i.row() for i in self.table.selectionModel().selectedRows()})

    def _update_choose_text(self) -> None:
        self.choose_button.setText(self.choose_text.replace("{n}", str(self.selected_count())))

    def _choose(self) -> None:
        if self._timer.isActive():                    # Enter قبل انتهاء الانتظار: يُبحث بالنصّ الأخير أوّلًا
            self.run_search()
        if self.multi:
            rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
            ids = [self.table.item(r, 0).data(Qt.UserRole) for r in rows if self.table.item(r, 0) is not None]
            if ids:
                self.selected_ids = ids
                self.selected_id = ids[0]
                self.selected_row = self.table.rows[rows[0]]
                self.accept()
                return
        record_id = self.table.current_id()
        if record_id is None:
            return
        self.selected_id = record_id
        self.selected_ids = [record_id]
        self.selected_row = self.table.current_row_data()
        self.accept()


__all__ = ["LookupDialog", "ALL_FIELDS", "DB_SEARCH_DELAY_MS", "DIALOG_SIZE"]
