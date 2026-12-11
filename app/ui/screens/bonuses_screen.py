"""شاشة «المكافآت» — نفس تصميم «الغيابات» (النموذج 1 بعد التعديل) + «صرف مكافأة جماعي» (قرار المستخدم 2026-12-11).

```
┌ ترويسة خضراء: 🎁 المكافآت ································································ المستخدم · التاريخ ┐
│ [جديد][صرف مكافأة جماعي][تعديل][حفظ][إلغاء][حذف][تحديث][بحث F1][طباعة][تصدير إكسل][📎][خروج]  ⏮ ▶ 1 من 12 ◀ ⏭ │
│ [① الموظفون الذين صُرفت لهم مكافآت] [② عدد مكافآت الموظف المختار] [③ إجمالي المكافآت] [④ مكافآت الموظف المختار] │
├ بيانات المكافأة ────────────────────────────┬ البحث والتسجيل ───────────────────────────────────────────┤
│ رقم القيد · التاريخ                          │ [الموظف 🔍 ✖] [التاريخ] [عرض الكلّ]                         │
│ الموظف [الكود] [الاسم] 🔍 ✖                  │ آخر 100 حركة (الأحدث أوّلًا) / حركات الموظف …               │
│ القسم · المهنة                               │ رقم · التاريخ · اسم الموظف · المبلغ · ملاحظات                 │
│ قيمة المكافأة · الشهر                        │                                                             │
│ ملاحظات                                      │ المعروض 12 من 12                         [عرض المزيد (+20)] │
│ المبلغ كتابةً: …                              │                                                             │
└────────────────────────────────────────────┴─────────────────────────────────────────────────────────────┘
```

* شاشة الأكسس ``Fmokfaat``: التاريخ + الموظف + قيمة المكافأة + ملاحظات، ورقم القيد ``DMax(...) + 1`` — لا حسابات.
* **القائمة تعرض آخر 100 حركة** (الأحدث أوّلًا)، و**«عرض المزيد» يزيد 20** في كلّ ضغطة.
* **اختيار موظف يفلتر تلقائيًّا** (من خانة الموظف فوق القائمة أو في القيد) ويحدّث البطاقتين ②④.
* **«صرف مكافأة جماعي»** يفتح نافذة البديل (أ) — ``BulkBonusDialog``.
* المرفقات، والطباعة (إشعار مكافأة بقالب طباعة أحمد نور والمبلغ بالحروف)، وتصدير إكسل، ونافذة البحث F1، والتنقّل.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QDoubleValidator, QIntValidator
from PySide6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from app.security.session import SESSION
from app.services.bonus_service import FIRST_PAGE, MAX_AMOUNT, MORE_STEP, BonusService, Totals, count_text
from app.services.employee_lookup import EMPLOYEE_COLUMNS, employee_source
from app.services.tafqit import amount_in_words
from app.ui.common import html_print, messages
from app.ui.common.base_screen import RIGHT, BaseScreen, align_form_right, export_rows_to_excel
from app.ui.common.data_table import DataTable
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.invoice_print import InvoicePrint, PrintCol, build_invoice_html
from app.ui.common.lookup_field import LookupField
from app.ui.common.print_choices import PDF, PREVIEW, ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices
from app.ui.common.theme import (BG_READONLY, GREEN, GREEN_DARK, RED, TEXT_MUTED, WARNING_BG, WARNING_TEXT,
                                 button_style)
from app.ui.screens.absences_screen import TotalCard, fmt_date, fmt_money, parse_number

CURRENCY, SUB_CURRENCY = "درهم", "فلس"
LIST_COLUMNS = [("entry_no", "رقم"), ("entry_date", "التاريخ"), ("employee_name", "اسم الموظف"),
                ("amount", "المبلغ"), ("notes", "ملاحظات")]
EXPORT_COLUMNS = [("entry_no", "رقم القيد"), ("entry_date", "التاريخ"), ("employee_id", "الكود"),
                  ("employee_name", "اسم الموظف"), ("department_name", "القسم"), ("profession_name", "المهنة"),
                  ("amount", "قيمة المكافأة"), ("month_year", "الشهر"), ("notes", "ملاحظات")]
MONEY_KEYS = {"amount", "total_salary"}
PRINT_FIELDS = (ChoiceItem("department", "القسم"), ChoiceItem("profession", "المهنة"),
                ChoiceItem("month", "الشهر"), ChoiceItem("notes", "ملاحظات"),
                ChoiceItem("words", "المبلغ بالحروف"))
PRINT_SECTIONS = (ChoiceSection("fields", "بيانات القيد", "📋", PRINT_FIELDS),)


def list_cell(key: str, value: Any, _row: dict) -> str:
    if key in MONEY_KEYS:
        return fmt_money(value)
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else str(value)


def export_cell(key: str, value: Any, _row: dict) -> Any:
    if key in MONEY_KEYS:
        return None if value is None else round(float(value), 2)
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else value


def words_of(value: Any) -> str:
    return amount_in_words(round(float(value), 2), CURRENCY, SUB_CURRENCY).strip() if value else ""


class BonusesScreen(BaseScreen):
    MODULE = "trx"
    TARGET = "bonuses"
    ATTACH_ENTITY = "hr.bonuses"
    TITLE = "المكافآت"
    ICON = "🎁"
    FORM_TITLE = "بيانات المكافأة"
    COLUMNS = LIST_COLUMNS
    EXIT_LAST = True
    PRINT_ID = "bonus_notice"

    def __init__(self, service: BonusService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        self.service = service or BonusService()
        self.today = today or dt.date.today()
        self.list_limit = FIRST_PAGE
        self.list_total = 0
        self.form_employee: dict | None = None
        self._filling = False
        super().__init__(parent)
        self.setMinimumSize(1180, 700)
        if self.table.rows:                           # تُفتح الشاشة على أحدث قيد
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
        list_box = self._build_list_box()
        content.addWidget(form_box, 46)               # من اليمين: الأوّل = اليمين
        content.addWidget(list_box, 54)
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
        self.bulk_button = self._button("👥 صرف مكافأة جماعي", "new", self.open_bulk)
        self.bulk_button.setStyleSheet(button_style("#6D28D9", "#5B21B6"))
        self.bulk_button.setToolTip("صرف مكافأة لأكثر من موظف مرّة واحدة (بفلتر القسم والمهنة وتشيك بوكس)")
        self.bulk_button.setVisible(self.has_action("bulk"))           # صلاحية مستقلّة «تسجيل جماعي»
        self.lookup_button = self._button("بحث (F1)", "refresh", self.open_lookup)
        self.lookup_button.setToolTip("نافذة البحث عن قيد مكافأة (F1): برقم القيد أو اسم الموظف أو الكود أو التاريخ")
        self.first_button = self._nav_button("⏮", "الأول (الأحدث)", self.go_first)
        self.prev_button = self._nav_button("▶", "السابق", self.go_prev)
        self.next_button = self._nav_button("◀", "التالي", self.go_next)
        self.last_button = self._nav_button("⏭", "الأخير", self.go_last)
        self.position_label = QLabel("")
        self.position_label.setAlignment(Qt.AlignCenter)
        self.position_label.setMinimumWidth(70)
        self.position_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:900;")
        while layout.count():
            layout.takeAt(0)
        for button in (self.new_button, self.bulk_button, self.edit_button, self.save_button, self.cancel_button,
                       self.delete_button, self.refresh_button, self.lookup_button, self.print_button,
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
        self.print_button = self._button("طباعة", "print", self.print_bonus)
        self.print_button.setVisible(self.has_action("print"))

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
        self.card_employees = TotalCard("👥", "① الموظفون الذين صُرفت لهم مكافآت", "all")
        self.card_my_count = TotalCard("🎁", "② عدد مكافآت الموظف المختار", "me")
        self.card_amount = TotalCard("💰", "③ إجمالي المكافآت — كلّ الموظفين", "all")
        self.card_my_amount = TotalCard("💵", "④ إجمالي مكافآت الموظف المختار", "me_amount")
        for card in (self.card_employees, self.card_my_count, self.card_amount, self.card_my_amount):
            row.addWidget(card, 1)
        return row

    @staticmethod
    def _label(text: str, required: bool = False) -> QLabel:
        widget = QLabel(f"{text} <span style='color:{RED}'>*</span>" if required else text)
        widget.setTextFormat(Qt.RichText)
        widget.setAlignment(RIGHT)
        widget.setStyleSheet("font-weight:800;")
        return widget

    @staticmethod
    def _readonly(field: QLineEdit) -> QLineEdit:
        field.setReadOnly(True)
        field.setFocusPolicy(Qt.NoFocus)
        field.setStyleSheet(f"background:{BG_READONLY};")
        return field

    def _employee_field(self, placeholder: str = "اضغط 🔍 لاختيار الموظف") -> LookupField:
        return LookupField(employee_source(self.service.db), "الموظفون", EMPLOYEE_COLUMNS, key_field="id",
                           display_field="full_name", key_placeholder="الكود", display_placeholder=placeholder,
                           key_width=70)

    def build_form(self, box: QGroupBox) -> None:
        grid = QGridLayout(box)
        grid.setContentsMargins(12, 18, 12, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)
        self.entry_no = QLineEdit()
        self.entry_no.setValidator(QIntValidator(1, 2_147_483_647, self))
        self.entry_date = NullableDateEdit()
        self.entry_date.dateChanged.connect(self._live_checks)
        self.employee = self._employee_field()
        self.employee.changed.connect(self._on_form_employee)
        self.department = self._readonly(QLineEdit())
        self.profession = self._readonly(QLineEdit())
        self.amount = QLineEdit()
        validator = QDoubleValidator(0, MAX_AMOUNT, 2, self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        self.amount.setValidator(validator)
        self.amount.textChanged.connect(self._update_words)
        self.month = self._readonly(QLineEdit())
        self.notes = QLineEdit()
        self.notes.setMaxLength(150)
        rows = [
            [("رقم القيد", self.entry_no, 1, True), ("التاريخ", self.entry_date, 1, True)],
            [("الموظف", self.employee, 3, True)],
            [("القسم", self.department), ("المهنة", self.profession)],
            [("قيمة المكافأة", self.amount, 1, True), ("الشهر", self.month)],
            [("ملاحظات", self.notes, 3)],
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
        self.words_label = QLabel("")
        self.words_label.setTextFormat(Qt.RichText)
        self.words_label.setWordWrap(True)
        self.words_label.setAlignment(RIGHT)
        self.words_label.setStyleSheet("background:#F8FAFC; border:1px dashed #CBD5E1; border-radius:8px; "
                                       "padding:6px 10px; font-size:13px; color:#334155;")
        grid.addWidget(self.words_label, len(rows), 0, 1, 4)
        note = QLabel("ℹ قيمة المكافأة تُكتب يدويًّا كما في الأكسس (لا حساب)، والشهر يُحسب من التاريخ.")
        note.setWordWrap(True)
        note.setAlignment(RIGHT)
        note.setStyleSheet("color:#0B3B23; background:#F3FBF6; border:1px solid #BFE6CF; border-radius:8px; "
                           "padding:6px 10px; font-size:12px;")
        grid.addWidget(note, len(rows) + 1, 0, 1, 4)
        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setAlignment(RIGHT)
        self.warning.setStyleSheet(f"color:{WARNING_TEXT}; background:{WARNING_BG}; border-radius:5px; "
                                   "padding:4px 8px; font-weight:800;")
        self.warning.setVisible(False)
        grid.addWidget(self.warning, len(rows) + 2, 0, 1, 4)
        grid.setRowStretch(len(rows) + 3, 1)

    def _build_list_box(self) -> QGroupBox:
        box = QGroupBox(f"🗂 {self.LIST_TITLE}")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 18, 10, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()                     # للشاشة الأساسية (البحث هنا بالموظف والتاريخ)
        self.search.hide()
        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.filter_employee = self._employee_field("🔍 اختر موظفًا لعرض حركاته فقط…")
        self.filter_employee.changed.connect(self._on_filter_changed)
        self.filter_date = NullableDateEdit()
        self.filter_date.setToolTip("حركات تاريخ معيّن فقط (فارغ = كلّ التواريخ)")
        self.filter_date.setFixedWidth(140)
        self.filter_date.dateChanged.connect(self._on_filter_changed)
        self.show_all_button = QPushButton("✖ عرض الكلّ")
        self.show_all_button.setCursor(Qt.PointingHandCursor)
        self.show_all_button.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:6px; padding:5px 10px; "
            "font-weight:800; } QPushButton:hover { background:#F3F4F6; }")
        self.show_all_button.clicked.connect(self.show_all)
        filters.addWidget(self.filter_employee, 1)
        filters.addWidget(self.filter_date)
        filters.addWidget(self.show_all_button)
        layout.addLayout(filters)
        self.list_info = QLabel("")
        self.list_info.setAlignment(RIGHT)
        layout.addWidget(self.list_info)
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

    # ---- القائمة: آخر 100 + «عرض المزيد» (+20) وفلتر الموظف ----------------------
    def format_cell(self, key: str, value: Any, row: dict) -> str:
        return list_cell(key, value, row)

    def list_filters(self) -> tuple[int | None, dt.date | None]:
        return self.filter_employee.value(), self.filter_date.value()

    def fetch_rows(self, _keyword: str) -> list[dict]:
        employee_id, on_date = self.list_filters()
        self.list_total = self.service.count(employee_id, on_date)
        return self.service.recent(employee_id, on_date, 0, self.list_limit)

    def refresh_list(self) -> None:
        super().refresh_list()
        shown = len(self.table.rows)
        self.count_label.setText(f"المعروض {shown} من {self.list_total}")
        self.more_button.setEnabled(shown < self.list_total and self.mode == "view")
        employee_id, on_date = self.list_filters()
        if employee_id is not None:
            record = self.filter_employee.record() or {}
            info = f"👤 حركات الموظف: {record.get('full_name') or employee_id}"
        else:
            info = f"🕘 آخر {self.list_limit} حركة (الأحدث أوّلًا)"
        if on_date is not None:
            info += f" · بتاريخ {on_date:%d/%m/%Y}"
        self.list_info.setText(info)
        self.list_info.setStyleSheet(
            ("color:#1D4ED8; background:#EFF6FF; border:1px solid #BFDBFE;" if employee_id is not None else
             "color:#087443; background:#ECFDF3; border:1px solid #B7E4C7;")
            + " border-radius:11px; padding:3px 12px; font-weight:900;")
        self._update_navigation()
        self.update_cards()

    def show_more(self) -> None:
        """«عرض المزيد»: 20 حركة أخرى (والقيد المختار يبقى مختارًا)."""
        if self.mode != "view":
            return
        self.list_limit += MORE_STEP
        self.refresh_list()

    def _on_filter_changed(self, *_args) -> None:
        if self._filling:
            return
        self.list_limit = FIRST_PAGE                   # فلتر جديد ← من آخر 100 حركة
        self.refresh_list()
        if self.mode == "view" and self.table.rows and self.current_id not in [r["id"] for r in self.table.rows]:
            self._go(0)

    def show_all(self) -> None:
        """«عرض الكلّ»: بلا فلتر موظف ولا تاريخ ← آخر 100 حركة."""
        self._filling = True
        try:
            self.filter_employee.set_value(None)
            self.filter_date.set_value(None)
        finally:
            self._filling = False
        self.list_limit = FIRST_PAGE
        self.refresh_list()

    def set_filter_employee(self, employee_id: int | None, record: dict | None = None) -> None:
        """يفلتر القائمة على الموظف (اختيار الموظف في القيد يفلتر تلقائيًّا)."""
        if employee_id == self.filter_employee.value():
            return
        self._filling = True
        try:
            self.filter_employee.set_value(employee_id, record)
        finally:
            self._filling = False
        self.list_limit = FIRST_PAGE
        self.refresh_list()

    # ---- البطاقات الأربع ---------------------------------------------------------
    def selected_employee(self) -> tuple[int | None, str]:
        """الموظف المختار للبطاقتين ②④: موظف الفلتر، وإلا موظف القيد المعروض أو الذي يُكتب."""
        employee_id = self.filter_employee.value()
        if employee_id is not None:
            return employee_id, (self.filter_employee.record() or {}).get("full_name") or ""
        employee_id = self.employee.value() if hasattr(self, "employee") else None
        return employee_id, (self.employee.record() or {}).get("full_name") or "" if employee_id else ""

    def update_cards(self) -> None:
        if not hasattr(self, "card_employees"):
            return
        employee_id, name = self.selected_employee()
        try:
            t = self.service.totals(employee_id)
        except Exception:  # noqa: BLE001 - البطاقات للعرض فقط
            t = Totals()
        self.totals = t
        self.card_employees.set(f"{t.employees} موظفًا" if t.employees != 1 else "موظف واحد",
                                f"من {t.entries} قيدًا · كلّ موظف مرّة واحدة")
        self.card_amount.set(fmt_money(t.amount), f"{t.entries} قيدًا")
        if employee_id is None:
            self.card_my_count.set("—", "اختر موظفًا (🔍)")
            self.card_my_amount.set("—", "اختر موظفًا (🔍)")
        else:
            self.card_my_count.set(count_text(t.emp_entries) if t.emp_entries else "0", name)
            self.card_my_amount.set(fmt_money(t.emp_amount), f"{count_text(t.emp_entries)} · {name}")

    # ---- النموذج --------------------------------------------------------------
    def editable_widgets(self) -> list[QWidget]:
        return [self.entry_no, self.entry_date, self.employee, self.amount, self.notes]

    def fetch_record(self, record_id: Any) -> dict | None:
        return self.service.get(int(record_id))

    @staticmethod
    def _employee_row(record: dict) -> dict:
        return {"id": record.get("employee_id"), "full_name": record.get("employee_name"),
                "employee_no": record.get("employee_no"), "department_name": record.get("department_name"),
                "profession_name": record.get("profession_name")}

    def fill_form(self, record: dict) -> None:
        self._filling = True
        try:
            self.entry_no.setText(str(record.get("entry_no") or ""))
            self.entry_date.set_value(record.get("entry_date"))
            self.employee.set_value(record.get("employee_id"), self._employee_row(record))
            self.form_employee = self._employee_row(record)
            self.department.setText(record.get("department_name") or "")
            self.profession.setText(record.get("profession_name") or "")
            self.amount.setText(fmt_money(record.get("amount")).replace(",", ""))
            self.month.setText(record.get("month_year") or "")
            self.notes.setText(record.get("notes") or "")
        finally:
            self._filling = False
        self._set_warning("")
        self._update_words()
        self.update_cards()

    def clear_form(self) -> None:
        self._filling = True
        try:
            for field in (self.entry_no, self.department, self.profession, self.amount, self.month, self.notes):
                field.clear()
            self.entry_date.set_value(None)
            self.employee.set_value(None)
            self.form_employee = None
        finally:
            self._filling = False
        self._set_warning("")
        self._update_words()

    def collect(self) -> dict:
        return {"entry_no": self.entry_no.text().strip() or None, "entry_date": self.entry_date.value(),
                "employee_id": self.employee.value(), "amount": self.amount.text().replace(",", "").strip(),
                "notes": self.notes.text()}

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
        self.entry_date.set_value(self.today)
        employee_id = self.filter_employee.value()       # القائمة مفلترة على موظف ← هو المقترح
        if employee_id is not None:
            self.employee.set_value(employee_id, self.filter_employee.record())
        self.employee.key_edit.setFocus()

    def set_mode(self, mode: str) -> None:
        super().set_mode(mode)
        self.entry_no.setPlaceholderText("التالي" if mode == "new" else "")
        if mode not in ("new", "edit"):
            self._set_warning("")
        else:
            self._live_checks()

    def update_extra_buttons(self) -> None:
        idle = self.mode == "view"
        has_record = self.current_id is not None
        self.bulk_button.setEnabled(idle and self.can("bulk"))
        self.lookup_button.setEnabled(idle and self.can("view"))
        self.print_button.setEnabled(idle and has_record and self.can("print"))
        if hasattr(self, "more_button"):
            self.more_button.setEnabled(idle and len(self.table.rows) < self.list_total)
            for widget in (self.filter_employee, self.filter_date, self.show_all_button):
                widget.setEnabled(idle)
        self._update_navigation()

    def attachment_caption(self) -> str:
        r = self.current_record or {}
        return (f"مكافأة قيد {r.get('entry_no', '')} · {r.get('employee_name') or ''} · "
                f"{fmt_date(r.get('entry_date'))}")

    def cancel(self) -> None:
        super().cancel()
        if self.current_id is None and self.table.rows:
            self._go(0)

    def delete(self) -> None:
        index = self._position()
        super().delete()
        if self.current_id is None and self.table.rows:
            self._go(min(max(index, 0), len(self.table.rows) - 1))
        else:
            self.update_cards()

    # ---- الموظف في القيد: القسم والمهنة والفلتر التلقائي ------------------------------
    def _on_form_employee(self, employee_id: Any) -> None:
        if self._filling or self.mode not in ("new", "edit"):
            return
        row = None
        if employee_id is not None:
            try:
                row = self.service.employee(int(employee_id))
            except Exception as exc:  # noqa: BLE001
                messages.show_error(self, "تعذّر تحميل الموظف", exc)
        self.form_employee = row
        self.department.setText((row or {}).get("department_name") or "")
        self.profession.setText((row or {}).get("profession_name") or "")
        if employee_id is not None:                      # اختيار الموظف يفلتر القائمة عليه تلقائيًّا
            self.set_filter_employee(int(employee_id), self.employee.record())
        else:
            self.update_cards()
        self._live_checks()

    def _update_words(self) -> None:
        if self._filling or not hasattr(self, "words_label"):
            return
        value = parse_number(self.amount.text())
        self.words_label.setText(f"✍ المبلغ كتابةً: <b style='color:{GREEN}'>{words_of(value)}</b>"
                                 if value else "✍ المبلغ كتابةً: —")
        date = self.entry_date.value() if hasattr(self, "entry_date") else None
        if date is not None and self.mode in ("new", "edit"):
            self.month.setText(f"{date.month}-{date.year}")

    def _live_checks(self, *_args) -> None:
        """تنبيه (لا يمنع الحفظ): للموظف مكافأة مسجَّلة في التاريخ نفسه."""
        if self._filling or self.mode not in ("new", "edit"):
            return
        self._update_words()
        employee_id, date = self.employee.value(), self.entry_date.value()
        notes = []
        if employee_id is not None and date is not None:
            try:
                existing = self.service.bonuses_on(date, [int(employee_id)])
            except Exception:  # noqa: BLE001
                existing = {}
            amount = existing.get(int(employee_id))
            record = self.current_record or {}
            same = (self.mode == "edit" and record.get("entry_date") == date
                    and record.get("employee_id") == employee_id
                    and amount is not None and amount <= float(record.get("amount") or 0) + 1e-9)
            if amount and not same:
                notes.append(f"للموظف مكافأة مسجَّلة في {date:%d/%m/%Y} ({fmt_money(amount)}) — تأكّد أنّها ليست تكرارًا")
        self._set_warning(" · ".join(f"⚠ {n}" for n in notes))

    def _set_warning(self, text: str) -> None:
        self.warning.setText(text)
        self.warning.setVisible(bool(text))

    # ---- التنقّل (على القائمة المعروضة: الأحدث أوّلًا) -----------------------------------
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

        columns = [("entry_no", "رقم القيد"), ("entry_date", "التاريخ"), ("employee_id", "الكود"),
                   ("employee_name", "اسم الموظف"), ("amount", "المبلغ"), ("notes", "ملاحظات")]
        return LookupDialog(self.TITLE, columns, formatter=list_cell, parent=self, source=self.service.lookup_source(),
                            stretch_key="employee_name")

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

    # ---- الصرف الجماعي --------------------------------------------------------------
    def make_bulk_dialog(self):  # noqa: ANN201 - BulkBonusDialog
        from app.ui.dialogs.bulk_bonus_dialog import BulkBonusDialog

        return BulkBonusDialog(self.service, self, today=self.today)

    def open_bulk(self) -> None:
        if self.mode != "view" or not self.can("bulk"):
            return
        try:
            dialog = self.make_bulk_dialog()
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "صرف مكافأة جماعي", exc)
            return
        self.bulk_dialog = dialog
        if dialog.exec() and dialog.created_ids:
            self.after_bulk(dialog.created_ids)

    def after_bulk(self, ids: list[int]) -> None:
        self.show_all()
        if ids:
            self.load(ids[-1])
            self.table.blockSignals(True)
            self.table.select_id(ids[-1])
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
        """كلّ الحركات بفلتر القائمة الحالي (الموظف / التاريخ) — لا المعروض فقط — بكلّ الحقول."""
        try:
            employee_id, on_date = self.list_filters()
            rows = self.service.export_rows(employee_id, on_date)
            export_rows_to_excel(path, self.TITLE, EXPORT_COLUMNS, rows, export_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} قيدًا.")
        return True

    # ---- الطباعة: «إشعار مكافأة» بقالب طباعة أحمد نور ------------------------------------
    def print_choices(self) -> PrintChoices:
        return PrintChoices(self.PRINT_ID, SESSION.username, PRINT_SECTIONS)

    def print_document(self, choices: PrintChoices | None = None) -> InvoicePrint:
        choices = choices or self.print_choices()
        show = choices.shown
        r = self.current_record or {}
        cards = [("الموظف", r.get("employee_name")), ("الكود", str(r.get("employee_id") or ""))]
        for key, label, value in (("department", "القسم", r.get("department_name")),
                                  ("profession", "المهنة", r.get("profession_name")),
                                  ("month", "الشهر", r.get("month_year"))):
            if show(key):
                cards.append((label, "" if value is None else str(value)))
        columns = [PrintCol("entry_no", "رقم القيد", "center"), PrintCol("date", "التاريخ", "center"),
                   PrintCol("amount", "قيمة المكافأة", "center")]
        rows = [{"entry_no": str(r.get("entry_no") or ""), "date": fmt_date(r.get("entry_date")),
                 "amount": fmt_money(r.get("amount"))}] if r else []
        total = float(r.get("amount") or 0)
        return InvoicePrint(
            title="إشعار مكافأة", footer_title=f"إشعار مكافأة رقم {r.get('entry_no') or ''}",
            number=str(r.get("entry_no") or ""), date=fmt_date(r.get("entry_date")),
            cards=cards, columns=columns, rows=rows, total_label="قيمة المكافأة", total=fmt_money(total),
            words=amount_in_words(round(total, 2), CURRENCY, SUB_CURRENCY) if show("words") else None,
            notes=(r.get("notes") or None) if show("notes") else None,
            printed_by=SESSION.username or "")

    def print_html(self, choices: PrintChoices | None = None) -> str:
        return build_invoice_html(self.print_document(choices))

    def print_bonus(self) -> None:
        if self.current_id is None or not self.can("print"):
            return
        choices = self.print_choices()
        name = (self.current_record or {}).get("employee_name", "")
        dialog = PrintChoiceDialog(choices, subtitle=f"مكافأة الموظف «{name}» — اختر البيانات ثم اضغط «معاينة»",
                                   parent=self)
        self.print_dialog = dialog
        html_print.warm_up()
        if dialog.exec() and dialog.action:
            self.run_print(dialog.action, choices)

    def run_print(self, action: str, choices: PrintChoices | None = None) -> None:
        r = self.current_record or {}
        title = f"إشعار مكافأة {r.get('employee_name') or ''}"
        try:
            page = self.print_html(choices)
            if action == PREVIEW:
                html_print.preview_pdf(title, page)
            elif action == PDF:
                html_print.save_pdf_dialog(self, title, page, f"{html_print.safe_name(title)}.pdf")
            else:
                html_print.print_dialog(self, title, page)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "طباعة", exc)


__all__ = ["BonusesScreen", "EXPORT_COLUMNS", "LIST_COLUMNS", "PRINT_SECTIONS", "words_of"]
