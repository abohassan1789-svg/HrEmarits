"""نافذة البحث (F1) — منقولة من Itec: جدول يُصفّى أثناء الكتابة، والاختيار بالنقر المزدوج أو Enter.

``multi=True``: اختيار أكثر من صفّ بـ **Ctrl + نقرة** (صفًّا صفًّا) أو **Shift + نقرة** (من صفّ إلى صفّ
وكلّ ما بينهما) ← ``selected_ids`` بترتيب الجدول (و``selected_id`` = أوّلها)."""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from app.ui.common.data_table import Column, DataTable, Formatter
from app.ui.common.theme import TEXT_MUTED, toolbar_button_style


def _matches(row: dict, columns: Sequence[Column], text: str, formatter) -> bool:
    if not text:
        return True
    needle = text.casefold()
    return any(needle in str(formatter(k, row.get(k), row)).casefold() for k, _t in columns)


class LookupDialog(QDialog):
    def __init__(self, title: str, columns: Sequence[Column], rows: Sequence[dict],
                 formatter: Formatter | None = None, parent: QWidget | None = None, multi: bool = False,
                 choose_text: str = "اختيار", table_class: type[DataTable] = DataTable) -> None:
        """``choose_text`` نصّ زرّ الاختيار؛ وفي ``multi`` يُستبدل فيه ``{n}`` بعدد الصفوف المحدَّدة."""
        super().__init__(parent)
        self.multi = multi
        self.selected_ids: list[Any] = []
        self.setWindowTitle(f"بحث — {title}")
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(760, 520)
        self.all_rows = list(rows)
        self.selected_id: Any = None
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 اكتب للبحث…")
        layout.addWidget(self.search)
        self.table = table_class(columns, formatter=formatter)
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
        self.choose_text = choose_text
        choose = QPushButton(choose_text.replace("{n}", "0"))
        choose.setStyleSheet(toolbar_button_style("primary"))
        close = QPushButton("إغلاق")
        close.setStyleSheet(toolbar_button_style("exit"))
        self.choose_button = choose
        bottom.addWidget(choose)
        bottom.addWidget(close)
        layout.addLayout(bottom)

        if multi:
            self.table.itemSelectionChanged.connect(self._update_choose_text)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._choose)
        self.table.doubleClicked.connect(lambda _i: self._choose())
        choose.clicked.connect(self._choose)
        close.clicked.connect(self.reject)
        self._filter()
        self.search.setFocus()

    def _filter(self) -> None:
        text = self.search.text().strip()
        rows = [r for r in self.all_rows if _matches(r, self.table.columns, text, self.table.formatter)]
        self.table.set_rows(rows)
        if rows:
            self.table.select_index(0)
        self.count.setText(f"عدد السجلّات: {len(rows)}")

    def selected_count(self) -> int:
        return len({i.row() for i in self.table.selectionModel().selectedRows()})

    def _update_choose_text(self) -> None:
        self.choose_button.setText(self.choose_text.replace("{n}", str(self.selected_count())))

    def _choose(self) -> None:
        if self.multi:
            rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
            ids = [self.table.item(r, 0).data(Qt.UserRole) for r in rows if self.table.item(r, 0) is not None]
            if ids:
                self.selected_ids = ids
                self.selected_id = ids[0]
                self.accept()
                return
        record_id = self.table.current_id()
        if record_id is None:
            return
        self.selected_id = record_id
        self.selected_ids = [record_id]
        self.accept()
