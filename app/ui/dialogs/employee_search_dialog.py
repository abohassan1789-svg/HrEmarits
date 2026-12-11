"""نافذة البحث عن موظف (F1) في «ملف الموظفين» — طلب المستخدم مع النموذج 1 (2026-12-11).

```
┌ بحث — ملف الموظفين ─────────────────────────────────────────────────────────────────┐
│ الكود [▼]   اسم الموظف [اكتب أيّ جزء…]   القسم [▼]   المهنة [▼]   الجنسية [▼]   [مسح] │
│ ╔ الكود ╤ اسم الموظف (أعرض) ═══════════════╤ القسم ╤ المهنة ╤ الجنسية ╗             │
│ المعروض 300 من N                                    [عرض المزيد] [اختيار] [إغلاق]   │
└───────────────────────────────────────────────────────────────────────────────────┘
```

* **نافذة عريضة**، وعمود اسم الموظف أعرض من غيره (يأخذ بقيّة العرض).
* **الكود والقسم والمهنة والجنسية قوائم منسدلة** للتصفية (أوّل 300 + «عرض المزيد»، والكتابة فيها تبحث)، و**اسم
  الموظف خانة كتابة** (أيّ جزء من الاسم). القائمة الفارغة = «الكلّ».
* **الفلاتر تجتمع معًا (AND)**، والبحث في القاعدة كلّها، وأوّل 300 + «عرض المزيد».
* الاختيار بالنقر المزدوج أو Enter؛ والسهمان ↑↓ في خانة الاسم يتنقّلان في الجدول.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

from app.ui.common import messages
from app.ui.common.data_table import DataTable
from app.ui.common.search_combo import MISSING, SearchCombo
from app.ui.common.theme import TEXT_MUTED, toolbar_button_style

DIALOG_SIZE = (1280, 700)
SEARCH_DELAY_MS = 250
COLUMNS = [("id", "الكود"), ("full_name", "اسم الموظف"), ("department_name", "القسم (الإدارة)"),
           ("profession_name", "المهنة"), ("nationality_name", "الجنسية")]
NAME_COLUMN = 1
SIDE_WIDTH = 190                      # عرض الأعمدة الأخرى (القسم · المهنة · الجنسية)
CODE_WIDTH = 90
NO_MATCH = object()                   # نصّ مكتوب في قائمة لا يطابق أيّ خيار ← لا نتائج


class EmployeeSearchDialog(QDialog):
    def __init__(self, source, parent: QWidget | None = None, search_delay_ms: int = SEARCH_DELAY_MS,  # noqa: ANN001
                 current_id: Any = None) -> None:
        """``source`` = ``EmployeeSearchSource`` (fetch/count بالفلاتر، ومصادر القوائم)."""
        super().__init__(parent)
        self.source = source
        self.selected_id: Any = None
        self.selected_row: dict | None = None
        self.loaded: list[dict] = []
        self.total = 0
        self.search_delay_ms = search_delay_ms
        self.setWindowTitle("بحث — ملف الموظفين")
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(*DIALOG_SIZE)
        layout = QVBoxLayout(self)

        filters = QGridLayout()
        filters.setHorizontalSpacing(8)
        filters.setVerticalSpacing(4)
        self.code = SearchCombo(placeholder="الكلّ")
        self.code.set_source(source.code_source(), text_fn=lambda r: str(r["id"]),
                             search_fn=lambda r: r.get("full_name") or "")
        self.name = QLineEdit()
        self.name.setPlaceholderText("🔍 اكتب أيّ جزء من الاسم…")
        self.name.setClearButtonEnabled(True)
        self.department = self._ref_combo("department_id")
        self.profession = self._ref_combo("profession_id")
        self.nationality = self._ref_combo("nationality_id")
        self.clear_button = QPushButton("مسح الفلاتر")
        self.clear_button.setStyleSheet(toolbar_button_style("cancel"))
        self.clear_button.setCursor(Qt.PointingHandCursor)
        self.clear_button.clicked.connect(self.clear_filters)
        fields = [("الكود", self.code, 1), ("اسم الموظف", self.name, 3), ("القسم (الإدارة)", self.department, 2),
                  ("المهنة", self.profession, 2), ("الجنسية", self.nationality, 2)]
        for column, (title, widget, stretch) in enumerate(fields):
            label = QLabel(title)
            label.setStyleSheet("font-weight:800;")
            filters.addWidget(label, 0, column)
            filters.addWidget(widget, 1, column)
            filters.setColumnStretch(column, stretch)
        filters.addWidget(self.clear_button, 1, len(fields))
        layout.addLayout(filters)

        self.table = DataTable(COLUMNS)
        layout.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.count = QLabel("")
        self.count.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
        bottom.addWidget(self.count, 1)
        self.more_button = QPushButton("عرض المزيد")
        self.more_button.setStyleSheet(toolbar_button_style("refresh"))
        self.more_button.setCursor(Qt.PointingHandCursor)
        self.more_button.clicked.connect(self.load_more)
        self.choose_button = QPushButton("اختيار")
        self.choose_button.setStyleSheet(toolbar_button_style("primary"))
        self.choose_button.clicked.connect(self._choose)
        close = QPushButton("إغلاق")
        close.setStyleSheet(toolbar_button_style("exit"))
        close.clicked.connect(self.reject)
        for button in (self.more_button, self.choose_button, close):
            bottom.addWidget(button)
        layout.addLayout(bottom)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.run_search)
        self.name.textChanged.connect(self._schedule)
        self.name.returnPressed.connect(self._choose)
        self.name.installEventFilter(self)
        for combo in (self.code, self.department, self.profession, self.nationality):
            combo.currentIndexChanged.connect(lambda _i: self.run_search())
            combo.lineEdit().editingFinished.connect(self.run_search)
        self.table.doubleClicked.connect(lambda _i: self._choose())
        self.run_search()
        if current_id is not None:
            self.table.select_id(current_id)
        self.name.setFocus()

    def _ref_combo(self, column: str) -> SearchCombo:
        combo = SearchCombo(placeholder="الكلّ")
        combo.set_source(self.source.reference_source(column), text_fn=lambda r: r.get("name") or "")
        return combo

    # ---- الفلاتر ---------------------------------------------------------------------------
    @staticmethod
    def _combo_value(combo: SearchCombo) -> Any:
        """قيمة القائمة: ``None`` = الكلّ (فارغة)، أو ``NO_MATCH`` إن كُتب فيها ما لا يطابق أيّ خيار."""
        if not combo.currentText().strip():
            return None
        value = combo.value()
        return NO_MATCH if value is MISSING else value

    def filters(self) -> dict[str, Any] | None:
        """الفلاتر الحالية مجتمعةً؛ ``None`` = لا يمكن أن يطابق شيء (قيمة غير موجودة في قائمة)."""
        out: dict[str, Any] = {"name": self.name.text().strip()}
        for key, combo in (("code", self.code), ("department_id", self.department),
                           ("profession_id", self.profession), ("nationality_id", self.nationality)):
            value = self._combo_value(combo)
            if value is NO_MATCH:
                return None
            if value is not None:
                out[key] = value
        return out

    def clear_filters(self) -> None:
        for combo in (self.code, self.department, self.profession, self.nationality):
            combo.blockSignals(True)
            combo.set_value(None)
            combo.blockSignals(False)
        self.name.blockSignals(True)
        self.name.clear()
        self.name.blockSignals(False)
        self.run_search()

    def _schedule(self) -> None:
        if self.search_delay_ms <= 0:
            self.run_search()
        else:
            self._timer.start(self.search_delay_ms)

    # ---- البحث والصفحات ----------------------------------------------------------------------
    def run_search(self) -> None:
        """الصفحة الأولى للفلاتر (من القاعدة كلّها)."""
        self._timer.stop()
        filters = self.filters()
        try:
            if filters is None:
                rows, total = [], 0
            else:
                rows = self.source.fetch(filters, 0)
                total = self.source.count(filters) if len(rows) >= self.source.page_size else len(rows)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر البحث", exc)
            rows, total = [], 0
        self.loaded, self.total = list(rows), total
        self._show(0)

    def load_more(self) -> int:
        if self._timer.isActive():
            self.run_search()
        filters = self.filters()
        if filters is None or len(self.loaded) >= self.total:
            return 0
        current = self.table.selected_index()
        try:
            more = self.source.fetch(filters, len(self.loaded))
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر البحث", exc)
            return 0
        if not more:
            self.total = len(self.loaded)
            self._show(current)
            return 0
        self.loaded.extend(more)
        self._show(max(0, current))
        return len(more)

    def _show(self, select: int) -> None:
        self.table.set_rows(self.loaded)
        self._fit_columns()
        if self.loaded:
            self.table.select_index(min(max(0, select), len(self.loaded) - 1))
        shown = len(self.loaded)
        self.count.setText(f"عدد السجلّات: {shown}" if shown >= self.total else f"المعروض {shown} من {self.total}")
        left = max(0, self.total - shown)
        self.more_button.setText(f"عرض المزيد ({min(left, self.source.page_size)})" if left else "عرض المزيد")
        self.more_button.setVisible(left > 0)

    def _fit_columns(self) -> None:
        """عمود الاسم يأخذ بقيّة العرض (أعرض من غيره)، والبقيّة بعرض ثابت مريح."""
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        for index in range(self.table.columnCount()):
            if index == NAME_COLUMN:
                header.setSectionResizeMode(index, QHeaderView.Stretch)
            else:
                header.setSectionResizeMode(index, QHeaderView.Interactive)
                self.table.setColumnWidth(index, CODE_WIDTH if index == 0 else SIDE_WIDTH)

    # ---- لوحة المفاتيح والاختيار ------------------------------------------------------------
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 - اسم Qt
        if obj is self.name and event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Down, Qt.Key_Up):
            if self.table.rowCount():
                step = 1 if event.key() == Qt.Key_Down else -1
                row = min(max(0, self.table.selected_index() + step), self.table.rowCount() - 1)
                self.table.select_index(row)
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.table.hasFocus():
            self._choose()
            return
        super().keyPressEvent(event)

    def _choose(self) -> None:
        if self._timer.isActive():
            self.run_search()
        record_id = self.table.current_id()
        if record_id is None:
            return
        self.selected_id = record_id
        self.selected_row = self.table.current_row_data()
        self.accept()


__all__ = ["EmployeeSearchDialog", "COLUMNS", "DIALOG_SIZE", "NAME_COLUMN"]
