"""شاشات تقارير الحركات الخمسة (المرحلة 6، القرار 34) — **نفس تصميم «تقرير الوقت الإضافي» وسلوكه بالظبط** (القرار 33):

```
┌ ترويسة خضراء: <أيقونة> <عنوان التقرير> ··································· المستخدم · التاريخ ┐
│ [التفاف النصّ][عرض][معاينة][طباعة][PDF][Excel][شكل الطباعة][الأعمدة][تفريغ][خروج]                   │
│ من [__] إلى [__]  (الكلّ)(الشهر الحالي)(الشهر السابق)(السنة)   الموظف [كود][اسم][🔍]              │
│ القسم ▾  الجنسية ▾  [نوع الأجازة ▾]  بحث…  ☐ النشطون فقط   تجميع: (بدون)(الموظف)(القسم)(الجنسية)(الشهر) │
│ 5 كروت ملوّنة (حسب التقرير)                                                                          │
│ الجدول (كلّ الخلايا في الوسط) — مسطّح أو مجمَّع بسطر لكلّ مجموعة — وصفّ الإجمالي — «عرض المزيد»     │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
صنف واحد عامّ :class:`MovementReportScreen` تحدّد «وصفته» (``UiSpec``) الأعمدة والكروت والمجاميع، ولكلّ تقرير صنف صغير
بصلاحياته المستقلّة ``rep.<التقرير>.view/preview/print/export``؛ والطباعة بالقالب «ب» (A4 بالعرض لتقرير الأجازات).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from app.security.session import SESSION
from app.services.employee_lookup import EMPLOYEE_COLUMNS, employee_source
from app.services.errors import BusinessError
from app.services.movement_report_service import (FIRST_PAGE, GROUP_NONE, GROUP_TEXT, GROUPS, MORE_STEP, PERIOD_ALL,
                                                  PERIOD_CURRENT, PERIOD_PREVIOUS, PERIOD_TEXT, PERIOD_YEAR, MovementFilters,
                                                  MovementReportService, group_label, period_range)
from app.ui.common import html_print, messages
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.lookup_field import LookupField
from app.ui.common.movement_report_columns import UI_SPECS, Card, UiSpec, visible
from app.ui.common.movement_report_print import (MovementReportPrint, build_movement_html, group_tail, metric_text,
                                                 total_label)
from app.ui.common.overtime_report_print import SUMMARY_TITLES, fmt_date, money, num
from app.ui.common.print_choices import ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices, _read
from app.ui.common.report_columns import ColumnPrefs, ColumnsDialog
from app.ui.common.report_excel import SummarySheet, write_report_workbook
from app.ui.common.report_table import MIN_ROW_HEIGHT, begin_fill, fit_heights, fit_rows, style_table
from app.ui.common.theme import BORDER_CARD, GREEN, TEXT_MUTED, toolbar_button_style

SUMMARY_DIMS = ("department", "nationality", "employee", "month")
PRINT_ITEMS = (ChoiceItem("details", "التفاصيل (الحركات)"),
               *(ChoiceItem(f"sum_{d}", f"ملخّص {SUMMARY_TITLES[d]}") for d in SUMMARY_DIMS))
PRINT_SECTIONS = (ChoiceSection("parts", "أجزاء التقرير المطبوع", "🧾", PRINT_ITEMS),)
PERIOD_KEYS = (PERIOD_ALL, PERIOD_CURRENT, PERIOD_PREVIOUS, PERIOD_YEAR)
# عمود الموظف بقدر أطول اسم + هامش مريح (لا يُقصّ الاسم)، وعمود الملاحظات يتمدّد بباقي العرض
OWNER_EXTRA_WIDTH = 60
OWNER_MIN_WIDTH = 190
OWNER_MAX_WIDTH = 340
TICKET_COLORS = {True: "#087443", False: "#6B7280"}
COLORED_TEXT = "#1D4ED8"


def cell_text(key: str, kind: str, value: Any, row: dict) -> str:
    if key == "seq":
        return str(row.get("seq", ""))
    if hasattr(value, "strftime"):
        return fmt_date(value)
    if kind == "money":
        return money(value)
    if kind == "qty":
        return num(value)
    if value is None or value == "":
        return "—" if kind in ("text", "date") and key not in ("employee_name",) else ""
    return str(value)


class ColorCard(QFrame):
    """كرت ملوّن: أيقونة وعنوان ورقم كبير وسطر صغير، وحافّة ملوّنة يمينًا (كروت الإضافي)."""

    def __init__(self, card: Card) -> None:
        super().__init__()
        color, bg = card.color
        self.setObjectName("colorCard")
        self.setStyleSheet(f"QFrame#colorCard {{ background:{bg}; border:1px solid #E5E7EB; border-right:5px solid {color}; "
                           "border-radius:10px; } QLabel { background:transparent; }")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 12, 6)
        layout.setSpacing(10)
        badge = QLabel(card.icon)
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(40, 40)
        badge.setStyleSheet(f"background:#FFFFFF; border:1px solid {color}; border-radius:10px; font-size:19px;")
        text = QVBoxLayout()
        text.setSpacing(0)
        self.title = QLabel(card.title)
        self.title.setStyleSheet("color:#4B5563; font-size:12px; font-weight:800;")
        self.value = QLabel("—")
        self.value.setStyleSheet(f"color:{color}; font-size:21px; font-weight:900;")
        self.sub = QLabel("")
        self.sub.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px; font-weight:700;")
        for label in (self.title, self.value, self.sub):
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            text.addWidget(label)
        layout.addWidget(badge)
        layout.addLayout(text, 1)

    def set(self, value: str, sub: str = "") -> None:
        self.value.setText(value)
        self.sub.setText(sub)


class MovementReportScreen(QWidget):
    REPORT_KEY = ""                 # يحدّده الصنف الفرعي (rep_absences …)

    def __init__(self, service: MovementReportService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        super().__init__(parent)
        self.spec: UiSpec = UI_SPECS[self.REPORT_KEY]
        self.TITLE, self.ICON = self.spec.title, self.spec.icon
        self.service = service or MovementReportService(self.spec.report)
        self.today = today or dt.date.today()
        self.group = GROUP_NONE
        self.limit = FIRST_PAGE
        self.rows: list[dict[str, Any]] = []
        self.totals: dict[str, Any] = {}
        self.group_totals: dict[str, dict[str, Any]] = {}
        self.prefs = ColumnPrefs(self.REPORT_KEY, SESSION.username or "", self.spec.columns())
        self.chips: dict[str, QPushButton] = {}
        self.group_chips: dict[str, QPushButton] = {}
        self.cards: dict[str, ColorCard] = {}
        self.kind_combo: QComboBox | None = None
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(f"{self.ICON}  {self.TITLE}")
        self.setMinimumSize(1180, 700)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.refresh)
        self._build_ui()
        self.set_period(PERIOD_CURRENT, refresh=False)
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
        icon = QLabel(self.ICON)
        icon.setObjectName("hdrIcon")
        icon.setFixedSize(44, 44)
        icon.setAlignment(Qt.AlignCenter)
        title = QLabel(self.TITLE)
        title.setStyleSheet("font-size:25px; font-weight:900;")
        sub = QLabel(self.spec.header_sub)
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
        self.report_title = QLabel(f"{self.ICON} {self.TITLE}")
        self.report_title.setStyleSheet(f"color:{GREEN}; font-weight:900; font-size:17px;")
        row.addWidget(self.report_title)
        row.addStretch(1)
        self.wrap = QCheckBox("التفاف النصّ")
        self.wrap.setChecked(True)
        self.wrap.setToolTip("يلفّ النصّ الطويل (الاسم والملاحظات) على أكثر من سطر في الشاشة والطباعة؛ وبدونه سطر واحد")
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
        # الصفّ الأوّل: الفترة والموظف
        one = QHBoxLayout()
        one.setSpacing(6)
        self.date_from = NullableDateEdit()
        self.date_to = NullableDateEdit()
        for edit in (self.date_from, self.date_to):
            edit.setFixedWidth(130)
            edit.dateChanged.connect(lambda _d: self._dates_edited())
        one.addWidget(self._label("من"))
        one.addWidget(self.date_from)
        one.addWidget(self._label("إلى"))
        one.addWidget(self.date_to)
        for kind in PERIOD_KEYS:
            chip = self._chip(PERIOD_TEXT[kind], lambda _c=False, k=kind: self.set_period(k))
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
        # الصفّ الثاني: القسم والجنسية و(نوع الأجازة) والبحث و«النشطون فقط» والتجميع
        two = QHBoxLayout()
        two.setSpacing(6)
        self.department = self._combo(150)
        self.nationality = self._combo(130)
        self._fill_combo(self.department, [(r["id"], r["name"]) for r in self.service.departments()])
        self._fill_combo(self.nationality, [(r["id"], r["name"]) for r in self.service.nationalities()])
        combos = [("القسم", self.department), ("الجنسية", self.nationality)]
        if self.spec.report.kind_label:
            self.kind_combo = self._combo(150)
            self._fill_combo(self.kind_combo, [(r["id"], r["name"]) for r in self.service.kinds()])
            combos.append((self.spec.report.kind_label, self.kind_combo))
        for text, combo in combos:
            two.addWidget(self._label(text))
            two.addWidget(combo)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 بحث في الملاحظات أو الاسم…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(230)
        self.search.textChanged.connect(lambda _t: self._timer.start())
        two.addWidget(self.search)
        self.active_only = QCheckBox("النشطون فقط")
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
        for card in self.spec.cards:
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
        self.table.setStyleSheet("QHeaderView::section { background:#137A38; color:#FFFFFF; font-weight:900; padding:6px; }")
        style_table(self.table)
        root.addWidget(self.table, 1)
        foot = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        self.more_button = self._button("+ عرض المزيد", "refresh", self.show_more)
        foot.addWidget(self.count_label)
        foot.addStretch(1)
        foot.addWidget(self.more_button)
        root.addLayout(foot)

    # ---- الفلاتر -------------------------------------------------------------
    def filters(self) -> MovementFilters:
        return MovementFilters(
            date_from=self.date_from.value(), date_to=self.date_to.value(), employee_id=self.employee.value(),
            department_id=self.department.currentData(), nationality_id=self.nationality.currentData(),
            kind_id=self.kind_combo.currentData() if self.kind_combo is not None else None,
            search=self.search.text().strip(), active_only=self.active_only.isChecked())

    def _changed(self) -> None:
        self.limit = FIRST_PAGE
        self.refresh()

    def _dates_edited(self) -> None:
        """تعديل التاريخ يدويًّا يُلغي تحديد زرّ الفترة السريع."""
        for chip in self.chips.values():
            with QSignalBlocker(chip):
                chip.setChecked(False)
        self._changed()

    def set_period(self, kind: str, refresh: bool = True) -> None:
        first, last = period_range(kind, self.today)
        for edit, value in ((self.date_from, first), (self.date_to, last)):
            with QSignalBlocker(edit):
                edit.set_value(value)
        for k, chip in self.chips.items():
            with QSignalBlocker(chip):
                chip.setChecked(k == kind)
        self.limit = FIRST_PAGE
        if refresh:
            self.refresh()

    def set_group(self, group: str) -> None:
        self.group = group
        self.limit = FIRST_PAGE
        self.refresh()

    def reset_filters(self) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        for combo in (self.department, self.nationality, self.kind_combo):
            if combo is not None:
                with QSignalBlocker(combo):
                    combo.setCurrentIndex(0)
        with QSignalBlocker(self.active_only):
            self.active_only.setChecked(False)
        with QSignalBlocker(self.employee):
            self.employee.set_value(None)
        self.set_period(PERIOD_CURRENT, refresh=False)
        self.group = GROUP_NONE
        self.limit = FIRST_PAGE
        self.refresh()

    def show_more(self) -> None:
        self.limit += MORE_STEP
        self.refresh()

    # ---- العرض ------------------------------------------------------------------
    def _current_group(self) -> str | None:
        return None if self.group == GROUP_NONE else self.group

    def refresh(self) -> None:
        f = self.filters()
        group = self._current_group()
        try:
            self.totals = self.service.totals(f)
            self.rows = self.service.listing(f, group, 0, self.limit)
            self.group_totals = ({g["label"]: g for g in self.service.groups(f, group)} if group else {})
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, self.TITLE, exc)
            return
        for g, chip in self.group_chips.items():
            with QSignalBlocker(chip):
                chip.setChecked(g == self.group)
        for card in self.spec.cards:
            self.cards[card.key].set(card.value(self.totals), card.sub(self.totals))
        self._fill_table(group)
        total = self.totals["entries"]
        self.count_label.setText(f"المعروض {len(self.rows)} من {total}")
        self.more_button.setVisible(len(self.rows) < total)
        self._update_buttons()

    def _fill_table(self, group: str | None) -> None:
        columns = visible(self.prefs.screen_columns(), group)
        begin_fill(self.table)
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels([c.title for c in columns])
        keys = [c.key for c in columns]
        body_rows: list[tuple[str, Any]] = []
        last: Any = object()
        for row in self.rows:
            if group:
                label = group_label(row, group)
                if label != last:
                    body_rows.append(("group", label))
                    last = label
            body_rows.append(("row", row))
        body_rows.append(("total", None))
        self.table.setRowCount(len(body_rows))
        bold = QFont(self.table.font())
        bold.setBold(True)
        for r, (kind, payload) in enumerate(body_rows):
            if kind == "row":
                self._fill_row(r, columns, payload)
            elif kind == "group":
                self._fill_group(r, len(columns), payload)
            else:
                self._fill_total(r, keys, bold)
        self.table.setUpdatesEnabled(True)
        # «ملاحظات» تتمدّد بباقي العرض وعمود الموظف بقدر أطول اسم + هامش؛ وبلا ملاحظات (الأجازات) يتمدّد عمود الموظف
        wrap = self.wrap.isChecked()
        self.table.setWordWrap(wrap)
        self.table.setTextElideMode(Qt.ElideNone if wrap else Qt.ElideRight)
        notes = keys.index("notes") if "notes" in keys else None
        owner = keys.index("employee_name") if "employee_name" in keys else None
        fit_rows(self.table, notes if notes is not None else owner)
        if owner is not None and notes is not None:
            width = min(max(self.table.columnWidth(owner) + OWNER_EXTRA_WIDTH, OWNER_MIN_WIDTH), OWNER_MAX_WIDTH)
            self.table.horizontalHeader().setSectionResizeMode(owner, QHeaderView.Interactive)
            self.table.setColumnWidth(owner, width)
        fit_heights(self.table)
        if not wrap:                                                   # سطر واحد: كلّ الصفوف بالارتفاع الأدنى
            for r in range(self.table.rowCount()):
                self.table.setRowHeight(r, MIN_ROW_HEIGHT)

    def _fill_row(self, r: int, columns, row: dict) -> None:  # noqa: ANN001
        for c, column in enumerate(columns):
            item = QTableWidgetItem(cell_text(column.key, column.kind, row.get(column.key), row))
            item.setTextAlignment(Qt.AlignCenter)                      # كلّ خلايا الجدول في الوسط
            color = None
            if column.key == "ticket_status":
                color = TICKET_COLORS[bool(row.get("ticket_obtained"))]
            elif column.key in self.spec.colored:
                color = COLORED_TEXT
            if color:
                item.setForeground(QBrush(QColor(color)))
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            self.table.setItem(r, c, item)

    def _fill_group(self, r: int, columns: int, label: str) -> None:
        item = QTableWidgetItem(f"▾ {label}{group_tail(self.spec, self.group_totals.get(label))}")
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        font = item.font()
        font.setBold(True)
        item.setFont(font)
        item.setBackground(QBrush(QColor("#E7F6EE")))
        item.setForeground(QBrush(QColor("#0B3B23")))
        self.table.setItem(r, 0, item)
        if columns > 1:
            self.table.setSpan(r, 0, 1, columns)

    def _fill_total(self, r: int, keys: list[str], bold: QFont) -> None:
        metrics = {m.key: m for m in self.spec.report.sql.metrics}
        first = next((i for i, k in enumerate(keys) if k in metrics), len(keys))
        for c, key in enumerate(keys):
            text = metric_text(metrics[key], self.totals[key]) if key in metrics else ""
            if c == 0:
                text = total_label(self.spec, self.totals)
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)
            item.setFont(bold)
            item.setBackground(QBrush(QColor("#0F6B30")))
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

    @property
    def print_id(self) -> str:
        return self.REPORT_KEY.removeprefix("rep_") + "_report"

    def print_choices(self) -> PrintChoices:
        """أجزاء الطباعة: الافتراضي التفاصيل وحدها (والملخّصات اختيارية) حتى يختار المستخدم غير ذلك."""
        choices = PrintChoices(self.print_id, SESSION.username or "", PRINT_SECTIONS)
        if not _read().get(choices.store_key):
            choices.hidden = {f"sum_{d}" for d in SUMMARY_DIMS}
        return choices

    def choose_print(self) -> None:
        """نافذة «شكل الطباعة»: التفاصيل و/أو الجداول الملخّصة، ثمّ معاينة أو طباعة أو PDF (كلٌّ بصلاحيته)."""
        if not any(self.can(a) for a in ("preview", "print", "export")):
            return
        dialog = PrintChoiceDialog(self.print_choices(), f"شكل طباعة {self.TITLE}",
                                   "اختر ما يظهر في الورقة (التفاصيل أو الملخّصات بالقسم والجنسية والموظف والشهر)", self,
                                   locked_note="الأرقام الإجمالية")
        dialog.exec()
        if dialog.action:
            self.output({"preview": "preview", "print": "print", "pdf": "pdf"}[dialog.action])

    # ---- المعاينة والطباعة وPDF والتصدير ----------------------------------------------
    def subtitle(self) -> str:
        f = self.filters()
        parts = []
        if f.date_from or f.date_to:
            parts.append(f"الفترة: من {fmt_date(f.date_from) or '…'} إلى {fmt_date(f.date_to) or '…'}")
        else:
            parts.append("كلّ الفترات")
        if f.employee_id is not None:
            parts.append(f"الموظف: {(self.employee.record() or {}).get('full_name', '')}")
        if f.department_id is not None:
            parts.append(f"القسم: {self.department.currentText()}")
        if f.nationality_id is not None:
            parts.append(f"الجنسية: {self.nationality.currentText()}")
        if f.kind_id is not None and self.kind_combo is not None:
            parts.append(f"{self.spec.report.kind_label}: {self.kind_combo.currentText()}")
        if f.search:
            parts.append(f"بحث: {f.search}")
        parts.append("الموظفون النشطون" if f.active_only else "كلّ الموظفين")
        if self.group != GROUP_NONE:
            parts.append(f"مجمَّع ب{GROUP_TEXT[self.group]}")
        return " — ".join(parts)

    def build_html(self, action: str, choices: PrintChoices | None = None) -> str:
        f = self.filters()
        group = self._current_group()
        choices = choices or self.print_choices()
        details = choices.shown("details")
        rows = self.service.full_rows(action, f, group) if details else []
        summaries = {d: self.service.summary(action, f, d) for d in SUMMARY_DIMS if choices.shown(f"sum_{d}")}
        group_totals = {g["label"]: g for g in self.service.groups(f, group)} if (group and details) else {}
        return build_movement_html(MovementReportPrint(
            self.spec, self.prefs.print_columns(), rows, self.service.totals(f), self.subtitle(), group, group_totals,
            details, summaries, SESSION.username or "", wrap=self.wrap.isChecked()))

    def output(self, action: str) -> None:
        """معاينة (preview) · طباعة (print) · حفظ PDF (pdf ← صلاحية «تصدير»)."""
        permission = "export" if action == "pdf" else action
        if not self.can(permission):
            return
        landscape = self.spec.landscape
        try:
            html_print.warm_up()
            page = self.build_html("export" if action == "pdf" else action)
            if action == "preview":
                html_print.preview_pdf(self.TITLE, page, landscape=landscape)
            elif action == "pdf":
                html_print.save_pdf_dialog(self, self.TITLE, page, f"{html_print.safe_name(self.TITLE)}.pdf",
                                           landscape=landscape)
            else:
                html_print.print_dialog(self, self.TITLE, page, landscape=landscape)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "طباعة", exc)

    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{self.TITLE}.xlsx", "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """كلّ الحركات بفلتر الشاشة بأعمدة «الطباعة / PDF / Excel» المختارة، وأوراق ملخّص بالقسم والجنسية والموظف والشهر."""
        try:
            f = self.filters()
            rows = self.service.full_rows("export", f, self._current_group())
            t = self.service.totals(f)
            cards = [(c.title, c.excel(t)) for c in self.spec.cards]
            metrics = self.spec.report.sql.metrics
            main = metrics[0]
            sheets = []
            for dim in SUMMARY_DIMS:
                groups = self.service.summary("export", f, dim)
                sheets.append(SummarySheet(f"ملخّص {SUMMARY_TITLES[dim]}", GROUP_TEXT[dim],
                                           [(g["label"], g["entries"], g["employees"], g[main.key]) for g in groups],
                                           ("عدد الحركات", "عدد الموظفين")))
            write_report_workbook(path, self.TITLE, self.subtitle(), cards, self.prefs.print_columns(), rows,
                                  SESSION.username or "", total_key=main.key,
                                  extra_total_keys=tuple(m.key for m in metrics[1:]), summaries=sheets,
                                  sheet_title="التقرير")
        except BusinessError as exc:
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} سطرًا.")
        return True


class AbsencesReportScreen(MovementReportScreen):
    REPORT_KEY = "rep_absences"


class DeductionsReportScreen(MovementReportScreen):
    REPORT_KEY = "rep_deductions"


class BonusesReportScreen(MovementReportScreen):
    REPORT_KEY = "rep_bonuses"


class AdvancesReportScreen(MovementReportScreen):
    REPORT_KEY = "rep_advances"


class LeavesReportScreen(MovementReportScreen):
    REPORT_KEY = "rep_leaves"


SCREENS: dict[str, type[MovementReportScreen]] = {cls.REPORT_KEY: cls for cls in (
    AbsencesReportScreen, DeductionsReportScreen, BonusesReportScreen, AdvancesReportScreen, LeavesReportScreen)}

__all__ = ["MovementReportScreen", "AbsencesReportScreen", "DeductionsReportScreen", "BonusesReportScreen",
           "AdvancesReportScreen", "LeavesReportScreen", "SCREENS", "ColorCard", "cell_text", "OWNER_MIN_WIDTH",
           "OWNER_MAX_WIDTH", "OWNER_EXTRA_WIDTH"]
