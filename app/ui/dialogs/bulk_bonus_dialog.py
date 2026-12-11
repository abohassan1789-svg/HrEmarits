"""نافذة «صرف مكافأة جماعي» — مثل «الغياب الجماعي» (البديل أ)، قرار المستخدم 2026-12-11.

```
┌ 👥 صرف مكافأة جماعي ──────────────────────────────────────────────────────────────────────┐
│ التاريخ [..]  مبلغ المكافأة [200]  [✔ تطبيق على المحدَّدين]  ملاحظات [.................]     │
│ القسم [الكلّ ▾]  المهنة [الكلّ ▾]  [🔍 الكود أو الرقم الوظيفي أو الاسم]  ☐ المحدَّدون فقط     │
│ ☐ تحديد كلّ المعروضين                                           المعروض N من M · المحدَّد K │
│ ✓ · الكود · الرقم الوظيفي · اسم الموظف · القسم · المهنة · إجمالي الراتب · مبلغ المكافأة      │
│                                                                        [عرض المزيد]       │
│ [الموظفون المحدَّدون K] [إجمالي المكافآت]                      [إلغاء] [حفظ المكافآت]      │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

* **تشيك بوكس لكلّ موظف**؛ وتحديد موظف يعطيه **المبلغ الافتراضي** المكتوب فوق، و**مبلغ أيّ موظف يُعدَّل في
  الجدول** (الخانة المعدّلة بالأزرق)؛ و«تطبيق على المحدَّدين» يعطي الكلّ المبلغ الافتراضي.
* الفلاتر مجتمعة (القسم · المهنة · بحث) في القاعدة كلّها، وأوّل 300 + «عرض المزيد»؛ والتحديد يبقى عند تغيير الفلتر.
* **الموظف المسجَّلة له مكافأة في التاريخ نفسه** يظهر بالبرتقالي مع تنبيه (يمكن تحديده رغم ذلك).
* «إجمالي الراتب» للاسترشاد فقط.
* «حفظ» = قيد مستقلّ لكلّ موظف محدَّد بأرقام متتالية، والكلّ أو لا شيء (``BonusService.create_bulk``).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QDoubleValidator
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from app.services.bonus_service import MAX_AMOUNT, BonusService, BulkCandidateSource
from app.ui.common import messages
from app.ui.common.base_screen import RIGHT
from app.ui.common.date_field import NullableDateEdit
from app.ui.common.search_combo import MISSING, SearchCombo
from app.ui.common.theme import GREEN, GREEN_DARK, TEXT_MUTED, button_style

SEARCH_DELAY_MS = 250
DIALOG_SIZE = (1180, 700)
TITLE = "صرف مكافأة جماعي"
COLUMNS = ["", "الكود", "الرقم الوظيفي", "اسم الموظف", "القسم", "المهنة", "إجمالي الراتب", "مبلغ المكافأة"]
CHECK, CODE, EMP_NO, NAME, DEPT, PROF, SALARY, AMOUNT = range(8)
ROW_ON, ROW_WARN = QColor("#F0FAF4"), QColor("#FFF7ED")
EDITED_BG, EDITED_FG = QColor("#EFF6FF"), QColor("#1D4ED8")


def money(value: Any) -> str:
    return f"{float(value or 0):,.2f}"


def parse_money(text: str) -> float | None:
    try:
        value = float(str(text).replace(",", "").strip())
    except ValueError:
        return None
    return round(value, 2) if 0 < value <= MAX_AMOUNT else None


class BulkBonusDialog(QDialog):
    def __init__(self, service: BonusService, parent: QWidget | None = None, today: dt.date | None = None,
                 search_delay_ms: int = SEARCH_DELAY_MS) -> None:
        super().__init__(parent)
        self.service = service
        self.source = BulkCandidateSource(service)
        self.today = today or dt.date.today()
        self.selected: dict[int, float] = {}        # الموظف ← مبلغه
        self.edited: set[int] = set()               # مبالغ عُدِّلت يدويًّا (بالأزرق)
        self.known: dict[int, dict] = {}
        self.loaded: list[dict] = []
        self.total = 0
        self.on_date: dict[int, float] = {}
        self.created_ids: list[int] = []
        self._painting = False
        self.setWindowTitle(TITLE)
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(*DIALOG_SIZE)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(max(0, search_delay_ms))
        self._timer.timeout.connect(self.reload)
        self._build()
        self._refresh_on_date()
        self.reload()

    # ---- البناء ------------------------------------------------------------
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QFrame()
        head.setObjectName("bulkHead")
        head.setStyleSheet(f"QFrame#bulkHead {{ background:{GREEN}; }} QLabel {{ color:#FFFFFF; "
                           "background:transparent; }")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 9, 16, 9)
        title = QLabel(f"👥 {TITLE}")
        title.setStyleSheet("font-size:20px; font-weight:900;")
        hint = QLabel("حدِّد الموظفين، واكتب مبلغ المكافأة فوق (ويُعدَّل لأيّ موظف في الجدول)، ثم «حفظ»")
        hint.setStyleSheet("font-size:12px; font-weight:700;")
        hl.addWidget(title)
        hl.addSpacing(14)
        hl.addWidget(hint, 1)
        root.addWidget(head)

        body = QVBoxLayout()
        body.setContentsMargins(14, 10, 14, 8)
        body.setSpacing(8)
        root.addLayout(body, 1)

        # الإعدادات: التاريخ والمبلغ الافتراضي والملاحظة المشتركة
        settings = QFrame()
        settings.setObjectName("bulkSet")
        settings.setStyleSheet("QFrame#bulkSet { background:#FFFFFF; border:1px solid #BFE6CF; border-radius:8px; }")
        sl = QHBoxLayout(settings)
        sl.setContentsMargins(12, 8, 12, 8)
        sl.setSpacing(10)
        self.date = NullableDateEdit()
        self.date.set_value(self.today)
        self.date.setFixedWidth(150)
        self.date.dateChanged.connect(self._on_date_changed)
        self.default_amount = QLineEdit("")
        self.default_amount.setPlaceholderText("0.00")
        validator = QDoubleValidator(0, MAX_AMOUNT, 2, self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        self.default_amount.setValidator(validator)
        self.default_amount.setFixedWidth(120)
        self.default_amount.setAlignment(Qt.AlignCenter)
        self.default_amount.setStyleSheet(f"QLineEdit {{ border:2px solid {GREEN}; font-size:17px; font-weight:900; "
                                          f"color:{GREEN}; }}")
        self.apply_button = QPushButton("✔ تطبيق على المحدَّدين")
        self.apply_button.setCursor(Qt.PointingHandCursor)
        self.apply_button.setStyleSheet(button_style(GREEN, GREEN_DARK))
        self.apply_button.setToolTip("يعطي كلّ الموظفين المحدَّدين المبلغ المكتوب (ويلغي التعديلات الفردية)")
        self.apply_button.clicked.connect(self.apply_default)
        self.notes = QLineEdit()
        self.notes.setMaxLength(150)
        self.notes.setPlaceholderText("ملاحظة مشتركة لكلّ القيود (اختياري)")
        for text, widget in (("التاريخ *", self.date), ("مبلغ المكافأة *", self.default_amount)):
            sl.addWidget(self._label(text))
            sl.addWidget(widget)
        sl.addWidget(self.apply_button)
        sl.addSpacing(8)
        sl.addWidget(self._label("ملاحظات"))
        sl.addWidget(self.notes, 1)
        body.addWidget(settings)

        # الفلاتر
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.department = self._ref_combo("hr.departments", "القسم")
        self.profession = self._ref_combo("hr.professions", "المهنة")
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 الكود أو الرقم الوظيفي أو أيّ جزء من الاسم…")
        self.search.textChanged.connect(lambda _t: self._timer.start())
        self.only_selected = QCheckBox("المحدَّدون فقط")
        self.only_selected.toggled.connect(lambda _c: self.reload())
        filters.addWidget(self._label("القسم"))
        filters.addWidget(self.department)
        filters.addWidget(self._label("المهنة"))
        filters.addWidget(self.profession)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.only_selected)
        body.addLayout(filters)

        bar = QHBoxLayout()
        self.select_all = QCheckBox("تحديد كلّ المعروضين")
        self.select_all.setTristate(False)
        self.select_all.clicked.connect(self._on_select_all)
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        bar.addWidget(self.select_all)
        bar.addStretch(1)
        bar.addWidget(self.count_label)
        body.addLayout(bar)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                   | QAbstractItemView.AnyKeyPressed | QAbstractItemView.SelectedClicked)
        self.table.setAlternatingRowColors(False)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignCenter)
        for column in range(len(COLUMNS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(NAME, QHeaderView.Stretch)
        self.table.itemChanged.connect(self._on_item_changed)
        body.addWidget(self.table, 1)

        more_row = QHBoxLayout()
        self.more_button = QPushButton("عرض المزيد")
        self.more_button.setCursor(Qt.PointingHandCursor)
        self.more_button.setStyleSheet(
            f"QPushButton {{ background:#FFFFFF; color:{GREEN}; border:1px solid #BFE6CF; border-radius:7px; "
            "padding:4px 14px; font-weight:900; } QPushButton:disabled { color:#AEB6C0; border-color:#E2E8F0; }")
        self.more_button.clicked.connect(self.load_more)
        more_row.addStretch(1)
        more_row.addWidget(self.more_button)
        body.addLayout(more_row)

        footer = QFrame()
        footer.setObjectName("bulkFoot")
        footer.setStyleSheet("QFrame#bulkFoot { background:#FFFFFF; border-top:1px solid #E2E8F0; }")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(14, 8, 14, 8)
        fl.setSpacing(8)
        self.total_selected = self._total_box("الموظفون المحدَّدون", "#087443", "#ECFDF3", "#B7E4C7")
        self.total_value = self._total_box("إجمالي المكافآت", "#1D4ED8", "#EFF6FF", "#BFDBFE")
        for box in (self.total_selected, self.total_value):
            fl.addWidget(box)
        fl.addStretch(1)
        self.cancel_button = QPushButton("✖ إلغاء")
        self.cancel_button.setStyleSheet(button_style("#6B7280", "#4B5563"))
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton("💾 حفظ المكافآت")
        self.save_button.setStyleSheet(button_style(GREEN, GREEN_DARK))
        self.save_button.clicked.connect(self.save)
        for button in (self.cancel_button, self.save_button):
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(38)
            fl.addWidget(button)
        root.addWidget(footer)
        self._update_totals()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-weight:800;")
        return label

    def _ref_combo(self, table: str, label: str) -> SearchCombo:
        combo = SearchCombo(placeholder="الكلّ")
        combo.setMinimumWidth(170)
        combo.set_source(self.service.reference_source(table, label), text_fn=lambda r: r.get("name") or "")
        combo.set_value(None)
        combo.currentIndexChanged.connect(lambda _i: self._timer.start())
        combo.lineEdit().editingFinished.connect(self._timer.start)
        return combo

    @staticmethod
    def _total_box(title: str, color: str, bg: str, border: str) -> QLabel:
        box = QLabel()
        box.setTextFormat(Qt.RichText)
        box.setStyleSheet(f"background:{bg}; border:1px solid {border}; border-radius:8px; padding:5px 12px; "
                          f"color:{color};")
        box.setProperty("title", title)
        return box

    @staticmethod
    def _set_total(box: QLabel, value: str) -> None:
        box.setText(f"<span style='color:#6B7280; font-size:12px'>{box.property('title')}</span>&nbsp;&nbsp;"
                    f"<span style='font-size:17px; font-weight:900'>{value}</span>")

    # ---- الفلاتر والتحميل -------------------------------------------------------
    @staticmethod
    def _combo_value(combo: SearchCombo) -> int | None:
        if not combo.currentText().strip():
            return None
        value = combo.value()
        return None if value is MISSING else value

    def filters(self) -> dict[str, Any]:
        out: dict[str, Any] = {"department_id": self._combo_value(self.department),
                               "profession_id": self._combo_value(self.profession),
                               "text": self.search.text().strip()}
        if self.only_selected.isChecked():
            out["ids"] = sorted(self.selected)
        return out

    def reload(self) -> None:
        self._timer.stop()
        try:
            filters = self.filters()
            self.total = self.source.count(filters)
            self.loaded = self.source.fetch(filters, 0)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل الموظفين", exc)
            self.total, self.loaded = 0, []
        self._paint()

    def load_more(self) -> int:
        if len(self.loaded) >= self.total:
            return 0
        try:
            rows = self.source.fetch(self.filters(), len(self.loaded))
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل الموظفين", exc)
            return 0
        self.loaded += rows
        self._paint()
        return len(rows)

    def _on_date_changed(self, *_args) -> None:
        self._refresh_on_date()
        self._paint()

    def _refresh_on_date(self) -> None:
        try:
            self.on_date = self.service.bonuses_on(self.date.value())
        except Exception:  # noqa: BLE001 - التنبيه للعرض فقط
            self.on_date = {}

    # ---- الجدول -------------------------------------------------------------------
    def default_value(self) -> float | None:
        return parse_money(self.default_amount.text())

    def _item(self, text: str, align: Qt.AlignmentFlag = Qt.AlignCenter, editable: bool = False) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setTextAlignment(align)
        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if editable:
            flags |= Qt.ItemIsEditable
        item.setFlags(flags)
        return item

    def _paint(self) -> None:
        self._painting = True
        try:
            self.table.setRowCount(len(self.loaded))
            for r, row in enumerate(self.loaded):
                eid = int(row["id"])
                self.known[eid] = row
                on = eid in self.selected
                warn = eid in self.on_date
                check = self._item("")
                check.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                check.setCheckState(Qt.Checked if on else Qt.Unchecked)
                check.setData(Qt.UserRole, eid)
                name = row.get("full_name") or ""
                if warn:
                    name += f"   ⚠ له مكافأة في هذا التاريخ ({money(self.on_date[eid])})"
                amount = self.selected.get(eid)
                cells = [check, self._item(str(eid)), self._item("" if row.get("employee_no") is None
                                                                 else str(row["employee_no"])),
                         self._item(name, RIGHT), self._item(row.get("department_name") or "—"),
                         self._item(row.get("profession_name") or "—", RIGHT),
                         self._item(money(row.get("total_salary"))),
                         self._item(money(amount) if amount is not None else "", editable=True)]
                bg = ROW_WARN if warn else ROW_ON if on else None
                for c, item in enumerate(cells):
                    if bg is not None:
                        item.setBackground(bg)
                    self.table.setItem(r, c, item)
                if eid in self.edited and on:
                    cells[AMOUNT].setBackground(EDITED_BG)
                    cells[AMOUNT].setForeground(EDITED_FG)
                if warn:
                    cells[NAME].setForeground(QColor("#9A3412"))
                    cells[NAME].setToolTip(f"مسجَّلة له مكافأة في {self.date.value():%d/%m/%Y} — تأكّد أنّها ليست "
                                           "تكرارًا")
        finally:
            self._painting = False
        shown = [int(r["id"]) for r in self.loaded]
        self.select_all.setChecked(bool(shown) and all(e in self.selected for e in shown))
        self.count_label.setText(f"المعروض {len(self.loaded)} من {self.total} · المحدَّد {len(self.selected)}")
        self.more_button.setEnabled(len(self.loaded) < self.total)
        self._update_totals()

    def row_of(self, employee_id: int) -> int:
        return next((i for i, r in enumerate(self.loaded) if int(r["id"]) == int(employee_id)), -1)

    def _need_default(self) -> None:
        messages.warn(self, TITLE, "اكتب مبلغ المكافأة فوق أوّلًا (رقم أكبر من صفر).")

    def set_checked(self, employee_id: int, on: bool) -> bool:
        """تحديد موظف (بالمبلغ الافتراضي) أو إلغاؤه — يُعيد False إن كان المبلغ الافتراضي غير صالح."""
        employee_id = int(employee_id)
        if on:
            if employee_id not in self.selected:
                amount = self.default_value()
                if amount is None:
                    self._need_default()
                    self._paint()
                    return False
                self.selected[employee_id] = amount
                self.edited.discard(employee_id)
        else:
            self.selected.pop(employee_id, None)
            self.edited.discard(employee_id)
        self._paint()
        return True

    def set_amount(self, employee_id: int, text: str) -> bool:
        """مبلغ موظف في الجدول (يُحدَّد إن لم يكن محدَّدًا) — الرقم غير الصالح يُرجع القيمة السابقة."""
        employee_id = int(employee_id)
        amount = parse_money(text)
        if amount is None:
            if str(text).strip():
                messages.warn(self, TITLE, "مبلغ المكافأة يجب أن يكون رقمًا أكبر من صفر.")
            self._paint()
            return False
        self.selected[employee_id] = amount
        if amount != self.default_value():
            self.edited.add(employee_id)
        else:
            self.edited.discard(employee_id)
        self._paint()
        return True

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._painting:
            return
        row = item.row()
        if not 0 <= row < len(self.loaded):
            return
        eid = int(self.loaded[row]["id"])
        if item.column() == CHECK:
            on = item.checkState() == Qt.Checked
            if on != (eid in self.selected):
                QTimer.singleShot(0, lambda: self.set_checked(eid, on))
        elif item.column() == AMOUNT:
            text = item.text()
            QTimer.singleShot(0, lambda: self.set_amount(eid, text))

    def _on_select_all(self, checked: bool) -> None:
        if checked:
            amount = self.default_value()
            if amount is None:
                self._need_default()
                self._paint()
                return
            for row in self.loaded:
                self.selected.setdefault(int(row["id"]), amount)
        else:
            for row in self.loaded:
                self.selected.pop(int(row["id"]), None)
                self.edited.discard(int(row["id"]))
        self._paint()

    def apply_default(self) -> None:
        """«تطبيق على المحدَّدين»: كلّ المحدَّدين يأخذون المبلغ المكتوب فوق."""
        amount = self.default_value()
        if amount is None:
            messages.warn(self, TITLE, "اكتب مبلغ المكافأة فوق (رقم أكبر من صفر).")
            return
        for eid in self.selected:
            self.selected[eid] = amount
        self.edited.clear()
        self._paint()

    # ---- الإجماليات والحفظ ----------------------------------------------------------
    def totals(self) -> tuple[int, float]:
        return len(self.selected), round(sum(self.selected.values()), 2)

    def _update_totals(self) -> None:
        count, value = self.totals()
        self._set_total(self.total_selected, str(count))
        self._set_total(self.total_value, money(value))
        self.save_button.setText(f"💾 حفظ المكافآت ({count} قيدًا)" if count else "💾 حفظ المكافآت")
        self.save_button.setEnabled(count > 0)

    def lines(self) -> list[tuple[int, float]]:
        order = {int(r["id"]): i for i, r in enumerate(self.loaded)}
        return sorted(self.selected.items(), key=lambda x: (order.get(x[0], 10**9), x[0]))

    def save(self) -> None:
        date = self.date.value()
        if date is None:
            messages.warn(self, TITLE, "التاريخ مطلوب.")
            return
        lines = self.lines()
        if not lines:
            messages.warn(self, TITLE, "حدِّد موظفًا واحدًا على الأقلّ.")
            return
        count, value = self.totals()
        dups = [e for e, _a in lines if e in self.on_date]
        text = f"سيُسجَّل {count} قيدًا بتاريخ {date:%d/%m/%Y}\nإجمالي المكافآت: {money(value)}"
        if dups:
            text += f"\n\n⚠ منهم {len(dups)} لهم مكافأة مسجَّلة في التاريخ نفسه."
        if not messages.ask_yes_no(self, "حفظ المكافآت الجماعية", text + "\n\nهل تريد الحفظ؟"):
            return
        try:
            self.created_ids = self.service.create_bulk(date, lines, self.notes.text())
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر الحفظ", exc)
            return
        messages.info(self, TITLE, f"تمّ تسجيل {len(self.created_ids)} قيدًا بنجاح.")
        self.accept()


__all__ = ["BulkBonusDialog", "COLUMNS", "parse_money"]
