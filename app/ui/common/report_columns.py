"""اختيار أعمدة التقرير — ميزة مشتركة بين **كلّ التقارير** (طلب المستخدم 2026-12-02):

* أعمدة تظهر **في الشاشة**، وأعمدة تظهر **في الطباعة وPDF وExcel**، بالترتيب الذي يختاره المستخدم.
* يُحفظ الاختيار **لكلّ مستخدم ولكلّ تقرير** في ملفّ على الجهاز (``%LOCALAPPDATA%\\AHCODE_HR\\report_columns.json``)
  — لا جدول ولا حقل في قاعدة البيانات.
* :class:`ColumnsDialog` نافذة «⚙ اختيار الأعمدة» (صورتها المعتمدة: ``design_review/purchase_report/print/columns_dialog.png``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config.paths import user_data_dir
from app.ui.common import messages

KINDS = ("text", "int", "money", "qty", "date")


@dataclass(frozen=True)
class ReportColumn:
    """عمود تقرير: مفتاحه في السطر، وعنوانه، ونوعه (للتنسيق في Excel)، وهل يظهر افتراضيًّا في الشاشة / الطباعة."""

    key: str
    title: str
    kind: str = "text"
    screen: bool = True
    print: bool = True


def prefs_path() -> Path:
    return user_data_dir() / "report_columns.json"


def _read() -> dict:
    try:
        data = json.loads(prefs_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class ColumnPrefs:
    """اختيار الأعمدة لتقرير ومستخدم: ``order`` الترتيب الكامل، و``screen`` و``print`` الأعمدة الظاهرة."""

    def __init__(self, report: str, username: str, columns: Sequence[ReportColumn]) -> None:
        self.report, self.username, self.columns = report, username or "", list(columns)
        self.by_key = {c.key: c for c in self.columns}
        self.order: list[str] = []
        self.screen: set[str] = set()
        self.print: set[str] = set()
        self.load()

    @property
    def store_key(self) -> str:
        return f"{self.username}|{self.report}"

    def defaults(self) -> tuple[list[str], set[str], set[str]]:
        return ([c.key for c in self.columns], {c.key for c in self.columns if c.screen},
                {c.key for c in self.columns if c.print})

    def load(self) -> None:
        """الاختيار المحفوظ (إن وُجد وصحّ) وإلا الافتراضي؛ والأعمدة التي أضيفت بعد الحفظ تُلحق بآخره وفق افتراضيّها."""
        order, screen, printed = self.defaults()
        saved = _read().get(self.store_key)
        if isinstance(saved, dict):
            known = [k for k in saved.get("order", []) if k in self.by_key]
            if known:
                new = [k for k in order if k not in known]
                order = known + new
                screen = {k for k in saved.get("screen", []) if k in self.by_key} | {k for k in new if self.by_key[k].screen}
                printed = {k for k in saved.get("print", []) if k in self.by_key} | {k for k in new if self.by_key[k].print}
        if not screen:
            screen = self.defaults()[1]
        if not printed:
            printed = self.defaults()[2]
        self.order, self.screen, self.print = order, screen, printed

    def save(self) -> None:
        data = _read()
        data[self.store_key] = {"order": self.order, "screen": [k for k in self.order if k in self.screen],
                                "print": [k for k in self.order if k in self.print]}
        path = prefs_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    def reset(self) -> None:
        self.order, self.screen, self.print = self.defaults()
        data = _read()
        if data.pop(self.store_key, None) is not None:
            prefs_path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    def set(self, order: list[str], screen: set[str], printed: set[str]) -> None:
        self.order, self.screen, self.print = list(order), set(screen), set(printed)

    def screen_columns(self) -> list[ReportColumn]:
        return [self.by_key[k] for k in self.order if k in self.screen]

    def print_columns(self) -> list[ReportColumn]:
        return [self.by_key[k] for k in self.order if k in self.print]


class ColumnsDialog(QDialog):
    """نافذة «⚙ اختيار الأعمدة»: عمودان من خانات الاختيار (الشاشة · الطباعة/PDF/Excel) وأسهم الترتيب."""

    def __init__(self, prefs: ColumnPrefs, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.prefs = prefs
        self.setWindowTitle(f"⚙ اختيار الأعمدة — {title}")
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(760, 640)
        box = QVBoxLayout(self)
        note = QLabel("اختر الأعمدة التي تظهر في الشاشة وتلك التي تظهر في الطباعة وPDF وExcel، ورتّبها بالأسهم. "
                      "يُحفظ اختيارك لك (لكلّ مستخدم ولكلّ تقرير)، ويمكنك الرجوع للافتراضي.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#6B7280; font-weight:700;")
        box.addWidget(note)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["العمود", "يظهر في الشاشة", "يظهر في الطباعة / PDF / Excel"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setStyleSheet("QHeaderView::section { background:#137A38; color:#FFFFFF; font-weight:900; padding:5px; }"
                                 "QTableWidget { font-weight:700; }")
        box.addWidget(self.table, 1)
        self.order = list(prefs.order)
        self.fill(prefs.screen, prefs.print)
        row = QHBoxLayout()
        self.save_button = self._button("✔ حفظ", "#137A38", self.accept_choice)
        self.reset_button = self._button("↺ الأعمدة الافتراضية", "#6B7280", self.reset_defaults)
        up = self._button("▲ أعلى", "#0F766E", lambda: self.move(-1))
        down = self._button("▼ أسفل", "#0F766E", lambda: self.move(1))
        cancel = self._button("إلغاء", "#374151", self.reject)
        for b in (self.save_button, self.reset_button, up, down):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(cancel)
        box.addLayout(row)

    @staticmethod
    def _button(text: str, color: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(f"QPushButton {{ background:{color}; color:#FFFFFF; border:none; border-radius:7px; "
                             "padding:7px 14px; font-weight:900; }")
        button.clicked.connect(slot)
        return button

    def fill(self, screen: set[str], printed: set[str]) -> None:
        self.table.setRowCount(len(self.order))
        for index, key in enumerate(self.order):
            column = self.prefs.by_key[key]
            name = QTableWidgetItem(column.title)
            name.setData(Qt.UserRole, key)
            self.table.setItem(index, 0, name)
            for col, on in ((1, key in screen), (2, key in printed)):
                item = QTableWidgetItem()
                item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                item.setCheckState(Qt.Checked if on else Qt.Unchecked)
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(index, col, item)

    def chosen(self) -> tuple[list[str], set[str], set[str]]:
        order, screen, printed = [], set(), set()
        for index in range(self.table.rowCount()):
            key = self.table.item(index, 0).data(Qt.UserRole)
            order.append(key)
            if self.table.item(index, 1).checkState() == Qt.Checked:
                screen.add(key)
            if self.table.item(index, 2).checkState() == Qt.Checked:
                printed.add(key)
        return order, screen, printed

    def move(self, step: int) -> None:
        row = self.table.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.table.rowCount():
            return
        order, screen, printed = self.chosen()
        order[row], order[target] = order[target], order[row]
        self.order = order
        self.fill(screen, printed)
        self.table.setCurrentCell(target, 0)

    def reset_defaults(self) -> None:
        self.order, screen, printed = self.prefs.defaults()
        self.fill(screen, printed)

    def accept_choice(self) -> None:
        order, screen, printed = self.chosen()
        if not screen or not printed:
            messages.warn(self, "اختيار الأعمدة", "اختر عمودًا واحدًا على الأقلّ للشاشة وعمودًا للطباعة.")
            return
        self.prefs.set(order, screen, printed)
        self.accept()


__all__ = ["ColumnPrefs", "ColumnsDialog", "ReportColumn", "prefs_path"]
