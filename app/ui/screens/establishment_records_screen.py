"""شاشة «سجلات المنشأة» — النموذج 1 من معرض سجلات المنشأة = تصميم «الغيابات» و«السيارات» (قرار المستخدم 2026-12-12، القرار 30).

```
┌ ترويسة خضراء: 📁 سجلات المنشأة ································································ المستخدم · التاريخ ┐
│ [جديد][تعديل][حفظ][إلغاء][حذف][تحديث][بحث F1][طباعة الكشف][تصدير إكسل][📎][خروج]  ⏮ ▶ 3 من 19 ◀ ⏭      │
│ [① عدد السجلات] [② منتهية] [③ تنتهي خلال 60 يومًا] [④ المتبقّي للسجلّ المختار]                         │
├ بيانات السجلّ ─────────────────────────────────┬ البحث والقائمة ───────────────────────────────────────┤
│ الرقم                                          │ [بحث: اسم السجلّ] (الكلّ 19) (تنتهي قريبًا 0) (منتهية 0)│
│ اسم السجلّ                                     │ رقم · اسم السجلّ · البداية · النهاية · المتبقّي        │
│ تاريخ البداية · تاريخ النهاية (إشعار)           │                                                       │
│ الأيام المتبقّية · الحالة                       │ المعروض 19 من 19                    [عرض المزيد (+300)] │
└────────────────────────────────────────────────┴───────────────────────────────────────────────────────┘
```

* شاشة الأكسس ``Fseglat2``: اسم السجلّ + تاريخ البداية + تاريخ النهاية، وقائمة بحث بالاسم (تطابق تامّ)، وجدول بكلّ السجلات.
* ما زِدناه (بموافقة المستخدم): **الأيام المتبقّية والحالة** كتقرير ``REPALLNAF`` (المتبقّي = النهاية − اليوم) بلون الحالة
  (✔ سارية · ⏳ باقٍ ≤ 60 يومًا · ✖ منتهية)، والبطاقات الأربع، وبحث «يحتوي» بدل التطابق التامّ + فلتر الحالة،
  و«طباعة الكشف»، والمرفقات، والتصدير، والبحث F1، والتنقّل ⏮ ▶ ◀ ⏭. الاسم مطلوب ولا يتكرّر، والنهاية مطلوبة ولا تسبق البداية.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout, QWidget)

from app.security.session import SESSION
from app.services.employee_service import EXPIRED, NONE, OK, SOON
from app.services.establishment_record_service import (FIRST_PAGE, MORE_STEP, NAME_LIMIT, STATUS_EXPIRED, STATUS_SOON,
                                                       WARN_DAYS, EstablishmentRecordService, Totals, day_phrase,
                                                       record_status)
from app.ui.common import html_print, messages
from app.ui.common.base_screen import RIGHT, BaseScreen, align_form_right, export_rows_to_excel
from app.ui.common.data_table import DataTable
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.establishment_record_print import RecordsListPrint, build_records_list_html
from app.ui.common.print_choices import PDF, PREVIEW, ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices
from app.ui.common.theme import GREEN, GREEN_DARK, RED, TEXT_MUTED
from app.ui.screens.absences_screen import TotalCard, fmt_date

LIST_COLUMNS = [("id", "رقم"), ("name", "اسم السجلّ"), ("start_date", "البداية"), ("end_date", "النهاية"),
                ("left", "المتبقّي")]
EXPORT_COLUMNS = [("id", "الرقم"), ("name", "اسم السجلّ"), ("start_date", "تاريخ البداية"),
                  ("end_date", "تاريخ النهاية"), ("left", "الأيام المتبقّية"), ("state", "الحالة")]
STATUS_COLORS = {OK: ("#087443", "#ECFDF3", "#B7E4C7"), SOON: ("#9A3412", "#FFF7ED", "#FED7AA"),
                 EXPIRED: ("#B91C1C", "#FEF2F2", "#FECACA")}
SYMBOL = {OK: "✔ ", SOON: "⏳ ", EXPIRED: "✖ ", NONE: ""}
FILTERS = ((None, "الكلّ"), (STATUS_SOON, "تنتهي قريبًا"), (STATUS_EXPIRED, "منتهية"))
LIST_PRINT_SECTIONS = (ChoiceSection("parts", "ما يظهر في الكشف", "📋", (
    ChoiceItem("summary", "ملخّص العدد والحالات"),)),)


def list_cell(key: str, value: Any, row: dict, today: dt.date | None = None) -> str:
    if key == "left":
        end = row.get("end_date")
        return "" if end is None else day_phrase((end - (today or dt.date.today())).days)
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else str(value)


def export_cell(key: str, value: Any, _row: dict) -> Any:
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else value


def kind_of(row: dict, today: dt.date) -> str:
    return record_status(row, today)[0]


class EstablishmentRecordsScreen(BaseScreen):
    MODULE = "org"
    TARGET = "establishment_records"
    ATTACH_ENTITY = "hr.establishment_records"
    TITLE = "سجلات المنشأة"
    ICON = "📁"
    FORM_TITLE = "بيانات السجلّ"
    LIST_TITLE = "البحث والقائمة"
    COLUMNS = LIST_COLUMNS
    EXIT_LAST = True
    LIST_PRINT_ID = "establishment_records_list"

    def __init__(self, service: EstablishmentRecordService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        self.service = service or EstablishmentRecordService()
        self.today = today or dt.date.today()
        self.list_limit = FIRST_PAGE
        self.list_total = 0
        self.status_filter: str | None = None
        self.totals: Totals = Totals()
        self._filling = False
        super().__init__(parent)
        self.setMinimumSize(1180, 640)
        if self.table.rows:                           # تُفتح الشاشة على أوّل سجلّ
            self._go(0)
        else:
            self.update_cards()

    # ---- البناء ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.addWidget(self._build_header())
        root.addWidget(self._build_toolbar())
        root.addLayout(self._build_cards())
        content = QHBoxLayout()
        content.setSpacing(10)
        form_box = QGroupBox(f"{self.ICON} {self.FORM_TITLE}")
        form_box.setObjectName("formBox")
        self.build_form(form_box)
        align_form_right(form_box)
        content.addWidget(form_box, 44)               # من اليمين: الأوّل = اليمين
        content.addWidget(self._build_list_box(), 56)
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
        layout.addWidget(icon)
        layout.addWidget(title)
        layout.addStretch(1)
        self.user_meta = QLabel(f"👤 المستخدم: {SESSION.username or ''}")
        self.date_meta = QLabel(f"📅 {self.today:%d/%m/%Y}")
        for meta in (self.user_meta, self.date_meta):
            meta.setObjectName("hdrMeta")
            layout.addWidget(meta)
        return header

    def _build_toolbar(self) -> QFrame:
        bar = super()._build_toolbar()
        layout: QHBoxLayout = bar.layout()
        self.lookup_button = self._button("بحث (F1)", "refresh", self.open_lookup)
        self.lookup_button.setToolTip("نافذة البحث عن سجلّ (F1): بالرقم أو الاسم")
        self.first_button = self._nav_button("⏮", "الأوّل", self.go_first)
        self.prev_button = self._nav_button("▶", "السابق", self.go_prev)
        self.next_button = self._nav_button("◀", "التالي", self.go_next)
        self.last_button = self._nav_button("⏭", "الأخير", self.go_last)
        self.position_label = QLabel("")
        self.position_label.setAlignment(Qt.AlignCenter)
        self.position_label.setMinimumWidth(70)
        self.position_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:900;")
        while layout.count():
            layout.takeAt(0)
        for button in (self.new_button, self.edit_button, self.save_button, self.cancel_button, self.delete_button,
                       self.refresh_button, self.lookup_button, self.list_print_button, self.export_button,
                       self.exit_button):
            layout.addWidget(button)
        layout.addStretch(1)
        for widget in (self.first_button, self.prev_button, self.position_label, self.next_button,
                       self.last_button):
            layout.addWidget(widget)
        layout.addSpacing(4)
        layout.addWidget(self.mode_badge)
        return bar

    def add_toolbar_buttons(self, layout: QHBoxLayout) -> None:
        self.list_print_button = self._button("طباعة الكشف", "print", self.print_list)
        self.list_print_button.setToolTip("كشف بكلّ السجلات (بفلتر القائمة) وأيامها المتبقّية، مرتّبًا بالأقرب انتهاءً")
        self.list_print_button.setVisible(self.has_action("print"))

    def _nav_button(self, text: str, tip: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setFixedHeight(38)
        button.setToolTip(tip)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background:#FFFFFF; color:{GREEN_DARK}; border:1px solid #BFE6CF; border-radius:6px; "
            "font-weight:900; padding:6px 7px; } QPushButton:hover { background:#ECFDF3; }"
            "QPushButton:disabled { color:#CBD5E1; border-color:#E2E8F0; }")
        button.clicked.connect(slot)
        return button

    def _build_cards(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.card_records = TotalCard("📁", "① عدد السجلات", "all")
        self.card_expired = TotalCard("✖", "② منتهية", "me_amount")
        self.card_soon = TotalCard("⏳", f"③ تنتهي خلال {WARN_DAYS} يومًا", "warn")
        self.card_selected = TotalCard("🔔", "④ المتبقّي للسجلّ المختار", "me")
        for card in (self.card_records, self.card_expired, self.card_soon, self.card_selected):
            row.addWidget(card, 1)
        return row

    @staticmethod
    def _label(text: str, required: bool = False) -> QLabel:
        widget = QLabel(f"{text} <span style='color:{RED}'>*</span>" if required else text)
        widget.setTextFormat(Qt.RichText)
        widget.setAlignment(RIGHT)
        widget.setStyleSheet("font-weight:800;")
        return widget

    def build_form(self, box: QGroupBox) -> None:
        grid = QGridLayout(box)
        grid.setContentsMargins(12, 20, 12, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.record_no = QLineEdit()
        self.record_no.setReadOnly(True)
        self.record_no.setToolTip("الرقم يعطيه البرنامج تلقائيًّا")
        self.name = QLineEdit()
        self.name.setMaxLength(NAME_LIMIT)
        self.start_date = NullableDateEdit()
        self.end_date = NullableDateEdit()
        self.start_date.dateChanged.connect(self._live_checks)
        self.end_date.dateChanged.connect(self._live_checks)
        self.left_label = QLabel("—")
        self.left_label.setAlignment(Qt.AlignCenter)
        self.left_label.setMinimumHeight(30)
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setMinimumHeight(30)
        grid.addWidget(self._label("الرقم", True), 0, 0)
        grid.addWidget(self.record_no, 0, 1, 1, 3)
        grid.addWidget(self._label("اسم السجلّ", True), 1, 0)
        grid.addWidget(self.name, 1, 1, 1, 3)
        grid.addWidget(self._label("تاريخ البداية"), 2, 0)
        grid.addWidget(self.start_date, 2, 1)
        grid.addWidget(self._label("تاريخ النهاية (إشعار)", True), 2, 2)
        grid.addWidget(self.end_date, 2, 3)
        grid.addWidget(self._label("الأيام المتبقّية"), 3, 0)
        grid.addWidget(self.left_label, 3, 1)
        grid.addWidget(self._label("الحالة"), 3, 2)
        grid.addWidget(self.status_label, 3, 3)
        note = QLabel(f"ℹ المتبقّي = تاريخ النهاية − تاريخ اليوم ({self.today:%d/%m/%Y}) — بالسالب لو انتهى")
        note.setWordWrap(True)
        note.setAlignment(RIGHT)
        note.setStyleSheet(f"color:{GREEN}; font-weight:800;")
        grid.addWidget(note, 4, 0, 1, 4)
        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setAlignment(RIGHT)
        self.warning.setStyleSheet("color:#9A3412; background:#FFF7ED; border-radius:5px; padding:4px 8px; "
                                   "font-weight:800;")
        self.warning.setVisible(False)
        grid.addWidget(self.warning, 5, 0, 1, 4)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setRowStretch(6, 1)

    def _build_list_box(self) -> QGroupBox:
        box = QGroupBox(f"🗂 {self.LIST_TITLE}")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 18, 10, 8)
        layout.setSpacing(6)
        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 ابحث في اسم السجلّ…")
        self.search.textChanged.connect(self._on_filter_changed)
        filters.addWidget(self.search, 1)
        self.chip_group = QButtonGroup(self)
        self.chip_group.setExclusive(True)
        self.chips: dict[str | None, QPushButton] = {}
        for status, text in FILTERS:
            chip = QPushButton(text)
            chip.setCheckable(True)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setStyleSheet(
                "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:11px; padding:3px 12px; "
                "font-weight:800; } QPushButton:checked { background:#137A38; color:#FFFFFF; border-color:#137A38; }"
                "QPushButton:disabled { color:#AEB6C0; }")
            chip.clicked.connect(lambda _c=False, s=status: self._set_status_filter(s))
            self.chip_group.addButton(chip)
            self.chips[status] = chip
            filters.addWidget(chip)
        self.chips[None].setChecked(True)
        layout.addLayout(filters)
        self.table = DataTable(self.COLUMNS, formatter=self.format_cell)
        self.table.itemSelectionChanged.connect(self._on_selection)
        layout.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        self.more_button = QPushButton(f"＋ عرض المزيد (+{MORE_STEP})")
        self.more_button.setCursor(Qt.PointingHandCursor)
        self.more_button.setStyleSheet(
            f"QPushButton {{ background:#FFFFFF; color:{GREEN}; border:1px solid #BFE6CF; border-radius:7px; "
            "padding:5px 14px; font-weight:900; } QPushButton:hover { background:#ECFDF3; }"
            "QPushButton:disabled { color:#AEB6C0; border-color:#E2E8F0; }")
        self.more_button.clicked.connect(self.show_more)
        footer.addWidget(self.count_label)
        footer.addStretch(1)
        footer.addWidget(self.more_button)
        layout.addLayout(footer)
        return box

    # ---- القائمة: أوّل 300 + «عرض المزيد» وفلاتر البحث والحالة ------------------------------------
    def format_cell(self, key: str, value: Any, row: dict) -> str:
        return list_cell(key, value, row, self.today)

    def list_filters(self) -> tuple[str, str | None]:
        return self.search.text().strip(), self.status_filter

    def fetch_rows(self, _keyword: str) -> list[dict]:
        search, status = self.list_filters()
        self.list_total = self.service.count(search, status, self.today)
        return self.service.listing(search, status, self.today, 0, self.list_limit)

    def refresh_list(self) -> None:
        super().refresh_list()
        shown = len(self.table.rows)
        self.count_label.setText(f"المعروض {shown} من {self.list_total}")
        self.more_button.setEnabled(shown < self.list_total and self.mode == "view")
        for r, row in enumerate(self.table.rows):                # لون «المتبقّي» بحالته
            colors = STATUS_COLORS.get(kind_of(row, self.today))
            item = self.table.item(r, len(LIST_COLUMNS) - 1)
            if colors and item is not None:
                item.setForeground(QBrush(QColor(colors[0])))
                item.setBackground(QBrush(QColor(colors[1])))
        self._update_navigation()
        self.update_cards()

    def show_more(self) -> None:
        if self.mode != "view":
            return
        self.list_limit += MORE_STEP
        self.refresh_list()

    def _on_filter_changed(self, *_args) -> None:
        if self._filling or self.mode != "view":
            return
        self.list_limit = FIRST_PAGE
        self.refresh_list()
        if self.table.rows and self.current_id not in [r["id"] for r in self.table.rows]:
            self._go(0)

    def _set_status_filter(self, status: str | None) -> None:
        self.status_filter = status
        self._on_filter_changed()

    # ---- البطاقات الأربع ---------------------------------------------------------
    def _card_record(self) -> dict | None:
        """السجلّ الذي تخصّه البطاقة ④: المعروض، وأثناء الكتابة ما في الخانات."""
        if self.mode in ("new", "edit"):
            return {"name": self.name.text().strip() or None, "end_date": self.end_date.value()}
        return self.current_record

    def update_cards(self) -> None:
        if not hasattr(self, "card_records"):
            return
        try:
            t = self.service.totals(self._card_record(), self.today)
        except Exception:  # noqa: BLE001 - البطاقات للعرض فقط
            t = Totals()
        self.totals = t
        self.card_records.set(str(t.records), "كلّ سجلات المنشأة")
        self.card_expired.set(str(t.expired), t.expired_text or "لا سجلات منتهية")
        self.card_soon.set(str(t.soon), t.soon_text or f"لا سجلات تنتهي خلال {WARN_DAYS} يومًا")
        if t.selected_left is None:
            self.card_selected.set("—", "اختر سجلًّا" if self._card_record() is None else "لا تاريخ نهاية")
        else:
            self.card_selected.set(f"{t.selected_left} يومًا" if t.selected_left >= 0 else
                                   f"منتهٍ منذ {-t.selected_left} يومًا",
                                   f"{t.selected_name or ''} — {fmt_date(t.selected_end)}")
        for status, chip in self.chips.items():
            base = dict(FILTERS)[status]
            count = {None: t.records, STATUS_SOON: t.soon, STATUS_EXPIRED: t.expired}[status]
            chip.setText(f"{base} {count}")

    # ---- النموذج --------------------------------------------------------------
    def editable_widgets(self) -> list[QWidget]:
        return [self.name, self.start_date, self.end_date]

    def fetch_record(self, record_id: Any) -> dict | None:
        return self.service.get(int(record_id))

    def _paint_status(self) -> None:
        """«المتبقّي» و«الحالة» من تاريخ النهاية المكتوب (النهاية − اليوم)."""
        kind, text, left = record_status({"end_date": self.end_date.value()}, self.today)
        self.left_label.setText("—" if left is None else str(left))
        self.left_label.setStyleSheet(f"font-weight:900; color:{STATUS_COLORS.get(kind, ('#6B7280',))[0]};")
        self.status_label.setText(SYMBOL[kind] + text)
        colors = STATUS_COLORS.get(kind)
        if colors:
            fg, bg, border = colors
            self.status_label.setStyleSheet(f"color:{fg}; background:{bg}; border:1px solid {border}; "
                                            "border-radius:12px; padding:0 8px; font-weight:900;")
        else:
            self.status_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")

    def fill_form(self, record: dict) -> None:
        self._filling = True
        try:
            self.record_no.setText(str(record.get("id") or ""))
            self.name.setText(record.get("name") or "")
            self.start_date.set_value(record.get("start_date"))
            self.end_date.set_value(record.get("end_date"))
        finally:
            self._filling = False
        self._set_warning("")
        self._paint_status()
        self.update_cards()

    def clear_form(self) -> None:
        self._filling = True
        try:
            self.record_no.clear()
            self.name.clear()
            self.start_date.set_value(None)
            self.end_date.set_value(None)
        finally:
            self._filling = False
        self._set_warning("")
        self._paint_status()

    def collect(self) -> dict:
        return {"name": self.name.text(), "start_date": self.start_date.value(), "end_date": self.end_date.value()}

    def save_record(self, payload: dict, record_id: Any) -> Any:
        if record_id is None:
            return self.service.create(payload)
        self.service.update(int(record_id), payload, expected_version=self.current_version)
        return int(record_id)

    def delete_record(self, record_id: Any) -> None:
        self.service.delete(int(record_id), expected_version=self.current_version)

    def new_record(self) -> None:
        if not self.can("create"):
            return
        super().new_record()
        self.record_no.setText("")
        self.record_no.setPlaceholderText("تلقائي")
        self.name.setFocus()
        self.update_cards()

    def edit_record(self) -> None:
        super().edit_record()
        self.update_cards()

    def set_mode(self, mode: str) -> None:
        super().set_mode(mode)
        if mode in ("new", "edit"):
            self._live_checks()
        else:
            self._set_warning("")

    def update_extra_buttons(self) -> None:
        idle = self.mode == "view"
        self.lookup_button.setEnabled(idle and self.can("view"))
        self.list_print_button.setEnabled(idle and self.can("print"))
        if hasattr(self, "more_button"):
            self.more_button.setEnabled(idle and len(self.table.rows) < self.list_total)
            for chip in self.chips.values():
                chip.setEnabled(idle)
        self._update_navigation()

    def attachment_caption(self) -> str:
        r = self.current_record or {}
        return f"سجلّ منشأة {r.get('id', '')} · {r.get('name') or ''}"

    def cancel(self) -> None:
        super().cancel()
        if self.current_id is None and self.table.rows:
            self._go(0)
        self.update_cards()

    def delete(self) -> None:
        index = self._position()
        super().delete()
        if self.current_id is None and self.table.rows:
            self._go(min(max(index, 0), len(self.table.rows) - 1))
        else:
            self.update_cards()

    # ---- أثناء الكتابة: المتبقّي والحالة وتنبيهات ---------------------------------------------
    def _live_checks(self, *_args) -> None:
        if self._filling:
            return
        self._paint_status()
        if self.mode not in ("new", "edit"):
            return
        start, end = self.start_date.value(), self.end_date.value()
        notes = []
        if start and end and end < start:
            notes.append("تاريخ النهاية قبل تاريخ البداية")
        self._set_warning(" · ".join(f"⚠ {n}" for n in notes))
        self.update_cards()

    def _set_warning(self, text: str) -> None:
        self.warning.setText(text)
        self.warning.setVisible(bool(text))

    # ---- التنقّل (على القائمة المعروضة) --------------------------------------------------
    def _position(self) -> int:
        ids = [r.get("id") for r in self.table.rows]
        return ids.index(self.current_id) if self.current_id in ids else -1

    def _update_navigation(self) -> None:
        if not hasattr(self, "first_button"):
            return
        total = len(self.table.rows)
        index = self._position()
        idle = self.mode == "view"
        self.first_button.setEnabled(idle and total > 0 and index != 0)
        self.prev_button.setEnabled(idle and index > 0)
        self.next_button.setEnabled(idle and total > 0 and index < total - 1)
        self.last_button.setEnabled(idle and total > 0 and index != total - 1)
        self.position_label.setText(f"{index + 1} من {total}" if index >= 0 else f"— من {total}")

    def _go(self, index: int) -> None:
        if self.mode != "view" or not self.table.rows:
            return
        index = max(0, min(index, len(self.table.rows) - 1))
        self.table.blockSignals(True)
        self.table.select_index(index)
        self.table.blockSignals(False)
        self.load(self.table.rows[index]["id"])

    def go_first(self) -> None:
        self._go(0)

    def go_prev(self) -> None:
        self._go(self._position() - 1)

    def go_next(self) -> None:
        self._go(self._position() + 1)

    def go_last(self) -> None:
        self._go(len(self.table.rows) - 1)

    def load(self, record_id: Any) -> bool:
        ok = super().load(record_id)
        self._update_navigation()
        return ok

    # ---- البحث (F1) ---------------------------------------------------------------
    def make_lookup_dialog(self):  # noqa: ANN201 - LookupDialog
        from app.ui.dialogs.lookup_dialog import LookupDialog

        columns = [("id", "الرقم"), ("name", "اسم السجلّ"), ("start_date", "البداية"), ("end_date", "النهاية")]
        return LookupDialog(self.TITLE, columns, formatter=list_cell, parent=self, source=self.service.lookup_source(),
                            stretch_key="name")

    def open_lookup(self) -> None:
        if self.mode != "view" or not self.can("view"):
            return
        try:
            dialog = self.make_lookup_dialog()
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر البحث", exc)
            return
        self.lookup_dialog = dialog
        if dialog.exec() and dialog.selected_id is not None:
            self.load(dialog.selected_id)
            self.table.blockSignals(True)
            if not self.table.select_id(dialog.selected_id):
                self.table.clearSelection()
            self.table.blockSignals(False)
            self._update_navigation()

    # ---- التصدير -------------------------------------------------------------------
    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{self.TITLE}.xlsx", "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """كلّ السجلات بفلتر القائمة الحالي (لا المعروض فقط) + الأيام المتبقّية والحالة."""
        try:
            search, status = self.list_filters()
            rows = self.service.export_rows(search, status, self.today)
            for row in rows:
                _kind, text, left = record_status(row, self.today)
                row["left"], row["state"] = left, text
            export_rows_to_excel(path, self.TITLE, EXPORT_COLUMNS, rows, export_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} سجلًّا.")
        return True

    # ---- الطباعة: «كشف سجلات المنشأة» ------------------------------------------------------
    def list_choices(self) -> PrintChoices:
        return PrintChoices(self.LIST_PRINT_ID, SESSION.username, LIST_PRINT_SECTIONS)

    def list_subtitle(self) -> str:
        search, status = self.list_filters()
        parts = []
        if search:
            parts.append(f"بحث: {search}")
        if status:
            parts.append("المنتهية فقط" if status == STATUS_EXPIRED else f"التي تنتهي خلال {WARN_DAYS} يومًا")
        return " · ".join(parts)

    def list_html(self, choices: PrintChoices | None = None) -> str:
        choices = choices or self.list_choices()
        search, status = self.list_filters()
        rows = self.service.print_rows(search, status, self.today)
        return build_records_list_html(RecordsListPrint(rows, self.today, self.list_subtitle(),
                                                        choices.shown("summary"), SESSION.username or ""))

    def print_list(self) -> None:
        if not self.can("print"):
            return
        choices = self.list_choices()
        dialog = PrintChoiceDialog(choices, subtitle="كشف سجلات المنشأة (بفلتر القائمة الحالي) — اختر ما يظهر",
                                   parent=self)
        self.print_dialog = dialog
        html_print.warm_up()
        if dialog.exec() and dialog.action:
            self.run_print(dialog.action, "كشف سجلات المنشأة", lambda: self.list_html(choices))

    def run_print(self, action: str, title: str, build) -> None:  # noqa: ANN001
        try:
            page = build()
            if action == PREVIEW:
                html_print.preview_pdf(title, page)
            elif action == PDF:
                html_print.save_pdf_dialog(self, title, page, f"{html_print.safe_name(title)}.pdf")
            else:
                html_print.print_dialog(self, title, page)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "طباعة", exc)


__all__ = ["EstablishmentRecordsScreen", "EXPORT_COLUMNS", "LIST_COLUMNS", "LIST_PRINT_SECTIONS"]
