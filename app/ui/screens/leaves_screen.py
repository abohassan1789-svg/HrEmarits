"""شاشة «الأجازات» — النموذج 1 من معرض الأجازات = تصميم «الغيابات» (قرار المستخدم 2026-12-11، القرار 25).

```
┌ ترويسة خضراء: 🏖 الأجازات ·································································· المستخدم · التاريخ ┐
│ [جديد][تعديل][حفظ][إلغاء][حذف][تحديث][بحث F1][طباعة طلب الأجازة][تصدير إكسل][📎][خروج]  ⏮ ▶ 1 من 100 ◀ ⏭ (عرض) │
│ [① الموظفون الذين لهم أجازات] [② أيام أجازات الموظف المختار] [③ إجمالي أيام الأجازات] [④ رصيد الموظف حتى اليوم] │
├ بيانات الأجازة ──────────────────────────────┬ البحث والتسجيل ───────────────────────────────────────────┤
│ رقم القيد · التاريخ                          │ [الموظف 🔍 ✖] [التاريخ] [عرض الكلّ]                         │
│ الموظف [الكود] [الاسم] 🔍 ✖                  │ آخر 100 حركة (الأحدث أوّلًا) / حركات الموظف …               │
│ القسم · المهنة / تاريخ التعيين · الأجر اليومي │ رقم · التاريخ · اسم الموظف · نوع الأجازة · من · الأيام       │
│ نوع الأجازة · ● راتب مقدم ○ بدون راتب مقدم   │                                                             │
│ البداية · النهاية / عدد الأيام · المباشرة     │                                                             │
│ تليفون الأجازة · ☐ التذكرة / ملاحظات          │ المعروض 100 من 101                       [عرض المزيد (+20)] │
│ رصيد الأجازات: الأشهر × 2.5 + الإضافي − المستهلك = السابق ← − الأيام = حتى تاريخه                         │
└────────────────────────────────────────────┴─────────────────────────────────────────────────────────────┘
```

* شاشة الأكسس ``FAGAZANOTPaid`` «طلب أجازة»: نوع الأجازة يحدّد «راتب مقدم / بدون راتب مقدم»، وعدد الأيام = (النهاية −
  البداية) + 1، والتذكرة تشيك بوكس ونصّها «تم / لم يتم الحصول على تذكرة»، والرصيد السابق والرصيد حتى تاريخه
  (``LeaveService``) — يُعرضان كمعادلة ويُحفظان مع القيد.
* كلّ الباقي كالغيابات: آخر 100 حركة + «عرض المزيد» 20، واختيار الموظف يفلتر، والبطاقات الأربع، وتنبيه الأجازة
  المتداخلة، والمرفقات، والتصدير، والبحث F1؛ والطباعة **«طلب أجازة»** (تقرير الأكسس kash7). لا «أجازة جماعية».
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget)

from app.security.session import SESSION
from app.services.employee_lookup import EMPLOYEE_COLUMNS, employee_source
from app.services.absence_service import same_month
from app.services.leave_service import (FIRST_PAGE, MORE_STEP, TICKET_NO, TICKET_YES, Balance, LeaveService, Totals,
                                        days_text, leave_days, salary_flags)
from app.ui.common import html_print, messages
from app.ui.common.base_screen import RIGHT, BaseScreen, align_form_right, export_rows_to_excel
from app.ui.common.data_table import DataTable
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.leave_print import LeaveRequestPrint, build_leave_request_html
from app.ui.common.lookup_field import LookupField
from app.ui.common.print_choices import PDF, PREVIEW, ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices
from app.ui.common.theme import (BG_READONLY, GREEN, GREEN_DARK, RED, TEXT_MUTED, WARNING_BG, WARNING_TEXT)
from app.ui.screens.absences_screen import TotalCard, fmt_date, fmt_days, fmt_money

LIST_COLUMNS = [("entry_no", "رقم"), ("entry_date", "التاريخ"), ("employee_name", "اسم الموظف"),
                ("leave_type_name", "نوع الأجازة"), ("start_date", "من"), ("end_date", "إلى"), ("days", "الأيام")]
EXPORT_COLUMNS = [("entry_no", "رقم القيد"), ("entry_date", "التاريخ"), ("employee_id", "الكود"),
                  ("employee_name", "اسم الموظف"), ("department_name", "القسم"), ("profession_name", "المهنة"),
                  ("leave_type_name", "نوع الأجازة"), ("salary_advance", "راتب مقدم"), ("start_date", "بداية الأجازة"),
                  ("end_date", "نهاية الأجازة"), ("days", "عدد الأيام"), ("return_date", "تاريخ مباشرة العمل"),
                  ("phone_during_leave", "تليفون أثناء الأجازة"), ("ticket_status", "التذكرة"),
                  ("hire_date", "تاريخ التعيين"), ("daily_wage", "الأجر اليومي"), ("deduction_amount", "قيمة الأجازة"),
                  ("overtime_balance_days", "إضافي للرصيد"), ("balance_before", "رصيد الأجازات السابق"),
                  ("balance_after", "رصيد الأجازات حتى تاريخه"), ("month_year", "الشهر"), ("notes", "ملاحظات")]
MONEY_KEYS = {"daily_wage", "deduction_amount"}
DAY_KEYS = {"days", "overtime_balance_days", "balance_before", "balance_after"}
PRINT_PARTS = (ChoiceItem("manager", "يعبأ من قبل الرئيس المباشر"),
               ChoiceItem("hr", "يعبأ من قبل إدارة الموارد البشرية"),
               ChoiceItem("approve", "اعتماد السيد المدير العام"))
PRINT_SECTIONS = (ChoiceSection("parts", "أقسام الطلب", "📋", PRINT_PARTS),)


def list_cell(key: str, value: Any, _row: dict) -> str:
    if key in MONEY_KEYS:
        return fmt_money(value)
    if key in DAY_KEYS:
        return fmt_days(value)
    if isinstance(value, bool):
        return "نعم" if value else "لا"
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else str(value)


def export_cell(key: str, value: Any, _row: dict) -> Any:
    if key in MONEY_KEYS or key in DAY_KEYS:
        return None if value is None else round(float(value), 2)
    if isinstance(value, bool):
        return "نعم" if value else "لا"
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else value


def balance_html(b: Balance | None) -> str:
    """معادلة الرصيد: الأشهر × 2.5 + الإضافي − المستهلك = السابق ← − أيام الأجازة = حتى تاريخه."""
    if b is None:
        return ""
    grey = "<span style='color:#9CA3AF'>{}</span>"
    months = "—" if b.months is None else f"{b.months}"
    days = "—" if b.days is None else fmt_days(b.days)
    cut = (f"− أيام الأجازة <b>{days}</b>" if b.deducted else "<span style='color:#6B7280'>لا تُخصم من الرصيد</span>")
    return (f"<b style='color:#1D4ED8'>⚖ رصيد الأجازات:</b> {months} شهرًا × 2.5 = <b>{fmt_days(b.earned)}</b> "
            f"{grey.format('+')} إضافي للرصيد <b>{fmt_days(b.overtime)}</b> {grey.format('−')} المستهلك "
            f"<b style='color:#B91C1C'>{fmt_days(b.used)}</b> {grey.format('=')} السابق "
            f"<span style='background:#EFF6FF; color:#1D4ED8; font-weight:900'>&nbsp;{fmt_days(b.before)}&nbsp;</span>"
            f"<br>{grey.format('←')} {cut} {grey.format('=')} الرصيد حتى تاريخه "
            f"<span style='background:#ECFDF3; color:#087443; font-size:16px; font-weight:900'>&nbsp;"
            f"{fmt_days(b.after)}&nbsp;</span>")


def stored_balance(record: dict) -> Balance:
    """الرصيد كما حُفظ مع القيد (الأشهر من تاريخ التعيين المحفوظ حتى تاريخ القيد)."""
    hire, on_date = record.get("hire_date"), record.get("entry_date")
    months = None
    if hire is not None and on_date is not None:
        months = (on_date.year - hire.year) * 12 + (on_date.month - hire.month)
    earned = (months or 0) * 2.5
    before = float(record.get("balance_before") or 0)
    overtime = float(record.get("overtime_balance_days") or 0)
    after = float(record.get("balance_after") or 0)
    days = record.get("days")
    deducted = not (record.get("type_is_not_deducted") and not record.get("type_is_deducted"))   # كالأكسس
    return Balance(months, earned, overtime, earned + overtime - before, before,
                   None if days is None else float(days), deducted, after)


class LeavesScreen(BaseScreen):
    MODULE = "trx"
    TARGET = "leaves"
    ATTACH_ENTITY = "hr.leaves"
    TITLE = "الأجازات"
    ICON = "🏖"
    FORM_TITLE = "بيانات الأجازة"
    COLUMNS = LIST_COLUMNS
    EXIT_LAST = True
    PRINT_ID = "leave_request"

    def __init__(self, service: LeaveService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        self.service = service or LeaveService()
        self.today = today or dt.date.today()
        self.list_limit = FIRST_PAGE
        self.list_total = 0
        self.form_employee: dict | None = None      # الموظف في القيد (للأجر وتاريخ التعيين)
        self.types: list[dict] = []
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
        content.addWidget(form_box, 50)               # من اليمين: الأوّل = اليمين
        content.addWidget(list_box, 50)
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
        self.lookup_button.setToolTip("نافذة البحث عن أجازة (F1): برقم القيد أو اسم الموظف أو الكود أو النوع أو التاريخ")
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
        for button in (self.new_button, self.edit_button, self.save_button, self.cancel_button, self.delete_button,
                       self.refresh_button, self.lookup_button, self.print_button, self.export_button,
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
        self.print_button = self._button("طباعة طلب الأجازة", "print", self.print_request)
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
        self.card_employees = TotalCard("👥", "① الموظفون الذين لهم أجازات", "all")
        self.card_my_days = TotalCard("📅", "② أيام أجازات الموظف المختار", "me")
        self.card_days = TotalCard("🏖", "③ إجمالي أيام الأجازات — كلّ الموظفين", "all")
        self.card_balance = TotalCard("⚖", "④ رصيد الموظف المختار حتى اليوم", "balance")
        for card in (self.card_employees, self.card_my_days, self.card_days, self.card_balance):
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
        grid.setVerticalSpacing(8)
        self.entry_no = QLineEdit()
        self.entry_no.setValidator(QIntValidator(1, 2_147_483_647, self))
        self.entry_date = NullableDateEdit()
        self.entry_date.dateChanged.connect(self._live_checks)
        self.entry_date.dateChanged.connect(self._on_entry_date_changed)
        self.employee = self._employee_field()
        self.employee.changed.connect(self._on_form_employee)
        self.department = self._readonly(QLineEdit())
        self.profession = self._readonly(QLineEdit())
        self.hire_date = self._readonly(QLineEdit())
        self.daily_wage = self._readonly(QLineEdit())
        self.leave_type = QComboBox()
        self.leave_type.setToolTip("نوع الأجازة يحدّد «راتب مقدم / بدون راتب مقدم» كالأكسس")
        self.leave_type.currentIndexChanged.connect(self._on_type_changed)
        self.salary_advance = QRadioButton("راتب مقدم")
        self.no_salary_advance = QRadioButton("بدون راتب مقدم")
        salary = QWidget()
        salary_row = QHBoxLayout(salary)
        salary_row.setContentsMargins(0, 0, 0, 0)
        salary_row.setSpacing(14)
        for radio in (self.salary_advance, self.no_salary_advance):
            radio.setAttribute(Qt.WA_TransparentForMouseEvents)      # يتحدّد من نوع الأجازة (كالأكسس)
            radio.setFocusPolicy(Qt.NoFocus)
            radio.setToolTip("يتحدّد من نوع الأجازة («تخصم من الراتب» في أنواع الأجازات)")
            salary_row.addWidget(radio)
        salary_row.addStretch(1)
        self.start_date = NullableDateEdit()
        self.start_date.dateChanged.connect(self._live_checks)
        self.end_date = NullableDateEdit()
        self.end_date.dateChanged.connect(self._live_checks)
        self.days = self._readonly(QLineEdit())
        self.return_date = NullableDateEdit()
        self.return_date.setToolTip("تاريخ مباشرة العمل بعد الأجازة (اختياري)")
        self.phone = QLineEdit()
        self.phone.setMaxLength(25)
        self.ticket = QCheckBox(TICKET_NO)
        self.ticket.toggled.connect(lambda on: self.ticket.setText(TICKET_YES if on else TICKET_NO))
        self.notes = QLineEdit()
        self.notes.setMaxLength(100)
        rows = [
            [("رقم القيد", self.entry_no, 1, True), ("التاريخ", self.entry_date, 1, True)],
            [("الموظف", self.employee, 3, True)],
            [("القسم", self.department), ("المهنة", self.profession)],
            [("تاريخ التعيين", self.hire_date), ("الأجر اليومي", self.daily_wage)],
            [("نوع الأجازة", self.leave_type, 1, True), ("الراتب", salary)],
            [("بداية الأجازة", self.start_date, 1, True), ("نهاية الأجازة", self.end_date, 1, True)],
            [("عدد الأيام", self.days), ("تاريخ المباشرة", self.return_date)],
            [("تليفون الأجازة", self.phone), ("التذكرة", self.ticket)],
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
        self.balance_label = QLabel("")
        self.balance_label.setTextFormat(Qt.RichText)
        self.balance_label.setAlignment(RIGHT)
        self.balance_label.setWordWrap(True)
        self.balance_label.setStyleSheet("font-size:13px; background:#F8FBFF; border:1px solid #BFDBFE; "
                                         "border-radius:8px; padding:6px 10px;")
        grid.addWidget(self.balance_label, len(rows), 0, 1, 4)
        self.amount_label = QLabel("")
        self.amount_label.setTextFormat(Qt.RichText)
        self.amount_label.setAlignment(RIGHT)
        self.amount_label.setStyleSheet("font-size:13px;")
        grid.addWidget(self.amount_label, len(rows) + 1, 0, 1, 4)
        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setAlignment(RIGHT)
        self.warning.setStyleSheet(f"color:{WARNING_TEXT}; background:{WARNING_BG}; border-radius:5px; "
                                   "padding:4px 8px; font-weight:800;")
        self.warning.setVisible(False)
        grid.addWidget(self.warning, len(rows) + 2, 0, 1, 4)
        grid.setRowStretch(len(rows) + 3, 1)
        self.load_types()

    def load_types(self) -> None:
        """أنواع الأجازات من شاشة الإعدادات (رقمها في بيانات العنصر)."""
        current = self.leave_type.currentData()
        try:
            self.types = self.service.leave_types()
        except Exception:  # noqa: BLE001 - القائمة للعرض
            self.types = []
        self._filling = True
        try:
            self.leave_type.clear()
            for row in self.types:
                self.leave_type.addItem(row["name"], row["id"])
            self.leave_type.setCurrentIndex(self.leave_type.findData(current) if current is not None else -1)
        finally:
            self._filling = False

    def _type_row(self, type_id: Any) -> dict | None:
        return next((t for t in self.types if t["id"] == type_id), None)

    def _build_list_box(self) -> QGroupBox:
        box = QGroupBox(f"🗂 {self.LIST_TITLE}")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 18, 10, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()                     # للشاشة الأساسية (البحث هنا بالموظف والتاريخ)
        self.search.hide()
        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.filter_employee = self._employee_field("🔍 اختر موظفًا لعرض أجازاته فقط…")
        self.filter_employee.changed.connect(self._on_filter_changed)
        self.filter_date = NullableDateEdit()
        self.filter_date.setToolTip("أجازات مسجَّلة بتاريخ معيّن فقط (فارغ = كلّ التواريخ)")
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
            info = f"👤 أجازات الموظف: {record.get('full_name') or employee_id}"
        else:
            info = f"🕘 آخر {self.list_limit} حركة (الأحدث أوّلًا)"
        if on_date is not None:
            info += f" · بتاريخ {on_date:%d/%m/%Y}"
        self.list_info.setText(info)
        self.list_info.setStyleSheet(
            "color:#1D4ED8; background:#EFF6FF; border:1px solid #BFDBFE;" if employee_id is not None else
            "color:#087443; background:#ECFDF3; border:1px solid #B7E4C7;")
        self.list_info.setStyleSheet(self.list_info.styleSheet() + " border-radius:11px; padding:3px 12px; "
                                                                   "font-weight:900;")
        self._update_navigation()
        self.update_cards()

    def refresh_screen(self) -> None:
        self.load_types()                              # «تحديث» يجلب أنواع الأجازات الجديدة أيضًا
        super().refresh_screen()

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
            t = self.service.totals(employee_id, self.today)
        except Exception:  # noqa: BLE001 - البطاقات للعرض فقط
            t = Totals()
        self.totals = t
        self.card_employees.set(f"{t.employees} موظفًا" if t.employees != 1 else "موظف واحد",
                                f"من {t.entries} أجازة · كلّ موظف مرّة واحدة")
        self.card_days.set(days_text(t.days) if t.days else "0",
                           f"{t.entries} أجازة · منها راتب مقدم {fmt_days(t.paid_days)} يومًا")
        if employee_id is None:
            self.card_my_days.set("—", "اختر موظفًا (🔍)")
            self.card_balance.set("—", "اختر موظفًا (🔍)")
        else:
            self.card_my_days.set(days_text(t.emp_days) if t.emp_days else "0",
                                  f"{name} · {t.emp_entries} أجازات · راتب مقدم {fmt_days(t.emp_paid_days)}")
            if t.emp_balance is None:
                self.card_balance.set("—", "لا تاريخ تعيين في ملف الموظف")
            else:
                self.card_balance.set(f"{fmt_days(t.emp_balance)} يومًا",
                                      f"{t.emp_months} شهرًا × 2.5 + إضافي {fmt_days(t.emp_overtime)} − مستهلك "
                                      f"{fmt_days(t.emp_paid_days)}")

    # ---- النموذج --------------------------------------------------------------
    def editable_widgets(self) -> list[QWidget]:
        return [self.entry_no, self.entry_date, self.employee, self.leave_type, self.start_date, self.end_date,
                self.return_date, self.phone, self.ticket, self.notes]

    def fetch_record(self, record_id: Any) -> dict | None:
        return self.service.get(int(record_id))

    @staticmethod
    def _employee_row(record: dict) -> dict:
        return {"id": record.get("employee_id"), "full_name": record.get("employee_name"),
                "employee_no": record.get("employee_no"), "department_name": record.get("department_name"),
                "profession_name": record.get("profession_name"), "daily_wage": record.get("employee_daily_wage"),
                "hire_date": record.get("employee_hire_date")}

    def _set_salary(self, paid: bool, unpaid: bool) -> None:
        for radio, on in ((self.salary_advance, paid), (self.no_salary_advance, unpaid)):
            radio.setAutoExclusive(False)
            radio.setChecked(on)
            radio.setAutoExclusive(True)

    def fill_form(self, record: dict) -> None:
        self._filling = True
        try:
            self.entry_no.setText(str(record.get("entry_no") or ""))
            self.entry_date.set_value(record.get("entry_date"))
            self.employee.set_value(record.get("employee_id"), self._employee_row(record))
            self.form_employee = self._employee_row(record)
            self.department.setText(record.get("department_name") or "")
            self.profession.setText(record.get("profession_name") or "")
            self.hire_date.setText(fmt_date(record.get("hire_date")))
            self.daily_wage.setText(fmt_money(record.get("daily_wage")))
            if record.get("leave_type_id") is not None and self.leave_type.findData(record["leave_type_id"]) < 0:
                self.load_types()
            self.leave_type.setCurrentIndex(self.leave_type.findData(record.get("leave_type_id"))
                                            if record.get("leave_type_id") is not None else -1)
            self._set_salary(bool(record.get("salary_advance")), bool(record.get("no_salary_advance")))
            self.start_date.set_value(record.get("start_date"))
            self.end_date.set_value(record.get("end_date"))
            self.days.setText(fmt_days(record.get("days")))
            self.return_date.set_value(record.get("return_date"))
            self.phone.setText(record.get("phone_during_leave") or "")
            self.ticket.setChecked(bool(record.get("ticket_obtained")))
            self.ticket.setText(record.get("ticket_status") or (TICKET_YES if record.get("ticket_obtained")
                                                                else TICKET_NO))
            self.notes.setText(record.get("notes") or "")
        finally:
            self._filling = False
        self._set_warning("")
        self._show_balance(stored_balance(record))
        self._show_amount(record.get("days"), record.get("daily_wage"))
        self.update_cards()

    def clear_form(self) -> None:
        self._filling = True
        try:
            for field in (self.entry_no, self.department, self.profession, self.hire_date, self.daily_wage, self.days,
                          self.phone, self.notes):
                field.clear()
            self.leave_type.setCurrentIndex(-1)
            self._set_salary(False, False)
            for date in (self.entry_date, self.start_date, self.end_date, self.return_date):
                date.set_value(None)
            self.ticket.setChecked(False)
            self.ticket.setText(TICKET_NO)
            self.employee.set_value(None)
            self.form_employee = None
        finally:
            self._filling = False
        self._set_warning("")
        self._show_balance(None)
        self._show_amount(None, None)

    def collect(self) -> dict:
        return {"entry_no": self.entry_no.text().strip() or None, "entry_date": self.entry_date.value(),
                "employee_id": self.employee.value(), "leave_type_id": self.leave_type.currentData(),
                "start_date": self.start_date.value(), "end_date": self.end_date.value(),
                "return_date": self.return_date.value(), "phone_during_leave": self.phone.text(),
                "ticket_obtained": self.ticket.isChecked(), "notes": self.notes.text()}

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
        self.load_types()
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
        self.lookup_button.setEnabled(idle and self.can("view"))
        self.print_button.setEnabled(idle and has_record and self.can("print"))
        if hasattr(self, "more_button"):
            self.more_button.setEnabled(idle and len(self.table.rows) < self.list_total)
            for widget in (self.filter_employee, self.filter_date, self.show_all_button):
                widget.setEnabled(idle)
        self._update_navigation()

    def attachment_caption(self) -> str:
        r = self.current_record or {}
        return (f"أجازة قيد {r.get('entry_no', '')} · {r.get('employee_name') or ''} · "
                f"{fmt_date(r.get('start_date'))} — {fmt_date(r.get('end_date'))}")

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

    # ---- الموظف والنوع والفترة: الأجر والرصيد والفلتر التلقائي ---------------------------
    def _on_form_employee(self, employee_id: Any) -> None:
        if self._filling or self.mode not in ("new", "edit"):
            return
        row = None
        if employee_id is not None:
            try:
                row = self.service.employee(int(employee_id), self.entry_date.value())
            except Exception as exc:  # noqa: BLE001
                messages.show_error(self, "تعذّر تحميل الموظف", exc)
        self.form_employee = row
        self.department.setText((row or {}).get("department_name") or "")
        self.profession.setText((row or {}).get("profession_name") or "")
        record = self.current_record or {}
        if self.mode == "edit" and record.get("employee_id") == employee_id:
            self.hire_date.setText(fmt_date(record.get("hire_date")))        # كما سُجِّل مع القيد
        else:
            self.hire_date.setText(fmt_date((row or {}).get("hire_date")))
        self._show_wage()
        if employee_id is not None:                      # اختيار الموظف يفلتر القائمة عليه تلقائيًّا
            self.set_filter_employee(int(employee_id), self.employee.record())
        else:
            self.update_cards()
        self._live_checks()

    def _on_type_changed(self, *_args) -> None:
        if self._filling or self.mode not in ("new", "edit"):
            return
        self._set_salary(*salary_flags(self._type_row(self.leave_type.currentData())))
        self._live_checks()

    def _keeps_recorded_wage(self) -> bool:
        record = self.current_record or {}
        return (self.mode == "edit" and record.get("employee_id") == self.employee.value()
                and same_month(record.get("entry_date"), self.entry_date.value()))

    def _show_wage(self) -> None:
        """الأجر اليومي: في التعديل بالموظف وشهر القيد نفسيهما ← كما سُجِّل؛ وإلا من راتب شهر القيد (سجلّ الراتب)."""
        record = self.current_record or {}
        row = self.form_employee
        if self._keeps_recorded_wage():
            self.daily_wage.setText(fmt_money(record.get("daily_wage")))
        else:
            self.daily_wage.setText(fmt_money(row.get("daily_wage")) if row else "")
        self._live_checks()

    def _on_entry_date_changed(self, *_args) -> None:
        if self._filling or self.mode not in ("new", "edit") or self.employee.value() is None:
            return
        try:
            self.form_employee = self.service.employee(int(self.employee.value()), self.entry_date.value())
        except Exception:  # noqa: BLE001 - العرض فقط؛ الحفظ يحسب الأجر في القاعدة
            return
        self._show_wage()

    def _current_hire_and_wage(self) -> tuple[dt.date | None, Any]:
        record = self.current_record or {}
        row = self.form_employee or {}
        hire = (record.get("hire_date") if self.mode == "edit" and record.get("employee_id") == self.employee.value()
                else row.get("hire_date"))
        return hire, (record.get("daily_wage") if self._keeps_recorded_wage() else row.get("daily_wage"))

    def _preview_balance(self) -> Balance | None:
        """الرصيد كما سيُحفظ: في التعديل دون تغيير ما يُبنى عليه ← المحفوظ؛ وإلا يُحسب من جديد."""
        employee_id = self.employee.value()
        if employee_id is None:
            return None
        record = self.current_record or {}
        keys = {"employee_id": employee_id, "entry_date": self.entry_date.value(),
                "leave_type_id": self.leave_type.currentData(), "start_date": self.start_date.value(),
                "end_date": self.end_date.value()}
        if self.mode == "edit" and all(record.get(k) == v for k, v in keys.items()):
            return stored_balance(record)
        hire, _wage = self._current_hire_and_wage()
        try:
            return self.service.preview_balance(employee_id, keys["entry_date"], keys["leave_type_id"],
                                                keys["start_date"], keys["end_date"],
                                                self.current_id if self.mode == "edit" else None, hire)
        except Exception:  # noqa: BLE001 - للعرض فقط
            return None

    def _show_balance(self, balance: Balance | None) -> None:
        self.balance_label.setText(balance_html(balance))
        self.balance_label.setVisible(balance is not None)

    def _show_amount(self, days: Any, wage: Any) -> None:
        if days is None or wage is None:
            self.amount_label.setText("")
            return
        value = float(days) * float(wage)
        self.amount_label.setText(
            f"قيمة الأجازة = عدد الأيام <b>{fmt_days(days)}</b> <span style='color:#9CA3AF'>×</span> الأجر اليومي "
            f"<b>{fmt_money(wage)}</b> <span style='color:#9CA3AF'>=</span> "
            f"<span style='background:#EFF6FF; color:#1D4ED8; font-weight:900'>&nbsp;{fmt_money(value)}&nbsp;</span>")

    def _live_checks(self, *_args) -> None:
        """الأيام والرصيد والقيمة أثناء الكتابة؛ وتنبيهات (لا تمنع الحفظ): أجازة متداخلة، والنهاية قبل البداية."""
        if self._filling or self.mode not in ("new", "edit"):
            return
        start, end = self.start_date.value(), self.end_date.value()
        days = leave_days(start, end) if start and end and end >= start else None
        self.days.setText(fmt_days(days) if days is not None else "")
        self._show_balance(self._preview_balance())
        _hire, wage = self._current_hire_and_wage()
        self._show_amount(days, wage)
        notes = []
        if start and end and end < start:
            notes.append("نهاية الأجازة قبل بدايتها")
        employee_id = self.employee.value()
        if employee_id is not None and start and end and end >= start:
            try:
                others = self.service.overlapping(int(employee_id), start, end,
                                                  self.current_id if self.mode == "edit" else None)
            except Exception:  # noqa: BLE001
                others = []
            for other in others[:3]:
                notes.append(f"للموظف أجازة متداخلة (قيد {other['entry_no']}: {fmt_date(other['start_date'])} — "
                             f"{fmt_date(other['end_date'])}) — تأكّد أنّها ليست تكرارًا")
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
                   ("employee_name", "اسم الموظف"), ("leave_type_name", "نوع الأجازة"), ("start_date", "من"),
                   ("end_date", "إلى"), ("days", "الأيام")]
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

    # ---- التصدير -------------------------------------------------------------------
    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{self.TITLE}.xlsx", "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """كلّ الأجازات بفلتر القائمة الحالي (الموظف / التاريخ) — لا المعروض فقط — بكلّ الحقول."""
        try:
            employee_id, on_date = self.list_filters()
            rows = self.service.export_rows(employee_id, on_date)
            export_rows_to_excel(path, self.TITLE, EXPORT_COLUMNS, rows, export_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} أجازة.")
        return True

    # ---- الطباعة: «طلب أجازة» (تقرير الأكسس kash7) ---------------------------------------
    def print_choices(self) -> PrintChoices:
        return PrintChoices(self.PRINT_ID, SESSION.username, PRINT_SECTIONS)

    def print_document(self, choices: PrintChoices | None = None) -> LeaveRequestPrint:
        choices = choices or self.print_choices()
        r = self.current_record or {}
        previous = self.service.previous_leave(r) if r.get("employee_id") is not None else None
        cards = [("الاسم", r.get("employee_name") or ""), ("رقم الهوية", r.get("id_number") or ""),
                 ("التاريخ", fmt_date(r.get("entry_date"))), ("الكود", str(r.get("employee_id") or "")),
                 ("الجنسية", r.get("nationality_name") or ""), ("القسم", r.get("department_name") or ""),
                 ("الوظيفة", r.get("profession_name") or ""), ("نوع الأجازة", r.get("leave_type_name") or ""),
                 ("تاريخ بداية الأجازة", fmt_date(r.get("start_date"))),
                 ("تاريخ نهاية الأجازة", fmt_date(r.get("end_date"))),
                 ("عدد أيام الأجازة", fmt_days(r.get("days"))), ("رقم الجوال", r.get("phone_during_leave") or "")]
        return LeaveRequestPrint(
            number=str(r.get("entry_no") or ""), date=fmt_date(r.get("entry_date")), employee_cards=cards,
            notes=r.get("notes"), hire_date=fmt_date(r.get("hire_date")), balance=fmt_days(r.get("balance_after")),
            last_leave=fmt_date((previous or {}).get("start_date")), granted_days=fmt_days(r.get("days")),
            actual_start=fmt_date(r.get("start_date")), show_manager=choices.shown("manager"),
            show_hr=choices.shown("hr"), show_approve=choices.shown("approve"), printed_by=SESSION.username or "")

    def print_html(self, choices: PrintChoices | None = None) -> str:
        return build_leave_request_html(self.print_document(choices))

    def print_request(self) -> None:
        if self.current_id is None or not self.can("print"):
            return
        choices = self.print_choices()
        name = (self.current_record or {}).get("employee_name", "")
        dialog = PrintChoiceDialog(choices, subtitle=f"طلب أجازة الموظف «{name}» — اختر الأقسام ثم اضغط «معاينة»",
                                   parent=self)
        self.print_dialog = dialog
        html_print.warm_up()
        if dialog.exec() and dialog.action:
            self.run_print(dialog.action, choices)

    def run_print(self, action: str, choices: PrintChoices | None = None) -> None:
        r = self.current_record or {}
        title = f"طلب أجازة {r.get('employee_name') or ''}"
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


__all__ = ["LeavesScreen", "EXPORT_COLUMNS", "LIST_COLUMNS", "PRINT_SECTIONS", "balance_html", "stored_balance"]
