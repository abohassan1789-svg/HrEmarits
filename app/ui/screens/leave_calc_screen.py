"""شاشتا «حاسبة الأجازات بالشهر» و«حاسبة الأجازات بالأيام» (المرحلة 6، القرار 36) — **النموذج 1** بتصميم «تقرير الوقت
الإضافي» وسلوكه، وكلّ حاسبة بشاشتها وزرّها وصلاحياتها المستقلّة:

```
┌ ترويسة خضراء: 🧮 حاسبة الأجازات بالشهر ······································ المستخدم · التاريخ ┐
│ [التفاف النصّ][عرض][معاينة][طباعة][PDF][Excel][شكل الطباعة][الأعمدة][تفريغ][خروج]                      │
│ تاريخ الاستحقاق [13/12/2026] (اليوم)(آخر الشهر)(آخر السنة)      الموظف [كود][اسم][🔍]                  │
│ القسم ▾  الجنسية ▾  بحث…  ☑ النشطون فقط                         تجميع: (بدون)(القسم)(الجنسية)         │
│ 5 كروت: الموظفون · إجمالي الرصيد المكتسب · الإضافي «للرصيد» · أجازات برصيد · الرصيد المستحق           │
│ م · الكود · الموظف · القسم · تاريخ التعيين · الأشهر · إجمالي الرصيد · إجمالي الإضافي · أجازة برصيد ·   │
│ الرصيد المستحق · أجازة بدون رصيد — وصفّ الإجمالي                                                       │
└───────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
الصلاحيات ``rep.rep_leave_calc_month.*`` / ``rep.rep_leave_calc_days.*`` (view/preview/print/export)، والطباعة بالقالب «ب»
A4 بالعرض بأعمدة الطباعة المختارة من «⚙ الأعمدة».
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from app.repositories.leave_calc_repository import LeaveCalcFilters
from app.security.session import SESSION
from app.services.employee_lookup import EMPLOYEE_COLUMNS, employee_source
from app.services.errors import BusinessError
from app.services.leave_calc_service import (DUE_KEYS, DUE_TEXT, DUE_TODAY, GROUP_NONE, GROUP_TEXT, GROUPS, METHOD_DAYS,
                                             METHOD_MONTH, LeaveCalcService, due_date, group_label, groups_of, totals_of)
from app.ui.common import html_print, messages
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.leave_calc_columns import (BALANCE, DAY_KEYS, cards_for, cell_text, days_text, formula_text, group_tail,
                                              leave_calc_columns, visible)
from app.ui.common.leave_calc_print import LeaveCalcPrint, build_leave_calc_html
from app.ui.common.lookup_field import LookupField
from app.ui.common.overtime_report_print import SUMMARY_TITLES, fmt_date
from app.ui.common.print_choices import ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices, _read
from app.ui.common.report_columns import ColumnPrefs, ColumnsDialog
from app.ui.common.report_excel import SummarySheet, write_report_workbook
from app.ui.common.report_table import MIN_ROW_HEIGHT, begin_fill, fit_heights, fit_rows, style_table
from app.ui.common.theme import BORDER_CARD, GREEN, TEXT_MUTED, toolbar_button_style
from app.ui.screens.movement_report_screen import ColorCard

ICON = "🧮"
SUMMARY_DIMS = ("department", "nationality")
PRINT_ITEMS = (ChoiceItem("details", "رصيد الأجازات (سطر لكلّ موظف)"),
               *(ChoiceItem(f"sum_{d}", f"ملخّص {SUMMARY_TITLES[d]}") for d in SUMMARY_DIMS))
PRINT_SECTIONS = (ChoiceSection("parts", "أجزاء التقرير المطبوع", "🧾", PRINT_ITEMS),)
PAID_TEXT, OVERTIME_TEXT, BALANCE_TEXT, INACTIVE_TEXT, MUTED_TEXT = "#B91C1C", "#087443", "#1E3A8A", "#6B7280", "#64748B"
BALANCE_BACK, NEG_BACK = "#EEF3FA", "#FEF2F2"
GROUP_BACK, SUBTOTAL_BACK, TOTAL_BACK = "#E7F6EE", "#334155", "#0F6B30"
INACTIVE_MARK = "  (غير نشط)"
NO_HIRE_TEXT = "بلا تاريخ"
OWNER_EXTRA_WIDTH = 40          # هامش عمود الموظف بعد أطول اسم
OWNER_MIN_WIDTH = 190
SUM_ROW_HEIGHT = MIN_ROW_HEIGHT + 6


class _OwnerFitter(QObject):
    """يعيد ضبط عمود الموظف عند تغيّر عرض الجدول."""

    def __init__(self, screen: "LeaveCalcScreen") -> None:
        super().__init__(screen.table)
        self.screen = screen
        screen.table.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: ANN001, N802
        if event.type() in (QEvent.Resize, QEvent.Show):
            QTimer.singleShot(0, self.screen.fit_owner)
        return False


class LeaveCalcScreen(QWidget):
    """الشاشة العامّة للحاسبتين؛ ``METHOD`` يحدّد الطريقة (وصلاحياتها وعنوانها)."""

    METHOD = METHOD_MONTH

    def __init__(self, service: LeaveCalcService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        super().__init__(parent)
        self.service = service or LeaveCalcService(self.METHOD)
        self.spec = self.service.spec
        self.REPORT_KEY = self.spec.target
        self.TITLE, self.ICON = self.spec.title, ICON
        self.cards_spec = cards_for(self.spec)
        self.today = today or dt.date.today()
        self.group = GROUP_NONE
        self.rows: list[dict[str, Any]] = []
        self.totals: dict[str, Any] = {}
        self.group_totals: dict[str, dict[str, Any]] = {}
        self.prefs = ColumnPrefs(self.spec.target, SESSION.username or "", leave_calc_columns(self.spec))
        self.chips: dict[str, QPushButton] = {}
        self.group_chips: dict[str, QPushButton] = {}
        self.cards: dict[str, ColorCard] = {}
        self.special_rows: list[int] = []
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(f"{ICON}  {self.TITLE}")
        self.setMinimumSize(1180, 700)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.refresh)
        self._build_ui()
        self.set_due(DUE_TODAY, refresh=False)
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
        title = QLabel(self.TITLE)
        title.setStyleSheet("font-size:25px; font-weight:900;")
        sub = QLabel(f"رصيد أجازات كلّ موظف حتى تاريخ الاستحقاق — كالأكسس ({self.spec.access_report})")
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
        self.report_title = QLabel(f"{ICON} {self.TITLE}")
        self.report_title.setStyleSheet(f"color:{GREEN}; font-weight:900; font-size:17px;")
        row.addWidget(self.report_title)
        row.addStretch(1)
        self.wrap = QCheckBox("التفاف النصّ")
        self.wrap.setChecked(True)
        self.wrap.setToolTip("يلفّ النصّ الطويل (الاسم والقسم) على أكثر من سطر في الشاشة والطباعة؛ وبدونه سطر واحد")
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

    def _combo(self, width: int) -> QComboBox:
        combo = QComboBox()
        combo.setFixedWidth(width)
        combo.currentIndexChanged.connect(lambda _i: self._changed())
        return combo

    def _build_filters(self) -> QFrame:
        box = QFrame()
        box.setObjectName("filters")
        box.setStyleSheet(f"QFrame#filters {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:7px; }}")
        lines = QVBoxLayout(box)
        lines.setContentsMargins(8, 6, 8, 6)
        lines.setSpacing(6)
        # الصفّ الأوّل: تاريخ الاستحقاق (إلزامي) والموظف
        one = QHBoxLayout()
        one.setSpacing(6)
        self.due = NullableDateEdit()
        self.due.setFixedWidth(130)
        self.due.dateChanged.connect(lambda _d: self._due_edited())
        one.addWidget(self._label("تاريخ الاستحقاق"))
        one.addWidget(self.due)
        for kind in DUE_KEYS:
            chip = self._chip(DUE_TEXT[kind], lambda _c=False, k=kind: self.set_due(k))
            self.chips[kind] = chip
            one.addWidget(chip)
        one.addSpacing(10)
        one.addWidget(self._label("الموظف"))
        self.employee = LookupField(employee_source(self.service.db), "الموظفون", EMPLOYEE_COLUMNS, key_field="id",
                                    display_field="full_name", key_placeholder="الكود", display_placeholder="الكلّ — اضغط 🔍",
                                    key_width=70)
        self.employee.changed.connect(lambda _v: self._changed())
        one.addWidget(self.employee, 1)
        lines.addLayout(one)
        # الصفّ الثاني: القسم والجنسية والبحث و«النشطون فقط» والتجميع
        two = QHBoxLayout()
        two.setSpacing(6)
        self.department = self._combo(150)
        self.nationality = self._combo(130)
        self._fill_combo(self.department, [(r["id"], r["name"]) for r in self.service.departments()])
        self._fill_combo(self.nationality, [(r["id"], r["name"]) for r in self.service.nationalities()])
        for text, combo in (("القسم", self.department), ("الجنسية", self.nationality)):
            two.addWidget(self._label(text))
            two.addWidget(combo)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 بحث بالاسم أو الكود…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(230)
        self.search.textChanged.connect(lambda _t: self._timer.start())
        two.addWidget(self.search)
        self.active_only = QCheckBox("النشطون فقط")
        self.active_only.setChecked(True)
        self.active_only.setToolTip("ألغِ العلامة لتظهر الموظفين «غير النشطين» أيضًا (بعلامة «غير نشط»)")
        self.active_only.toggled.connect(lambda _c: self._changed())
        two.addWidget(self.active_only)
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
        with QSignalBlocker(combo):
            combo.clear()
            combo.addItem("الكلّ", None)
            for value, text in items:
                combo.addItem(text, value)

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
        note = QLabel(formula_text(self.spec))
        note.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
        foot.addWidget(self.count_label)
        foot.addStretch(1)
        foot.addWidget(note)
        root.addLayout(foot)

    # ---- الفلاتر -------------------------------------------------------------
    def due_value(self) -> dt.date:
        """تاريخ الاستحقاق (إلزامي: الفارغ = اليوم)."""
        return self.due.value() or self.today

    def filters(self) -> LeaveCalcFilters:
        return LeaveCalcFilters(due_date=self.due_value(), employee_id=self.employee.value(),
                                department_id=self.department.currentData(), nationality_id=self.nationality.currentData(),
                                search=self.search.text().strip(), active_only=self.active_only.isChecked())

    def _changed(self) -> None:
        self.refresh()

    def _mark_chips(self) -> None:
        current = self.due_value()
        for kind, chip in self.chips.items():
            with QSignalBlocker(chip):
                chip.setChecked(due_date(kind, self.today) == current)

    def _due_edited(self) -> None:
        """تعديل التاريخ يدويًّا يحدّد زرّ «اليوم / آخر الشهر / آخر السنة» إن طابقه."""
        self._mark_chips()
        self._changed()

    def set_due(self, kind: str, refresh: bool = True) -> None:
        with QSignalBlocker(self.due):
            self.due.set_value(due_date(kind, self.today))
        self._mark_chips()
        if refresh:
            self.refresh()

    def set_group(self, group: str) -> None:
        self.group = group
        self.refresh()

    def reset_filters(self) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        for combo in (self.department, self.nationality):
            with QSignalBlocker(combo):
                combo.setCurrentIndex(0)
        with QSignalBlocker(self.active_only):
            self.active_only.setChecked(True)
        with QSignalBlocker(self.employee):
            self.employee.set_value(None)
        self.group = GROUP_NONE
        self.set_due(DUE_TODAY)

    # ---- العرض ------------------------------------------------------------------
    def _current_group(self) -> str | None:
        return None if self.group == GROUP_NONE else self.group

    def refresh(self) -> None:
        group = self._current_group()
        try:
            self.rows = self.service.listing(self.filters(), group)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, self.TITLE, exc)
            return
        self.totals = totals_of(self.rows)
        self.group_totals = {g["label"]: g for g in groups_of(self.rows, group)} if group else {}
        for g, chip in self.group_chips.items():
            with QSignalBlocker(chip):
                chip.setChecked(g == self.group)
        for card in self.cards_spec:
            self.cards[card.key].set(card.value(self.totals), card.sub(self.totals))
        self._fill_table(group)
        negative = f" · {self.totals['negative']} رصيده بالسالب" if self.totals["negative"] else ""
        self.count_label.setText(f"حتى {fmt_date(self.due_value())}: {len(self.rows)} موظفًا{negative}")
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
                self._fill_group(r, len(columns), payload)
            elif kind == "subtotal":
                self._fill_sum(r, columns, self.group_totals[payload], f"إجمالي {payload}", SUBTOTAL_BACK, bold)
            else:
                self._fill_sum(r, columns, self.totals, f"الإجمالي — {self.totals['employees']} موظفًا", TOTAL_BACK, bold)
        self.table.setUpdatesEnabled(True)
        wrap = self.wrap.isChecked()
        self.table.setWordWrap(wrap)
        self.table.setTextElideMode(Qt.ElideNone if wrap else Qt.ElideRight)
        fit_rows(self.table)
        self.fit_owner()

    def fit_owner(self) -> None:
        """عمود الموظف بقدر أطول اسم + هامش (لا يُقصّ)، ويتمدّد بباقي العرض إن اتّسع الجدول؛ ثمّ ارتفاع الصفوف."""
        keys = [c.key for c in getattr(self, "columns", [])]
        if "employee_name" in keys and len(keys) == self.table.columnCount():
            owner = keys.index("employee_name")
            metrics = self.table.fontMetrics()
            longest = max((metrics.horizontalAdvance(f"{r['employee_name'] or ''}{INACTIVE_MARK if r['inactive'] else ''}")
                           for r in self.rows), default=0)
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
            color = back = None
            if column.key == "seq":
                text = str(row.get("seq", ""))
            elif column.key in DAY_KEYS:
                text = cell_text(column.key, value, self.spec)
                if value is not None and not value and column.key not in ("earned", BALANCE):
                    text = "—"
                if column.key == BALANCE:
                    color, back = (PAID_TEXT, NEG_BACK) if (value is not None and value < 0) else (BALANCE_TEXT, BALANCE_BACK)
                elif value and column.key == "paid_days":
                    color = PAID_TEXT
                elif value and column.key == "overtime_days":
                    color = OVERTIME_TEXT
                elif column.key == "unpaid_days":
                    color = MUTED_TEXT
            elif column.kind == "date":
                text = fmt_date(value) if value else NO_HIRE_TEXT
                if not value:
                    color = MUTED_TEXT
            elif column.key == "employee_name":
                text = f"{value or ''}{INACTIVE_MARK if row.get('inactive') else ''}"
                if row.get("inactive"):
                    color = INACTIVE_TEXT
            elif column.key == self.spec.period_key:
                text = "—" if value is None else f"{value:,}"
            else:
                text = "" if value is None else str(value)
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)                      # كلّ خلايا الجدول في الوسط
            if color:
                item.setForeground(QBrush(QColor(color)))
                if column.key not in ("unpaid_days", "hire_date"):
                    self._bold(item)
            if back:
                item.setBackground(QBrush(QColor(back)))
                self._bold(item)
            if column.key == "hire_date" and not value:
                item.setToolTip("لا تاريخ تعيين في ملف الموظف — لا يُحسب له رصيد")
            self.table.setItem(r, c, item)

    def _fill_group(self, r: int, columns: int, label: str) -> None:
        item = QTableWidgetItem(f"▾ {label}{group_tail(self.group_totals.get(label), self.spec)}")
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._bold(item)
        item.setBackground(QBrush(QColor(GROUP_BACK)))
        item.setForeground(QBrush(QColor("#0B3B23")))
        self.table.setItem(r, 0, item)
        if columns > 1:
            self.table.setSpan(r, 0, 1, columns)

    def _fill_sum(self, r: int, columns, t: dict, label: str, back: str, bold: QFont) -> None:  # noqa: ANN001
        first = next((i for i, c in enumerate(columns) if c.key in DAY_KEYS), len(columns))
        for c, column in enumerate(columns):
            text = cell_text(column.key, t[column.key], self.spec) if column.key in DAY_KEYS else ""
            if c == 0:
                text = label
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)
            item.setFont(bold)
            item.setBackground(QBrush(QColor(back)))
            item.setForeground(QBrush(QColor("#FFFFFF")))
            self.table.setItem(r, c, item)
        if first > 1:
            self.table.setSpan(r, 0, 1, first)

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
        dialog = ColumnsDialog(self.prefs, self.TITLE, self)
        if dialog.exec():
            self.prefs.save()
            self.refresh()

    def print_choices(self) -> PrintChoices:
        """الافتراضي: الجدول وحده (والملخّصان اختياريّان) حتى يختار المستخدم غير ذلك."""
        choices = PrintChoices(self.spec.target, SESSION.username or "", PRINT_SECTIONS)
        if not _read().get(choices.store_key):
            choices.hidden = {f"sum_{d}" for d in SUMMARY_DIMS}
        return choices

    def choose_print(self) -> None:
        if not any(self.can(a) for a in ("preview", "print", "export")):
            return
        dialog = PrintChoiceDialog(self.print_choices(), f"شكل طباعة {self.TITLE}",
                                   "اختر ما يظهر في الورقة (رصيد الموظفين · الملخّص بالقسم والجنسية)", self,
                                   locked_note="الأرقام الإجمالية")
        dialog.exec()
        if dialog.action:
            self.output({"preview": "preview", "print": "print", "pdf": "pdf"}[dialog.action])

    # ---- المعاينة والطباعة وPDF والتصدير ----------------------------------------------
    def subtitle(self) -> str:
        f = self.filters()
        parts = [f"حتى {fmt_date(f.due_date)}"]
        if f.employee_id is not None:
            parts.append(f"الموظف: {(self.employee.record() or {}).get('full_name', '')}")
        if f.department_id is not None:
            parts.append(f"القسم: {self.department.currentText()}")
        if f.nationality_id is not None:
            parts.append(f"الجنسية: {self.nationality.currentText()}")
        if f.search:
            parts.append(f"بحث: {f.search}")
        parts.append("الموظفون النشطون" if f.active_only else "كلّ الموظفين")
        if self.group != GROUP_NONE:
            parts.append(f"مجمَّع ب{GROUP_TEXT[self.group]}")
        return " — ".join(parts)

    def build_html(self, action: str, choices: PrintChoices | None = None) -> str:
        group = self._current_group()
        choices = choices or self.print_choices()
        f = self.filters()
        rows = self.service.full_rows(action, f, group)
        return build_leave_calc_html(LeaveCalcPrint(
            self.spec, self.prefs.print_columns(), rows, totals_of(rows), f.due_date, self.subtitle(), group,
            choices.shown("details"), tuple(d for d in SUMMARY_DIMS if choices.shown(f"sum_{d}")),
            SESSION.username or "", wrap=self.wrap.isChecked()))

    def output(self, action: str) -> None:
        """معاينة (preview) · طباعة (print) · حفظ PDF (pdf ← صلاحية «تصدير») — A4 بالعرض."""
        permission = "export" if action == "pdf" else action
        if not self.can(permission):
            return
        try:
            html_print.warm_up()
            page = self.build_html(permission)
            if action == "preview":
                html_print.preview_pdf(self.TITLE, page, landscape=True)
            elif action == "pdf":
                name = f"{html_print.safe_name(self.TITLE)} {self.due_value():%d-%m-%Y}.pdf"
                html_print.save_pdf_dialog(self, self.TITLE, page, name, landscape=True)
            else:
                html_print.print_dialog(self, self.TITLE, page, landscape=True)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "طباعة", exc)

    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{self.TITLE} {self.due_value():%d-%m-%Y}.xlsx",
                                              "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """الحاسبة كاملةً بأعمدة «الطباعة / PDF / Excel» المختارة، وورقتا ملخّص بالقسم والجنسية (الرصيد المستحق)."""
        try:
            rows = self.service.full_rows("export", self.filters(), self._current_group())
            t = totals_of(rows)
            columns = self.prefs.print_columns()
            day_keys = [c.key for c in columns if c.key in DAY_KEYS and c.key != BALANCE]
            sheets = [SummarySheet(f"ملخّص {SUMMARY_TITLES[dim]}", GROUP_TEXT[dim],
                                   [(g["label"], g["employees"], g["no_hire"], g[BALANCE])
                                    for g in groups_of(rows, dim, by_balance=True)], ("عدد الموظفين", "بلا تاريخ تعيين"))
                      for dim in SUMMARY_DIMS]
            cards = [("تاريخ الاستحقاق", fmt_date(self.due_value()))] + [(c.title, c.excel(t)) for c in self.cards_spec]
            write_report_workbook(path, self.TITLE, self.subtitle(), cards, columns, rows, SESSION.username or "",
                                  total_key=BALANCE, extra_total_keys=day_keys, summaries=sheets,
                                  sheet_title="رصيد الأجازات")
        except BusinessError as exc:
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} موظفًا.")
        return True


class LeaveCalcMonthScreen(LeaveCalcScreen):
    """«حاسبة الأجازات بالشهر» (HissapAgaza) — ``rep.rep_leave_calc_month.*``."""

    METHOD = METHOD_MONTH


class LeaveCalcDaysScreen(LeaveCalcScreen):
    """«حاسبة الأجازات بالأيام» (HissapAgaza1) — ``rep.rep_leave_calc_days.*``."""

    METHOD = METHOD_DAYS


__all__ = ["LeaveCalcScreen", "LeaveCalcMonthScreen", "LeaveCalcDaysScreen", "INACTIVE_MARK", "NO_HIRE_TEXT", "PRINT_SECTIONS",
           "days_text"]
