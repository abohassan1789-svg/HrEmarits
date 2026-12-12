"""شاشة «إيصال الراتب + كشف حساب موظف» — النموذج 1 من المعرض (قرار المستخدم 2026-12-12، القرار 28).

```
┌ ترويسة خضراء: 🧾 إيصال الراتب + كشف حساب موظف ··································· المستخدم · التاريخ ┐
│ [تحديث][🖨 طباعة الإيصال][📄 طباعة كشف الحساب][تصدير إكسل][خروج]                                         │
├ الفترة والموظف ─────────────────────────────────────────────────────────────────────────────────────────┤
│ من [..] إلى [..]  (ديسمبر 2026)(نوفمبر 2026)(أكتوبر 2026)(سنة 2026)   الموظف [الكود][الاسم] 🔍 ✖         │
│ الكود · الرقم الوظيفي · القسم · المهنة · نوع التعيين · تاريخ التعيين                                     │
├ تفاصيل الراتب ─────────────────────────────┬ كشف الحساب — حركات الفترة ─────────────────────────────────┤
│ ┌ الاستحقاقات ┐ ┌ الاستقطاعات ┐            │ التاريخ · اليوم · البيان · الاستحقاقات · الاستقطاعات        │
│ │ الأساسي…     │ │ الغيابات…    │            │                                                             │
│ ⓘ الأساسي من سجلّ الراتب (لكلّ شهر راتبه)  │ [الأساسي+البدلات+أخرى][الاستحقاقات][إجمالي][الاستقطاعات][الصافي] │
│ ■ صافي الراتب 2,950.00  ألفان …            │                                                             │
└────────────────────────────────────────────┴─────────────────────────────────────────────────────────────┘
```

* شاشة الأكسس ``FMO3amil``: الفترة ثم الموظف، والحساب يتحدّث مع أيّ تغيير (``PayslipService``)؛ والطباعة تقريرا
  الأكسس ``EisalRAT`` و``HISSAPEMP`` بقالب الطباعة المعتمد (معاينة · طباعة · PDF من نافذة الخيارات).
* الفترة الافتراضية = الشهر الحالي، وأزرار سريعة لآخر 3 أشهر وللسنة. **لا مرفقات** (قرار المستخدم).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.employee_lookup import EMPLOYEE_COLUMNS, employee_source
from app.services.errors import BusinessError
from app.services.payslip_service import (DEDUCTIONS, EARNINGS, Payslip, PayslipService, month_end, month_label,
                                          money_text, months_text)
from app.ui.common import html_print, messages
from app.ui.common.base_screen import RIGHT, export_rows_to_excel
from app.ui.common.data_table import DataTable
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.lookup_field import LookupField
from app.ui.common.payslip_print import PayslipPrint, build_payslip_html, build_statement_html, fmt_date
from app.ui.common.print_choices import PDF, PREVIEW, ChoiceItem, ChoiceSection, PrintChoiceDialog, PrintChoices
from app.ui.common.theme import BORDER_CARD, GREEN, GREEN_DARK, TEXT_MUTED, toolbar_button_style

# ترتيب أعمدة تقرير الأكسس HISSAPEMP: التاريخ · اليوم · الاستحقاقات · الاستقطاعات · البيان (أعرضها، آخرها).
MOVE_COLUMNS = [("entry_date", "التاريخ"), ("day_name", "اليوم"), ("dr", "الاستحقاقات"), ("cr", "الاستقطاعات"),
                ("statement", "البيان")]
EXPORT_COLUMNS = list(MOVE_COLUMNS)
PAYSLIP_PARTS = (ChoiceItem("words", "المبلغ بالحروف"), ChoiceItem("signatures", "سطور التوقيع (الموظف · المحاسب · المدير)"))
STATEMENT_PARTS = (ChoiceItem("summary", "خانات البنود التسعة والصافي"),)
PAYSLIP_SECTIONS = (ChoiceSection("parts", "أجزاء الإيصال", "🧾", PAYSLIP_PARTS),)
STATEMENT_SECTIONS = (ChoiceSection("parts", "أجزاء كشف الحساب", "📄", STATEMENT_PARTS),)
COUNT_KEYS = {"bonuses", "overtime", "absences", "advances", "deductions", "leaves"}
EARN_COLOR, DED_COLOR = "#087443", "#B91C1C"


def move_cell(key: str, value: Any, _row: dict) -> str:
    if key in ("dr", "cr"):
        return money_text(float(value)) if value else ""
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")
    return "" if value is None else str(value)


def export_cell(key: str, value: Any, _row: dict) -> Any:
    if key in ("dr", "cr"):
        return round(float(value), 2) if value else None
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")
    return "" if value is None else value


def shift_month(day: dt.date, months: int) -> dt.date:
    index = day.year * 12 + day.month - 1 + months
    return dt.date(index // 12, index % 12 + 1, 1)


class AmountsColumn(QFrame):
    """عمود «الاستحقاقات» أو «الاستقطاعات»: عنوان بالإجمالي، وسطر لكلّ بند (الاسم · عدد الحركات · المبلغ)."""

    def __init__(self, title: str, items: tuple[tuple[str, str], ...], color: str, bg: str, border: str) -> None:
        super().__init__()
        self.setObjectName("amountsCol")
        self.setStyleSheet(f"QFrame#amountsCol {{ background:#FFFFFF; border:1px solid {border}; border-radius:9px; }}"
                           "QLabel { background:transparent; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(0)
        head = QFrame()
        head.setStyleSheet(f"background:{bg}; border-top-left-radius:9px; border-top-right-radius:9px;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(12, 7, 12, 7)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color:{color}; font-size:15px; font-weight:900;")
        self.total = QLabel("—")
        self.total.setStyleSheet(f"color:{color}; font-size:15px; font-weight:900;")
        hl.addWidget(self.title)
        hl.addStretch(1)
        hl.addWidget(self.total)
        layout.addWidget(head)
        self.lines: dict[str, tuple[QLabel, QLabel]] = {}
        for key, label in items:
            row = QHBoxLayout()
            row.setContentsMargins(12, 6, 12, 6)
            name = QLabel(label)
            name.setStyleSheet("font-weight:800;")
            note = QLabel("")
            note.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px; font-weight:800;")
            amount = QLabel("—")
            amount.setStyleSheet(f"color:{color}; font-weight:900; font-size:15px;")
            row.addWidget(name)
            row.addWidget(note)
            row.addStretch(1)
            row.addWidget(amount)
            layout.addLayout(row)
            self.lines[key] = (note, amount)
        layout.addStretch(1)

    def set(self, key: str, amount: float | None, note: str = "") -> None:
        note_label, amount_label = self.lines[key]
        amount_label.setText("—" if amount is None else money_text(amount))
        note_label.setText(note)

    def set_total(self, amount: float | None) -> None:
        self.total.setText("—" if amount is None else money_text(amount))


class SummaryBox(QFrame):
    """خانة من تذييل كشف الحساب (كالأكسس)."""

    def __init__(self, title: str, color: str = "#111827", net: bool = False) -> None:
        super().__init__()
        self.setObjectName("sumBox")
        bg, border = ("#0F6B30", "#0F6B30") if net else ("#FFFFFF", "#E5E7EB")
        self.setStyleSheet(f"QFrame#sumBox {{ background:{bg}; border:1px solid {border}; border-radius:8px; }}"
                           "QLabel { background:transparent; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(0)
        self.title = QLabel(title)
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"color:{'#D1FAE5' if net else '#6B7280'}; font-size:11.5px; font-weight:800;")
        self.value = QLabel("—")
        self.value.setStyleSheet(f"color:{'#FFFFFF' if net else color}; font-size:17px; font-weight:900;")
        self.value.setAlignment(Qt.AlignLeft | Qt.AlignAbsolute | Qt.AlignVCenter)
        layout.addWidget(self.title)
        layout.addWidget(self.value)

    def set(self, amount: float | None) -> None:
        self.value.setText("—" if amount is None else money_text(amount))


class PayslipScreen(QWidget):
    MODULE = "pay"
    TARGET = "payslip"
    TITLE = "إيصال الراتب + كشف حساب موظف"
    ICON = "🧾"

    def __init__(self, service: PayslipService | None = None, parent: QWidget | None = None,
                 today: dt.date | None = None) -> None:
        super().__init__(parent)
        self.service = service or PayslipService()
        self.today = today or dt.date.today()
        self.slip: Payslip | None = None
        self.error = ""
        self._loading = False
        self._actions = set(reg.find_target(self.MODULE, self.TARGET).action_codes())
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(f"{self.ICON}  {self.TITLE}")
        self.setMinimumSize(1180, 700)
        self._build_ui()
        self.set_period(self.today.replace(day=1), month_end(self.today))
        self.recalculate()

    # ---- الصلاحيات ---------------------------------------------------------
    def has_action(self, action: str) -> bool:
        return action in self._actions

    def can(self, action: str) -> bool:
        return self.has_action(action) and SESSION.can(reg.permission_code(self.MODULE, self.TARGET, action))

    # ---- البناء ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.addWidget(self._build_header())
        root.addWidget(self._build_toolbar())
        root.addWidget(self._build_filters())
        content = QHBoxLayout()
        content.setSpacing(10)
        content.addWidget(self._build_details(), 45)          # من اليمين: الأوّل = اليمين
        content.addWidget(self._build_statement(), 55)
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
        for text in (f"👤 المستخدم: {SESSION.username or ''}", f"📅 {self.today:%d/%m/%Y}"):
            meta = QLabel(text)
            meta.setObjectName("hdrMeta")
            layout.addWidget(meta)
        return header

    def _button(self, text: str, kind: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setFixedHeight(38)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(toolbar_button_style(kind))
        bold = button.font()
        bold.setBold(True)
        button.setFont(bold)
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text) + 30)
        button.clicked.connect(slot)
        return button

    def _build_toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("toolbar")
        bar.setStyleSheet(f"QFrame#toolbar {{ background:#FFFFFF; border:1px solid {BORDER_CARD}; border-radius:7px; }}")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(5)
        self.refresh_button = self._button("تحديث", "refresh", self.recalculate)
        self.payslip_button = self._button("🖨 طباعة الإيصال", "print", self.print_payslip)
        self.payslip_button.setToolTip("«إيصال راتب» (تقرير الأكسس EisalRAT): معاينة · طباعة · PDF")
        self.statement_button = self._button("📄 طباعة كشف الحساب", "print", self.print_statement)
        self.statement_button.setToolTip("«كشف حساب موظف» (تقرير الأكسس HISSAPEMP): معاينة · طباعة · PDF")
        self.export_button = self._button("تصدير إكسل", "export", self.export_excel)
        self.exit_button = self._button("خروج", "exit", self.close)
        for button, shown in ((self.refresh_button, True), (self.payslip_button, self.has_action("print")),
                              (self.statement_button, self.has_action("print")),
                              (self.export_button, self.has_action("export")), (self.exit_button, True)):
            layout.addWidget(button)
            button.setVisible(shown)
        layout.addStretch(1)
        return bar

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

    def _build_filters(self) -> QGroupBox:
        box = QGroupBox("🔎 الفترة والموظف")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 16, 10, 8)
        layout.setSpacing(7)
        row = QHBoxLayout()
        row.setSpacing(8)
        period = QLabel("📅 الفترة")
        period.setStyleSheet(f"color:{GREEN}; font-weight:900;")
        row.addWidget(period)
        self.start_date = NullableDateEdit()
        self.end_date = NullableDateEdit()
        for label, field in (("من", self.start_date), ("إلى", self.end_date)):
            row.addWidget(QLabel(label))
            field.setFixedWidth(140)
            field.dateChanged.connect(self._on_period_changed)
            row.addWidget(field)
        self.chips: list[tuple[QPushButton, dt.date, dt.date]] = []
        for back in (0, 1, 2):
            first = shift_month(self.today.replace(day=1), -back)
            self._add_chip(row, month_label(first), first, month_end(first))
        year_start = dt.date(self.today.year, 1, 1)
        self._add_chip(row, f"سنة {self.today.year}", year_start, dt.date(self.today.year, 12, 31))
        row.addSpacing(10)
        row.addWidget(QLabel("الموظف"))
        self.employee = LookupField(employee_source(self.service.db), "الموظفون", EMPLOYEE_COLUMNS, key_field="id",
                                    display_field="full_name", key_placeholder="الكود",
                                    display_placeholder="اضغط 🔍 لاختيار الموظف", key_width=70)
        self.employee.changed.connect(lambda _v: self.recalculate())
        row.addWidget(self.employee, 1)
        layout.addLayout(row)
        self.employee_strip = QLabel("")
        self.employee_strip.setTextFormat(Qt.RichText)
        self.employee_strip.setAlignment(RIGHT)
        layout.addWidget(self.employee_strip)
        return box

    def _add_chip(self, row: QHBoxLayout, text: str, start: dt.date, end: dt.date) -> None:
        chip = self._chip(text, lambda _c=False, a=start, b=end: self.set_period(a, b))
        self.chips.append((chip, start, end))
        row.addWidget(chip)

    def _build_details(self) -> QGroupBox:
        box = QGroupBox("💵 تفاصيل الراتب")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 16, 10, 10)
        layout.setSpacing(8)
        cols = QGridLayout()
        cols.setHorizontalSpacing(8)
        self.earn_col = AmountsColumn("➕ الاستحقاقات", EARNINGS, EARN_COLOR, "#ECFDF3", "#B7E4C7")
        self.ded_col = AmountsColumn("➖ الاستقطاعات", DEDUCTIONS, DED_COLOR, "#FEF2F2", "#FECACA")
        cols.addWidget(self.earn_col, 0, 0)
        cols.addWidget(self.ded_col, 0, 1)
        layout.addLayout(cols)
        self.basic_note = QLabel("")
        self.basic_note.setWordWrap(True)
        self.basic_note.setTextFormat(Qt.RichText)
        self.basic_note.setAlignment(RIGHT)
        self.basic_note.setStyleSheet("background:#EFF6FF; border:1px solid #BFDBFE; color:#1E3A8A; "
                                      "border-radius:9px; padding:7px 12px; font-size:12.5px;")
        layout.addWidget(self.basic_note)
        net = QFrame()
        net.setObjectName("netCard")
        self.net_card = net
        self._paint_net(False)
        nl = QHBoxLayout(net)
        nl.setContentsMargins(16, 10, 16, 10)
        nl.setSpacing(14)
        caption = QLabel("صافي الراتب")
        caption.setStyleSheet("font-size:14px;")
        self.net_label = QLabel("—")
        self.net_label.setStyleSheet("font-size:30px; font-weight:900;")
        self.words_label = QLabel("")
        self.words_label.setWordWrap(True)
        self.words_label.setAlignment(RIGHT)
        self.words_label.setStyleSheet("font-size:12.5px;")
        nl.addWidget(caption)
        nl.addWidget(self.net_label)
        nl.addWidget(self.words_label, 1)
        layout.addWidget(net)
        layout.addStretch(1)
        return box

    def _paint_net(self, negative: bool) -> None:
        """بطاقة الصافي: خضراء، وحمراء إن كان الصافي بالسالب (الاستقطاعات أكبر من الاستحقاقات)."""
        self.net_card.setStyleSheet(f"QFrame#netCard {{ background:{'#B91C1C' if negative else GREEN_DARK}; "
                                    "border-radius:10px; } QLabel { background:transparent; color:#FFFFFF; }")

    def _build_statement(self) -> QGroupBox:
        box = QGroupBox("📋 كشف الحساب — حركات الفترة")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 16, 10, 10)
        layout.setSpacing(7)
        self.table = DataTable(MOVE_COLUMNS, id_key="entry_no", formatter=move_cell)
        layout.addWidget(self.table, 1)
        self.moves_label = QLabel("")
        self.moves_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        layout.addWidget(self.moves_label)
        boxes = QHBoxLayout()
        boxes.setSpacing(6)
        self.sum_boxes = [SummaryBox("الأساسي + البدلات + أخرى"), SummaryBox("إجمالي الاستحقاقات", EARN_COLOR),
                          SummaryBox("إجمالي الراتب"), SummaryBox("الاستقطاعات", DED_COLOR),
                          SummaryBox("صافي الراتب", net=True)]
        for b in self.sum_boxes:
            boxes.addWidget(b, 1)
        layout.addLayout(boxes)
        return box

    # ---- الفترة والحساب -------------------------------------------------------
    def set_period(self, start: dt.date, end: dt.date) -> None:
        self._loading = True
        try:
            self.start_date.set_value(start)
            self.end_date.set_value(end)
        finally:
            self._loading = False
        self._on_period_changed()

    def _on_period_changed(self, *_args) -> None:
        if self._loading:
            return
        start, end = self.start_date.value(), self.end_date.value()
        for chip, a, b in self.chips:
            chip.setChecked(a == start and b == end)
        self.recalculate()

    def recalculate(self) -> None:
        self.slip, self.error = None, ""
        employee_id = self.employee.value()
        if employee_id is not None:
            try:
                self.slip = self.service.compute(employee_id, self.start_date.value(), self.end_date.value())
            except BusinessError as exc:
                self.error = str(exc)
            except Exception as exc:  # noqa: BLE001
                self.error = f"تعذّر الحساب: {exc}"
        self.show_slip()

    def show_slip(self) -> None:
        slip = self.slip
        self._show_employee(slip)
        for col, items in ((self.earn_col, EARNINGS), (self.ded_col, DEDUCTIONS)):
            for key, _label in items:
                if slip is None:
                    col.set(key, None)
                    continue
                note = ""
                if key == "basic":
                    note = "(من سجلّ الراتب)" if not slip.multi_month else f"({months_text(len(slip.months))})"
                elif key == "allowances":
                    note = "(سكن + مواصلات)"
                elif key == "leaves":
                    note = (f"({slip.counts.get(key, 0)} حركة)" if slip.counts.get(key) else "(راتب مقدم)")
                elif key in COUNT_KEYS:
                    note = f"({slip.counts.get(key, 0)} حركة)" if slip.counts.get(key) else "—"
                col.set(key, slip.amounts[key], note)
        self.earn_col.set_total(None if slip is None else slip.earnings)
        self.ded_col.set_total(None if slip is None else slip.deductions)
        self.net_label.setText("—" if slip is None else money_text(slip.net))
        self._paint_net(slip is not None and slip.net < 0)
        self.words_label.setText("" if slip is None else slip.words())
        self.basic_note.setText(self._note_html(slip))
        self.table.set_rows([] if slip is None else slip.movements)
        if slip is None:
            self.moves_label.setText("")
        else:
            dr, cr = slip.movement_earnings, slip.movement_deductions
            self.moves_label.setText(f"إجمالي الحركات ({len(slip.movements)}) — الاستحقاقات {money_text(dr)} · "
                                     f"الاستقطاعات {money_text(cr)}")
        values = [None] * 5 if slip is None else [v for _k, v in slip.summary_rows()]
        for box, value in zip(self.sum_boxes, values):
            box.set(value)
        ready = slip is not None
        self.payslip_button.setEnabled(ready and self.can("print"))
        self.statement_button.setEnabled(ready and self.can("print"))
        self.export_button.setEnabled(ready and self.can("export"))

    def _note_html(self, slip: Payslip | None) -> str:
        if self.error:
            return f"<span style='color:#B91C1C'>⚠ {self.error}</span>"
        if slip is None:
            return "ⓘ اكتب الفترة ثم اختر الموظف بأيقونة 🔍 لحساب راتبه."
        if not slip.multi_month:
            m = slip.months[0]
            return (f"ⓘ الراتب الأساسي <b>{money_text(m.basic)}</b> = الساري في <b>{m.label}</b> من «سجلّ الراتب» — "
                    "والبدلات و«أخرى» من ملف الموظف.")
        parts = " + ".join(f"{m.label}: <b>{money_text(m.basic)}</b>" for m in slip.months)
        return (f"ⓘ الفترة فيها <b>{months_text(len(slip.months))}</b>، ولكلّ شهر راتبه من «سجلّ الراتب»: {parts} = "
                f"<b>{money_text(slip.amounts['basic'])}</b> — والبدلات و«أخرى» × {len(slip.months)}.")

    def _show_employee(self, slip: Payslip | None) -> None:
        if slip is None:
            self.employee_strip.setText("")
            return
        e = slip.employee
        items = [("الكود", e.get("id")), ("الرقم الوظيفي", e.get("employee_no")), ("القسم", e.get("department_name")),
                 ("المهنة", e.get("profession_name")), ("نوع التعيين", e.get("employment_type_name")),
                 ("تاريخ التعيين", fmt_date(e.get("hire_date")))]
        chip = ("<span style='color:#6B7280'>{}</span> <b>{}</b>")
        self.employee_strip.setText("&nbsp;&nbsp;·&nbsp;&nbsp;".join(
            chip.format(k, v if v not in (None, "") else "—") for k, v in items))

    # ---- الطباعة -------------------------------------------------------------
    def _document(self, choices: PrintChoices) -> PayslipPrint:
        return PayslipPrint(self.slip, show_words=choices.shown("words"), show_signatures=choices.shown("signatures"),
                            show_summary=choices.shown("summary"), printed_by=SESSION.username or "")

    def payslip_html(self, choices: PrintChoices | None = None) -> str:
        return build_payslip_html(self._document(choices or self.payslip_choices()))

    def statement_html(self, choices: PrintChoices | None = None) -> str:
        return build_statement_html(self._document(choices or self.statement_choices()))

    def payslip_choices(self) -> PrintChoices:
        return PrintChoices("payslip", SESSION.username, PAYSLIP_SECTIONS)

    def statement_choices(self) -> PrintChoices:
        return PrintChoices("employee_statement", SESSION.username, STATEMENT_SECTIONS)

    def print_payslip(self) -> None:
        self._print("إيصال راتب", self.payslip_choices(), self.payslip_html)

    def print_statement(self) -> None:
        self._print("كشف حساب موظف", self.statement_choices(), self.statement_html)

    def _print(self, title: str, choices: PrintChoices, builder) -> None:  # noqa: ANN001
        if self.slip is None or not self.can("print"):
            return
        name = self.slip.employee.get("full_name") or ""
        dialog = PrintChoiceDialog(choices, subtitle=f"{title} — «{name}» {fmt_date(self.slip.start)} – "
                                                    f"{fmt_date(self.slip.end)}", parent=self,
                                   locked_note="الحساب والصافي")
        self.print_dialog = dialog
        html_print.warm_up()
        if dialog.exec() and dialog.action:
            self.run_print(title, dialog.action, choices, builder)

    def run_print(self, title: str, action: str, choices: PrintChoices, builder) -> None:  # noqa: ANN001
        if self.slip is None:
            return
        full = f"{title} {self.slip.employee.get('full_name') or ''}"
        try:
            self.service.require_print()
            page = builder(choices)
            if action == PREVIEW:
                html_print.preview_pdf(full, page)
            elif action == PDF:
                html_print.save_pdf_dialog(self, full, page, f"{html_print.safe_name(full)}.pdf")
            else:
                html_print.print_dialog(self, full, page)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "طباعة", exc)

    # ---- التصدير ---------------------------------------------------------------
    def export_rows(self) -> list[dict]:
        """حركات الفترة ثم البنود التسعة وتذييل الكشف (للإكسل)."""
        slip = self.slip
        if slip is None:
            return []
        rows = [dict(m) for m in slip.movements]
        rows.append({"statement": ""})
        for key, label in EARNINGS:
            rows.append({"statement": label, "dr": slip.amounts[key]})
        for key, label in DEDUCTIONS:
            rows.append({"statement": label, "cr": slip.amounts[key]})
        rows.append({"statement": ""})
        for label, value in slip.summary_rows():
            rows.append({"statement": label, "dr": value})
        return rows

    def export_excel(self, path: Path | None = None) -> bool:
        if self.slip is None or not self.can("export"):
            return False
        if path is None:
            name = f"كشف حساب {self.slip.employee.get('full_name') or ''}"
            chosen, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{html_print.safe_name(name)}.xlsx",
                                                    "Excel (*.xlsx)")
            if not chosen:
                return False
            path = Path(chosen)
        try:
            self.service.require_export()
            export_rows_to_excel(path, "كشف حساب موظف", EXPORT_COLUMNS, self.export_rows(), export_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر كشف الحساب ({len(self.slip.movements)} حركة).")
        return True


__all__ = ["EXPORT_COLUMNS", "MOVE_COLUMNS", "PayslipScreen", "shift_month"]
