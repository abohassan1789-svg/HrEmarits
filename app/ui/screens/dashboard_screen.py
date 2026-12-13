"""شاشات «لوحة المؤشرات» (القرار 38) — خمس لوحات، لكلّ لوحة شاشتها وزرّها وصلاحياتها ``dash.<اللوحة>.view / print``:

```
┌ ترويسة خضراء: 🧭 لوحة المؤشّرات العامّة ··························· 🔄 آخر تحديث · 👤 المستخدم · 📅 اليوم ┐
│ 📅 من [..] إلى [..] (الشهر الحالي)(الشهر السابق)(هذه السنة)(كل الفترة) القسم ▾ الجنسية ▾ ☑ النشطون فقط   [تحديث][طباعة][خروج] │
│ كروت المؤشّرات (كلّ كرت لمن له «عرض» تقريره)                                                                       │
│ لوحات الرسوم …                                                                    │ لوحة جانبية بالتفاصيل + «فتح التقرير» │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
الضغط على كرت/عمود/نقطة/شريحة يفتح اللوحة الجانبية بأسمائها، و«فتح التقرير» يفتح التقرير المبني بنفس الفلاتر.
التحديث عند الفتح وبزرّ «تحديث» (بلا مؤقّت) · «طباعة» بالقالب «ب» الكحلي A4 بالعرض · لا Excel.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Callable

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QMenu, QPushButton, QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from app.repositories.dashboard_repository import UNDEFINED, DashFilters
from app.security.session import SESSION
from app.services.dashboard_service import (ALERT_BANDS, BAND_BY_KEY, BANDS, BOARD_SUBTITLES, BOARD_TITLES,
                                            DEDUCTION_PARTS, EMPLOYEE_REPORT, EMPLOYEES, GREEN, MOVE_BY_KEY, MOVEMENTS, NAVY,
                                            NOTIFICATIONS, NOTIFY_GROUPS, OVERVIEW, PERIOD_CURRENT, PERIOD_KEYS,
                                            PERIOD_TEXT, RED, SALARIES, SALARY_REPORT, DashboardService, left_text, money,
                                            month_short, period_range, period_text, qty)
from app.services.notification_service import DEF_BY_KEY, DEFS, STATE_ALL, STATE_EXPIRED, STATE_NONE, STATE_OK, STATE_SOON
from app.services.permission_service import PermissionService
from app.services.overtime_report_service import month_bounds
from app.ui.common import html_print, messages
from app.ui.common.dash_charts import ColumnChart, HBarChart, LineChart, SegmentBar, Sparkline
from app.ui.common.dash_widgets import BoardPrint, DetailColumn, DetailDrawer, KpiCard, Panel, build_board_html, png_uri
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.theme import BG_CONTENT, BORDER_CARD, TEXT_MUTED, toolbar_button_style

MONEY = " د"
BAND_STATE = {"expired": STATE_EXPIRED, "d15": STATE_SOON, "d30": STATE_SOON, "d60": STATE_SOON, "ok": STATE_OK,
              "none": STATE_NONE}
MATRIX_HEAD = {"expired": "منتهية", "d15": "≤ 15 يومًا", "d30": "16–30", "d60": "31–60", "ok": "سارية",
               "none": "بلا تاريخ"}
BAND_TINT = {"expired": "#FDE2E2", "d15": "#FDE6DA", "d30": "#FEF0CC", "d60": "#FEF6DC", "ok": "#DCF5E0", "none": "#EEF2F6"}
BAND_INK = {"expired": "#991B1B", "d15": "#9A3412", "d30": "#854D0E", "d60": "#713F12", "ok": "#166534", "none": "#475569"}


def axis_k(value: float) -> str:
    return f"{value / 1000:,.0f}k" if abs(value) >= 1000 else f"{value:,.0f}"


def months_span(months: list[dt.date]) -> str:
    if not months:
        return "—"
    if len(months) == 1:
        return month_short(months[0], True)
    return f"{month_short(months[0], True)} – {month_short(months[-1], True)}"


def band_color(row: dict[str, Any]) -> str:
    return BAND_INK.get(row.get("band") or "none", "#475569")


# ---- فتح التقارير المبنية بنفس الفلاتر ----------------------------------------------------------------------
def open_report_screen(key: str) -> QWidget | None:
    """يفتح شاشة تقرير عبر الواجهة الرئيسية (للتحقّق من الصلاحية وإعادة استعمال النافذة المفتوحة)؛ وإن لم توجد يبنيها."""
    from PySide6.QtWidgets import QApplication

    for widget in QApplication.topLevelWidgets():
        if hasattr(widget, "open_screen") and hasattr(widget, "open_windows"):
            return widget.open_screen(key)
    from app.ui.screen_registry import SCREEN_FACTORIES

    factory = SCREEN_FACTORIES.get(key)
    if factory is None:
        return None
    screen = factory()
    screen.setAttribute(Qt.WA_DeleteOnClose, True)
    screen.showMaximized()
    return screen


def _pick(combo: QComboBox | None, value: Any) -> None:
    if combo is None:
        return
    with QSignalBlocker(combo):
        index = combo.findData(value) if value is not None else 0
        combo.setCurrentIndex(max(index, 0))


EMP_COLUMNS = (DetailColumn("employee_id", "الكود", "num"), DetailColumn("employee_name", "الموظف"),
               DetailColumn("department_name", "القسم"), DetailColumn("nationality_name", "الجنسية"),
               DetailColumn("profession_name", "المهنة"), DetailColumn("hire_date", "التعيين", "date"),
               DetailColumn("status_name", "الحالة", color=lambda r: None if r.get("active") else "#B91C1C"))


class DashboardScreen(QWidget):
    BOARD = ""
    ICON = "📈"
    PERIOD = True                    # لوحة الإشعارات بحالتها اليوم: لا فترة

    def __init__(self, service: DashboardService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None, opener: Callable[[str], QWidget | None] | None = None) -> None:
        super().__init__(parent)
        self.today = today or dt.date.today()
        self.service = service or DashboardService(today=self.today)
        self.service.today = self.today
        self.opener = opener or open_report_screen
        self.TITLE = BOARD_TITLES[self.BOARD]
        self.period = PERIOD_CURRENT
        self.chips: dict[str, QPushButton] = {}
        self.row_widgets: list[QWidget] = []
        self.cards: dict[str, KpiCard] = {}
        self.charts: dict[str, Any] = {}
        self.data: dict[str, Any] = {}
        self.current = DashFilters()
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(f"{self.ICON}  {self.TITLE}")
        self.setMinimumSize(1180, 700)
        self._build_ui()
        self.set_period(PERIOD_CURRENT, refresh=False)
        self.refresh()

    # ---- الصلاحيات -----------------------------------------------------------------------------------
    def can(self, action: str) -> bool:
        return self.service.can_board(self.BOARD, action)

    # ---- البناء ----------------------------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(7)
        root.addWidget(self._build_header())
        root.addWidget(self._build_filters())
        body = QHBoxLayout()
        body.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("boardContent")
        self.content.setStyleSheet(f"QWidget#boardContent {{ background:{BG_CONTENT}; }}")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(8)
        self.content_layout.addStretch(1)
        self.scroll.setWidget(self.content)
        body.addWidget(self.scroll, 1)
        self.drawer = DetailDrawer()
        body.addWidget(self.drawer)
        root.addLayout(body, 1)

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
        sub = QLabel(BOARD_SUBTITLES[self.BOARD])
        sub.setStyleSheet("font-weight:700;")
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(icon)
        layout.addWidget(title)
        layout.addWidget(sub, 1)
        self.updated = QLabel("")
        self.updated.setObjectName("hdrMeta")
        layout.addWidget(self.updated)
        for text in (f"👤 {SESSION.username or ''}", f"📅 {self.today:%d/%m/%Y}"):
            meta = QLabel(text)
            meta.setObjectName("hdrMeta")
            layout.addWidget(meta)
        return header

    def _button(self, text: str, kind: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setFixedHeight(34)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(toolbar_button_style(kind))
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text) + 26)
        button.clicked.connect(slot)
        return button

    def _chip(self, text: str, slot) -> QPushButton:  # noqa: ANN001
        chip = QPushButton(text)
        chip.setCheckable(True)
        chip.setCursor(Qt.PointingHandCursor)
        chip.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#374151; border:1px solid #D7DEE7; border-radius:13px; "
            "padding:3px 9px; font-weight:800; font-size:12px; }"
            f"QPushButton:checked {{ background:{GREEN}; color:#FFFFFF; border-color:{GREEN}; }}"
            "QPushButton:hover:!checked { background:#F3F4F6; }")
        chip.clicked.connect(slot)
        return chip

    def _label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-weight:900; color:#374151;")
        return label

    def _build_filters(self) -> QFrame:
        """الفلاتر في سطر واحد فوق اللوحة."""
        box = QFrame()
        box.setObjectName("filters")
        box.setStyleSheet(f"QFrame#filters {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:7px; }}")
        row = QHBoxLayout(box)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(4)
        self.date_from = NullableDateEdit()
        self.date_to = NullableDateEdit()
        self.period_widgets: list[QWidget] = []
        for edit in (self.date_from, self.date_to):
            edit.setFixedWidth(124)
            edit.dateChanged.connect(lambda _d: self._dates_edited())
        for widget in (self._label("من"), self.date_from, self._label("إلى"), self.date_to):
            row.addWidget(widget)
            self.period_widgets.append(widget)
        for kind in PERIOD_KEYS:
            chip = self._chip(PERIOD_TEXT[kind], lambda _c=False, k=kind: self.set_period(k))
            self.chips[kind] = chip
            row.addWidget(chip)
            self.period_widgets.append(chip)
        self.today_note = QLabel(f"📌 الإشعارات بحالتها اليوم {self.today:%d/%m/%Y} — الفترة لا تؤثّر عليها")
        self.today_note.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        row.addWidget(self.today_note)
        for widget in self.period_widgets:
            widget.setVisible(self.PERIOD)
        self.today_note.setVisible(not self.PERIOD)
        self.department = QComboBox()
        self.department.setFixedWidth(118)
        self.nationality = QComboBox()
        self.nationality.setFixedWidth(100)
        for combo, rows in ((self.department, self.service.departments()), (self.nationality, self.service.nationalities())):
            combo.addItem("الكلّ", None)
            for r in rows:
                combo.addItem(r["name"], r["id"])
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        row.addWidget(self._label("القسم"))
        row.addWidget(self.department)
        row.addWidget(self._label("الجنسية"))
        row.addWidget(self.nationality)
        self.active_only = QCheckBox("النشطون فقط")
        self.active_only.setChecked(True)
        self.active_only.setToolTip("حالة الموظف ليست «غير نشط» — وفي الرواتب: النشطون + غير النشط الذي عليه حركة في الشهر")
        self.active_only.toggled.connect(lambda _c: self.refresh())
        row.addWidget(self.active_only)
        row.addStretch(1)
        self.refresh_button = self._button("🔄 تحديث", "primary", self.refresh)
        self.print_button = self._button("🖨 طباعة", "print", self._print_menu)
        self.print_button.setVisible(self.can("print"))
        self.exit_button = self._button("خروج", "exit", self.close)
        for button in (self.refresh_button, self.print_button, self.exit_button):
            row.addWidget(button)
        return box

    # ---- الفلاتر -----------------------------------------------------------------------------------
    def filters(self) -> DashFilters:
        return DashFilters(date_from=self.date_from.value() if self.PERIOD else None,
                           date_to=self.date_to.value() if self.PERIOD else None,
                           department_id=self.department.currentData(), nationality_id=self.nationality.currentData(),
                           active_only=self.active_only.isChecked())

    def set_period(self, kind: str, refresh: bool = True) -> None:
        first, last = period_range(kind, self.today)
        for edit, value in ((self.date_from, first), (self.date_to, last)):
            with QSignalBlocker(edit):
                edit.set_value(value)
        self.period = kind
        for k, chip in self.chips.items():
            with QSignalBlocker(chip):
                chip.setChecked(k == kind)
        if refresh:
            self.refresh()

    def _dates_edited(self) -> None:
        self.period = ""
        for chip in self.chips.values():
            with QSignalBlocker(chip):
                chip.setChecked(False)
        self.refresh()

    def filter_texts(self) -> list[tuple[str, str]]:
        f = self.current
        out = []
        if self.PERIOD:
            chip = PERIOD_TEXT.get(self.period, "")
            out.append(("الفترة:", f"{chip} — {period_text(f)}" if chip else period_text(f)))
        else:
            out.append(("الإشعارات بحالتها في:", f"{self.today:%d/%m/%Y}"))
        out.append(("القسم:", self.department.currentText()))
        out.append(("الجنسية:", self.nationality.currentText()))
        out.append(("الموظفون:", "النشطون فقط" if f.active_only else "الكلّ"))
        return out

    # ---- العرض ---------------------------------------------------------------------------------------
    def clear_board(self) -> None:
        for widget in self.row_widgets:
            self.content_layout.removeWidget(widget)
            widget.deleteLater()
        self.row_widgets = []
        self.cards = {}
        self.charts = {}

    def add_row(self, *items: tuple[QWidget, int] | QWidget) -> QWidget:
        row = QWidget()
        row.setObjectName("boardRow")
        row.setStyleSheet(f"QWidget#boardRow {{ background:{BG_CONTENT}; }}")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for item in items:
            widget, stretch = item if isinstance(item, tuple) else (item, 1)
            layout.addWidget(widget, stretch, Qt.AlignTop)
        self.content_layout.insertWidget(self.content_layout.count() - 1, row)
        self.row_widgets.append(row)
        return row

    def column(self, *widgets: QWidget) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for widget in widgets:
            layout.addWidget(widget)
        layout.addStretch(1)
        return box

    def card(self, key: str, title: str, value: str, sub: str, color: str, icon: str, slot: Callable[[], None],
             extra: QWidget | None = None, small: bool = False) -> KpiCard:
        card = KpiCard(key, title, value, sub, color, icon, extra, small)
        card.clicked.connect(slot)
        self.cards[key] = card
        return card

    def chart(self, key: str, chart: Any, slot: Callable[[Any], None]) -> Any:
        chart.clicked.connect(slot)
        self.charts[key] = chart
        return chart

    def refresh(self) -> None:
        self.current = self.filters()
        self.drawer.hide()
        self.clear_board()
        try:
            self.build_board(self.current)
        except Exception as exc:  # noqa: BLE001 — رسالة عربية بدل أن يتوقّف البرنامج
            messages.show_error(self, self.TITLE, exc)
        if not self.row_widgets:
            empty = QLabel("لا توجد مؤشّرات متاحة لصلاحياتك في هذه اللوحة — كلّ كرت يظهر لمن له «عرض» تقريره.")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color:{TEXT_MUTED}; font-size:15px; font-weight:800; padding:40px;")
            self.add_row(empty)
        self.updated.setText(f"🔄 آخر تحديث {dt.datetime.now():%H:%M}")

    def build_board(self, f: DashFilters) -> None:
        raise NotImplementedError

    # ---- التفاصيل (اللوحة الجانبية) --------------------------------------------------------------------
    def _summary(self, *parts: str) -> str:
        return " · ".join(p for p in parts if p)

    def show_employees(self, title: str, report: dict[str, Any] | None = None, **kw: Any) -> None:
        rows = self.service.employee_list(self.current, **kw)
        self.drawer.show_rows(f"👥 {title}", self._summary(f"{len(rows)} موظف", self.department.currentText()
                                                           if self.current.department_id else ""),
                              EMP_COLUMNS, rows, lambda: self.open_employee_data(**(report or {})),
                              "فتح تقرير بيانات الموظفين")

    def show_notifications(self, key: str, band: str | None = None) -> None:
        notify = DEF_BY_KEY[key]
        rows = self.service.notification_list(key, band, self.current)
        counts: dict[str, int] = {}
        for row in rows:
            counts[row["band"]] = counts.get(row["band"], 0) + 1
        summary = " · ".join(f"{BAND_BY_KEY[b].symbol} {BAND_BY_KEY[b].text}: {counts[b]}" for b in counts)
        columns = (DetailColumn("owner", notify.owner_label), DetailColumn("number", notify.number_label or "الرقم"),
                   DetailColumn("end_date", "الانتهاء", "date"),
                   DetailColumn("left", "الحالة", "num", color=band_color,
                                text=lambda r: f"{BAND_BY_KEY[r['band']].symbol} {left_text(r['left'])}"))
        band_text = f" — {BAND_BY_KEY[band].symbol} {BAND_BY_KEY[band].text}" if band else ""
        self.drawer.show_rows(f"{notify.icon} {notify.title}{band_text}", summary or "لا توجد وثائق", columns, rows,
                              lambda: self.open_notifications(key, band), f"فتح تقرير «{notify.title}»")

    def show_band(self, band: str) -> None:
        """شريحة واحدة في كلّ الإشعارات المسموحة."""
        rows: list[dict[str, Any]] = []
        for key in self.service.notify_keys():
            for row in self.service.notification_list(key, band, self.current):
                rows.append({**row, "key": key, "kind": DEF_BY_KEY[key].short})
        rows.sort(key=lambda r: (r["end_date"] or dt.date.max, r["owner"] or ""))
        columns = (DetailColumn("kind", "الوثيقة"), DetailColumn("owner", "الاسم"),
                   DetailColumn("end_date", "الانتهاء", "date"),
                   DetailColumn("left", "الحالة", "num", color=band_color,
                                text=lambda r: f"{BAND_BY_KEY[r['band']].symbol} {left_text(r['left'])}"))
        b = BAND_BY_KEY[band]
        first = rows[0]["key"] if rows else None
        self.drawer.show_rows(f"{b.symbol} {b.text} — كلّ الإشعارات", f"{len(rows)} وثيقة", columns, rows,
                              (lambda: self.open_notifications(first, band)) if first else None,
                              "فتح تقارير الإشعارات")

    def show_movement(self, key: str, month: dt.date | None = None, employee_id: int | None = None,
                      kind_id: int | None = None, title_extra: str = "") -> None:
        move = MOVE_BY_KEY[key]
        rows = self.service.movement_list(key, self.current, month, employee_id, kind_id)
        columns = [DetailColumn("entry_date", "التاريخ", "date"), DetailColumn("employee_name", "الموظف"),
                   DetailColumn("department_name", "القسم")]
        if key == "leaves":
            columns += [DetailColumn("leave_type_name", "النوع"), DetailColumn("days", "الأيام", "qty"),
                        DetailColumn("advance_text", "الراتب")]
        elif key == "overtime":
            columns += [DetailColumn("overtime_type", "النوع"), DetailColumn("days", "الأيام", "qty"),
                        DetailColumn("amount", "المبلغ", "money")]
        elif key == "absences":
            columns += [DetailColumn("days", "الأيام", "qty"), DetailColumn("amount", "المبلغ", "money")]
        else:
            columns += [DetailColumn("amount", "المبلغ", "money"), DetailColumn("notes", "ملاحظات")]
        days = sum(float(r.get("days") or 0) for r in rows)
        amount = sum(float(r.get("amount") or 0) for r in rows)
        summary = self._summary(f"{len(rows)} حركة", qty(days) if move.by_days or key == "absences" else "",
                                money(amount, MONEY) if key not in ("leaves",) else "")
        when = f" — {month_short(month, True)}" if month else ""
        self.drawer.show_rows(f"{move.icon} {move.name}{when}{title_extra}", summary, columns, rows,
                              lambda: self.open_movement_report(key, month, kind_id), f"فتح تقرير «{move.name}»")

    def show_month_moves(self, month: dt.date) -> None:
        """كلّ الحركات المسموحة في شهر (لعمود «الحركات شهريًّا»)."""
        rows = []
        for move in self.service.moves():
            items = self.service.movement_list(move.key, self.current, month)
            rows.append({"label": move.name, "key": move.key, "entries": len(items),
                         "days": sum(float(r.get("days") or 0) for r in items),
                         "amount": sum(float(r.get("amount") or 0) for r in items)})
        columns = (DetailColumn("label", "الحركة"), DetailColumn("entries", "عدد الحركات", "num"),
                   DetailColumn("days", "الأيام", "qty"), DetailColumn("amount", "المبلغ", "money"))
        self.drawer.show_rows(f"🔁 الحركات — {month_short(month, True)}",
                              f"{sum(r['entries'] for r in rows)} حركة في الشهر", columns, rows, None)

    def show_salary_months(self) -> None:
        data = self.data.get("salaries") or self.service.salaries(self.current, details=False)
        rows = [{"label": month_short(t["month"], True), "employees": t["employees"], "earnings_total": t["earnings_total"],
                 "deductions_total": t["deductions_total"], "net_salary": t["net_salary"], "month": t["month"]}
                for t in data["monthly"]]
        columns = (DetailColumn("label", "الشهر"), DetailColumn("employees", "الموظفون", "num"),
                   DetailColumn("earnings_total", "الاستحقاقات", "money"),
                   DetailColumn("deductions_total", "الاستقطاعات", "money"), DetailColumn("net_salary", "الصافي", "money"))
        total = data["total"]
        last = data["months"][-1] if data["months"] else None
        self.drawer.show_rows("💰 مسيّر الرواتب شهرًا بشهر",
                              self._summary(f"{len(rows)} شهر", f"الصافي {money(total['net_salary'], MONEY)}"), columns,
                              rows, (lambda: self.open_salaries(last)) if last else None, "فتح تقرير الرواتب")

    def show_salary_month(self, month: dt.date, department: str | None = None) -> None:
        rows = self.service.salary_rows(month, self.current, department)
        columns = (DetailColumn("employee_id", "الكود", "num"), DetailColumn("employee_name", "الموظف"),
                   DetailColumn("department_name", "القسم"), DetailColumn("earnings_total", "الاستحقاقات", "money"),
                   DetailColumn("deductions_total", "الاستقطاعات", "money"),
                   DetailColumn("net_salary", "الصافي", "money", color=lambda r: "#B91C1C" if r["net_salary"] < 0 else None))
        net = sum(r["net_salary"] for r in rows)
        self.drawer.show_rows(f"💰 مسيّر {month_short(month, True)}" + (f" — {department}" if department else ""),
                              self._summary(f"{len(rows)} موظف", f"الصافي {money(net, MONEY)}"), columns, rows,
                              lambda: self.open_salaries(month), "فتح تقرير الرواتب")

    def show_salary_department(self, department: str) -> None:
        rows = self.service.salary_department_rows(self.current, department)
        columns = (DetailColumn("employee_id", "الكود", "num"), DetailColumn("employee_name", "الموظف"),
                   DetailColumn("months", "الشهور", "num"), DetailColumn("earnings_total", "الاستحقاقات", "money"),
                   DetailColumn("deductions_total", "الاستقطاعات", "money"), DetailColumn("net_salary", "الصافي", "money"))
        months = self.service.period_months(self.current)
        net = sum(r["net_salary"] for r in rows)
        self.drawer.show_rows(f"🏬 صافي {department}", self._summary(f"{len(rows)} موظف", f"الصافي {money(net, MONEY)}"),
                              columns, rows, (lambda: self.open_salaries(months[-1], department)) if months else None,
                              "فتح تقرير الرواتب")

    # ---- «فتح التقرير» بنفس الفلاتر -------------------------------------------------------------------------
    def _open(self, key: str, configure: Callable[[QWidget], None]) -> QWidget | None:
        screen = self.opener(key)
        if screen is None:
            return None
        try:
            configure(screen)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, self.TITLE, exc)
        return screen

    def _common(self, screen: QWidget, department: Any = "same") -> None:
        f = self.current
        _pick(getattr(screen, "department", None), f.department_id if department == "same" else department)
        _pick(getattr(screen, "nationality", None), f.nationality_id)
        active = getattr(screen, "active_only", None)
        if active is not None:
            with QSignalBlocker(active):
                active.setChecked(f.active_only)

    def open_movement_report(self, key: str, month: dt.date | None = None, kind_id: int | None = None) -> QWidget | None:
        move = MOVE_BY_KEY[key]

        def configure(screen: QWidget) -> None:
            self._common(screen)
            if month is not None:
                first, last = month_bounds(month.year, month.month)
            else:
                first, last = self.current.date_from, self.current.date_to
            if month is None and self.period in getattr(screen, "chips", {}):
                screen.set_period(self.period, refresh=False)
            else:
                for edit, value in ((screen.date_from, first), (screen.date_to, last)):
                    with QSignalBlocker(edit):
                        edit.set_value(value)
                for chip in getattr(screen, "chips", {}).values():
                    with QSignalBlocker(chip):
                        chip.setChecked(False)
            _pick(getattr(screen, "kind_combo", None), kind_id)
            getattr(screen, "_changed", screen.refresh)()

        return self._open(move.report, configure)

    def open_notifications(self, key: str, band: str | None = None) -> QWidget | None:
        def configure(screen: QWidget) -> None:
            with QSignalBlocker(screen.active_only):
                screen.active_only.setChecked(self.current.active_only)
            screen.select(key)
            screen.set_state(BAND_STATE.get(band or "", STATE_ALL))

        return self._open("notifications", configure)

    def open_salaries(self, month: dt.date | None, department: str | None = None) -> QWidget | None:
        def configure(screen: QWidget) -> None:
            dept = self.current.department_id
            if department is not None:
                combo = screen.department
                index = combo.findText(department)
                dept = combo.itemData(index) if index > 0 else dept
            self._common(screen, dept)
            if month is not None:
                screen.set_month(month, refresh=False)
            screen.refresh()

        return self._open(SALARY_REPORT, configure)

    def open_employee_data(self, dim: str | None = None, key: Any = None, status: str | None = None) -> QWidget | None:
        def configure(screen: QWidget) -> None:
            for combo in screen.combos.values():
                _pick(combo, None)
            _pick(screen.combos["department"], self.current.department_id)
            _pick(screen.combos["nationality"], self.current.nationality_id)
            if dim is not None:
                _pick(screen.combos[dim], UNDEFINED if key in (None, UNDEFINED) else key)
            combo = screen.combos["status"]
            if status in ("inactive", "not_active"):
                _pick(combo, combo.itemData(combo.findText("غير نشط")) if combo.findText("غير نشط") > 0 else None)
            elif status == "no_status":
                _pick(combo, UNDEFINED)
            elif self.current.active_only:
                _pick(combo, screen.default_status)
            screen.refresh()

        return self._open(EMPLOYEE_REPORT, configure)

    # ---- الطباعة ---------------------------------------------------------------------------------------
    def _print_menu(self) -> None:
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.RightToLeft)
        for text, kind in (("👁 معاينة", "preview"), ("🖨 طباعة", "print"), ("💾 حفظ PDF", "pdf")):
            menu.addAction(text, lambda k=kind: self.output(k))
        menu.exec(self.print_button.mapToGlobal(self.print_button.rect().bottomLeft()))

    def print_html(self) -> str:
        PermissionService.require(self.service.board_code(self.BOARD, "print"))
        self.drawer.hide()
        doc = BoardPrint(self.TITLE, BOARD_SUBTITLES[self.BOARD], self.filter_texts(),
                         [png_uri(w) for w in self.row_widgets], printed_by=SESSION.username or "")
        return build_board_html(doc)

    def output(self, kind: str) -> None:
        try:
            page = self.print_html()
            if kind == "preview":
                html_print.preview_pdf(self.TITLE, page, landscape=True)
            elif kind == "print":
                html_print.print_dialog(self, self.TITLE, page, landscape=True)
            else:
                html_print.save_pdf_dialog(self, self.TITLE, page, landscape=True)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, self.TITLE, exc)

    # ---- أجزاء مشتركة بين اللوحات -----------------------------------------------------------------------
    def move_card(self, key: str, totals: dict[str, Any], series: list[dict[str, Any]] | None = None,
                  small: bool = False) -> KpiCard:
        move = MOVE_BY_KEY[key]
        n = totals["entries"]
        if key == "overtime":
            value, sub = qty(totals["days"]), f"{n} حركة · للراتب {money(totals['extra'], MONEY)}"
        elif key == "leaves":
            value, sub = qty(totals["days"]), f"{n} أجازة · «راتب مقدم» {money(totals['extra'], MONEY)}"
        elif key == "absences":
            value, sub = money(totals["amount"], MONEY), f"{n} حركة · {qty(totals['days'], ' يوم غياب')}"
        else:
            value, sub = money(totals["amount"], MONEY), f"{n} حركة"
        extra = None
        if series is not None:
            chart = self.data["movements"]["chart"]
            extra = Sparkline([s["entries"] for s in series], move.color, tips=chart.tips(),
                              fmt=lambda v: f"{v:,.0f} حركة")
        return self.card(f"move_{key}", move.name, value, sub, move.color, move.icon, lambda: self.show_movement(key),
                         extra, small)

    def employees_card(self, counts: dict[str, Any], small: bool = False) -> KpiCard:
        sub = f"{counts['active']} نشط · {counts['inactive']} غير نشط · {counts['no_status']} بلا حالة"
        return self.card("employees", "الموظفون", f"{counts['total']}", sub, GREEN, "👥",
                         lambda: self.show_employees("الموظفون"), small=small)

    def nationality_panel(self, groups: list[dict[str, Any]], total: int, title: str = "الموظفون حسب الجنسية",
                          dim: str = "nationality", icon: str = "🌍") -> Panel:
        panel = Panel(title, icon)
        chart = HBarChart(groups, GREEN, total=total or None, tip_unit=" موظف")
        panel.add(self.chart(f"emp_{dim}", chart, lambda key, d=dim, t=title: self._emp_dim(d, key, groups)))
        return panel

    def _emp_dim(self, dim: str, key: Any, groups: list[dict[str, Any]]) -> None:
        label = next((g["label"] for g in groups if g["key"] == key), "")
        self.show_employees(f"{label}", {"dim": dim, "key": key}, dim=dim, key=key)


# =============================================================================================================
class OverviewBoard(DashboardScreen):
    """1) النظرة العامة — النموذج 1: صفحة واحدة شاملة."""

    BOARD = OVERVIEW
    ICON = "🧭"

    def build_board(self, f: DashFilters) -> None:
        s = self.service
        self.data = {"employees": s.employees(f, full=False), "salaries": s.salaries(f, details=False),
                     "movements": s.movements(f), "notifications": s.notifications(f)}
        emp, sal, mov, ntf = (self.data[k] for k in ("employees", "salaries", "movements", "notifications"))
        cards: list[QWidget] = []
        if emp:
            cards.append(self.employees_card(emp["counts"], small=True))
        if sal:
            caption = months_span(sal["months"])
            cards.append(self.card("net", "صافي الرواتب", money(sal["total"]["net_salary"], MONEY),
                                   f"{caption} (مسيّر الرواتب)", NAVY, "💰", self.show_salary_months, small=True))
        if mov:
            cards += [self.move_card(m.key, mov["totals"][m.key], small=True) for m in mov["moves"]]
        if cards:
            self.add_row(*cards)
        panels: list[tuple[QWidget, int]] = []
        if ntf:
            panels.append((self._notify_panel(ntf), 23))
        if emp:
            panels.append((self.nationality_panel(emp["nationality"], emp["counts"]["total"]), 18))
        side = []
        if sal:
            side.append(self._net_panel(sal))
        if mov:
            side.append(self._moves_panel(mov))
        if side:
            panels.append((self.column(*side), 20))
        if panels:
            self.add_row(*panels)

    def _notify_panel(self, ntf: dict[str, Any]) -> Panel:
        panel = Panel(f"إشعارات الانتهاء (الـ{len(ntf['keys'])})", "🔔")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        for r, key in enumerate(ntf["keys"]):
            counts = ntf["per"][key]
            name = QPushButton(DEF_BY_KEY[key].short)
            name.setFlat(True)
            name.setCursor(Qt.PointingHandCursor)
            name.setStyleSheet("QPushButton { text-align:right; border:none; font-weight:900; color:#191919; padding:0; }"
                               "QPushButton:hover { color:#137A38; }")
            name.clicked.connect(lambda _c=False, k=key: self.show_notifications(k))
            bar = SegmentBar([{"key": b.key, "label": b.text, "value": counts[b.key], "color": b.color,
                               "symbol": b.symbol} for b in BANDS], height=12, fmt=lambda v: f"{v:,.0f}")
            self.chart(f"ntf_{key}", bar, lambda band, k=key: self.show_notifications(k, band))
            alerts = [b for b in BANDS if b.key in ALERT_BANDS and counts[b.key]]
            badges = QLabel(" ".join(
                f"<span style='background:{BAND_TINT[b.key]}; color:{BAND_INK[b.key]};'>&nbsp;{b.symbol} {counts[b.key]}&nbsp;</span>"
                for b in alerts) or f"<span style='color:{BAND_INK['ok']};'>✔ كلّه ساري</span>")
            badges.setTextFormat(Qt.RichText)
            badges.setToolTip(" · ".join(f"{b.symbol} {b.text}: {counts[b.key]}" for b in BANDS))
            grid.addWidget(name, r, 0)
            grid.addWidget(bar, r, 1)
            grid.addWidget(badges, r, 2)
        grid.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(grid)
        panel.add(holder)
        panel.add(self._legend())
        return panel

    @staticmethod
    def _legend() -> QLabel:
        legend = QLabel("&nbsp;&nbsp;".join(f"<span style='color:{b.color};'>■</span> {b.symbol} {b.text}" for b in BANDS))
        legend.setTextFormat(Qt.RichText)
        legend.setStyleSheet("color:#475569; font-size:11px; font-weight:800;")
        return legend

    def _net_panel(self, sal: dict[str, Any]) -> Panel:
        chart_def = sal["chart"]
        values = [t["net_salary"] for t in sal["series"]]
        panel = Panel("صافي الرواتب شهريًّا", "📈", caption=chart_def.caption)
        line = LineChart(values, chart_def.labels(), NAVY, lambda v: money(v, MONEY), chart_def.tips(), chart_def.months,
                         height=170, axis_fmt=axis_k)
        panel.add(self.chart("net_line", line, self.show_salary_month))
        return panel

    def _moves_panel(self, mov: dict[str, Any]) -> Panel:
        chart_def = mov["chart"]
        totals = [sum(mov["series"][m.key][i]["entries"] for m in mov["moves"]) for i in range(len(chart_def.months))]
        extra = [" · ".join(f"{m.name} {mov['series'][m.key][i]['entries']}" for m in mov["moves"]
                            if mov["series"][m.key][i]["entries"]) for i in range(len(chart_def.months))]
        panel = Panel("الحركات شهريًّا (عدد الحركات)", "📊", caption=chart_def.caption)
        cols = ColumnChart(totals, chart_def.labels(), "#257de0", lambda v: f"{v:,.0f}", chart_def.tips(), chart_def.months,
                           height=130, tip_extra=extra)
        panel.add(self.chart("moves_monthly", cols, self.show_month_moves))
        return panel


# =============================================================================================================
class EmployeesBoard(DashboardScreen):
    """2) الموظفون — النموذج 2: كروت + حسب الجنسية/القسم/نوع التعيين + التعيينات بالسنة + أكثر المهن."""

    BOARD = EMPLOYEES
    ICON = "👥"

    def build_board(self, f: DashFilters) -> None:
        emp = self.service.employees(f)
        self.data = {"employees": emp}
        if not emp:
            return
        c = emp["counts"]
        top = emp["nationality"][0] if emp["nationality"] else None
        hires = {h["key"]: h["value"] for h in emp["hires"]}
        prev = " · ".join(f"{hires.get(y, 0)} في {y}" for y in (self.today.year - 1, self.today.year - 2))
        service = f"{c['service_years']:.1f} سنة" if c["service_years"] is not None else "—"
        period = PERIOD_TEXT.get(self.period) or period_text(f)
        self.add_row(
            self.card("employees", "الموظفون" + (" النشطون" if f.active_only else ""), f"{c['total']}",
                      f"من {c['all']} في القاعدة", GREEN, "👥", lambda: self.show_employees("الموظفون")),
            self.card("not_active", "غير نشط / بلا حالة", f"{c['inactive']} · {c['no_status']}",
                      "حالتهم في ملف الموظف", "#64748B", "🚷",
                      lambda: self.show_employees("غير نشط / بلا حالة", {"status": "not_active"}, status="not_active")),
            self.card("hires", "تعيينات الفترة", f"{c['hires']}", f"{period} — {prev}", "#257de0", "🆕",
                      lambda: self.show_employees("المعيَّنون في الفترة", hired_in_period=True)),
            self.card("service", "متوسط مدة الخدمة", service, "من تاريخ التعيين حتى اليوم", NAVY, "⏳",
                      lambda: self.show_employees("الموظفون")),
            self.card("nationalities", "الجنسيات", f"{c['nationalities']}",
                      f"{top['label']} الأكثر ({top['value']})" if top else "—", "#6a4ce2", "🌍",
                      (lambda: self._emp_dim("nationality", top["key"], emp["nationality"])) if top else (lambda: None)))
        total = c["total"]
        self.add_row(self.nationality_panel(emp["nationality"], total, "حسب الجنسية"),
                     self.nationality_panel(emp["department"], total, "حسب القسم", "department", "🏬"),
                     self.nationality_panel(emp["employment_type"], total, "حسب نوع التعيين", "employment_type", "📋"))
        hires_panel = Panel("التعيينات حسب السنة", "🆕")
        cols = ColumnChart([h["value"] for h in emp["hires"]], [h["label"] for h in emp["hires"]], GREEN,
                           lambda v: f"{v:,.0f} موظف", [f"تعيينات {h['label']}" for h in emp["hires"]],
                           [h["key"] for h in emp["hires"]], height=170)
        hires_panel.add(self.chart("hires_year", cols, lambda y: self.show_employees(f"المعيَّنون في {y}", hire_year=y)))
        self.add_row(hires_panel,
                     self.nationality_panel(emp["profession"][:8], total, "أكثر المهن", "profession", "🛠"))


# =============================================================================================================
class NotificationsBoard(DashboardScreen):
    """3) الإشعارات — النموذج 3: بلاطات الحالة + مصفوفة الوثيقة × الشريحة + «أقرب الانتهاءات» (بحالتها اليوم)."""

    BOARD = NOTIFICATIONS
    ICON = "🔔"
    PERIOD = False

    def build_board(self, f: DashFilters) -> None:
        ntf = self.service.notifications(f, soon_limit=25)
        self.data = {"notifications": ntf}
        if not ntf:
            return
        n = len(ntf["keys"])
        self.add_row(*(self.card(f"band_{b.key}", b.text, f"{ntf['totals'][b.key]}", f"وثيقة في {n} إشعار", b.color,
                                 b.symbol, lambda k=b.key: self.show_band(k)) for b in BANDS[:5]))
        matrix = Panel("الوثائق × الحالة — بحالتها اليوم (الفترة لا تؤثّر عليها)", "🧮")
        matrix.add(self._matrix(ntf))
        matrix.add(OverviewBoard._legend())
        soon = Panel("أقرب الانتهاءات", "⏰", caption="المنتهية خلال آخر 30 يومًا والقادمة حتى 60 يومًا")
        soon.add(self._soon(ntf["soon"]))
        self.add_row((matrix, 16), (soon, 10))

    def _matrix(self, ntf: dict[str, Any]) -> QTableWidget:
        table = QTableWidget(0, len(BANDS) + 2)
        table.setLayoutDirection(Qt.RightToLeft)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.NoSelection)
        table.verticalHeader().setVisible(False)
        table.setHorizontalHeaderLabels(["الوثيقة", *(f"{b.symbol}\n{MATRIX_HEAD[b.key]}" for b in BANDS), "الإجمالي"])
        table.setWordWrap(False)
        table.setStyleSheet(f"QHeaderView::section {{ background:{GREEN}; color:#FFFFFF; font-weight:900; padding:5px; }}")
        self.matrix_keys: dict[int, str] = {}
        keys = set(ntf["keys"])
        for group, title in NOTIFY_GROUPS:
            items = [d for d in DEFS if d.group == group and d.key in keys]
            if not items:
                continue
            r = table.rowCount()
            table.insertRow(r)
            head = QTableWidgetItem(title)
            head.setBackground(QBrush(QColor("#E7F6EE")))
            head.setForeground(QBrush(QColor(GREEN)))
            table.setItem(r, 0, head)
            table.setSpan(r, 0, 1, table.columnCount())
            for d in items:
                r = table.rowCount()
                table.insertRow(r)
                self.matrix_keys[r] = d.key
                counts = ntf["per"][d.key]
                table.setItem(r, 0, QTableWidgetItem(f"{d.icon} {d.short}"))
                for c, b in enumerate(BANDS, 1):
                    v = counts[b.key]
                    item = QTableWidgetItem(f"{b.symbol} {v}" if v and b.key in ALERT_BANDS else (str(v) if v else "·"))
                    item.setTextAlignment(Qt.AlignCenter)
                    if v and b.key in ALERT_BANDS:
                        item.setBackground(QBrush(QColor(BAND_TINT[b.key])))
                        item.setForeground(QBrush(QColor(BAND_INK[b.key])))
                    else:
                        item.setForeground(QBrush(QColor("#64748B")))
                    item.setToolTip(f"{d.short} — {b.symbol} {b.text}: {v}")
                    table.setItem(r, c, item)
                total = QTableWidgetItem(str(counts["total"]))
                total.setTextAlignment(Qt.AlignCenter)
                table.setItem(r, len(BANDS) + 1, total)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for c in range(1, table.columnCount()):
            header.setSectionResizeMode(c, QHeaderView.Stretch)
        table.resizeRowsToContents()
        height = header.sizeHint().height() + sum(table.rowHeight(r) for r in range(table.rowCount())) + 6
        table.setFixedHeight(min(max(height, 120), 700))
        table.cellClicked.connect(self._matrix_clicked)
        self.charts["matrix"] = table
        return table

    def _matrix_clicked(self, row: int, column: int) -> None:
        key = self.matrix_keys.get(row)
        if key is None:
            return
        band = BANDS[column - 1].key if 1 <= column <= len(BANDS) else None
        self.show_notifications(key, band)

    def _soon(self, rows: list[dict[str, Any]]) -> QTableWidget:
        table = QTableWidget(len(rows), 3)
        table.setLayoutDirection(Qt.RightToLeft)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.verticalHeader().setVisible(False)
        table.setHorizontalHeaderLabels(["الحالة", "الاسم", "الوثيقة · الانتهاء"])
        table.setStyleSheet(f"QHeaderView::section {{ background:{GREEN}; color:#FFFFFF; font-weight:900; padding:5px; }}")
        for r, row in enumerate(rows):
            b = BAND_BY_KEY[row["band"]]
            state = QTableWidgetItem(f"{b.symbol} {left_text(row['left'])}")
            state.setBackground(QBrush(QColor(BAND_TINT[b.key])))
            state.setForeground(QBrush(QColor(BAND_INK[b.key])))
            state.setTextAlignment(Qt.AlignCenter)
            table.setItem(r, 0, state)
            table.setItem(r, 1, QTableWidgetItem(row["owner"] or "—"))
            table.setItem(r, 2, QTableWidgetItem(f"{row['short']} · {row['end_date']:%d/%m/%Y}"))
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        table.resizeRowsToContents()
        height = header.height() + sum(table.rowHeight(r) for r in range(table.rowCount())) + 6
        table.setFixedHeight(min(max(height, 80), 640))
        table.cellClicked.connect(lambda r, _c: self.show_notifications(rows[r]["key"], rows[r]["band"]))
        self.charts["soon"] = table
        return table


# =============================================================================================================
class MovementsBoard(DashboardScreen):
    """4) الحركات — النموذج 4: 6 كروت بخطّ صغير + رسم شهري لكلّ حركة + أيام الأجازات بالنوع + أكثر 5 موظفين أجازات."""

    BOARD = MOVEMENTS
    ICON = "🔁"

    def build_board(self, f: DashFilters) -> None:
        mov = self.service.movements(f, details=True)
        self.data = {"movements": mov}
        if not mov:
            return
        self.add_row(*(self.move_card(m.key, mov["totals"][m.key], mov["series"][m.key]) for m in mov["moves"]))
        chart_def = mov["chart"]
        mults = Panel("عدد الحركات شهريًّا — لكلّ حركة رسمها", "📊", caption=chart_def.caption)
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, m in enumerate(mov["moves"]):
            cell = QWidget()
            box = QVBoxLayout(cell)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(2)
            values = [s["entries"] for s in mov["series"][m.key]]
            title = QLabel(f"<span style='color:{m.color};'>■</span> {m.name} "
                           f"<span style='color:#64748B;'>{sum(values):,.0f} حركة</span>")
            title.setTextFormat(Qt.RichText)
            title.setStyleSheet("font-weight:900; font-size:12px;")
            box.addWidget(title)
            cols = ColumnChart(values, chart_def.labels(), m.color, lambda v: f"{v:,.0f} حركة", chart_def.tips(),
                               chart_def.months, height=125)
            box.addWidget(self.chart(f"mult_{m.key}", cols, lambda month, k=m.key: self.show_movement(k, month)))
            grid.addWidget(cell, i // 3, i % 3)
        holder = QWidget()
        holder.setLayout(grid)
        mults.add(holder)
        side = []
        if "leave_types" in mov:
            color = MOVE_BY_KEY["leaves"].color
            types = Panel("أيام الأجازات حسب النوع", "🏖")
            types.add(self.chart("leave_types", HBarChart(mov["leave_types"], color, lambda v: qty(v)),
                                 lambda key: self.show_movement("leaves", kind_id=key, title_extra=self._label_of(
                                     mov["leave_types"], key))))
            tops = Panel("أكثر 5 موظفين أجازات", "🏅")
            tops.add(self.chart("top_leaves", HBarChart(mov["top_leaves"], color, lambda v: qty(v)),
                                lambda key: self.show_movement("leaves", employee_id=key, title_extra=self._label_of(
                                    mov["top_leaves"], key))))
            side = [types, tops]
        self.add_row((mults, 17), *([(self.column(*side), 10)] if side else []))

    @staticmethod
    def _label_of(items: list[dict[str, Any]], key: Any) -> str:
        label = next((i["label"] for i in items if i["key"] == key), "")
        return f" — {label}" if label else ""


# =============================================================================================================
class SalariesBoard(DashboardScreen):
    """5) الرواتب — النموذج 5: مجموع مسيّر كلّ شهر في الفترة بمعادلة «تقرير الرواتب»."""

    BOARD = SALARIES
    ICON = "💰"

    def build_board(self, f: DashFilters) -> None:
        sal = self.service.salaries(f)
        self.data = {"salaries": sal}
        if not sal:
            return
        t, last = sal["total"], sal["last"]
        span = months_span(sal["months"])
        last_month = last["month"] if last else None
        avg = (last["net_salary"] / last["employees"]) if last and last["employees"] else None
        self.add_row(
            self.card("earnings", "إجمالي الاستحقاقات", money(t["earnings_total"], MONEY),
                      "الأساسي + البدلات + الإضافي + المكافآت", GREEN, "➕", self.show_salary_months),
            self.card("deductions", "إجمالي الاستقطاعات", money(t["deductions_total"], MONEY),
                      "غياب · خصومات · سلف · أجازات «راتب مقدم»", RED, "➖", self.show_salary_months),
            self.card("net", "صافي الرواتب", money(t["net_salary"], MONEY), f"{span} — زي «تقرير الرواتب»", NAVY, "💰",
                      self.show_salary_months),
            self.card("last_net", f"صافي {month_short(last_month) if last_month else 'آخر شهر'}",
                      money(last["net_salary"] if last else None, MONEY),
                      f"{last['employees']} موظف" if last else "—", "#257de0", "📅",
                      (lambda: self.show_salary_month(last_month)) if last_month else (lambda: None)),
            self.card("avg_net", "متوسط الصافي للموظف", money(avg, MONEY),
                      month_short(last_month, True) if last_month else "—", "#6a4ce2", "👤",
                      (lambda: self.show_salary_month(last_month)) if last_month else (lambda: None)))
        chart_def = sal["chart"]
        net = Panel("صافي الرواتب شهريًّا", "📈", caption=chart_def.caption)
        net.add(self.chart("net_line", LineChart([s["net_salary"] for s in sal["series"]], chart_def.labels(), NAVY,
                                                 lambda v: money(v, MONEY), chart_def.tips(), chart_def.months, height=200,
                                                 axis_fmt=axis_k), self.show_salary_month))
        ded = Panel("الاستقطاعات شهريًّا", "📊", caption=chart_def.caption)
        extra = [" · ".join(f"{name} {money(s[k], MONEY)}" for k, name, _c in DEDUCTION_PARTS if s[k])
                 for s in sal["series"]]
        ded.add(self.chart("deductions_monthly", ColumnChart([s["deductions_total"] for s in sal["series"]],
                                                             chart_def.labels(), RED, lambda v: money(v, MONEY),
                                                             chart_def.tips(), chart_def.months, height=200,
                                                             tip_extra=extra), self.show_salary_month))
        self.add_row((net, 13), (ded, 11))
        comp = Panel("تركيب الاستقطاعات (الفترة)", "🧩")
        comp.add(self.chart("parts", SegmentBar(sal["parts"], height=30, labels=True, fmt=lambda v: money(v, MONEY)),
                            lambda _k: self.show_salary_months()))
        legend = QLabel("<br>".join(f"<span style='color:{p['color']};'>■</span> {p['label']}: <b>{money(p['value'], MONEY)}</b>"
                                    for p in sal["parts"]))
        legend.setTextFormat(Qt.RichText)
        legend.setStyleSheet("color:#191919; font-size:12px; font-weight:800;")
        comp.add(legend)
        dept = Panel("صافي الرواتب حسب القسم (الفترة)", "🏬")
        dept.add(self.chart("net_department", HBarChart(sal["by_department"], NAVY, lambda v: money(v, MONEY)),
                            self.show_salary_department))
        self.add_row((comp, 13), (dept, 11))


BOARDS: dict[str, type[DashboardScreen]] = {OVERVIEW: OverviewBoard, EMPLOYEES: EmployeesBoard,
                                            NOTIFICATIONS: NotificationsBoard, MOVEMENTS: MovementsBoard,
                                            SALARIES: SalariesBoard}

__all__ = ["DashboardScreen", "OverviewBoard", "EmployeesBoard", "NotificationsBoard", "MovementsBoard", "SalariesBoard",
           "BOARDS", "open_report_screen"]
