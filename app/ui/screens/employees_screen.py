"""شاشة «ملف الموظفين» — النموذج 1 الذي اختاره المستخدم (2026-12-11) **دون قائمة «البحث والتسجيل»**.

```
┌ ترويسة خضراء: 🪪 ملف الموظفين ································· المستخدم · التاريخ ┐
│ [جديد][تعديل][حفظ][إلغاء][حذف][تحديث][بحث F1][طباعة][تصدير إكسل][📎 المرفقات][خروج]  ⏮ ◀ 1 من 41 ▶ ⏭ (عرض) │
├ بيانات الموظف ─────────────────────────────────┬ الراتب والبدلات ───────────────────────┤
│ [صورة] الكود · المسلسل · الرقم الوظيفي           │ الأساسي · السكن · المواصلات             │
│        اسم الموظف* · الجوال                       │ أخرى · ساعات العمل · إجمالي الراتب       │
│        القسم · المهنة · الجنسية                   │ [إجمالي الراتب][الأجر اليومي]            │
│        نوع التعيين · الحالة · تاريخ التعيين        │ [أجر الساعة][رصيد الأجازات حتى اليوم]   │
│        ملاحظات                                    │                                         │
├ [📂 الوثائق والعقد] [📜 سجلّ الراتب (N)] ─────────────────────────────────────────────────┤
│ الوثيقة · الرقم · البداية · النهاية · الحالة (سارية / باقٍ N يومًا / منتهية)                 │
│ — أو — يسري من · الراتب الأساسي · الفرق · الحالة (سابق / ساري / قادم) · ملاحظة  [🗑 حذف]     │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

* **تاريخ سريان الراتب الأساسي (النموذج 5 من معرض ``design_review/salary_history``، قرار المستخدم 27):** خانة «تاريخ
  سريان الراتب» بجانب الأساسي، وعند «حفظ» وقد تغيّر الأساسي تسأل الرسالة «هل تريد تطبيق الزيادة في الشهر الحالي أم
  الشهر القادم؟»؛ وبطاقتا «الراتب الأساسي الساري (من …)» و«القادم (من …)»، وتبويب «سجلّ الراتب» بجانب الوثائق.

* **لا جدول بحث في الشاشة** (تعديل المستخدم على النموذج 1): زرّ «بحث (F1)» أو **F1** يفتح نافذة عريضة بفلاتر
  (الكود · اسم الموظف · القسم · المهنة · الجنسية) — ``EmployeeSearchDialog``.
* التنقّل (الأول · السابق · التالي · الأخير + «1 من N») في شريط الأزرار بترتيب الكود، كشاشة الموردين في أحمد نور؛
  والجدول الخفيّ ``self.table`` من الشاشة الأساسية يحمل أرقام الموظفين بالترتيب ولا يظهر.
* كلّ حقول FEMP1 (القاموس 3-1)؛ والقسم والمهنة والجنسية ونوع التعيين والحالة قوائم من جداول الإعدادات (أوّل 300 +
  «عرض المزيد»)؛ والمسلسل والرقم الوظيفي مقترحان (أكبر رقم + 1) ويمكن كتابتهما.
* الحسابات كالأكسس (إجمالي الراتب · الأجر اليومي · أجر الساعة · رصيد الأجازات)، وصورة الموظف داخل القاعدة،
  والمرفقات، والطباعة بأسلوب طباعة أحمد نور، وتصدير إكسل.
* كلّ شيء عبر ``EmployeeService`` (الصلاحيات، وسجلّ التعديلات، و``row_version``، والمرفقات).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QDoubleValidator, QImage, QIntValidator, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QAbstractItemView,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.security.session import SESSION
from app.services.employee_service import (APPLY_CURRENT, APPLY_NEXT, DOCUMENTS, EXPIRED, LABELS, OK,
                                           SALARY_CURRENT, SALARY_UPCOMING, SOON, EmployeeSearchSource,
                                           EmployeeService, days_text, document_status, documents, leave_balance,
                                           month_start, next_month_start, photo_mime)
from app.ui.common import html_print, messages
from app.ui.common.base_screen import RIGHT, BaseScreen, align_form_right, export_rows_to_excel
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.employee_print import DocumentLine, EmployeePrint, build_employee_html
from app.ui.common.print_choices import PDF, PREVIEW, ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices
from app.ui.common.search_combo import MISSING, SearchCombo
from app.ui.common.theme import (BG_READONLY, BORDER_CARD, GREEN, GREEN_DARK, RED, TEXT, TEXT_MUTED, WARNING_BG,
                                 WARNING_TEXT)

PHOTO_SIZE = (150, 172)
PHOTO_MAX_SIDE = 800                      # الصورة الأكبر تُصغَّر قبل حفظها (أسرع في الفتح)
PHOTO_MAX_BYTES = 600 * 1024
STATUS_COLORS = {OK: ("#087443", "#ECFDF3", "#B7E4C7"), SOON: ("#9A3412", "#FFF7ED", "#FED7AA"),
                 EXPIRED: ("#B91C1C", "#FEF2F2", "#FECACA")}
REFS = ("department_id", "profession_id", "nationality_id", "employment_type_id", "status_id")
MONEY = ("basic_salary", "housing_allowance", "transport_allowance", "other_allowance")
SALARY_STATUS_COLORS = {SALARY_CURRENT: ("#087443", "#E7F6EE"), SALARY_UPCOMING: ("#92400E", "#FFFBEB")}
HISTORY_HEADS = ("يسري من", "الراتب الأساسي", "الفرق", "الحالة", "ملاحظة")
EXPORT_COLUMNS = [
    ("id", "الكود"), ("serial_no", "المسلسل"), ("employee_no", "الرقم الوظيفي"), ("full_name", "اسم الموظف"),
    ("department_name", "القسم"), ("profession_name", "المهنة"), ("nationality_name", "الجنسية"),
    ("employment_type_name", "نوع التعيين"), ("status_name", "حالة الموظف"), ("hire_date", "تاريخ التعيين"),
    ("phone", "الجوال"), ("basic_salary", "الراتب الأساسي"), ("housing_allowance", "بدل السكن"),
    ("transport_allowance", "بدل المواصلات"), ("other_allowance", "أخرى"), ("total_salary", "إجمالي الراتب"),
    ("work_hours", "ساعات العمل"), ("daily_wage", "الأجر اليومي"), ("hourly_wage", "أجر الساعة"),
    ("leave_balance_days", "رصيد الأجازات"),
    *[(c, t) for d in DOCUMENTS for c, t in ((d.number, f"رقم {d.title}"), (d.start, f"بداية {d.title}"),
                                              (d.end, f"نهاية {d.title}")) if c],
    ("notes", "ملاحظات"),
]
MONEY_KEYS = {"basic_salary", "housing_allowance", "transport_allowance", "other_allowance", "total_salary",
              "daily_wage", "hourly_wage", "total_allowances"}

PRINT_FIELDS = (ChoiceItem("photo", "صورة الموظف"), ChoiceItem("serial_no", "المسلسل"),
                ChoiceItem("employee_no", "الرقم الوظيفي"), ChoiceItem("department", "القسم"),
                ChoiceItem("profession", "المهنة"), ChoiceItem("nationality", "الجنسية"),
                ChoiceItem("employment_type", "نوع التعيين"), ChoiceItem("status", "حالة الموظف"),
                ChoiceItem("hire_date", "تاريخ التعيين"), ChoiceItem("phone", "الجوال"), ChoiceItem("notes", "ملاحظات"))
PRINT_SALARY = (ChoiceItem("basic_salary", "الراتب الأساسي"), ChoiceItem("housing_allowance", "بدل السكن"),
                ChoiceItem("transport_allowance", "بدل المواصلات"), ChoiceItem("other_allowance", "أخرى"),
                ChoiceItem("work_hours", "ساعات العمل"), ChoiceItem("daily_wage", "الأجر اليومي"),
                ChoiceItem("hourly_wage", "أجر الساعة"), ChoiceItem("leave_balance", "رصيد الأجازات"),
                ChoiceItem("total_salary", "إجمالي الراتب"))
PRINT_SECTIONS = (ChoiceSection("fields", "بيانات الموظف", "📋", PRINT_FIELDS),
                  ChoiceSection("salary", "الراتب والبدلات", "💵", PRINT_SALARY),
                  ChoiceSection("documents", "الوثائق والعقد", "📂",
                                tuple(ChoiceItem(f"doc_{d.key}", d.title) for d in DOCUMENTS)))


def fmt_money(value: Any) -> str:
    return "" if value is None else f"{float(value):,.2f}"


def fmt_hours(value: Any) -> str:
    return "" if value is None else f"{float(value):g}"


def fmt_date(value: Any) -> str:
    return value.strftime("%d/%m/%Y") if hasattr(value, "strftime") else ""


def parse_number(text: str) -> float | None:
    text = (text or "").replace(",", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def export_cell(key: str, value: Any, row: dict) -> Any:
    if key in MONEY_KEYS:
        return None if value is None else round(float(value), 2)
    if key == "leave_balance_days":
        return None if value is None else round(float(value), 2)
    if hasattr(value, "strftime"):
        return fmt_date(value)
    return "" if value is None else value


class StatCard(QFrame):
    """بطاقة رقم (العنوان فوق، والقيمة كبيرة تحته) — كبطاقات حساب المورد في أحمد نور."""

    def __init__(self, title: str, color: str = TEXT, bg: str = "#FFFFFF", border: str = BORDER_CARD) -> None:
        super().__init__()
        self.setObjectName("statCard")
        self.setStyleSheet(f"QFrame#statCard {{ background:{bg}; border:1px solid {border}; border-radius:10px; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(0)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color:{TEXT_MUTED}; font-size:13px; font-weight:800; background:transparent;")
        self.value = QLabel("—")
        self.value.setStyleSheet(f"color:{color}; font-size:21px; font-weight:900; background:transparent;")
        for label in (self.title, self.value):
            label.setAlignment(RIGHT)
            layout.addWidget(label)

    def set_text(self, text: str) -> None:
        self.value.setText(text)


class SalaryCard(StatCard):
    """بطاقة راتب (النموذج 5): العنوان (من أيّ شهر)، والراتب الأساسي كبيرًا، وتحته الإجمالي والأجر اليومي."""

    def __init__(self, title: str, color: str, bg: str, border: str) -> None:
        super().__init__(title, color, bg, border)
        self.layout().setContentsMargins(12, 4, 12, 4)
        self.value.setStyleSheet(f"color:{color}; font-size:19px; font-weight:900; background:transparent;")
        self.note = QLabel("")
        self.note.setAlignment(RIGHT)
        self.note.setStyleSheet(f"color:{TEXT_MUTED}; font-size:12px; font-weight:700; background:transparent;")
        self.layout().addWidget(self.note)

    def set_title(self, text: str) -> None:
        self.title.setText(text)

    def set_note(self, text: str) -> None:
        self.note.setText(text)


class EmployeesScreen(BaseScreen):
    MODULE = "emp"
    TARGET = "employees"
    ATTACH_ENTITY = "hr.employees"
    TITLE = "ملف الموظفين"
    ICON = "🪪"
    FORM_TITLE = "بيانات الموظف"
    COLUMNS = [("id", "الكود")]              # الجدول الخفيّ للتنقّل
    EXIT_LAST = True
    PRINT_ID = "employee_file"

    def __init__(self, service: EmployeeService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        self.service = service or EmployeeService()
        self.today = today or dt.date.today()
        self.photo_data: bytes | None = None
        self.photo_changed = False
        self.search_delay_ms: int | None = None          # نافذة البحث (None = الافتراضي)
        super().__init__(parent)
        self.setMinimumSize(1180, 700)
        if self.table.rows:                               # كما في الأكسس: تُفتح الشاشة على أوّل موظف
            self._go(0)

    # ---- البناء ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.addWidget(self._build_header())
        root.addWidget(self._build_toolbar())
        top = QHBoxLayout()
        top.setSpacing(10)
        form_box = QGroupBox(f"👤 {self.FORM_TITLE}")
        form_box.setObjectName("formBox")
        self.build_form(form_box)
        salary_box = self._build_salary_box()
        top.addWidget(form_box, 11)                      # من اليمين: الأوّل = اليمين
        top.addWidget(salary_box, 9)
        root.addLayout(top)
        root.addWidget(self._build_bottom_tabs(), 1)
        for box in (form_box, salary_box, self.documents_box):
            align_form_right(box)
        # قائمة الشاشة الأساسية (خانة البحث والجدول) لا تظهر: تحمل أرقام الموظفين بالترتيب للتنقّل فقط.
        self.list_box = self._build_list_box()
        self.list_box.setParent(self)
        self.list_box.hide()

    def _build_header(self) -> QFrame:
        """الترويسة الخضراء كشاشات أحمد نور: الأيقونة والعنوان، والمستخدم والتاريخ."""
        header = QFrame()
        header.setObjectName("screenHeader")
        header.setStyleSheet(
            f"QFrame#screenHeader {{ background:{GREEN}; border-radius:7px; }}"
            "QLabel { color:#FFFFFF; background:transparent; }"
            "QLabel#hdrIcon { background:rgba(255,255,255,0.16); border:1px solid rgba(255,255,255,0.3); "
            "border-radius:8px; font-size:24px; }"
            "QLabel#hdrMeta { background:rgba(255,255,255,0.14); border:1px solid rgba(255,255,255,0.26); "
            "border-radius:7px; padding:7px 14px; font-weight:800; }")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 7, 16, 7)
        layout.setSpacing(14)
        icon = QLabel(self.ICON)
        icon.setObjectName("hdrIcon")
        icon.setFixedSize(48, 48)
        icon.setAlignment(Qt.AlignCenter)
        title = QLabel(self.TITLE)
        title.setStyleSheet("font-size:26px; font-weight:900;")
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
        self.lookup_button.setToolTip("نافذة البحث عن موظف (F1): بالكود أو الاسم أو القسم أو المهنة أو الجنسية")
        # الأسهم بالاتجاه من اليمين: الأول والسابق إلى اليمين، والتالي والأخير إلى اليسار.
        self.first_button = self._nav_button("⏮", "الأول", self.go_first)
        self.prev_button = self._nav_button("▶", "السابق", self.go_prev)
        self.next_button = self._nav_button("◀", "التالي", self.go_next)
        self.last_button = self._nav_button("⏭", "الأخير", self.go_last)
        self.position_label = QLabel("")
        self.position_label.setAlignment(Qt.AlignCenter)
        self.position_label.setMinimumWidth(64)
        self.position_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:900;")
        # ترتيب النموذج 1: جديد، تعديل، حفظ، إلغاء، حذف، تحديث، بحث، طباعة، تصدير، (المرفقات)، خروج ثم التنقّل.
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
        layout.addSpacing(6)
        layout.addWidget(self.mode_badge)
        return bar

    def add_toolbar_buttons(self, layout: QHBoxLayout) -> None:
        self.print_button = self._button("طباعة", "print", self.print_employee)
        self.print_button.setVisible(self.has_action("print"))

    def _nav_button(self, text: str, tip: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setFixedHeight(38)
        button.setToolTip(tip)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background:#FFFFFF; color:{GREEN_DARK}; border:1px solid #BFE6CF; border-radius:6px; "
            "font-weight:900; padding:6px 8px; } QPushButton:hover { background:#ECFDF3; }"
            "QPushButton:disabled { color:#CBD5E1; border-color:#E2E8F0; }")
        button.clicked.connect(slot)
        return button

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

    def _ref_combo(self, column: str) -> SearchCombo:
        combo = SearchCombo(placeholder="")
        combo.set_source(self.service.reference_source(column), text_fn=lambda r: r.get("name") or "")
        return combo

    def build_form(self, box: QGroupBox) -> None:
        outer = QHBoxLayout(box)
        outer.setContentsMargins(12, 16, 12, 8)
        outer.setSpacing(12)
        # الصورة (يمينًا) وزرّاها
        photo_col = QVBoxLayout()
        photo_col.setSpacing(6)
        self.photo_label = QLabel("👤\nلا توجد صورة")
        self.photo_label.setAlignment(Qt.AlignCenter)
        self.photo_label.setFixedSize(*PHOTO_SIZE)
        self.photo_label.setStyleSheet(f"background:#F0FBF4; border:1px dashed #9BD3B0; border-radius:8px; "
                                       f"color:{GREEN}; font-weight:800;")
        self.photo_button = QPushButton("📷 صورة الموظف")
        self.photo_button.setCursor(Qt.PointingHandCursor)
        self.photo_button.setStyleSheet(
            f"QPushButton {{ background:#FFFFFF; color:{GREEN}; border:1px solid #BFE6CF; border-radius:6px; "
            "font-weight:900; padding:5px 8px; } QPushButton:hover { background:#ECFDF3; }"
            "QPushButton:disabled { color:#CBD5E1; border-color:#E2E8F0; }")
        self.photo_button.setToolTip("اختيار صورة (JPG أو PNG أو BMP) — تُحفظ داخل قاعدة البيانات مع «حفظ»")
        self.photo_button.clicked.connect(self.choose_photo)
        self.photo_clear = QPushButton("✖ إزالة الصورة")
        self.photo_clear.setCursor(Qt.PointingHandCursor)
        self.photo_clear.setStyleSheet(
            f"QPushButton {{ background:#FFFFFF; color:{RED}; border:1px solid #FECACA; border-radius:6px; "
            "font-weight:800; padding:4px 8px; } QPushButton:disabled { color:#CBD5E1; border-color:#E2E8F0; }")
        self.photo_clear.clicked.connect(self.clear_photo)
        photo_col.addWidget(self.photo_label)
        photo_col.addWidget(self.photo_button)
        photo_col.addWidget(self.photo_clear)
        photo_col.addStretch(1)
        outer.addLayout(photo_col)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        self.code_field = self._readonly(QLineEdit())
        self.serial_no = QLineEdit()
        self.serial_no.setValidator(QIntValidator(1, 2_147_483_647, self))
        self.employee_no = QLineEdit()
        self.employee_no.setValidator(QIntValidator(1, 2_147_483_647, self))
        self.employee_no.textChanged.connect(self._live_checks)
        self.full_name = QLineEdit()
        self.full_name.setMaxLength(120)
        self.full_name.textChanged.connect(self._live_checks)
        self.phone = QLineEdit()
        self.phone.setMaxLength(30)
        self.refs: dict[str, SearchCombo] = {c: self._ref_combo(c) for c in REFS}
        self.hire_date = NullableDateEdit()
        self.hire_date.dateChanged.connect(self._update_calculations)
        self.notes = QLineEdit()
        self.notes.setMaxLength(120)
        rows = [
            [("الكود", self.code_field), ("المسلسل", self.serial_no), ("الرقم الوظيفي", self.employee_no)],
            [("اسم الموظف", self.full_name, 3), ("الجوال", self.phone)],
            [(LABELS["department_id"], self.refs["department_id"]), (LABELS["profession_id"], self.refs["profession_id"]),
             (LABELS["nationality_id"], self.refs["nationality_id"])],
            [(LABELS["employment_type_id"], self.refs["employment_type_id"]),
             (LABELS["status_id"], self.refs["status_id"]), ("تاريخ التعيين", self.hire_date)],
            [("ملاحظات", self.notes, 5)],
        ]
        for r, cells in enumerate(rows):
            column = 0
            for cell in cells:
                title, widget = cell[0], cell[1]
                span = cell[2] if len(cell) > 2 else 1
                grid.addWidget(self._label(title, required=widget is self.full_name), r, column)
                grid.addWidget(widget, r, column + 1, 1, span)
                column += 1 + span
        for c in (1, 3, 5):
            grid.setColumnStretch(c, 1)
        self.warning = QLabel("")
        self.warning.setStyleSheet(f"color:{WARNING_TEXT}; background:{WARNING_BG}; border-radius:5px; "
                                   "padding:3px 8px; font-weight:800;")
        self.warning.setAlignment(RIGHT)
        self.warning.setVisible(False)
        grid.addWidget(self.warning, len(rows), 0, 1, 6)
        outer.addLayout(grid, 1)

    def _build_salary_box(self) -> QGroupBox:
        box = QGroupBox("💵 الراتب والبدلات")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(12, 16, 12, 8)
        layout.setSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        validator = QDoubleValidator(0, 1e12, 2, self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        self.money: dict[str, QLineEdit] = {}
        for column in MONEY:
            field = QLineEdit()
            field.textChanged.connect(self._update_calculations)
            self.money[column] = field
        self.work_hours = QLineEdit()
        self.work_hours.setValidator(QDoubleValidator(0, 24, 2, self))
        self.work_hours.textChanged.connect(self._update_calculations)
        self.total_field = self._readonly(QLineEdit())
        self.salary_date = NullableDateEdit()
        self.salary_date.setToolTip("اكتب أيّ تاريخ؛ وعند الحفظ — إن تغيّر الراتب الأساسي — تختار تطبيقه من أوّل الشهر "
                                    "الحالي أو الشهر القادم")
        date_label = self._label("تاريخ سريان الراتب")
        date_label.setStyleSheet(f"font-weight:800; color:{WARNING_TEXT};")
        # إجمالي الراتب في بطاقة «الساري» (النموذج 5)؛ والخانة تبقى للحساب الفوريّ دون أن تظهر في الصندوق.
        self.total_field.setParent(box)
        self.total_field.hide()
        for field in (*self.money.values(), self.work_hours):
            field.setMinimumWidth(86)
        self.salary_date.setMinimumWidth(124)
        cells = [(self._label("الراتب الأساسي"), self.money["basic_salary"]), (date_label, self.salary_date),
                 (self._label("بدل السكن"), self.money["housing_allowance"]),
                 (self._label("بدل المواصلات"), self.money["transport_allowance"]),
                 (self._label("أخرى"), self.money["other_allowance"]), (self._label("ساعات العمل"), self.work_hours)]
        for index, (label, field) in enumerate(cells):
            r, c = divmod(index, 2)
            grid.addWidget(label, r, c * 2)
            grid.addWidget(field, r, c * 2 + 1)
            grid.setColumnStretch(c * 2 + 1, 1)
        layout.addLayout(grid)
        cards = QGridLayout()
        cards.setSpacing(8)
        self.current_card = SalaryCard("الراتب الأساسي الساري", GREEN, "#F0FBF4", "#BFE6CF")
        self.upcoming_card = SalaryCard("الراتب الأساسي القادم", "#B45309", "#FFFBEB", "#FCD34D")
        self.hourly_card = StatCard("أجر الساعة")
        self.balance_card = StatCard("رصيد الأجازات حتى اليوم", "#1D4ED8", "#EFF6FF", "#BFDBFE")
        for index, card in enumerate((self.current_card, self.upcoming_card, self.hourly_card, self.balance_card)):
            cards.addWidget(card, *divmod(index, 2))
        layout.addLayout(cards)
        layout.addStretch(1)
        return box

    def _build_bottom_tabs(self) -> QTabWidget:
        """تبويبا «الوثائق والعقد» و«سجلّ الراتب» (النموذج 5)."""
        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.setDocumentMode(False)
        # الوثائق داخل منطقة تمرير: في الشاشة الصغيرة يأخذ صندوق الراتب (والبطاقتان) حجمه كاملًا وتُمرَّر الوثائق.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self._build_documents_box())
        self.bottom_tabs.addTab(scroll, "📂 الوثائق والعقد")
        self.bottom_tabs.addTab(self._build_history_page(), "📜 سجلّ الراتب")
        return self.bottom_tabs

    def _build_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.history_table = QTableWidget(0, len(HISTORY_HEADS))
        self.history_table.setHorizontalHeaderLabels(list(HISTORY_HEADS))
        self.history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.history_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.history_table.verticalHeader().setVisible(False)
        header = self.history_table.horizontalHeader()
        for c in range(len(HISTORY_HEADS) - 1):
            header.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(len(HISTORY_HEADS) - 1, QHeaderView.Stretch)
        self.history_table.itemSelectionChanged.connect(self._update_history_buttons)
        layout.addWidget(self.history_table, 1)
        row = QHBoxLayout()
        self.history_delete_button = QPushButton("🗑 حذف السجلّ المختار")
        self.history_delete_button.setCursor(Qt.PointingHandCursor)
        self.history_delete_button.setStyleSheet(
            f"QPushButton {{ background:{RED}; color:#FFFFFF; border:0; border-radius:6px; padding:6px 14px; "
            "font-weight:900; } QPushButton:disabled { background:#EAECEF; color:#AEB6C0; }")
        self.history_delete_button.setToolTip("يحذف سجلّ الراتب المختار (لا يُحذف آخر سجلّ) — بصلاحية «تعديل»")
        self.history_delete_button.clicked.connect(self.delete_salary_entry)
        self.history_hint = QLabel("راتب أيّ شهر = آخر سجلّ «يسري من» قبله أو فيه")
        self.history_hint.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
        row.addWidget(self.history_delete_button)
        row.addWidget(self.history_hint)
        row.addStretch(1)
        layout.addLayout(row)
        return page

    def _build_documents_box(self) -> QWidget:
        box = QWidget()
        self.documents_box = box
        grid = QGridLayout(box)
        grid.setContentsMargins(12, 16, 12, 8)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(3)
        heads = ["الوثيقة", "الرقم", "البداية", "النهاية", "الحالة"]
        for c, text in enumerate(heads):
            head = QLabel(text)
            head.setAlignment(Qt.AlignCenter)
            head.setStyleSheet(f"background:{GREEN}; color:#FFFFFF; font-weight:900; padding:5px;")
            grid.addWidget(head, 0, c)
        self.doc_fields: dict[str, dict[str, Any]] = {}
        for r, d in enumerate(DOCUMENTS, start=1):
            title = QLabel(f"{d.icon} {d.title}")
            title.setStyleSheet("font-weight:900; padding:0 8px;")
            number = QLineEdit() if d.number else None
            if number is not None:
                number.setMaxLength(50)
                if d.number == "id_number":
                    number.textChanged.connect(self._live_checks)
            start, end = NullableDateEdit(), NullableDateEdit()
            end.dateChanged.connect(lambda _d, key=d.key: self._paint_status(key))
            status = QLabel("—")
            status.setAlignment(Qt.AlignCenter)
            grid.addWidget(title, r, 0)
            grid.addWidget(number if number is not None else self._dash(), r, 1)
            grid.addWidget(start, r, 2)
            grid.addWidget(end, r, 3)
            grid.addWidget(status, r, 4, Qt.AlignCenter)
            self.doc_fields[d.key] = {"def": d, "number": number, "start": start, "end": end, "status": status}
        for c, stretch in enumerate((2, 3, 2, 2, 2)):
            grid.setColumnStretch(c, stretch)
        grid.setRowStretch(len(DOCUMENTS) + 1, 1)
        return box

    @staticmethod
    def _dash() -> QLabel:
        label = QLabel("—")
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(f"color:{TEXT_MUTED};")
        return label

    # ---- نقاط الشاشة الأساسية ----------------------------------------------
    def editable_widgets(self) -> list[QWidget]:
        widgets: list[QWidget] = [self.serial_no, self.employee_no, self.full_name, self.phone, self.hire_date,
                                  self.notes, self.work_hours, self.photo_button, self.photo_clear, self.salary_date,
                                  *self.refs.values(), *self.money.values()]
        for f in self.doc_fields.values():
            widgets += [w for w in (f["number"], f["start"], f["end"]) if w is not None]
        return widgets

    def fetch_rows(self, _keyword: str) -> list[dict]:
        return [{"id": i} for i in self.service.ordered_ids()]

    def fetch_record(self, record_id: Any) -> dict | None:
        return self.service.get(int(record_id), self.today)

    def fill_form(self, record: dict) -> None:
        self._filling = True
        try:
            self.code_field.setText(str(record.get("id") or ""))
            self.serial_no.setText("" if record.get("serial_no") is None else str(record["serial_no"]))
            self.employee_no.setText("" if record.get("employee_no") is None else str(record["employee_no"]))
            self.full_name.setText(record.get("full_name") or "")
            self.phone.setText(record.get("phone") or "")
            self.notes.setText(record.get("notes") or "")
            self.hire_date.set_value(record.get("hire_date"))
            for column, combo in self.refs.items():
                combo.set_value(record.get(column))
            for column, field in self.money.items():
                field.setText(fmt_money(record.get(column) or 0))
            self.work_hours.setText(fmt_hours(record.get("work_hours")))
            for f in self.doc_fields.values():
                d = f["def"]
                if f["number"] is not None:
                    f["number"].setText(record.get(d.number) or "")
                f["start"].set_value(record.get(d.start))
                f["end"].set_value(record.get(d.end))
            self.photo_data = record.get("photo")
            self.photo_changed = False
            self._show_photo()
            current = record.get("current_salary") or {}
            self.salary_date.set_value(current.get("effective_from"))
        finally:
            self._filling = False
        self._fill_history(record.get("salary_history") or [])
        self._set_warning("")
        self._update_calculations()
        self._paint_all_status()

    def clear_form(self) -> None:
        self._filling = True
        try:
            for field in (self.code_field, self.serial_no, self.employee_no, self.full_name, self.phone, self.notes,
                          self.work_hours, *self.money.values()):
                field.clear()
            self.hire_date.set_value(None)
            for combo in self.refs.values():
                combo.set_value(None)
            for f in self.doc_fields.values():
                if f["number"] is not None:
                    f["number"].clear()
                f["start"].set_value(None)
                f["end"].set_value(None)
            self.photo_data = None
            self.photo_changed = False
            self._show_photo()
            self.salary_date.set_value(None)
        finally:
            self._filling = False
        self._fill_history([])
        self._set_warning("")
        self._update_calculations()
        self._paint_all_status()

    # ---- سجلّ الراتب (النموذج 5) -------------------------------------------------------------
    def _fill_history(self, rows: list[dict]) -> None:
        self.history_rows = list(rows)
        table = self.history_table
        table.setRowCount(0)
        for r, row in enumerate(rows):
            table.insertRow(r)
            diff = row.get("difference")
            cells = (fmt_date(row.get("effective_from")), fmt_money(row.get("basic_salary")),
                     "—" if diff is None else f"{diff:+,.2f}", row.get("status_text") or "", row.get("notes") or "")
            colors = SALARY_STATUS_COLORS.get(row.get("status"))
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter if c < 4 else RIGHT)
                if colors:
                    item.setForeground(QColor(colors[0]))
                    item.setBackground(QColor(colors[1]))
                table.setItem(r, c, item)
        self.bottom_tabs.setTabText(1, f"📜 سجلّ الراتب ({len(rows)})")
        self._update_history_buttons()

    def selected_history(self) -> dict | None:
        rows = self.history_table.selectionModel().selectedRows() if self.history_table.selectionModel() else []
        if not rows:
            return None
        index = rows[0].row()
        return self.history_rows[index] if 0 <= index < len(self.history_rows) else None

    def _update_history_buttons(self) -> None:
        if not hasattr(self, "history_delete_button"):
            return
        can = (self.mode == "view" and self.current_id is not None and self.can("edit") and self.can("save")
               and len(getattr(self, "history_rows", [])) > 1 and self.selected_history() is not None)
        self.history_delete_button.setEnabled(can)

    def delete_salary_entry(self) -> None:
        entry = self.selected_history()
        if entry is None or self.current_id is None or self.mode != "view":
            return
        text = (f"هل تريد حذف سجلّ الراتب {fmt_money(entry.get('basic_salary'))} الذي يسري من "
                f"{fmt_date(entry.get('effective_from'))}؟")
        if not messages.ask_yes_no(self, "حذف من سجلّ الراتب", text):
            return
        try:
            self.service.delete_salary_entry(int(self.current_id), int(entry["id"]), today=self.today)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر الحذف", exc)
            return
        self.load(self.current_id)

    # ---- رسالة «الشهر الحالي أم القادم؟» ---------------------------------------------------
    def choose_salary_month(self, old: float, new: float, typed: dt.date) -> str | None:
        """رسالة قرار المستخدم 27: يعيد «الشهر الحالي» أو «الشهر القادم» أو None (إلغاء)."""
        word = "الزيادة" if new >= old else "التعديل"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("تاريخ سريان الراتب الأساسي")
        box.setText(f"الراتب الأساسي تغيّر من {fmt_money(old)} إلى {fmt_money(new)} ({new - old:+,.2f})، "
                    f"وتاريخ السريان المكتوب {typed:%d/%m/%Y}.\n\nهل تريد تطبيق {word} في الشهر الحالي أم الشهر القادم؟")
        current = box.addButton(f"📅 الشهر الحالي — من {month_start(typed):%d/%m/%Y}", QMessageBox.YesRole)
        upcoming = box.addButton(f"⏭ الشهر القادم — من {next_month_start(typed):%d/%m/%Y}", QMessageBox.NoRole)
        cancel = box.addButton("إلغاء", QMessageBox.RejectRole)
        box.setDefaultButton(current)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return APPLY_CURRENT if clicked is current else APPLY_NEXT if clicked is upcoming else None

    def save(self) -> None:
        """قبل الحفظ: إذا تغيّر الراتب الأساسي عن الساري تسأل الرسالة عن الشهر (والإلغاء = لا حفظ)."""
        self.salary_apply = None
        if self.mode == "edit" and self.current_id is not None and self.save_button.isEnabled():
            new = parse_number(self.money["basic_salary"].text())
            old = float((self.current_record or {}).get("basic_salary") or 0)
            if new is not None and abs(new - old) > 0.005:
                typed = self.salary_date.value() or self.today
                choice = self.choose_salary_month(old, new, typed)
                if choice is None:
                    return
                self.salary_apply = choice
        super().save()

    def _ref_value(self, column: str) -> int | None:
        combo = self.refs[column]
        if not combo.currentText().strip():
            return None
        value = combo.value()
        if value is MISSING:
            raise ValueError(f"{LABELS[column]} «{combo.currentText().strip()}» غير موجود في القائمة — اختر من القائمة.")
        return value

    def collect(self) -> dict:
        payload: dict[str, Any] = {
            "serial_no": self.serial_no.text().strip() or None,
            "employee_no": self.employee_no.text().strip() or None,
            "full_name": self.full_name.text(), "phone": self.phone.text(), "notes": self.notes.text(),
            "hire_date": self.hire_date.value(), "work_hours": self.work_hours.text().replace(",", "").strip(),
        }
        for column in REFS:
            payload[column] = self._ref_value(column)
        for column, field in self.money.items():
            payload[column] = field.text().replace(",", "").strip()
        for f in self.doc_fields.values():
            d = f["def"]
            if f["number"] is not None:
                payload[d.number] = f["number"].text()
            payload[d.start] = f["start"].value()
            payload[d.end] = f["end"].value()
        if self.photo_changed:
            payload["photo"] = self.photo_data
        payload["salary_effective_date"] = self.salary_date.value() or self.today
        return payload

    def save_record(self, payload: dict, record_id: Any) -> Any:
        if record_id is None:
            return self.service.create(payload, today=self.today)
        self.service.update(int(record_id), payload, expected_version=self.current_version,
                            salary_apply=getattr(self, "salary_apply", None), today=self.today)
        return int(record_id)

    def delete_record(self, record_id: Any) -> None:
        self.service.delete(int(record_id), expected_version=self.current_version)

    def set_mode(self, mode: str) -> None:
        super().set_mode(mode)
        self.code_field.setPlaceholderText("تلقائي" if mode == "new" else "")
        if mode in ("new", "edit"):
            self.full_name.setFocus()
            self.salary_date.set_value(self.today)          # يكتب أيّ تاريخ؛ والرسالة تحدّد الشهر عند الحفظ
            self._live_checks()
        else:
            self._set_warning("")
        self.photo_clear.setEnabled(mode in ("new", "edit") and self.photo_data is not None)
        self._update_history_buttons()

    def update_extra_buttons(self) -> None:
        idle = self.mode == "view"
        has_record = self.current_id is not None
        self.lookup_button.setEnabled(idle and self.can("view"))
        self.print_button.setEnabled(idle and has_record and self.can("print"))
        self._update_navigation()

    def new_record(self) -> None:
        if not self.can("create"):
            return
        super().new_record()
        try:
            suggested = self.service.next_numbers()      # أكبر رقم + 1 (يمكن تغييرهما)
        except Exception:  # noqa: BLE001 - اقتراح فقط
            suggested = {}
        self.serial_no.setText(str(suggested.get("serial_no", "")))
        self.employee_no.setText(str(suggested.get("employee_no", "")))
        self.work_hours.setText("8")
        for field in self.money.values():
            field.setText("0")
        self._live_checks()

    def attachment_caption(self) -> str:
        record = self.current_record or {}
        return f"موظف كود {record.get('id', self.current_id)} · {record.get('full_name') or ''}"

    # ---- الحسابات (عرض فوريّ بمعادلات الأكسس، والقاعدة تحسبها عند الحفظ) --------------------
    def _numbers(self) -> tuple[float, float]:
        total = sum(parse_number(f.text()) or 0 for f in self.money.values())
        hours = parse_number(self.work_hours.text())
        return total, (8.0 if hours is None else hours)

    def _update_calculations(self) -> None:
        if getattr(self, "_filling", False) or not hasattr(self, "balance_card"):
            return
        total, hours = self._numbers()
        daily = total / 30
        record = self.current_record or {}
        basic = parse_number(self.money["basic_salary"].text()) or 0
        allowances = total - basic
        self.total_field.setText(fmt_money(total))
        current = record.get("current_salary") if self.current_id is not None else None
        self.current_card.set_title(f"الراتب الأساسي الساري (من {current['effective_from']:%m/%Y})" if current
                                    else "الراتب الأساسي الساري")
        self.current_card.set_text(fmt_money(basic))
        self.current_card.set_note(f"إجمالي الراتب {fmt_money(total)} · اليومي {fmt_money(daily)}")
        upcoming = record.get("upcoming_salary") if self.current_id is not None else None
        if upcoming:
            new_basic = float(upcoming["basic_salary"])
            self.upcoming_card.set_title(f"الراتب الأساسي القادم (من {upcoming['effective_from']:%m/%Y})")
            self.upcoming_card.set_text(f"{fmt_money(new_basic)}  ({upcoming['difference']:+,.2f})"
                                        if upcoming.get("difference") is not None else fmt_money(new_basic))
            self.upcoming_card.set_note(f"إجمالي الراتب {fmt_money(new_basic + allowances)} · اليومي "
                                        f"{fmt_money((new_basic + allowances) / 30)}")
        else:
            self.upcoming_card.set_title("الراتب الأساسي القادم")
            self.upcoming_card.set_text("—")
            self.upcoming_card.set_note("لا يوجد تغيير قادم")
        self.hourly_card.set_text(fmt_money(daily / hours) if hours else "—")
        paid = record.get("paid_leave_days") if self.current_id is not None else 0
        extra = record.get("overtime_balance_days") if self.current_id is not None else 0
        balance = leave_balance(self.hire_date.value(), self.today, paid, extra)
        self.balance_card.set_text(days_text(balance))
        if balance is None:
            self.balance_card.setToolTip("لا يوجد تاريخ تعيين")
        else:
            months = (self.today.year - self.hire_date.value().year) * 12 + self.today.month - self.hire_date.value().month
            self.balance_card.setToolTip(
                f"أشهر الخدمة {months} × 2.5 = {months * 2.5:g}\n− الأجازات المدفوعة {float(paid or 0):g} يومًا"
                f"\n+ الإضافي «إضافة للرصيد» {float(extra or 0):g} يومًا")

    def _paint_status(self, key: str) -> None:
        f = self.doc_fields[key]
        kind, text = document_status(f["end"].value(), self.today)
        label: QLabel = f["status"]
        label.setText(("✔ " if kind == OK else "⏳ " if kind == SOON else "✖ " if kind == EXPIRED else "") + text)
        colors = STATUS_COLORS.get(kind)
        if colors:
            fg, bg, border = colors
            label.setStyleSheet(f"color:{fg}; background:{bg}; border:1px solid {border}; border-radius:10px; "
                                "padding:2px 10px; font-weight:900;")
        else:
            label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")

    def _paint_all_status(self) -> None:
        for key in self.doc_fields:
            self._paint_status(key)

    def document_rows(self) -> list[dict]:
        """صفوف «الوثائق والعقد» للسجلّ الحالي (كما في الطباعة)."""
        return documents(self.current_record, self.today)

    # ---- التحقّق الفوري -------------------------------------------------------
    def _live_checks(self) -> None:
        if getattr(self, "_filling", False) or self.mode not in ("new", "edit"):
            return
        exclude = self.current_id if self.mode == "edit" else None
        notes = []
        try:
            if self.service.name_taken(self.full_name.text(), exclude):
                notes.append("اسم الموظف موجود من قبل")
            id_field = self.doc_fields["id"]["number"]
            if self.service.id_number_taken(id_field.text(), exclude):
                notes.append("رقم الهوية مسجَّل لموظف آخر")
            if self.service.employee_no_taken(self.employee_no.text(), exclude):
                notes.append("الرقم الوظيفي مسجَّل لموظف آخر")
        except Exception:  # noqa: BLE001 — التحقّق الفوري لا يوقف الكتابة (والحفظ يتحقّق مرّة أخرى)
            notes = []
        self._set_warning(" · ".join(f"⚠ {n}" for n in notes))

    def _set_warning(self, text: str) -> None:
        self.warning.setText(text)
        self.warning.setVisible(bool(text))

    # ---- الصورة ---------------------------------------------------------------
    def _show_photo(self) -> None:
        pixmap = QPixmap()
        if self.photo_data and pixmap.loadFromData(self.photo_data):
            self.photo_label.setPixmap(pixmap.scaled(PHOTO_SIZE[0] - 4, PHOTO_SIZE[1] - 4, Qt.KeepAspectRatio,
                                                     Qt.SmoothTransformation))
        else:
            self.photo_label.setPixmap(QPixmap())
            self.photo_label.setText("👤\nلا توجد صورة")
        if hasattr(self, "photo_clear"):
            self.photo_clear.setEnabled(self.mode in ("new", "edit") and self.photo_data is not None)

    def choose_photo(self) -> None:
        if self.mode not in ("new", "edit"):
            return
        path, _ = QFileDialog.getOpenFileName(self, "اختيار صورة الموظف", "",
                                              "صور (*.jpg *.jpeg *.png *.bmp *.gif)")
        if path:
            self.set_photo_file(Path(path))

    def set_photo_file(self, path: Path) -> bool:
        """يقرأ الصورة (ويصغّرها إن كانت كبيرة) ويعرضها؛ وتُحفظ في القاعدة مع «حفظ»."""
        try:
            data = prepare_photo(path.read_bytes())
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "صورة الموظف", exc)
            return False
        self.photo_data = data
        self.photo_changed = True
        self._show_photo()
        return True

    def clear_photo(self) -> None:
        if self.mode not in ("new", "edit"):
            return
        self.photo_data = None
        self.photo_changed = True
        self._show_photo()

    # ---- الحذف ------------------------------------------------------------------
    def delete(self) -> None:
        """الموظف المستعمل في الحركات لا يُحذف: الرسالة بالعدد مباشرةً (دون سؤال «هل تريد الحذف؟»)."""
        if self.current_id is None or not self.can("delete"):
            return
        try:
            usage = self.service.usage(int(self.current_id))
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر الحذف", exc)
            return
        if usage:
            name = (self.current_record or {}).get("full_name", "")
            messages.warn(self, "تعذّر الحذف", self.service.usage_message(name, usage))
            return
        index = self._position()
        super().delete()
        if self.current_id is None and self.table.rows:          # بعد الحذف: الموظف التالي (أو الأخير)
            self._go(min(max(index, 0), len(self.table.rows) - 1))

    def cancel(self) -> None:
        super().cancel()
        if self.current_id is None and self.table.rows:          # إلغاء «جديد» ← أوّل موظف
            self._go(0)

    # ---- التنقّل -----------------------------------------------------------------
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

    def refresh_list(self) -> None:
        super().refresh_list()
        self._update_navigation()

    # ---- البحث (F1) ---------------------------------------------------------------
    def make_lookup_dialog(self):  # noqa: ANN201 - EmployeeSearchDialog
        from app.ui.dialogs.employee_search_dialog import SEARCH_DELAY_MS, EmployeeSearchDialog

        delay = SEARCH_DELAY_MS if self.search_delay_ms is None else self.search_delay_ms
        return EmployeeSearchDialog(EmployeeSearchSource(self.service), self, search_delay_ms=delay,
                                    current_id=self.current_id)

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
            self.select_employee(dialog.selected_id)

    def select_employee(self, employee_id: Any) -> None:
        if not self.table.select_id(employee_id):              # أُضيف من جهاز آخر بعد فتح الشاشة
            self.refresh_list()
            self.table.blockSignals(True)
            self.table.select_id(employee_id)
            self.table.blockSignals(False)
        self.load(employee_id)

    # ---- التصدير -------------------------------------------------------------------
    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{self.TITLE}.xlsx", "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """كلّ الموظفين بكلّ الحقول والحسابات ورصيد الأجازات."""
        try:
            rows = self.service.export_rows(self.today)
            export_rows_to_excel(path, self.TITLE, EXPORT_COLUMNS, rows, export_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} موظفًا.")
        return True

    # ---- الطباعة (بأسلوب طباعة أحمد نور: HTML ← PDF) ----------------------------------
    def print_choices(self) -> PrintChoices:
        return PrintChoices(self.PRINT_ID, SESSION.username, PRINT_SECTIONS)

    def print_document(self, choices: PrintChoices | None = None) -> EmployeePrint:
        choices = choices or self.print_choices()
        show = choices.shown
        r = self.current_record or {}
        fields = [("serial_no", "المسلسل", r.get("serial_no")), ("employee_no", "الرقم الوظيفي", r.get("employee_no")),
                  ("department", "القسم", r.get("department_name")), ("profession", "المهنة", r.get("profession_name")),
                  ("nationality", "الجنسية", r.get("nationality_name")),
                  ("employment_type", "نوع التعيين", r.get("employment_type_name")),
                  ("status", "حالة الموظف", r.get("status_name")),
                  ("hire_date", "تاريخ التعيين", fmt_date(r.get("hire_date"))), ("phone", "الجوال", r.get("phone"))]
        salary = [("basic_salary", "الراتب الأساسي", fmt_money(r.get("basic_salary"))),
                  ("housing_allowance", "بدل السكن", fmt_money(r.get("housing_allowance"))),
                  ("transport_allowance", "بدل المواصلات", fmt_money(r.get("transport_allowance"))),
                  ("other_allowance", "أخرى", fmt_money(r.get("other_allowance"))),
                  ("work_hours", "ساعات العمل", fmt_hours(r.get("work_hours"))),
                  ("daily_wage", "الأجر اليومي", fmt_money(r.get("daily_wage"))),
                  ("hourly_wage", "أجر الساعة", fmt_money(r.get("hourly_wage")) or "—"),
                  ("leave_balance", "رصيد الأجازات حتى اليوم", days_text(r.get("leave_balance_days")))]
        docs = [DocumentLine(d["title"], d["number"] or "", fmt_date(d["start"]), fmt_date(d["end"]), d["status"],
                             d["status_kind"])
                for d in self.document_rows() if show(f"doc_{d['id']}")]
        return EmployeePrint(
            name=r.get("full_name") or "", code=str(r.get("id") or ""),
            footer_title=f"بيانات الموظف {r.get('full_name') or ''}",
            cards=[("اسم الموظف", r.get("full_name"))] + [(t, "" if v is None else str(v)) for k, t, v in fields if show(k)],
            salary_cards=[(t, v) for k, t, v in salary if show(k)],
            total=fmt_money(r.get("total_salary")) if show("total_salary") else None,
            documents=docs, notes=(r.get("notes") or None) if show("notes") else None,
            photo=r.get("photo"), photo_mime=r.get("photo_mime"), show_photo=show("photo"),
            printed_by=SESSION.username or "")

    def print_html(self, choices: PrintChoices | None = None) -> str:
        return build_employee_html(self.print_document(choices))

    def print_employee(self) -> None:
        """«طباعة»: نافذة «ما الذي يظهر في الطباعة؟» ثم المعاينة أو الطباعة أو حفظ PDF."""
        if self.current_id is None or not self.can("print"):
            return
        choices = self.print_choices()
        name = (self.current_record or {}).get("full_name", "")
        dialog = PrintChoiceDialog(choices, subtitle=f"بيانات الموظف «{name}» — اختر البيانات ثم اضغط «معاينة»",
                                   parent=self)
        self.print_dialog = dialog
        html_print.warm_up()
        if dialog.exec() and dialog.action:
            self.run_print(dialog.action, choices)

    def run_print(self, action: str, choices: PrintChoices | None = None) -> None:
        name = (self.current_record or {}).get("full_name", "")
        title = f"بيانات الموظف {name}"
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


def prepare_photo(data: bytes) -> bytes:
    """يتحقّق من الصورة، ويصغّر الكبيرة (أطول ضلع ``PHOTO_MAX_SIDE``) إلى JPG حتى تُفتح الشاشة بسرعة."""
    photo_mime(data)                                         # خطأ واضح إن لم تكن صورة
    image = QImage()
    if not image.loadFromData(data):
        raise ValueError("تعذّرت قراءة الصورة.")
    if max(image.width(), image.height()) <= PHOTO_MAX_SIDE and len(data) <= PHOTO_MAX_BYTES:
        return data
    scaled = image.scaled(PHOTO_MAX_SIDE, PHOTO_MAX_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.WriteOnly)
    scaled.save(buffer, "JPG", 88)
    buffer.close()
    return bytes(raw.data())


__all__ = ["EmployeesScreen", "EXPORT_COLUMNS", "PRINT_SECTIONS", "prepare_photo"]
