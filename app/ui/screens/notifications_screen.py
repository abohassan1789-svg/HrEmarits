"""شاشة «تقارير الإشعارات» — النموذج 2 من المعرض + الطباعة بالقالب «ب» (قرار المستخدم 2026-12-12، القرار 32).

```
┌ ترويسة خضراء: 🔔 تقارير الإشعارات ·········································· المستخدم · التاريخ ┐
│ ┌ الإشعارات ┐ │ [اسم التقرير]            [عرض][معاينة][طباعة][PDF][Excel][الأعمدة][تفريغ][خروج] │
│ │ 👥 وثائق الموظفين │ الحالة: (الكلّ)(منتهية)(خلال 60 يومًا)(سارية)(بلا تاريخ)  بحث…  ☑ النشطون فقط │
│ │ [الهوية][الإقامة]…│ كروت العدد · الجدول مرتّبًا بالأقرب انتهاءً · «المعروض n من N» + «عرض المزيد»  │
│ │ 🚗 السيارات …     │                                                                               │
│ │ 🏢 المنشأة والشركة│                                                                               │
└─────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

* شاشة الأكسس ``Report3``: 14 زرًّا يفتح كلٌّ تقريره؛ هنا زرّ واحد في القائمة يفتح اللوحة، ولكلّ تقرير **صلاحياته المستقلّة**
  (``rep.ntf_*.view/preview/print/export``): ما ليس لك عرضه يظهر **مقفولًا 🔒**، والمعاينة والطباعة وPDF/Excel كلٌّ بصلاحيته.
* على كلّ زرّ عدد المنتهية والقريبة؛ والجدول: الأقرب انتهاءً (المنتهية أوّلًا) والنشطون فقط افتراضيًّا؛ أوّل 300 + «عرض المزيد».
* الأعمدة بـ``⚙ الأعمدة`` (الشاشة والطباعة وPDF وExcel لكلّ مستخدم ولكلّ تقرير)، والطباعة بقالب «ب» بشعار المنشأة.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from app.security.session import SESSION
from app.services.employee_service import EXPIRED, NONE, OK, SOON
from app.services.errors import BusinessError
from app.services.notification_service import (DEF_BY_KEY, DEFS, FIRST_PAGE, GROUP_TITLES, MORE_STEP, STATE_ALL,
                                               STATE_EXPIRED, STATE_KEYS, STATE_NONE, STATE_OK, STATE_SOON,
                                               STATE_TEXT, WARN_DAYS, NotificationService, NotifyDef)
from app.ui.common import html_print, messages
from app.ui.common.notification_columns import columns_for
from app.ui.common.notification_print import NotificationPrint, build_notification_html
from app.ui.common.report_columns import ColumnPrefs, ColumnsDialog
from app.ui.common.report_excel import write_report_workbook
from app.ui.common.report_table import begin_fill, fit_heights, fit_rows, style_table
from app.ui.common.theme import BORDER_CARD, GREEN, GREEN_DARK, TEXT_MUTED, toolbar_button_style

KIND_COLORS = {EXPIRED: "#B91C1C", SOON: "#B45309", OK: "#087443", NONE: "#64748B"}
KIND_BG = {EXPIRED: "#FEF2F2", SOON: "#FFFBEB"}
STATE_COLORS = {STATE_EXPIRED: "#DC2626", STATE_SOON: "#D97706", STATE_OK: "#22A05A", STATE_NONE: "#64748B",
                STATE_ALL: GREEN}
KIND_OF_STATE = {STATE_EXPIRED: EXPIRED, STATE_SOON: SOON, STATE_OK: OK, STATE_NONE: NONE}


def date_text(value: dt.date | None) -> str:
    return value.strftime("%d/%m/%Y") if value else ""


def cell_text(key: str, value: Any, row: dict) -> str:
    if key == "seq":
        return str(row.get("seq", ""))
    if hasattr(value, "strftime"):
        return date_text(value)
    if key == "state":
        return {EXPIRED: "✖ ", SOON: "⏳ ", OK: "✔ "}.get(row.get("kind"), "") + str(value or "—")
    if value is None or value == "":
        return "—" if key in ("left", "number", "start_date", "end_date") else ""
    return str(value)


class NotifyTile(QFrame):
    """زرّ إشعار في اللوحة: اسمه وعدد المنتهية والقريبة؛ مقفول (🔒) لمن لا صلاحية عرض له."""

    clicked = Signal(str)

    def __init__(self, notify: NotifyDef, locked: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.notify, self.locked = notify, locked
        self.setObjectName("notifyTile")
        self.setCursor(Qt.ArrowCursor if locked else Qt.PointingHandCursor)
        self.setMinimumHeight(54)
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 5, 8, 5)
        box.setSpacing(2)
        self.title = QLabel(f"{notify.icon} {notify.short}" + (" 🔒" if locked else ""))
        self.title.setStyleSheet("font-weight:900; background:transparent;")
        self.title.setWordWrap(True)                                  # «تصريح نقل مواد غذائية» تلتفّ بدل أن تُقصّ
        self.badges = QLabel("لا صلاحية عرض" if locked else "…")
        self.badges.setTextFormat(Qt.RichText)
        self.badges.setStyleSheet("background:transparent; font-size:12px; font-weight:800;")
        self.badges.setWordWrap(True)
        box.addWidget(self.title)
        box.addWidget(self.badges)
        self.set_selected(False)

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        edge = "#CBD5E1" if self.locked else GREEN
        self.setStyleSheet(
            f"QFrame#notifyTile {{ background:{'#F3FBF6' if selected else '#FFFFFF'}; "
            f"border:{'2.5px solid ' + GREEN if selected else '1px solid #E2E8F0'}; border-right:4px solid {edge}; "
            f"border-radius:8px; }} QFrame#notifyTile QLabel {{ color:{'#9CA3AF' if self.locked else '#111827'}; }}")

    def set_counts(self, counts: dict[str, int] | None) -> None:
        if self.locked or counts is None:
            return
        parts = []
        if counts["expired"]:
            parts.append(f"<span style='color:#B91C1C'>{counts['expired']} منتهية</span>")
        if counts["soon"]:
            parts.append(f"<span style='color:#B45309'>{counts['soon']} قريبًا</span>")
        if not parts:
            parts.append("<span style='color:#087443'>✔ سليمة</span>" if counts["total"]
                         else "<span style='color:#64748B'>لا سجلّات</span>")
        self.badges.setText(" · ".join(parts))

    def mousePressEvent(self, event) -> None:  # noqa: ANN001, N802
        if not self.locked and event.button() == Qt.LeftButton:
            self.clicked.emit(self.notify.key)
        super().mousePressEvent(event)


class NotificationsScreen(QWidget):
    TITLE = "تقارير الإشعارات"
    ICON = "🔔"

    def __init__(self, service: NotificationService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        super().__init__(parent)
        self.service = service or NotificationService()
        self.today = today or dt.date.today()
        self.key: str | None = None
        self.state = STATE_ALL
        self.limit = FIRST_PAGE
        self.rows: list[dict[str, Any]] = []
        self.counts: dict[str, int] = {"total": 0, "expired": 0, "soon": 0, "ok": 0, "none": 0}
        self.prefs: ColumnPrefs | None = None
        self.tiles: dict[str, NotifyTile] = {}
        self.chips: dict[str, QPushButton] = {}
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(f"{self.ICON}  {self.TITLE}")
        self.setMinimumSize(1180, 680)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(300)
        self._search_timer.timeout.connect(self.refresh)
        self._build_ui()
        self.refresh_tiles()
        first = next((d.key for d in DEFS if self.service.can(d.key, "view")), None)
        if first:
            self.select(first)

    # ---- الصلاحيات ---------------------------------------------------------
    def can(self, action: str) -> bool:
        return bool(self.key) and self.service.can(self.key, action)

    # ---- البناء ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.addWidget(self._build_header())
        content = QHBoxLayout()
        content.setSpacing(10)
        content.addWidget(self._build_tiles(), 0)                       # من اليمين: الأوّل = اليمين
        content.addWidget(self._build_report(), 1)
        root.addLayout(content, 1)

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
        sub = QLabel(f"{len(DEFS)} إشعارًا — الأيام المتبقّية = تاريخ الانتهاء − اليوم")
        sub.setStyleSheet("font-weight:700; opacity:0.85;")
        layout.addWidget(icon)
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addStretch(1)
        for text in (f"👤 المستخدم: {SESSION.username or ''}", f"📅 اليوم {self.today:%d/%m/%Y}"):
            meta = QLabel(text)
            meta.setObjectName("hdrMeta")
            layout.addWidget(meta)
        return header

    def _build_tiles(self) -> QGroupBox:
        box = QGroupBox("🗂 الإشعارات")
        box.setFixedWidth(370)
        outer = QVBoxLayout(box)
        outer.setContentsMargins(8, 16, 8, 8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background:transparent; }")
        scroll.viewport().setAutoFillBackground(False)
        body = QWidget()
        body.setObjectName("tilesBody")
        body.setStyleSheet("QWidget#tilesBody { background:transparent; }")
        body.setLayoutDirection(Qt.RightToLeft)
        lines = QVBoxLayout(body)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(6)
        for group, (title, icon) in GROUP_TITLES.items():
            label = QLabel(f"{icon} {title}")
            label.setStyleSheet(f"color:{GREEN}; font-weight:900; font-size:15px;")
            lines.addWidget(label)
            grid = QGridLayout()
            grid.setSpacing(6)
            members = [d for d in DEFS if d.group == group]
            for index, d in enumerate(members):
                tile = NotifyTile(d, locked=not self.service.can(d.key, "view"))
                tile.clicked.connect(self.select)
                self.tiles[d.key] = tile
                grid.addWidget(tile, index // 2, index % 2)
            for column in (0, 1):
                grid.setColumnStretch(column, 1)
            lines.addLayout(grid)
        lock = QLabel("🔒 المقفول = ليس لك صلاحية عرضه")
        lock.setStyleSheet(f"color:{TEXT_MUTED}; font-size:12px; font-weight:800;")
        lines.addWidget(lock)
        lines.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        return box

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

    def _chip(self, text: str, slot, color: str = GREEN) -> QPushButton:  # noqa: ANN001
        chip = QPushButton(text)
        chip.setCheckable(True)
        chip.setCursor(Qt.PointingHandCursor)
        chip.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#374151; border:1px solid #D7DEE7; border-radius:13px; "
            "padding:4px 12px; font-weight:800; }"
            f"QPushButton:checked {{ background:{color}; color:#FFFFFF; border-color:{color}; }}"
            "QPushButton:hover:!checked { background:#F3F4F6; }")
        chip.clicked.connect(slot)
        return chip

    def _build_report(self) -> QWidget:
        panel = QWidget()
        box = QVBoxLayout(panel)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(7)
        bar = QFrame()
        bar.setObjectName("toolbar")
        bar.setStyleSheet(f"QFrame#toolbar {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:7px; }}")
        row = QHBoxLayout(bar)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(5)
        self.report_title = QLabel("اختر إشعارًا من القائمة")
        self.report_title.setStyleSheet(f"color:{GREEN}; font-weight:900; font-size:17px;")
        row.addWidget(self.report_title)
        row.addStretch(1)
        self.show_button = self._button("🔍 عرض", "primary", self.refresh)
        self.preview_button = self._button("👁 معاينة", "print", lambda: self.output("preview"))
        self.print_button = self._button("🖨 طباعة", "print", lambda: self.output("print"))
        self.pdf_button = self._button("PDF", "export", lambda: self.output("pdf"))
        self.excel_button = self._button("Excel", "export", self.export_excel)
        self.columns_button = self._button("⚙ الأعمدة", "primary", self.choose_columns)
        self.clear_button = self._button("✖ تفريغ", "refresh", self.reset_filters)
        self.exit_button = self._button("خروج", "exit", self.close)
        for button in (self.show_button, self.preview_button, self.print_button, self.pdf_button, self.excel_button,
                       self.columns_button, self.clear_button, self.exit_button):
            row.addWidget(button)
        box.addWidget(bar)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        for state in STATE_KEYS:
            chip = self._chip(STATE_TEXT[state], lambda _c=False, s=state: self.set_state(s), STATE_COLORS[state])
            self.chips[state] = chip
            filters.addWidget(chip)
        filters.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 بحث بالاسم أو الرقم…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        filters.addWidget(self.search)
        self.active_only = QCheckBox("النشطون فقط")
        self.active_only.setChecked(True)
        self.active_only.toggled.connect(lambda _c: (self.refresh_tiles(), self.refresh()))
        filters.addWidget(self.active_only)
        box.addLayout(filters)

        self.summary = QLabel("")
        self.summary.setTextFormat(Qt.RichText)
        self.summary.setStyleSheet("background:#F3FBF6; border:1px solid #BFE6CF; border-radius:8px; padding:6px 12px; "
                                   "font-weight:800;")
        box.addWidget(self.summary)

        self.table = QTableWidget(0, 0)
        self.table.setLayoutDirection(Qt.RightToLeft)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet("QHeaderView::section { background:#137A38; color:#FFFFFF; font-weight:900; padding:6px; }")
        style_table(self.table)
        box.addWidget(self.table, 1)

        foot = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        self.more_button = self._button("+ عرض المزيد", "refresh", self.show_more)
        foot.addWidget(self.count_label)
        foot.addStretch(1)
        foot.addWidget(self.more_button)
        box.addLayout(foot)
        return panel

    # ---- الحالة ---------------------------------------------------------------
    def select(self, key: str) -> None:
        """يعرض تقرير إشعار (إن كان للمستخدم «عرضه»)، بأعمدة المستخدم المحفوظة."""
        if key not in DEF_BY_KEY or not self.service.can(key, "view"):
            return
        self.key = key
        notify = DEF_BY_KEY[key]
        self.prefs = ColumnPrefs(key, SESSION.username or "", columns_for(notify))
        for k, tile in self.tiles.items():
            tile.set_selected(k == key)
        self.report_title.setText(f"{notify.icon} {notify.title}")
        self.active_only.setVisible(notify.is_employees)
        with QSignalBlocker(self.search):
            self.search.clear()
        self.state, self.limit = STATE_ALL, FIRST_PAGE
        self.refresh()

    def set_state(self, state: str) -> None:
        self.state, self.limit = state, FIRST_PAGE
        self.refresh()

    def reset_filters(self) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        with QSignalBlocker(self.active_only):
            self.active_only.setChecked(True)
        self.state, self.limit = STATE_ALL, FIRST_PAGE
        self.refresh_tiles()
        self.refresh()

    def show_more(self) -> None:
        self.limit += MORE_STEP
        self.refresh()

    def filters(self) -> tuple[str, str, bool]:
        notify = DEF_BY_KEY[self.key]
        return (self.search.text().strip(), self.state, self.active_only.isChecked() or not notify.is_employees)

    def refresh_tiles(self) -> None:
        try:
            counts = self.service.tile_counts(self.today, self.active_only.isChecked())
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, self.TITLE, exc)
            return
        for key, tile in self.tiles.items():
            tile.set_counts(counts.get(key))

    def refresh(self) -> None:
        if not self.key:
            return
        search, state, active = self.filters()
        try:
            self.counts = self.service.counts(self.key, search, active, self.today)
            self.rows = self.service.listing(self.key, search, state, active, self.today, 0, self.limit)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, self.TITLE, exc)
            return
        for index, row in enumerate(self.rows, 1):
            row["seq"] = index
        self._fill_chips()
        self._fill_table()
        total = self.total_for_state()
        self.count_label.setText(f"المعروض {len(self.rows)} من {total}")
        self.more_button.setVisible(len(self.rows) < total)
        self._update_buttons()

    def total_for_state(self) -> int:
        return self.counts["total"] if self.state == STATE_ALL else self.counts[self.state]

    def _fill_chips(self) -> None:
        for state, chip in self.chips.items():
            count = self.counts["total"] if state == STATE_ALL else self.counts[state]
            with QSignalBlocker(chip):
                chip.setText(f"{STATE_TEXT[state]}  {count}")
                chip.setChecked(state == self.state)
        c = self.counts
        self.summary.setText(
            f"<span style='color:#B91C1C'>✖ {c['expired']} منتهية</span> &nbsp;·&nbsp; "
            f"<span style='color:#B45309'>⏳ {c['soon']} خلال {WARN_DAYS} يومًا</span> &nbsp;·&nbsp; "
            f"<span style='color:#087443'>✔ {c['ok']} سارية</span> &nbsp;·&nbsp; "
            f"<span style='color:#64748B'>— {c['none']} بلا تاريخ</span> &nbsp;·&nbsp; "
            f"<span style='color:#111827'>الكلّ {c['total']}</span>")

    def _fill_table(self) -> None:
        columns = self.prefs.screen_columns()
        begin_fill(self.table)
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels([c.title for c in columns])
        self.table.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            kind = row.get("kind", NONE)
            for c, column in enumerate(columns):
                item = QTableWidgetItem(cell_text(column.key, row.get(column.key), row))
                item.setTextAlignment(Qt.AlignVCenter | (Qt.AlignRight if column.kind == "text" and column.key != "state"
                                                         else Qt.AlignCenter))
                if column.key in ("left", "state"):
                    item.setForeground(QBrush(QColor(KIND_COLORS[kind])))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                if kind in KIND_BG:
                    item.setBackground(QBrush(QColor(KIND_BG[kind])))
                self.table.setItem(r, c, item)
        self.table.setUpdatesEnabled(True)
        owner = next((i for i, c in enumerate(columns) if c.key == "owner"), None)
        fit_rows(self.table, owner)
        # عمود صاحب الوثيقة لا يضيق عن 190 والقسم/السائق/السيارة لا يتجاوز 200 (وإلا التفّ الاسم حرفًا حرفًا)
        header = self.table.horizontalHeader()
        for index, column in enumerate(columns):
            if column.key == "sub" and self.table.columnWidth(index) > 200:
                header.setSectionResizeMode(index, QHeaderView.Interactive)
                self.table.setColumnWidth(index, 200)
        if owner is not None and self.table.columnWidth(owner) < 190:
            header.setSectionResizeMode(owner, QHeaderView.Interactive)
            self.table.setColumnWidth(owner, 190)
        fit_heights(self.table)

    def _update_buttons(self) -> None:
        enabled = {self.preview_button: self.can("preview"), self.print_button: self.can("print"),
                   self.pdf_button: self.can("export"), self.excel_button: self.can("export")}
        for button, ok in enabled.items():
            button.setEnabled(ok and bool(self.rows))
            button.setToolTip("" if ok else "ليس لك صلاحية هذا الإجراء على هذا التقرير")

    # ---- الأعمدة ---------------------------------------------------------------
    def choose_columns(self) -> None:
        if not self.key:
            return
        dialog = ColumnsDialog(self.prefs, DEF_BY_KEY[self.key].title, self)
        if dialog.exec():
            self.prefs.save()
            self.refresh()

    # ---- المعاينة والطباعة وPDF والتصدير ------------------------------------------
    def _full_rows(self, action: str) -> list[dict[str, Any]]:
        search, state, active = self.filters()
        rows = self.service.full_rows(self.key, action, search, state, active, self.today)
        for index, row in enumerate(rows, 1):
            row["seq"] = index
        return rows

    def subtitle(self) -> str:
        search, state, active = self.filters()
        parts = [f"حتى {date_text(self.today)}"]
        if state != STATE_ALL:
            parts.append(f"الحالة: {STATE_TEXT[state]}")
        if DEF_BY_KEY[self.key].is_employees:
            parts.append("الموظفون النشطون" if active else "كلّ الموظفين")
        if search:
            parts.append(f"بحث: {search}")
        return " — ".join(parts)

    def build_html(self, action: str) -> str:
        rows = self._full_rows(action)
        return build_notification_html(NotificationPrint(DEF_BY_KEY[self.key], self.prefs.print_columns(), rows, self.today,
                                                         self.subtitle(), SESSION.username or ""))

    def output(self, action: str) -> None:
        """معاينة (preview) · طباعة (print) · حفظ PDF (pdf ← صلاحية «تصدير»)."""
        permission = "export" if action == "pdf" else action
        if not self.key or not self.can(permission):
            return
        title = DEF_BY_KEY[self.key].title
        try:
            html_print.warm_up()
            page = self.build_html("export" if action == "pdf" else action)
            if action == "preview":
                html_print.preview_pdf(title, page)
            elif action == "pdf":
                html_print.save_pdf_dialog(self, title, page, f"{html_print.safe_name(title)}.pdf")
            else:
                html_print.print_dialog(self, title, page)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "طباعة", exc)

    def export_excel(self) -> None:
        if not self.key or not self.can("export"):
            return
        title = DEF_BY_KEY[self.key].title
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{title}.xlsx", "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """كلّ سطور التقرير بفلتر الشاشة (لا المعروض فقط) بأعمدة «الطباعة / PDF / Excel» التي اختارها المستخدم."""
        try:
            rows = self._full_rows("export")
            c = self.counts
            cards = [("العدد", len(rows)), ("منتهية", sum(r["kind"] == EXPIRED for r in rows)),
                     (f"خلال {WARN_DAYS} يومًا", sum(r["kind"] == SOON for r in rows)),
                     ("بلا تاريخ", sum(r["kind"] == NONE for r in rows))]
            write_report_workbook(path, DEF_BY_KEY[self.key].title, self.subtitle(), cards, self.prefs.print_columns(),
                                  rows, SESSION.username or "", total_key=None, sheet_title="التقرير")
        except BusinessError as exc:
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} سطرًا.")
        return True


__all__ = ["NotificationsScreen", "NotifyTile", "cell_text"]
