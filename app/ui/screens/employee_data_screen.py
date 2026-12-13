"""شاشة «تقرير بيانات الموظفين» (المرحلة 6، القرار 37) — **النموذج 1** بتصميم «تقرير الوقت الإضافي» وسلوكه، بشاشتها وزرّها
وصلاحياتها ``rep.rep_employee_data.*`` (view/preview/print/export) — شاشة الأكسس ``FREPDATA`` والتقرير ``data``:

```
┌ ترويسة خضراء: 🪪 تقرير بيانات الموظفين ········································ المستخدم · التاريخ ┐
│ [التفاف النصّ][عرض][معاينة][طباعة][PDF][Excel][شكل الطباعة][الأعمدة][تفريغ][خروج]                      │
│ المهنة ▾  الجنسية ▾  نوع التعيين ▾  الحالة [نشط]▾  القسم ▾                                              │
│ بحث بالاسم/الكود…                                  تجميع: (بدون)(القسم)(المهنة)(الجنسية)(نوع التعيين)    │
│ 5 كروت: الموظفون · أكثر مهنة · أكثر جنسية · أكثر نوع تعيين · متوسط مدة الخدمة                            │
│ م · الكود · إسم الموظف · القسم · المهنة · الجنسية · تاريخ التعيين · نوع التعيين · حالة الموظف            │
└───────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
كلّ قائمة فيها «الكلّ» و«— غير محدّد»، والحالة افتراضيًّا «نشط». الطباعة بالقالب «ب»: بالطول، وبالعرض تلقائيًّا إن زادت
أعمدة الطباعة المختارة من «⚙ الأعمدة» عن 9.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from app.repositories.employee_data_repository import UNDEFINED, UNDEFINED_TEXT, EmployeeDataFilters
from app.security.session import SESSION
from app.services.employee_data_service import (ACCESS_REPORT, EXPIRED, EXPIRY_KEYS, GROUP_NONE, GROUP_TEXT, GROUPS, SOON, TARGET,
                                                TITLE, EmployeeDataService, expiry_state, group_label, groups_of, totals_of)
from app.services.errors import BusinessError
from app.ui.common import html_print, messages
from app.ui.common.employee_data_columns import (NUMBER_KEYS, cards, cell_text, employee_data_columns, group_tail, note_text,
                                                 visible)
from app.ui.common.employee_data_print import SUMMARY_DIMS, SUMMARY_TITLES, EmployeeDataPrint, build_employee_data_html
from app.ui.common.print_choices import ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices, _read
from app.ui.common.report_columns import ColumnPrefs, ColumnsDialog
from app.ui.common.report_excel import SummarySheet, write_report_workbook
from app.ui.common.report_table import MIN_ROW_HEIGHT, begin_fill, fit_heights, fit_rows, style_table
from app.ui.common.theme import BORDER_CARD, GREEN, TEXT_MUTED, toolbar_button_style
from app.ui.screens.movement_report_screen import ColorCard

ICON = "🪪"
FILTERS = (("profession", "المهنة", 170), ("nationality", "الجنسية", 130), ("employment_type", "نوع التعيين", 140),
           ("status", "الحالة", 110), ("department", "القسم", 150))
PRINT_ITEMS = (ChoiceItem("details", "بيانات الموظفين (سطر لكلّ موظف)"),
               *(ChoiceItem(f"sum_{d}", f"ملخّص {SUMMARY_TITLES[d]}") for d in SUMMARY_DIMS))
PRINT_SECTIONS = (ChoiceSection("parts", "أجزاء التقرير المطبوع", "🧾", PRINT_ITEMS),)
INACTIVE_TEXT, BAD_TEXT, SOON_TEXT, OK_TEXT = "#6B7280", "#B91C1C", "#B45309", "#15803D"
BAD_BACK, SOON_BACK = "#FEE2E2", "#FFEDD5"
GROUP_BACK, SUBTOTAL_BACK, TOTAL_BACK = "#E7F6EE", "#334155", "#0F6B30"
OWNER_EXTRA_WIDTH = 40          # هامش عمود الموظف بعد أطول اسم
OWNER_MIN_WIDTH = 190
SUM_ROW_HEIGHT = MIN_ROW_HEIGHT + 6


class _OwnerFitter(QObject):
    """يعيد ضبط عمود الموظف عند تغيّر عرض الجدول."""

    def __init__(self, screen: "EmployeeDataScreen") -> None:
        super().__init__(screen.table)
        self.screen = screen
        screen.table.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: ANN001, N802
        if event.type() in (QEvent.Resize, QEvent.Show):
            QTimer.singleShot(0, self.screen.fit_owner)
        return False


class EmployeeDataScreen(QWidget):
    REPORT_KEY = TARGET

    def __init__(self, service: EmployeeDataService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        super().__init__(parent)
        self.today = today or dt.date.today()
        self.service = service or EmployeeDataService(today=self.today)
        self.service.today = self.today
        self.TITLE, self.ICON = TITLE, ICON
        self.cards_spec = cards()
        self.group = GROUP_NONE
        self.rows: list[dict[str, Any]] = []
        self.totals: dict[str, Any] = {}
        self.group_totals: dict[str, dict[str, Any]] = {}
        self.columns: list = []
        self.prefs = ColumnPrefs(TARGET, SESSION.username or "", employee_data_columns())
        self.combos: dict[str, QComboBox] = {}
        self.group_chips: dict[str, QPushButton] = {}
        self.cards: dict[str, ColorCard] = {}
        self.special_rows: list[int] = []
        self.default_status = self.service.default_status_id()
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(f"{ICON}  {TITLE}")
        self.setMinimumSize(1180, 700)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.refresh)
        self._build_ui()
        self.refresh()

    # ---- الصلاحيات ---------------------------------------------------------
    def can(self, action: str) -> bool:
        return self.service.can(action)

    # ---- البناء ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(7)
        root.addWidget(self._build_header())
        root.addWidget(self._build_toolbar())
        root.addWidget(self._build_filters())
        root.addLayout(self._build_cards())
        self._build_table(root)

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("screenHeader")
        header.setStyleSheet(
            f"QFrame#screenHeader {{ background:{GREEN}; border-radius:7px; }}"
            "QLabel { color:#FFFFFF; background:transparent; }"
            "QLabel#hdrIcon { background:rgba(255,255,255,0.16); border:1px solid rgba(255,255,255,0.3); "
            "border-radius:8px; font-size:22px; }"
            "QLabel#hdrMeta { background:rgba(255,255,255,0.14); border:1px solid rgba(255,255,255,0.26); "
            "border-radius:7px; padding:6px 14px; font-weight:800; }")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 6, 16, 6)
        layout.setSpacing(14)
        icon = QLabel(ICON)
        icon.setObjectName("hdrIcon")
        icon.setFixedSize(44, 44)
        icon.setAlignment(Qt.AlignCenter)
        title = QLabel(TITLE)
        title.setStyleSheet("font-size:25px; font-weight:900;")
        sub = QLabel(f"كشف الموظفين بالمهنة والجنسية ونوع التعيين والحالة — تقرير الأكسس «{ACCESS_REPORT}»")
        sub.setStyleSheet("font-weight:700;")
        layout.addWidget(icon)
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addStretch(1)
        for text in (f"👤 المستخدم: {SESSION.username or ''}", f"📅 اليوم {self.today:%d/%m/%Y}"):
            meta = QLabel(text)
            meta.setObjectName("hdrMeta")
            layout.addWidget(meta)
        return header

    def _button(self, text: str, kind: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setFixedHeight(36)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(toolbar_button_style(kind))
        bold = button.font()
        bold.setBold(True)
        button.setFont(bold)
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text) + 26)
        button.clicked.connect(slot)
        return button

    def _chip(self, text: str, slot) -> QPushButton:  # noqa: ANN001
        chip = QPushButton(text)
        chip.setCheckable(True)
        chip.setCursor(Qt.PointingHandCursor)
        chip.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#374151; border:1px solid #D7DEE7; border-radius:13px; "
            "padding:4px 12px; font-weight:800; }"
            f"QPushButton:checked {{ background:{GREEN}; color:#FFFFFF; border-color:{GREEN}; }}"
            "QPushButton:hover:!checked { background:#F3F4F6; }")
        chip.clicked.connect(slot)
        return chip

    def _build_toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("toolbar")
        bar.setStyleSheet(f"QFrame#toolbar {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:7px; }}")
        row = QHBoxLayout(bar)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(5)
        self.report_title = QLabel(f"{ICON} {TITLE}")
        self.report_title.setStyleSheet(f"color:{GREEN}; font-weight:900; font-size:17px;")
        row.addWidget(self.report_title)
        row.addStretch(1)
        self.wrap = QCheckBox("التفاف النصّ")
        self.wrap.setChecked(True)
        self.wrap.setToolTip("يلفّ النصّ الطويل (الاسم والمهنة) على أكثر من سطر في الشاشة والطباعة؛ وبدونه سطر واحد")
        self.wrap.toggled.connect(lambda _c: self.refresh())
        row.addWidget(self.wrap)
        self.show_button = self._button("🔍 عرض", "primary", self.refresh)
        self.preview_button = self._button("👁 معاينة", "print", lambda: self.output("preview"))
        self.print_button = self._button("🖨 طباعة", "print", lambda: self.output("print"))
        self.pdf_button = self._button("PDF", "export", lambda: self.output("pdf"))
        self.excel_button = self._button("Excel", "export", self.export_excel)
        self.print_options_button = self._button("🧾 شكل الطباعة", "refresh", self.choose_print)
        self.columns_button = self._button("⚙ الأعمدة", "primary", self.choose_columns)
        self.clear_button = self._button("✖ تفريغ", "refresh", self.reset_filters)
        self.exit_button = self._button("خروج", "exit", self.close)
        for button in (self.show_button, self.preview_button, self.print_button, self.pdf_button, self.excel_button,
                       self.print_options_button, self.columns_button, self.clear_button, self.exit_button):
            row.addWidget(button)
        return bar

    def _label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-weight:900; color:#374151;")
        return label

    def _build_filters(self) -> QFrame:
        box = QFrame()
        box.setObjectName("filters")
        box.setStyleSheet(f"QFrame#filters {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:7px; }}")
        lines = QVBoxLayout(box)
        lines.setContentsMargins(8, 6, 8, 6)
        lines.setSpacing(6)
        # الصفّ الأوّل: قوائم الأكسس الأربع + القسم
        one = QHBoxLayout()
        one.setSpacing(6)
        for key, text, width in FILTERS:
            combo = QComboBox()
            combo.setFixedWidth(width)
            self._fill_combo(combo, [(r["id"], r["name"]) for r in self.service.lookup(key)])
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
            self.combos[key] = combo
            one.addWidget(self._label(text))
            one.addWidget(combo)
        self._set_status_default()
        one.addStretch(1)
        lines.addLayout(one)
        # الصفّ الثاني: البحث والتجميع
        two = QHBoxLayout()
        two.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 بحث بالاسم أو الكود…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(lambda _t: self._timer.start())
        two.addWidget(self.search)
        two.addStretch(1)
        two.addWidget(self._label("تجميع"))
        for g in GROUPS:
            chip = self._chip(GROUP_TEXT[g], lambda _c=False, key=g: self.set_group(key))
            self.group_chips[g] = chip
            two.addWidget(chip)
        lines.addLayout(two)
        return box

    @staticmethod
    def _fill_combo(combo: QComboBox, items: list[tuple[Any, str]]) -> None:
        """«الكلّ» ثمّ عناصر القائمة ثمّ «— غير محدّد» (الحقل فارغ في ملف الموظف)."""
        with QSignalBlocker(combo):
            combo.clear()
            combo.addItem("الكلّ", None)
            for value, text in items:
                combo.addItem(text, value)
            combo.addItem(UNDEFINED_TEXT, UNDEFINED)

    def _set_status_default(self) -> None:
        combo = self.combos["status"]
        with QSignalBlocker(combo):
            index = combo.findData(self.default_status) if self.default_status is not None else 0
            combo.setCurrentIndex(max(index, 0))

    def _build_cards(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        for card in self.cards_spec:
            widget = ColorCard(card)
            self.cards[card.key] = widget
            row.addWidget(widget, 1)
        return row

    def _build_table(self, root: QVBoxLayout) -> None:
        self.table = QTableWidget(0, 0)
        self.table.setLayoutDirection(Qt.RightToLeft)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        style_table(self.table)
        _OwnerFitter(self)
        root.addWidget(self.table, 1)
        foot = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        note = QLabel(note_text())
        note.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
        foot.addWidget(self.count_label)
        foot.addStretch(1)
        foot.addWidget(note)
        root.addLayout(foot)

    # ---- الفلاتر -------------------------------------------------------------
    def filters(self) -> EmployeeDataFilters:
        v = {key: combo.currentData() for key, combo in self.combos.items()}
        return EmployeeDataFilters(profession_id=v["profession"], nationality_id=v["nationality"],
                                   employment_type_id=v["employment_type"], status_id=v["status"],
                                   department_id=v["department"], search=self.search.text().strip())

    def set_filter(self, key: str, value: Any) -> None:
        """يختار عنصر قائمة فلتر بقيمته (None = الكلّ · UNDEFINED = غير محدّد)."""
        combo = self.combos[key]
        index = combo.findData(value) if value is not None else 0
        combo.setCurrentIndex(max(index, 0))

    def set_group(self, group: str) -> None:
        self.group = group
        self.refresh()

    def reset_filters(self) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        for combo in self.combos.values():
            with QSignalBlocker(combo):
                combo.setCurrentIndex(0)
        self._set_status_default()
        self.group = GROUP_NONE
        self.refresh()

    # ---- العرض ------------------------------------------------------------------
    def _current_group(self) -> str | None:
        return None if self.group == GROUP_NONE else self.group

    def refresh(self) -> None:
        group = self._current_group()
        try:
            self.rows = self.service.listing(self.filters(), group)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, TITLE, exc)
            return
        self.totals = totals_of(self.rows)
        self.group_totals = {g["label"]: g for g in groups_of(self.rows, group)} if group else {}
        for g, chip in self.group_chips.items():
            with QSignalBlocker(chip):
                chip.setChecked(g == self.group)
        for card in self.cards_spec:
            self.cards[card.key].set(card.value(self.totals), card.sub(self.totals))
        self._fill_table(group)
        groups = f" في {len(self.group_totals)} مجموعة" if group else ""
        self.count_label.setText(f"{len(self.rows)} موظفًا{groups}")
        self._update_buttons()

    def _fill_table(self, group: str | None) -> None:
        columns = visible(self.prefs.screen_columns(), group)
        self.columns = columns
        begin_fill(self.table)
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels([c.title for c in columns])
        body: list[tuple[str, Any]] = []
        last: Any = object()
        for row in self.rows:
            if group:
                label = group_label(row, group)
                if label != last:
                    if last in self.group_totals:
                        body.append(("subtotal", last))
                    body.append(("group", label))
                    last = label
            body.append(("row", row))
        if group and last in self.group_totals:
            body.append(("subtotal", last))
        body.append(("total", None))
        self.table.setRowCount(len(body))
        self.special_rows = [r for r, (kind, _p) in enumerate(body) if kind != "row"]
        bold = QFont(self.table.font())
        bold.setBold(True)
        for r, (kind, payload) in enumerate(body):
            if kind == "row":
                self._fill_row(r, columns, payload)
            elif kind == "group":
                self._fill_band(r, len(columns), f"▾ {payload}{group_tail(self.group_totals.get(payload))}",
                                GROUP_BACK, "#0B3B23", bold)
            elif kind == "subtotal":
                self._fill_band(r, len(columns), f"عدد {payload}: {self.group_totals[payload]['employees']} موظف",
                                SUBTOTAL_BACK, "#FFFFFF", bold)
            else:
                self._fill_band(r, len(columns), f"الإجمالي — {self.totals['employees']} موظفًا", TOTAL_BACK, "#FFFFFF",
                                bold)
        self.table.setUpdatesEnabled(True)
        wrap = self.wrap.isChecked()
        self.table.setWordWrap(wrap)
        self.table.setTextElideMode(Qt.ElideNone if wrap else Qt.ElideRight)
        fit_rows(self.table)
        self.fit_owner()

    def fit_owner(self) -> None:
        """عمود الموظف بقدر أطول اسم + هامش (لا يُقصّ)، ويتمدّد بباقي العرض إن اتّسع الجدول؛ ثمّ ارتفاع الصفوف."""
        keys = [c.key for c in self.columns]
        if "employee_name" in keys and len(keys) == self.table.columnCount():
            owner = keys.index("employee_name")
            metrics = self.table.fontMetrics()
            longest = max((metrics.horizontalAdvance(r["employee_name"] or "") for r in self.rows), default=0)
            needed = max(longest + OWNER_EXTRA_WIDTH, OWNER_MIN_WIDTH)
            others = sum(self.table.columnWidth(c) for c in range(self.table.columnCount()) if c != owner)
            room = self.table.viewport().width() - others
            header = self.table.horizontalHeader()
            if room >= needed:
                header.setSectionResizeMode(owner, QHeaderView.Stretch)
            else:
                header.setSectionResizeMode(owner, QHeaderView.Interactive)
                self.table.setColumnWidth(owner, needed)
        fit_heights(self.table)
        if not self.wrap.isChecked():
            for r in range(self.table.rowCount()):
                self.table.setRowHeight(r, MIN_ROW_HEIGHT)
        for r in self.special_rows:                    # سطور المجموعة والإجمالي بارتفاع ثابت (نصّها ممتدّ على الأعمدة)
            if r < self.table.rowCount():
                self.table.setRowHeight(r, SUM_ROW_HEIGHT)

    @staticmethod
    def _bold(item: QTableWidgetItem) -> None:
        font = item.font()
        font.setBold(True)
        item.setFont(font)

    def _fill_row(self, r: int, columns, row: dict) -> None:  # noqa: ANN001
        for c, column in enumerate(columns):
            value = row.get(column.key)
            text = cell_text(column, value)
            color = back = None
            if column.key in EXPIRY_KEYS:
                state = expiry_state(value, self.today)
                if state == EXPIRED:
                    color, back = BAD_TEXT, BAD_BACK
                elif state == SOON:
                    color, back = SOON_TEXT, SOON_BACK
            elif column.key == "status_name":
                color = OK_TEXT if row.get("active") else BAD_TEXT
            elif column.key == "employee_name" and not row.get("active"):
                color = INACTIVE_TEXT
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)                      # كلّ خلايا الجدول في الوسط
            if column.key in NUMBER_KEYS:
                item.setData(Qt.AccessibleTextRole, text)
            if color:
                item.setForeground(QBrush(QColor(color)))
                if column.key != "employee_name":
                    self._bold(item)
            if back:
                item.setBackground(QBrush(QColor(back)))
                item.setToolTip("منتهية" if color == BAD_TEXT else "تنتهي خلال 60 يومًا")
            self.table.setItem(r, c, item)

    def _fill_band(self, r: int, columns: int, text: str, back: str, fore: str, bold: QFont) -> None:
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        item.setFont(bold)
        item.setBackground(QBrush(QColor(back)))
        item.setForeground(QBrush(QColor(fore)))
        self.table.setItem(r, 0, item)
        if columns > 1:
            self.table.setSpan(r, 0, 1, columns)

    def _update_buttons(self) -> None:
        has = bool(self.rows)
        enabled = {self.preview_button: self.can("preview"), self.print_button: self.can("print"),
                   self.pdf_button: self.can("export"), self.excel_button: self.can("export"),
                   self.print_options_button: self.can("preview") or self.can("print") or self.can("export")}
        for button, ok in enabled.items():
            button.setEnabled(ok and has)
            button.setToolTip("" if ok else "ليس لك صلاحية هذا الإجراء على هذا التقرير")

    # ---- الأعمدة وشكل الطباعة --------------------------------------------------------
    def choose_columns(self) -> None:
        dialog = ColumnsDialog(self.prefs, TITLE, self)
        if dialog.exec():
            self.prefs.save()
            self.refresh()

    def print_choices(self) -> PrintChoices:
        """الافتراضي: الجدول وحده (والملخّصات اختياريّة) حتى يختار المستخدم غير ذلك."""
        choices = PrintChoices(TARGET, SESSION.username or "", PRINT_SECTIONS)
        if not _read().get(choices.store_key):
            choices.hidden = {f"sum_{d}" for d in SUMMARY_DIMS}
        return choices

    def choose_print(self) -> None:
        if not any(self.can(a) for a in ("preview", "print", "export")):
            return
        dialog = PrintChoiceDialog(self.print_choices(), f"شكل طباعة {TITLE}",
                                   "اختر ما يظهر في الورقة (بيانات الموظفين · ملخّصات العدد)", self,
                                   locked_note="الكروت والعدد الإجمالي")
        dialog.exec()
        if dialog.action:
            self.output({"preview": "preview", "print": "print", "pdf": "pdf"}[dialog.action])

    # ---- المعاينة والطباعة وPDF والتصدير ----------------------------------------------
    def subtitle(self) -> str:
        f = self.filters()
        parts = []
        for key, text, _w in FILTERS:
            if self.combos[key].currentData() is not None:
                parts.append(f"{text}: {self.combos[key].currentText()}")
        if f.search:
            parts.append(f"بحث: {f.search}")
        if not parts:
            parts.append("كلّ الموظفين")
        parts.append("مرتّب بالكود")
        if self.group != GROUP_NONE:
            parts.append(f"مجمَّع ب{GROUP_TEXT[self.group]}")
        return " — ".join(parts)

    def print_doc(self, action: str, choices: PrintChoices | None = None) -> EmployeeDataPrint:
        group = self._current_group()
        choices = choices or self.print_choices()
        rows = self.service.full_rows(action, self.filters(), group)
        return EmployeeDataPrint(self.prefs.print_columns(), rows, totals_of(rows), self.today, self.subtitle(), group,
                                 choices.shown("details"), tuple(d for d in SUMMARY_DIMS if choices.shown(f"sum_{d}")),
                                 SESSION.username or "", wrap=self.wrap.isChecked())

    def build_html(self, action: str, choices: PrintChoices | None = None) -> str:
        return build_employee_data_html(self.print_doc(action, choices))

    def output(self, action: str) -> None:
        """معاينة (preview) · طباعة (print) · حفظ PDF (pdf ← صلاحية «تصدير») — بالطول أو بالعرض حسب عدد الأعمدة."""
        permission = "export" if action == "pdf" else action
        if not self.can(permission):
            return
        try:
            html_print.warm_up()
            doc = self.print_doc(permission)
            page = build_employee_data_html(doc)
            if action == "preview":
                html_print.preview_pdf(TITLE, page, landscape=doc.landscape)
            elif action == "pdf":
                name = f"{html_print.safe_name(TITLE)} {self.today:%d-%m-%Y}.pdf"
                html_print.save_pdf_dialog(self, TITLE, page, name, landscape=doc.landscape)
            else:
                html_print.print_dialog(self, TITLE, page, landscape=doc.landscape)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "طباعة", exc)

    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{TITLE} {self.today:%d-%m-%Y}.xlsx", "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """التقرير كاملًا بأعمدة «الطباعة / PDF / Excel» المختارة، وأوراق ملخّص بعدد الموظفين حسب القسم والمهنة والجنسية
        ونوع التعيين."""
        try:
            rows = self.service.full_rows("export", self.filters(), self._current_group())
            t = totals_of(rows)
            sheets = [SummarySheet(f"ملخّص {SUMMARY_TITLES[dim]}", GROUP_TEXT[dim],
                                   [(g["label"], g["active"], g["inactive"], g["employees"])
                                    for g in sorted(groups_of(rows, dim), key=lambda g: (-g["employees"], g["label"]))],
                                   ("نشط", "غير نشط / بلا حالة"))
                      for dim in SUMMARY_DIMS]
            cards_excel = [(c.title, c.excel(t)) for c in self.cards_spec]
            write_report_workbook(path, TITLE, self.subtitle(), cards_excel, self.prefs.print_columns(), rows,
                                  SESSION.username or "", total_key=None, summaries=sheets, sheet_title="بيانات الموظفين")
        except BusinessError as exc:
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} موظفًا.")
        return True


__all__ = ["EmployeeDataScreen", "PRINT_SECTIONS", "FILTERS"]
