"""شاشة «السيارات» — النموذج 1 من معرض السيارات = تصميم «الغيابات» و«الأجازات» (قرار المستخدم 2026-12-12، القرار 29).

```
┌ ترويسة خضراء: 🚗 السيارات ···································································· المستخدم · التاريخ ┐
│ [جديد][تعديل][حفظ][إلغاء][حذف][تحديث][بحث F1][طباعة][كشف السيارات][تصدير إكسل][📎][خروج]  ⏮ ▶ 3 من 8 ◀ ⏭ │
│ [① عدد السيارات] [② وثائق منتهية] [③ تنتهي خلال 60 يومًا] [④ أقرب انتهاء للسيارة المختارة]              │
├ بيانات السيارة ───────────────────────────────┬ البحث والقائمة ───────────────────────────────────────────┤
│ الرقم · اسم السيارة                           │ [بحث: الاسم · النوع · اللوحة · السائق] [نوع المركبة ▾]        │
│ نوع المركبة · رقم اللوحة                      │ (الكلّ 8) (تنتهي قريبًا 1) (منتهية 1)                       │
│ الفئة · الإمارة                               │ رقم · اسم السيارة · نوع المركبة · رقم اللوحة · أقرب انتهاء   │
│ سنة الصنع · اسم السائق                        │                                                             │
│ شركة التأمين                                  │                                                             │
│ الوثائق والتصاريح — المتبقّي = النهاية − اليوم │                                                             │
│ الوثيقة · البداية · النهاية · المتبقّي · الحالة│ المعروض 8 من 8                         [عرض المزيد (+300)] │
└───────────────────────────────────────────────┴─────────────────────────────────────────────────────────────┘
```

* شاشة الأكسس ``FCar`` «المركبات»: بيانات السيارة وتواريخ الوثائق الخمس (الترخيص · التأمين · تصريح إعلان المركبة ·
  تصريح نقل المواد الغذائية · رخصة القيادة — نهايتها فقط)، وقائمتا بحث «نوع المركبة» و«رقم اللوحة».
* ما زِدناه (بموافقة المستخدم): **الأيام المتبقّية والحالة** لكلّ وثيقة كتقارير الأكسس (المتبقّي = النهاية − اليوم)
  بلون الحالة (✔ سارية · ⏳ باقٍ ≤ 60 يومًا · ✖ منتهية)، والبطاقات الأربع، وزرّا «طباعة» (بيانات السيارة) و«كشف
  السيارات» (كلّ السيارات بتاريخ نهاية كلّ وثيقة)، والمرفقات، والتصدير، والبحث F1، والتنقّل ⏮ ▶ ◀ ⏭.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QIntValidator
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app.security.session import SESSION
from app.services.employee_service import EXPIRED, NONE, OK, SOON, document_status
from app.services.vehicle_service import (DOCS, FIRST_PAGE, MORE_STEP, STATUS_EXPIRED, STATUS_SOON, WARN_DAYS, Totals,
                                          VehicleService, day_phrase, vehicle_title)
from app.ui.common import html_print, messages
from app.ui.common.base_screen import RIGHT, BaseScreen, align_form_right, export_rows_to_excel
from app.ui.common.data_table import DataTable
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.print_choices import PDF, PREVIEW, ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices
from app.ui.common.theme import BG_READONLY, GREEN, GREEN_DARK, RED, TEXT_MUTED
from app.ui.common.vehicle_print import (VehiclePrint, VehiclesListPrint, build_vehicle_html,
                                         build_vehicles_list_html)
from app.ui.screens.absences_screen import TotalCard, fmt_date

LIST_COLUMNS = [("entry_no", "رقم"), ("vehicle_name", "اسم السيارة"), ("vehicle_type", "نوع المركبة"),
                ("plate_no", "رقم اللوحة"), ("near_date", "أقرب انتهاء")]
EXPORT_COLUMNS = [("entry_no", "الرقم"), ("vehicle_name", "اسم السيارة"), ("vehicle_type", "نوع المركبة"),
                  ("plate_no", "رقم اللوحة"), ("category", "الفئة"), ("emirate", "الإمارة"),
                  ("model_year", "سنة الصنع"), ("driver_name", "اسم السائق"), ("insurance_company", "شركة التأمين"),
                  ("license_start_date", "بداية الترخيص"), ("license_end_date", "نهاية الترخيص"),
                  ("license_left", "المتبقّي: الترخيص"),
                  ("insurance_start_date", "بداية التأمين"), ("insurance_end_date", "نهاية التأمين"),
                  ("insurance_left", "المتبقّي: التأمين"),
                  ("ad_permit_start_date", "بداية تصريح إعلان المركبة"),
                  ("ad_permit_end_date", "نهاية تصريح إعلان المركبة"), ("ad_left", "المتبقّي: تصريح الإعلان"),
                  ("food_permit_start_date", "بداية تصريح نقل مواد غذائية"),
                  ("food_permit_end_date", "نهاية تصريح نقل مواد غذائية"), ("food_left", "المتبقّي: نقل المواد الغذائية"),
                  ("driving_license_end_date", "انتهاء رخصة القيادة"), ("driving_left", "المتبقّي: رخصة القيادة")]
STATUS_COLORS = {OK: ("#087443", "#ECFDF3", "#B7E4C7"), SOON: ("#9A3412", "#FFF7ED", "#FED7AA"),
                 EXPIRED: ("#B91C1C", "#FEF2F2", "#FECACA")}
SYMBOL = {OK: "✔ ", SOON: "⏳ ", EXPIRED: "✖ ", NONE: ""}
ALL_TYPES = "كلّ الأنواع"
LIST_SHORT = {"food": "المواد الغذائية"}          # اسم أقصر لعمود «أقرب انتهاء» في القائمة
CARD_CARS_FILTERS = ((None, "الكلّ"), (STATUS_SOON, "تنتهي قريبًا"), (STATUS_EXPIRED, "منتهية"))
CARD_PRINT_SECTIONS = (ChoiceSection("parts", "ما يظهر في الطباعة", "📋", (
    ChoiceItem("basics", "بيانات السيارة"), ChoiceItem("docs", "الوثائق والتصاريح")),),)
LIST_PRINT_SECTIONS = (ChoiceSection("parts", "ما يظهر في الكشف", "📋", (
    ChoiceItem("summary", "ملخّص العدد والحالات"), ChoiceItem("driver", "اسم السائق")),),)


def list_cell(key: str, value: Any, row: dict, today: dt.date | None = None) -> str:
    if key == "near_date":
        if value is None:
            return ""
        doc = next((d for d in DOCS if d.key == row.get("near_key")), None)
        left = (value - (today or dt.date.today())).days
        return f"{LIST_SHORT.get(doc.key, doc.short) if doc else ''} · {day_phrase(left)}"
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else str(value)


def export_cell(key: str, value: Any, _row: dict) -> Any:
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else value


def kind_of(row: dict, today: dt.date) -> str:
    """حالة الصفّ في القائمة من أقرب انتهاء (أصغر تاريخ نهاية)."""
    return document_status(row.get("near_date"), today)[0]


class VehiclesScreen(BaseScreen):
    MODULE = "org"
    TARGET = "vehicles"
    ATTACH_ENTITY = "hr.vehicles"
    TITLE = "السيارات"
    ICON = "🚗"
    FORM_TITLE = "بيانات السيارة"
    LIST_TITLE = "البحث والقائمة"
    COLUMNS = LIST_COLUMNS
    EXIT_LAST = True
    PRINT_ID = "vehicle_card"
    LIST_PRINT_ID = "vehicles_list"

    def __init__(self, service: VehicleService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        self.service = service or VehicleService()
        self.today = today or dt.date.today()
        self.list_limit = FIRST_PAGE
        self.list_total = 0
        self.status_filter: str | None = None
        self.totals: Totals = Totals()
        self._filling = False
        super().__init__(parent)
        self.setMinimumSize(1180, 700)
        if self.table.rows:                           # تُفتح الشاشة على أوّل سيارة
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
        content.addWidget(form_box, 56)               # من اليمين: الأوّل = اليمين
        content.addWidget(self._build_list_box(), 44)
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
        self.lookup_button.setToolTip("نافذة البحث عن سيارة (F1): بالرقم أو الاسم أو النوع أو اللوحة أو السائق")
        self.first_button = self._nav_button("⏮", "الأولى", self.go_first)
        self.prev_button = self._nav_button("▶", "السابقة", self.go_prev)
        self.next_button = self._nav_button("◀", "التالية", self.go_next)
        self.last_button = self._nav_button("⏭", "الأخيرة", self.go_last)
        self.position_label = QLabel("")
        self.position_label.setAlignment(Qt.AlignCenter)
        self.position_label.setMinimumWidth(70)
        self.position_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:900;")
        while layout.count():
            layout.takeAt(0)
        for button in (self.new_button, self.edit_button, self.save_button, self.cancel_button, self.delete_button,
                       self.refresh_button, self.lookup_button, self.print_button, self.list_print_button,
                       self.export_button, self.exit_button):
            layout.addWidget(button)
        layout.addStretch(1)
        for widget in (self.first_button, self.prev_button, self.position_label, self.next_button,
                       self.last_button):
            layout.addWidget(widget)
        layout.addSpacing(4)
        layout.addWidget(self.mode_badge)
        return bar

    def add_toolbar_buttons(self, layout: QHBoxLayout) -> None:
        self.print_button = self._button("طباعة", "print", self.print_vehicle)
        self.print_button.setToolTip("طباعة بيانات السيارة المعروضة ووثائقها")
        self.list_print_button = self._button("كشف السيارات", "print", self.print_list)
        self.list_print_button.setToolTip("كشف بكلّ السيارات (بفلتر القائمة) وتاريخ نهاية كلّ وثيقة وأيامها المتبقّية")
        for button in (self.print_button, self.list_print_button):
            button.setVisible(self.has_action("print"))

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
        self.card_cars = TotalCard("🚗", "① عدد السيارات", "all")
        self.card_expired = TotalCard("✖", "② وثائق منتهية", "me_amount")
        self.card_soon = TotalCard("⏳", f"③ تنتهي خلال {WARN_DAYS} يومًا", "warn")
        self.card_near = TotalCard("🚘", "④ أقرب انتهاء للسيارة المختارة", "me")
        for card in (self.card_cars, self.card_expired, self.card_soon, self.card_near):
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
        # النموذج داخل منطقة تمرير: في الشاشات القصيرة (768) يظهر شريط تمرير بدل أن تتراكب الصفوف.
        outer = QVBoxLayout(box)
        outer.setContentsMargins(2, 14, 2, 2)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background:transparent; } QScrollArea > QWidget > QWidget "
                             "{ background:transparent; }")
        inner = QWidget()
        inner.setObjectName("vehicleFormBody")
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        grid = QGridLayout(inner)
        grid.setContentsMargins(10, 6, 10, 8)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.entry_no = QLineEdit()
        self.entry_no.setValidator(QIntValidator(1, 2_147_483_647, self))
        self.vehicle_name = QLineEdit()
        self.vehicle_type = QLineEdit()
        self.plate_no = QLineEdit()
        self.category = QLineEdit()
        self.emirate = QLineEdit()
        self.model_year = QLineEdit()
        self.driver_name = QLineEdit()
        self.driver_name.setToolTip("اسم السائق نصّ حرّ كالأكسس")
        self.insurance_company = QLineEdit()
        for field, limit in ((self.vehicle_name, 50), (self.vehicle_type, 40), (self.plate_no, 20), (self.category, 30),
                             (self.emirate, 30), (self.model_year, 12), (self.driver_name, 100),
                             (self.insurance_company, 60)):
            field.setMaxLength(limit)
        rows = [
            [("الرقم", self.entry_no, 1, True), ("اسم السيارة", self.vehicle_name, 1, True)],
            [("نوع المركبة", self.vehicle_type), ("رقم اللوحة", self.plate_no, 1, True)],
            [("الفئة", self.category), ("الإمارة", self.emirate)],
            [("سنة الصنع", self.model_year), ("اسم السائق", self.driver_name)],
            [("شركة التأمين", self.insurance_company, 3)],
        ]
        for r, cells in enumerate(rows):
            column = 0
            for cell in cells:
                title, widget = cell[0], cell[1]
                span = cell[2] if len(cell) > 2 else 1
                grid.addWidget(self._label(title, required=len(cell) > 3 and cell[3]), r, column)
                grid.addWidget(widget, r, column + 1, 1, span)
                column += 1 + span
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        title = QLabel(f"📅 الوثائق والتصاريح — المتبقّي = تاريخ النهاية − اليوم ({self.today:%d/%m/%Y})")
        title.setStyleSheet(f"color:{GREEN}; font-weight:900; font-size:14px;")
        title.setAlignment(RIGHT)
        grid.addWidget(title, len(rows), 0, 1, 4)
        grid.addWidget(self._build_docs_grid(), len(rows) + 1, 0, 1, 4)
        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setAlignment(RIGHT)
        self.warning.setStyleSheet("color:#9A3412; background:#FFF7ED; border-radius:5px; padding:4px 8px; "
                                   "font-weight:800;")
        self.warning.setVisible(False)
        grid.addWidget(self.warning, len(rows) + 2, 0, 1, 4)
        grid.setRowStretch(len(rows) + 3, 1)

    def _build_docs_grid(self) -> QFrame:
        """جدول الوثائق: الوثيقة · البداية · النهاية · المتبقّي · الحالة — الخانات للتعديل والباقي محسوب."""
        frame = QFrame()
        frame.setObjectName("docsGrid")
        frame.setStyleSheet("QFrame#docsGrid { background:#FFFFFF; border:1px solid #E5E7EB; border-radius:8px; }")
        grid = QGridLayout(frame)
        grid.setContentsMargins(0, 0, 0, 5)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        heads = ("الوثيقة / التصريح", "البداية", "النهاية", "المتبقّي", "الحالة")
        for c, text in enumerate(heads):
            head = QLabel(text)
            head.setAlignment(Qt.AlignCenter)
            head.setStyleSheet(f"background:{GREEN}; color:#FFFFFF; font-weight:900; padding:3px 4px;"
                               + (" border-top-right-radius:7px;" if c == 0 else "")
                               + (" border-top-left-radius:7px;" if c == len(heads) - 1 else ""))
            grid.addWidget(head, 0, c)
        self.doc_fields: dict[str, dict[str, Any]] = {}
        for r, d in enumerate(DOCS, start=1):
            name = QLabel(f"{d.icon} {d.label}")
            name.setAlignment(RIGHT)
            name.setStyleSheet("font-weight:800; padding-right:8px;")
            start = None
            if d.start:
                start = NullableDateEdit()
                start.dateChanged.connect(self._live_checks)
            else:
                start = QLabel("—")
                start.setAlignment(Qt.AlignCenter)
                start.setToolTip("رخصة القيادة: تاريخ النهاية فقط (كالأكسس)")
                start.setStyleSheet(f"color:{TEXT_MUTED};")
            end = NullableDateEdit()
            end.dateChanged.connect(self._live_checks)
            for edit in (start, end):
                if isinstance(edit, NullableDateEdit):
                    edit.setFixedSize(124, 28)            # صفّ مضغوط: الوثائق الخمس مع بقيّة النموذج في الشاشة
            left = QLabel("")
            left.setAlignment(Qt.AlignCenter)
            left.setStyleSheet("font-weight:900;")
            status = QLabel("")
            status.setAlignment(Qt.AlignCenter)
            status.setMinimumWidth(1)                     # الحالة تتقلّص في الشاشة الضيّقة بدل شريط تمرير أفقي
            name.setMinimumWidth(1)
            for c, widget in enumerate((name, start, end, left, status)):
                grid.addWidget(widget, r, c, Qt.AlignCenter if isinstance(widget, NullableDateEdit) else Qt.Alignment())
            self.doc_fields[d.key] = {"start": start if d.start else None, "end": end, "left": left, "status": status}
        for column, width in ((0, 172), (1, 124), (2, 124), (3, 44), (4, 112)):     # لا يُقصّ اسم وثيقة ولا حالة
            grid.setColumnMinimumWidth(column, width)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 2)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(4, 2)
        return frame

    def _build_list_box(self) -> QGroupBox:
        box = QGroupBox(f"🗂 {self.LIST_TITLE}")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 18, 10, 8)
        layout.setSpacing(6)
        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 ابحث: اسم السيارة · النوع · اللوحة · السائق…")
        self.search.textChanged.connect(self._on_filter_changed)
        self.type_filter = QComboBox()
        self.type_filter.setMinimumWidth(170)
        self.type_filter.setToolTip("نوع المركبة (كقائمة البحث في الأكسس)")
        self.type_filter.currentIndexChanged.connect(self._on_filter_changed)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.type_filter)
        layout.addLayout(filters)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.chip_group = QButtonGroup(self)
        self.chip_group.setExclusive(True)
        self.chips: dict[str | None, QPushButton] = {}
        for status, text in CARD_CARS_FILTERS:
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
            chips.addWidget(chip)
        self.chips[None].setChecked(True)
        chips.addStretch(1)
        layout.addLayout(chips)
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
        self._load_types()
        return box

    def _load_types(self) -> None:
        current = self.type_filter.currentData()
        try:
            types = self.service.types()
        except Exception:  # noqa: BLE001 - القائمة للعرض
            types = []
        self._filling = True
        try:
            self.type_filter.clear()
            self.type_filter.addItem(ALL_TYPES, None)
            for name in types:
                self.type_filter.addItem(name, name)
            index = self.type_filter.findData(current) if current is not None else 0
            self.type_filter.setCurrentIndex(max(index, 0))
        finally:
            self._filling = False

    # ---- القائمة: أوّل 300 + «عرض المزيد» وفلاتر البحث والنوع والحالة ------------------------
    def format_cell(self, key: str, value: Any, row: dict) -> str:
        return list_cell(key, value, row, self.today)

    def list_filters(self) -> tuple[str, str | None, str | None]:
        return self.search.text().strip(), self.type_filter.currentData(), self.status_filter

    def fetch_rows(self, _keyword: str) -> list[dict]:
        search, vehicle_type, status = self.list_filters()
        self.list_total = self.service.count(search, vehicle_type, status, self.today)
        return self.service.listing(search, vehicle_type, status, self.today, 0, self.list_limit)

    def refresh_list(self) -> None:
        super().refresh_list()
        shown = len(self.table.rows)
        self.count_label.setText(f"المعروض {shown} من {self.list_total}")
        self.more_button.setEnabled(shown < self.list_total and self.mode == "view")
        for r, row in enumerate(self.table.rows):                # لون «أقرب انتهاء» بحالته
            colors = STATUS_COLORS.get(kind_of(row, self.today))
            item = self.table.item(r, len(LIST_COLUMNS) - 1)
            if colors and item is not None:
                item.setForeground(QBrush(QColor(colors[0])))
                item.setBackground(QBrush(QColor(colors[1])))
        self._update_navigation()
        self.update_cards()

    def refresh_screen(self) -> None:
        self._load_types()                              # «تحديث» يجلب الأنواع الجديدة أيضًا
        super().refresh_screen()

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
        """السيارة التي تخصّها البطاقة ④: المعروضة، وأثناء الكتابة ما في الخانات."""
        if self.mode in ("new", "edit"):
            return self._form_dates()
        return self.current_record

    def update_cards(self) -> None:
        if not hasattr(self, "card_cars"):
            return
        try:
            t = self.service.totals(self._card_record(), self.today)
        except Exception:  # noqa: BLE001 - البطاقات للعرض فقط
            t = Totals()
        self.totals = t
        self.card_cars.set(str(t.vehicles), "كلّ السيارات المسجَّلة")
        self.card_expired.set(str(t.expired_docs), t.expired_text or "لا وثائق منتهية")
        self.card_soon.set(str(t.soon_docs), t.soon_text or f"لا وثائق تنتهي خلال {WARN_DAYS} يومًا")
        if t.nearest_left is None:
            self.card_near.set("—", "اختر سيارة" if self._card_record() is None else "لا تواريخ نهاية للوثائق")
        else:
            self.card_near.set(f"{abs(t.nearest_left)} يومًا" if t.nearest_left >= 0 else
                               f"منتهية منذ {-t.nearest_left} يومًا",
                               f"{t.nearest_label} — {fmt_date(t.nearest_date)}")
        for status, chip in self.chips.items():
            base = dict(CARD_CARS_FILTERS)[status]
            count = {None: t.vehicles, STATUS_SOON: t.soon_cars, STATUS_EXPIRED: t.expired_cars}[status]
            chip.setText(f"{base} {count}")

    # ---- النموذج --------------------------------------------------------------
    def editable_widgets(self) -> list[QWidget]:
        widgets: list[QWidget] = [self.entry_no, self.vehicle_name, self.vehicle_type, self.plate_no, self.category,
                                  self.emirate, self.model_year, self.driver_name, self.insurance_company]
        for f in self.doc_fields.values():
            widgets += [w for w in (f["start"], f["end"]) if w is not None]
        return widgets

    def fetch_record(self, record_id: Any) -> dict | None:
        return self.service.get(int(record_id))

    def _form_dates(self) -> dict:
        record: dict[str, Any] = {}
        for d in DOCS:
            f = self.doc_fields[d.key]
            record[d.end] = f["end"].value()
            if d.start:
                record[d.start] = f["start"].value()
        return record

    def _paint_docs(self) -> None:
        """«المتبقّي» و«الحالة» لكلّ وثيقة من التواريخ المكتوبة (النهاية − اليوم)."""
        for d in DOCS:
            f = self.doc_fields[d.key]
            end = f["end"].value()
            kind, text = document_status(end, self.today)
            left = None if end is None else (end - self.today).days
            f["left"].setText("—" if left is None else str(left))
            f["left"].setStyleSheet(f"font-weight:900; color:{STATUS_COLORS.get(kind, ('#6B7280',))[0]};")
            label: QLabel = f["status"]
            label.setText(SYMBOL[kind] + text)
            colors = STATUS_COLORS.get(kind)
            if colors:
                fg, bg, border = colors
                label.setStyleSheet(f"color:{fg}; background:{bg}; border:1px solid {border}; border-radius:10px; "
                                    "padding:0 8px; font-weight:900;")
            else:
                label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")

    def fill_form(self, record: dict) -> None:
        self._filling = True
        try:
            self.entry_no.setText(str(record.get("entry_no") or ""))
            for key in ("vehicle_name", "vehicle_type", "plate_no", "category", "emirate", "model_year",
                        "driver_name", "insurance_company"):
                getattr(self, key).setText(record.get(key) or "")
            for d in DOCS:
                f = self.doc_fields[d.key]
                f["end"].set_value(record.get(d.end))
                if d.start:
                    f["start"].set_value(record.get(d.start))
        finally:
            self._filling = False
        self._set_warning("")
        self._paint_docs()
        self.update_cards()

    def clear_form(self) -> None:
        self._filling = True
        try:
            for field in (self.entry_no, self.vehicle_name, self.vehicle_type, self.plate_no, self.category,
                          self.emirate, self.model_year, self.driver_name, self.insurance_company):
                field.clear()
            for f in self.doc_fields.values():
                f["end"].set_value(None)
                if f["start"] is not None:
                    f["start"].set_value(None)
        finally:
            self._filling = False
        self._set_warning("")
        self._paint_docs()

    def collect(self) -> dict:
        data = {"entry_no": self.entry_no.text().strip() or None, "vehicle_name": self.vehicle_name.text(),
                "vehicle_type": self.vehicle_type.text(), "plate_no": self.plate_no.text(),
                "category": self.category.text(), "emirate": self.emirate.text(), "model_year": self.model_year.text(),
                "driver_name": self.driver_name.text(), "insurance_company": self.insurance_company.text()}
        data.update(self._form_dates())
        return data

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
        try:
            self.entry_no.setText(str(self.service.next_entry_no()))   # أكبر رقم + 1 (يمكن تغييره)
        except Exception:  # noqa: BLE001 - اقتراح فقط
            pass
        self.vehicle_name.setFocus()
        self.update_cards()

    def edit_record(self) -> None:
        super().edit_record()
        self.update_cards()

    def set_mode(self, mode: str) -> None:
        super().set_mode(mode)
        self.entry_no.setPlaceholderText("التالي" if mode == "new" else "")
        if mode in ("new", "edit"):
            self._live_checks()
        else:
            self._set_warning("")

    def update_extra_buttons(self) -> None:
        idle = self.mode == "view"
        has_record = self.current_id is not None
        self.lookup_button.setEnabled(idle and self.can("view"))
        self.print_button.setEnabled(idle and has_record and self.can("print"))
        self.list_print_button.setEnabled(idle and self.can("print"))
        if hasattr(self, "more_button"):
            self.more_button.setEnabled(idle and len(self.table.rows) < self.list_total)
            for widget in (self.type_filter, *self.chips.values()):
                widget.setEnabled(idle)
        self._update_navigation()

    def attachment_caption(self) -> str:
        r = self.current_record or {}
        return f"سيارة {r.get('entry_no', '')} · {vehicle_title(r)} · {r.get('plate_no') or ''}"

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
        self._paint_docs()
        if self.mode not in ("new", "edit"):
            return
        notes = []
        for d in DOCS:
            if d.start:
                start, end = self.doc_fields[d.key]["start"].value(), self.doc_fields[d.key]["end"].value()
                if start and end and end < start:
                    notes.append(f"نهاية {d.label} قبل بدايتها")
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

        columns = [("entry_no", "الرقم"), ("vehicle_name", "اسم السيارة"), ("vehicle_type", "نوع المركبة"),
                   ("plate_no", "رقم اللوحة"), ("driver_name", "اسم السائق"), ("emirate", "الإمارة")]
        return LookupDialog(self.TITLE, columns, formatter=list_cell, parent=self, source=self.service.lookup_source(),
                            stretch_key="vehicle_type")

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
        """كلّ السيارات بفلتر القائمة الحالي (لا المعروض فقط) بكلّ الحقول + الأيام المتبقّية لكلّ وثيقة."""
        try:
            search, vehicle_type, status = self.list_filters()
            rows = self.service.export_rows(search, vehicle_type, status, self.today)
            for row in rows:
                for d in DOCS:
                    end = row.get(d.end)
                    row[f"{d.key}_left"] = None if end is None else (end - self.today).days
            export_rows_to_excel(path, self.TITLE, EXPORT_COLUMNS, rows, export_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّرت {len(rows)} سيارة.")
        return True

    # ---- الطباعة: «بيانات سيارة» و«كشف السيارات والوثائق» --------------------------------------
    def card_choices(self) -> PrintChoices:
        return PrintChoices(self.PRINT_ID, SESSION.username, CARD_PRINT_SECTIONS)

    def list_choices(self) -> PrintChoices:
        return PrintChoices(self.LIST_PRINT_ID, SESSION.username, LIST_PRINT_SECTIONS)

    def vehicle_html(self, choices: PrintChoices | None = None) -> str:
        choices = choices or self.card_choices()
        return build_vehicle_html(VehiclePrint(self.current_record or {}, self.today, choices.shown("basics"),
                                               choices.shown("docs"), SESSION.username or ""))

    def list_subtitle(self) -> str:
        search, vehicle_type, status = self.list_filters()
        parts = []
        if search:
            parts.append(f"بحث: {search}")
        if vehicle_type:
            parts.append(f"نوع المركبة: {vehicle_type}")
        if status:
            parts.append("المنتهية فقط" if status == STATUS_EXPIRED else f"التي تنتهي خلال {WARN_DAYS} يومًا")
        return " · ".join(parts)

    def list_html(self, choices: PrintChoices | None = None) -> str:
        choices = choices or self.list_choices()
        search, vehicle_type, status = self.list_filters()
        rows = self.service.print_rows(search, vehicle_type, status, self.today)
        return build_vehicles_list_html(VehiclesListPrint(rows, self.today, self.list_subtitle(),
                                                          choices.shown("driver"), choices.shown("summary"),
                                                          SESSION.username or ""))

    def print_vehicle(self) -> None:
        if self.current_id is None or not self.can("print"):
            return
        title = vehicle_title(self.current_record or {})
        self._choose_and_print(self.card_choices(), f"بيانات سيارة «{title}» — اختر ما يظهر ثم اضغط «معاينة»",
                               f"بيانات سيارة {title}", self.vehicle_html)

    def print_list(self) -> None:
        if not self.can("print"):
            return
        self._choose_and_print(self.list_choices(), "كشف السيارات والوثائق (بفلتر القائمة الحالي) — اختر ما يظهر",
                               "كشف السيارات والوثائق", self.list_html)

    def _choose_and_print(self, choices: PrintChoices, subtitle: str, title: str, builder) -> None:  # noqa: ANN001
        dialog = PrintChoiceDialog(choices, subtitle=subtitle, parent=self)
        self.print_dialog = dialog
        html_print.warm_up()
        if dialog.exec() and dialog.action:
            self.run_print(dialog.action, title, lambda: builder(choices))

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


__all__ = ["VehiclesScreen", "EXPORT_COLUMNS", "LIST_COLUMNS", "CARD_PRINT_SECTIONS", "LIST_PRINT_SECTIONS"]
