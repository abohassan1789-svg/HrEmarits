"""شاشة «سجلّ التعديلات» — شاشة جديدة (ليست في Itec) على نمط شاشة «سجلّ الدخول» (تصفية في الأعلى + جدول).

تعرض ``sec.audit_log``: من فعل ماذا ومتى، ومن أيّ جهاز، والقيم قبل التعديل وبعده.
للقراءة فقط (والقاعدة نفسها تمنع تعديل السجلّ أو حذفه). على الشاشة الأساسية:

* في الأعلى: التصفية في سطر واحد (المستخدم، والعملية، ونوع السجلّ، ومن، وإلى) وتحتها البحث.
* الجدول: الوقت، والمستخدم، والعملية، ونوع السجلّ، والسجلّ، وملخّص التغييرات، والجهاز.
* على اليسار: «تفاصيل التعديل» للسطر المختار — كلّ تغيير في سطر (القيمة القديمة ← الجديدة).
* شريط الأدوات: تحديث / تصدير إكسل / خروج (بحسب الصلاحية).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.services.audit_service import ACTION_NAMES, AuditService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.common.base_screen import BaseScreen
from app.ui.common.data_table import default_format
from app.ui.common.theme import GREEN, RED

LIMIT = 1000
ACTION_COLORS = {"create": GREEN, "delete": RED, "deactivate": RED, "activate": GREEN}
NO_SELECTION = "اختر سطرًا من الجدول لعرض تفاصيله."


class AuditLogScreen(BaseScreen):
    MODULE = "sys"
    TARGET = "audit_log"
    TITLE = "سجلّ التعديلات"
    ICON = "📜"
    FORM_TITLE = "تفاصيل التعديل"
    LIST_TITLE = "سجلّ التعديلات"
    SEARCH_PLACEHOLDER = "🔍 بحث بالمستخدم / السجلّ / الجهاز…"
    COLUMNS = [("occurred_at", "الوقت"), ("user_display", "المستخدم"), ("action_ar", "العملية"),
               ("entity_label", "نوع السجلّ"), ("record_label", "السجلّ"), ("summary", "التغييرات"),
               ("device_name", "الجهاز")]

    def __init__(self, audit: AuditService | None = None, users: UserService | None = None,
                 parent: QWidget | None = None) -> None:
        self.audit = audit or AuditService()
        self.users = users or UserService(self.audit.repository.db)
        self._ready = False                      # التصفية قيد البناء ← لا يُحمَّل مرّتين
        super().__init__(parent)
        self._ready = True
        self.setMinimumSize(1100, 600)
        self.refresh_list()

    # ---- البناء ------------------------------------------------------------
    def build_form(self, box: QGroupBox) -> None:
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 16, 10, 8)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText(NO_SELECTION)
        self.details.setStyleSheet("QPlainTextEdit { font-size:15px; font-weight:700; }")
        layout.addWidget(self.details, 1)

    def arrange_content(self, content: QHBoxLayout, form_box: QGroupBox, list_box: QGroupBox) -> None:
        content.addWidget(list_box, 3)            # الجدول على اليمين
        content.addWidget(form_box, 1)            # والتفاصيل على يساره

    def add_list_filters(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.user_filter = QComboBox()
        self.user_filter.addItem("الكلّ", None)
        try:
            for user in self.users.list_users(include_inactive=True):
                label = user["username"] + (f" — {user['full_name']}" if user.get("full_name") else "")
                self.user_filter.addItem(label, int(user["id"]))
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل المستخدمين", exc)
        self.action_filter = QComboBox()
        self.action_filter.addItem("الكلّ", None)
        for code, name in ACTION_NAMES.items():
            self.action_filter.addItem(name, code)
        self.entity_filter = QComboBox()
        self.entity_filter.addItem("الكلّ", None)
        try:
            for kind in self.audit.list_entity_kinds():
                self.entity_filter.addItem(kind.get("entity_label") or kind["entity"], kind["entity"])
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل أنواع السجلّات", exc)
        today = QDate.currentDate()
        self.date_from = self._date_edit(QDate(today.year(), today.month(), 1))   # أوّل الشهر
        self.date_to = self._date_edit(today)
        for text, widget, stretch in (("المستخدم", self.user_filter, 3), ("العملية", self.action_filter, 2),
                                      ("نوع السجلّ", self.entity_filter, 2),
                                      ("من", self.date_from, 2), ("إلى", self.date_to, 2)):
            label = QLabel(text)
            label.setStyleSheet("font-weight:800;")
            row.addWidget(label)
            row.addWidget(widget, stretch)
        layout.insertLayout(0, row)               # التصفية فوق البحث
        for combo in (self.user_filter, self.action_filter, self.entity_filter):
            combo.currentIndexChanged.connect(self.refresh_list)
        self.date_from.dateChanged.connect(self.refresh_list)
        self.date_to.dateChanged.connect(self.refresh_list)

    @staticmethod
    def _date_edit(value: QDate) -> QDateEdit:
        edit = QDateEdit(value)
        edit.setCalendarPopup(True)
        # الاتجاه من اليمين يقلب ترتيب أجزاء التاريخ ← يُضبط الاتجاه **قبل** التنسيق.
        edit.setLayoutDirection(Qt.LeftToRight)
        edit.setDisplayFormat("dd/MM/yyyy")
        return edit

    # ---- البيانات ----------------------------------------------------------
    def filters(self) -> dict[str, Any]:
        start, end = self.date_from.date(), self.date_to.date()
        if start > end:
            start, end = end, start
        return {"user_id": self.user_filter.currentData(), "action": self.action_filter.currentData(),
                "entity": self.entity_filter.currentData(),
                "date_from": start.toPython(), "date_to": end.toPython()}

    def fetch_rows(self, keyword: str) -> list[dict]:
        if not getattr(self, "_ready", False):
            return []
        return self.audit.list_entries(keyword=keyword, limit=LIMIT, **self.filters())

    def fetch_record(self, record_id: Any) -> dict | None:
        return next((r for r in self.table.rows if r.get("id") == record_id), None)

    def fill_form(self, record: dict) -> None:
        head = [f"الوقت: {self.format_cell('occurred_at', record.get('occurred_at'), record)}",
                f"المستخدم: {record.get('user_display') or '—'}",
                f"العملية: {record.get('action_ar', '')}",
                f"نوع السجلّ: {record.get('entity_label') or record.get('entity', '')}",
                f"السجلّ: {record.get('record_label') or record.get('entity_id') or '—'}",
                f"الجهاز: {record.get('device_name') or '—'}"]
        lines = record.get("change_lines") or ["(لا تفاصيل)"]
        self.details.setPlainText("\n".join(head) + "\n\nالتغييرات:\n" + "\n".join(f"• {x}" for x in lines))

    def clear_form(self) -> None:
        self.details.clear()

    def format_cell(self, key: str, value: Any, row: dict) -> str:
        if key == "occurred_at" and value is not None:
            return value.astimezone().strftime("%d-%m-%Y %I:%M %p").replace("AM", "ص").replace("PM", "م")
        if key == "summary" and not value:
            return "—"
        return default_format(key, value, row)

    def refresh_list(self) -> None:
        super().refresh_list()
        rows = self.table.rows
        action_col = [k for k, _t in self.COLUMNS].index("action_ar")
        bold = QFont()
        bold.setBold(True)
        for r, row in enumerate(rows):
            item = self.table.item(r, action_col)
            if item is None:
                continue
            item.setFont(bold)
            color = ACTION_COLORS.get(row.get("action"))
            if color:
                item.setForeground(QBrush(QColor(color)))
        text = f"عدد السجلّات المعروضة: {len(rows)}"
        if len(rows) >= LIMIT:
            text += f"  (أوّل {LIMIT} فقط — ضيِّق التصفية)"
        self.count_label.setText(text)
