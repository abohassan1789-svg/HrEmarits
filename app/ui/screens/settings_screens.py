"""شاشات «الإعدادات» الستّ — النموذج 1 الذي اختاره المستخدم (2026-12-11): شاشة مستقلّة لكلّ جدول بشكل شاشات
أحمد نور، وكلّها من صنف واحد ``SettingsScreen`` (لا تكرار للكود).

```
┌ ترويسة خضراء: 🏬 الأقسام ······································ المستخدم · التاريخ ┐
│ [جديد][تعديل][حفظ][إلغاء][حذف][تحديث][بحث F1][تصدير إكسل][📎 المرفقات][خروج]       (عرض) │
├ بيانات القسم ─────────────────────────┬ البحث والتسجيل ──────────────────────────┤
│ الرقم · اسم القسم*                     │ [اكتب أيّ جزء من الاسم…]                   │
│ (أنواع الأجازات: الخصم ◉ تخصم ○ لا تخصم) │ الرقم · الاسم · (الخصم) · الموظفون          │
├ الاستعمال ────────────────────────────┤                                           │
│ 👥 عدد الموظفين: 17 — لا يُحذف ما دام مستعملًا │ عدد السجلّات: N            [عرض المزيد] │
└───────────────────────────────────────┴───────────────────────────────────────────┘
```

* البيانات على اليمين ومعها **عدد ما يستعمل القيمة** (الموظفون، أو الأجازات لنوع الأجازة)؛ والبحث والقائمة على
  اليسار — **أوّل 300 + «عرض المزيد»**، والبحث **بأيّ جزء من الاسم** في القاعدة كلّها.
* الأزرار حسب صلاحيات كلّ شاشة في ``permission_registry`` (القسم ``set``)؛ و«بحث (F1)» يفتح نافذة البحث.
* الاسم لا يتكرّر (تنبيه فوريّ بجانب الحقل، والخدمة تتحقّق عند الحفظ)؛ والقيمة المستعملة لا تُحذف (رسالة بالعدد).
* كلّ شيء عبر ``SettingsService`` (الصلاحيات، وسجلّ التعديلات، و``row_version``، والمرفقات).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app.security.session import SESSION
from app.services.lookup_source import PAGE_SIZE
from app.services.settings_service import (DEDUCTED_TEXT, NOT_DEDUCTED_TEXT, SCREENS, SettingsScreenDef,
                                           SettingsService)
from app.ui.common import messages
from app.ui.common.base_screen import RIGHT, BaseScreen, align_form_right, export_rows_to_excel
from app.ui.common.data_table import DataTable, default_format
from app.ui.common.theme import (BADGE_BG, BADGE_BORDER, BG_READONLY, BORDER_CARD, BORDER_INPUT, GREEN, RED,
                                 TEXT, TEXT_MUTED, WARNING_BG, WARNING_TEXT, toolbar_button_style)

SEARCH_DELAY_MS = 250            # انتظار بعد آخر حرف قبل الاستعلام (لا استعلام مع كلّ حرف)
_PILLS = {DEDUCTED_TEXT: ("#087443", "#ECFDF3"), NOT_DEDUCTED_TEXT: ("#9A3412", "#FFF7ED")}


class SettingsScreen(BaseScreen):
    """الشاشة العامّة؛ وكلّ شاشة من الستّ صنف صغير يحدّد ``DEF`` فقط."""

    DEF: SettingsScreenDef
    MODULE = "set"
    EXIT_LAST = True
    SEARCH_PLACEHOLDER = "🔍 اكتب أيّ جزء من الاسم…"
    FORM_STRETCH, LIST_STRETCH = 1, 1
    search_delay_ms = SEARCH_DELAY_MS

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        d = cls.__dict__.get("DEF")
        if d is not None:                       # الثوابت التي تقرؤها الشاشة الأساسية من وصف الشاشة
            cls.TARGET, cls.TITLE, cls.ICON = d.target, d.title, d.icon
            cls.FORM_TITLE = f"بيانات {d.noun}"
            cls.ATTACH_ENTITY = d.entity
            cls.COLUMNS = [("id", "الرقم"), ("name", d.name_label)]
            if d.has_deduction:
                cls.COLUMNS.append(("deduction_text", "الخصم"))
            cls.COLUMNS.append(("usage_count", d.usage_column))

    def __init__(self, service: SettingsService | None = None, parent: QWidget | None = None) -> None:
        self.service = service or SettingsService(self.DEF)
        self.loaded: list[dict] = []
        self.total = 0
        self._search_timer: QTimer | None = None
        super().__init__(parent)
        self.setMinimumSize(1100, 640)
        if self.table.rows:                      # تُفتح الشاشة على أوّل سجلّ (كما في الأكسس والمرجع)
            self.table.select_index(0)
            self.load(self.table.rows[0]["id"])

    # ---- البناء ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.addWidget(self._build_header())
        root.addWidget(self._build_toolbar())
        content = QHBoxLayout()
        content.setSpacing(10)
        right = QVBoxLayout()
        right.setSpacing(10)
        form_box = QGroupBox(self.FORM_TITLE)
        form_box.setObjectName("formBox")
        self.build_form(form_box)
        align_form_right(form_box)
        right.addWidget(form_box)
        right.addWidget(self._build_usage_box(), 1)
        content.addLayout(right, self.FORM_STRETCH)               # من اليمين: الأوّل = اليمين
        content.addWidget(self._build_list_box(), self.LIST_STRETCH)
        root.addLayout(content, 1)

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
        layout.setContentsMargins(16, 9, 16, 9)
        layout.setSpacing(14)
        icon = QLabel(self.ICON)
        icon.setObjectName("hdrIcon")
        icon.setFixedSize(52, 52)
        icon.setAlignment(Qt.AlignCenter)
        title = QLabel(self.TITLE)
        title.setStyleSheet("font-size:28px; font-weight:900;")
        layout.addWidget(icon)
        layout.addWidget(title)
        layout.addStretch(1)
        self.user_meta = QLabel(f"👤 المستخدم: {SESSION.username or ''}")
        self.date_meta = QLabel(f"📅 {dt.date.today():%d/%m/%Y}")
        for meta in (self.user_meta, self.date_meta):
            meta.setObjectName("hdrMeta")
            layout.addWidget(meta)
        return header

    def _build_toolbar(self) -> QFrame:
        bar = super()._build_toolbar()
        layout: QHBoxLayout = bar.layout()
        self.lookup_button = self._button("بحث (F1)", "refresh", self.open_lookup)
        self.lookup_button.setToolTip(f"نافذة البحث في {self.TITLE} (F1)")
        # ترتيب النموذج 1 (كالموردين في أحمد نور): جديد، تعديل، حفظ، إلغاء، حذف، تحديث، بحث، تصدير، خروج —
        # و«📎 المرفقات» تُدرج قبل «خروج» من الشاشة الأساسية.
        while layout.count():
            layout.takeAt(0)
        for button in (self.new_button, self.edit_button, self.save_button, self.cancel_button,
                       self.delete_button, self.refresh_button, self.lookup_button, self.export_button,
                       self.exit_button):
            layout.addWidget(button)
        layout.addStretch(1)
        layout.addWidget(self.mode_badge)
        return bar

    def _build_list_box(self) -> QGroupBox:
        box = QGroupBox(self.LIST_TITLE)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 16, 10, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.SEARCH_PLACEHOLDER)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._schedule_search)
        layout.addWidget(self.search)
        self.table = DataTable(self.COLUMNS, formatter=self.format_cell)
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)   # الاسم يأخذ بقيّة العرض
        layout.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
        footer.addWidget(self.count_label, 1)
        self.more_button = QPushButton("عرض المزيد")
        self.more_button.setStyleSheet(toolbar_button_style("refresh"))
        self.more_button.setCursor(Qt.PointingHandCursor)
        self.more_button.clicked.connect(self.load_more)
        footer.addWidget(self.more_button)
        layout.addLayout(footer)
        return box

    def build_form(self, box: QGroupBox) -> None:
        grid = QGridLayout(box)
        grid.setContentsMargins(16, 14, 16, 10)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        def label(text: str, required: bool = False) -> QLabel:
            widget = QLabel(f"{text} <span style='color:{RED}'>*</span>" if required else text)
            widget.setTextFormat(Qt.RichText)
            widget.setAlignment(RIGHT)
            widget.setStyleSheet("font-weight:800;")
            return widget

        self.number = QLineEdit()
        self.number.setReadOnly(True)
        self.number.setFocusPolicy(Qt.NoFocus)
        self.number.setStyleSheet(f"background:{BG_READONLY};")
        self.name = QLineEdit()
        self.name.setMaxLength(self.DEF.table.name_max)
        self.name.textChanged.connect(self._check_name)
        self.name.returnPressed.connect(self.save)
        self.name_warning = QLabel("")
        self.name_warning.setStyleSheet(f"color:{WARNING_TEXT}; background:{WARNING_BG}; border-radius:5px; "
                                        "padding:3px 8px; font-weight:800;")
        self.name_warning.setVisible(False)
        grid.addWidget(label("الرقم"), 0, 0)
        grid.addWidget(self.number, 0, 1)
        grid.addWidget(label(self.DEF.name_label, required=True), 1, 0)
        grid.addWidget(self.name, 1, 1)
        grid.addWidget(self.name_warning, 2, 1)
        self.deduct_yes = self.deduct_no = None
        if self.DEF.has_deduction:
            # «تخصم / لا تخصم من الراتب» — متعاكسان كزرّي الأكسس z1 و z2.
            self.deduct_yes = QRadioButton("تخصم من الراتب")
            self.deduct_no = QRadioButton("لا تخصم من الراتب")
            self.deduct_group = QButtonGroup(self)
            self.deduct_group.addButton(self.deduct_yes)
            self.deduct_group.addButton(self.deduct_no)
            row = QHBoxLayout()
            row.setSpacing(24)
            row.addWidget(self.deduct_yes)
            row.addWidget(self.deduct_no)
            row.addStretch(1)
            grid.addWidget(label("الخصم"), 3, 0)          # اختياري كالأكسس
            grid.addLayout(row, 3, 1)
        grid.setColumnStretch(1, 1)

    def _build_usage_box(self) -> QGroupBox:
        box = QGroupBox("الاستعمال")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(14, 18, 14, 10)
        self.usage_card = QFrame()
        self.usage_card.setObjectName("usageCard")
        card = QHBoxLayout(self.usage_card)
        card.setContentsMargins(14, 10, 14, 10)
        card.setSpacing(12)
        icon = QLabel("👥")
        icon.setStyleSheet("font-size:22px; background:transparent;")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.usage_label = QLabel("")
        self.usage_label.setStyleSheet(f"color:{TEXT}; font-weight:900; background:transparent;")
        self.usage_hint = QLabel("")
        self.usage_hint.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700; background:transparent;")
        texts.addWidget(self.usage_label)
        texts.addWidget(self.usage_hint)
        card.addWidget(icon)
        card.addLayout(texts, 1)
        layout.addWidget(self.usage_card)
        layout.addStretch(1)
        self._show_usage(None)
        return box

    def _show_usage(self, record: dict | None) -> None:
        if not record or record.get("id") is None:
            self.usage_label.setText(f"عدد {self.DEF.usage_title}: —")
            self.usage_hint.setText("اختر سجلًّا من القائمة لترى استعماله")
            bg, border = BG_READONLY, BORDER_CARD
        else:
            used = int(record.get("usage_count") or 0)
            self.usage_label.setText(f"عدد {self.DEF.usage_title}: {used}")
            if used:
                self.usage_hint.setText("لا يُحذف ما دام مستعملًا — يمكن تعديل اسمه")
                bg, border = BADGE_BG, BADGE_BORDER
            else:
                self.usage_hint.setText("غير مستعمل — يمكن حذفه")
                bg, border = "#FFFFFF", BORDER_INPUT
        self.usage_card.setStyleSheet(f"QFrame#usageCard {{ background:{bg}; border:1px solid {border}; "
                                      "border-radius:8px; }")

    # ---- نقاط الشاشة الأساسية ----------------------------------------------
    def editable_widgets(self) -> list[QWidget]:
        return [w for w in (self.name, self.deduct_yes, self.deduct_no) if w is not None]

    def fetch_rows(self, keyword: str) -> list[dict]:
        return self.service.list_page(keyword, 0)

    def fetch_record(self, record_id: Any) -> dict | None:
        return self.service.get(int(record_id))

    def fill_form(self, record: dict) -> None:
        self.number.setText(str(record.get("id") or ""))
        self.name.blockSignals(True)
        self.name.setText(record.get("name") or "")
        self.name.blockSignals(False)
        self._set_deduction(True if record.get("is_deducted") else False if record.get("is_not_deducted") else None)
        self._set_name_warning("")
        self._show_usage(record)

    def clear_form(self) -> None:
        self.number.clear()
        self.name.blockSignals(True)
        self.name.clear()
        self.name.blockSignals(False)
        self._set_deduction(None)
        self._set_name_warning("")
        self._show_usage(None)

    def _set_deduction(self, value: bool | None) -> None:
        if self.deduct_yes is None:
            return
        self.deduct_group.setExclusive(False)             # حتى يمكن إلغاء الاختيارين (سجلّ لم يُختر فيه)
        self.deduct_yes.setChecked(value is True)
        self.deduct_no.setChecked(value is False)
        self.deduct_group.setExclusive(True)

    def deduction_choice(self) -> bool | None:
        if self.deduct_yes is None:
            return None
        if self.deduct_yes.isChecked():
            return True
        if self.deduct_no.isChecked():
            return False
        return None

    def collect(self) -> dict:
        payload: dict[str, Any] = {"name": self.name.text()}
        if self.DEF.has_deduction:
            payload["is_deducted"] = self.deduction_choice()
        return payload

    def save_record(self, payload: dict, record_id: Any) -> Any:
        if record_id is None:
            return self.service.create(payload)
        self.service.update(int(record_id), payload, expected_version=self.current_version)
        return int(record_id)

    def delete_record(self, record_id: Any) -> None:
        self.service.delete(int(record_id), expected_version=self.current_version)

    def set_mode(self, mode: str) -> None:
        super().set_mode(mode)
        self.number.setPlaceholderText("تلقائي" if mode == "new" else "")
        if mode in ("new", "edit"):
            self.name.setFocus()
        else:
            self._set_name_warning("")

    def update_extra_buttons(self) -> None:
        idle = self.mode == "view"
        self.lookup_button.setEnabled(idle and self.can("view"))
        self.more_button.setEnabled(idle and len(self.loaded) < self.total)

    def format_cell(self, key: str, value: Any, row: dict) -> str:
        if key == "usage_count":
            return str(int(value or 0))
        return default_format(key, value, row)

    # ---- القائمة: أوّل 300 + «عرض المزيد» --------------------------------------
    def _schedule_search(self) -> None:
        if self.search_delay_ms <= 0:
            self.refresh_list()
            return
        if self._search_timer is None:
            self._search_timer = QTimer(self)
            self._search_timer.setSingleShot(True)
            self._search_timer.timeout.connect(self.refresh_list)
        self._search_timer.start(self.search_delay_ms)

    def refresh_list(self) -> None:
        self._attach_counts = None                 # تُحمَّل أعداد المرفقات من جديد عند أوّل عرض لسجلّ
        text = self.search.text().strip()
        try:
            self.loaded = self.service.list_page(text, 0)
            self.total = self.service.count(text)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل البيانات", exc)
            self.loaded, self.total = [], 0
        self._show_rows()

    def load_more(self) -> int:
        """يجلب الـ 300 التالية ويضيفها إلى القائمة؛ ويُعيد عدد ما أُضيف."""
        if len(self.loaded) >= self.total:
            return 0
        try:
            more = self.service.list_page(self.search.text().strip(), len(self.loaded))
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل البيانات", exc)
            return 0
        self.loaded += more
        self._show_rows()
        return len(more)

    def _show_rows(self) -> None:
        self.table.blockSignals(True)
        self.table.set_rows(self.loaded)
        self._paint_pills()
        if self.current_id is not None and self.mode == "view":
            self.table.select_id(self.current_id)
        self.table.blockSignals(False)
        shown = len(self.loaded)
        self.count_label.setText(f"عدد السجلّات: {self.total}" if shown >= self.total
                                 else f"المعروض {shown} من {self.total}")
        if hasattr(self, "lookup_button"):
            self.update_extra_buttons()

    def _paint_pills(self) -> None:
        """عمود «الخصم» في أنواع الأجازات: «تخصم» أخضر و«لا تخصم» برتقالي (كالنموذج)."""
        keys = [k for k, _t in self.COLUMNS]
        if "deduction_text" not in keys:
            return
        column = keys.index("deduction_text")
        for r, row in enumerate(self.loaded):
            colors = _PILLS.get(row.get("deduction_text") or "")
            item = self.table.item(r, column)
            if colors and item is not None:
                item.setForeground(QColor(colors[0]))
                item.setBackground(QColor(colors[1]))

    # ---- التحقّق الفوري -------------------------------------------------------
    def _check_name(self) -> None:
        if self.mode not in ("new", "edit"):
            self._set_name_warning("")
            return
        try:
            taken = self.service.name_taken(self.name.text(), self.current_id)
        except Exception:  # noqa: BLE001 — التحقّق الفوري لا يوقف الكتابة (والحفظ يتحقّق مرّة أخرى)
            taken = False
        self._set_name_warning(f"⚠ {self.DEF.name_label} موجود من قبل" if taken else "")

    def _set_name_warning(self, text: str) -> None:
        self.name_warning.setText(text)
        self.name_warning.setVisible(bool(text))

    # ---- الحذف -----------------------------------------------------------------
    def delete(self) -> None:
        """القيمة المستعملة لا تُحذف: الرسالة بالعدد مباشرةً (دون سؤال «هل تريد الحذف؟»)."""
        if self.current_id is None or not self.can("delete"):
            return
        try:
            record = self.service.get(int(self.current_id))
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر الحذف", exc)
            return
        if record and record.get("usage_count"):
            self._show_usage(record)
            messages.warn(self, "تعذّر الحذف", self.service.in_use_message(record["name"], record["usage_count"]))
            return
        index = max(self.table.selected_index(), 0)
        super().delete()
        if self.current_id is None and self.table.rows:          # بعد الحذف: السجلّ التالي (أو الأخير)
            index = min(index, len(self.table.rows) - 1)
            self.table.select_index(index)
            self.load(self.table.rows[index]["id"])

    def cancel(self) -> None:
        super().cancel()
        if self.current_id is None and self.table.rows:          # إلغاء «جديد» ← أوّل سجلّ
            self.table.select_index(0)
            self.load(self.table.rows[0]["id"])

    # ---- البحث (F1) والتصدير ---------------------------------------------------
    def make_lookup_dialog(self):  # noqa: ANN201 - LookupDialog
        from app.ui.dialogs.lookup_dialog import LookupDialog

        dialog = LookupDialog(self.TITLE, self.COLUMNS, formatter=self.format_cell, parent=self,
                              source=self.service.source(), stretch_key="name")
        dialog.search.setPlaceholderText(f"🔍 اكتب أيّ جزء من {self.DEF.name_label}…")
        if self.current_id is not None:
            dialog.table.select_id(self.current_id)
        return dialog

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
            if not self.table.select_id(dialog.selected_id):
                self.table.blockSignals(True)
                self.table.clearSelection()
                self.table.blockSignals(False)

    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{self.TITLE}.xlsx", "Excel (*.xlsx)")
        if path:
            self.export_to(Path(path))

    def export_to(self, path: Path) -> bool:
        """كلّ السجلّات (لا الصفحة المعروضة فقط)."""
        try:
            rows = self.service.export_rows()
            export_rows_to_excel(path, self.TITLE, self.COLUMNS, rows, self.format_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return False
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(rows)} سجلًّا.")
        return True


# ---- الشاشات الستّ ------------------------------------------------------------------
class DepartmentsScreen(SettingsScreen):
    DEF = SCREENS["departments"]


class ProfessionsScreen(SettingsScreen):
    DEF = SCREENS["professions"]


class EmploymentTypesScreen(SettingsScreen):
    DEF = SCREENS["employment_types"]


class NationalitiesScreen(SettingsScreen):
    DEF = SCREENS["nationalities"]


class EmployeeStatusesScreen(SettingsScreen):
    DEF = SCREENS["employee_statuses"]


class LeaveTypesScreen(SettingsScreen):
    DEF = SCREENS["leave_types"]


SCREEN_CLASSES: dict[str, type[SettingsScreen]] = {cls.DEF.target: cls for cls in (
    DepartmentsScreen, ProfessionsScreen, EmploymentTypesScreen, NationalitiesScreen, EmployeeStatusesScreen,
    LeaveTypesScreen)}

__all__ = ["SettingsScreen", "SCREEN_CLASSES", "DepartmentsScreen", "ProfessionsScreen", "EmploymentTypesScreen",
           "NationalitiesScreen", "EmployeeStatusesScreen", "LeaveTypesScreen", "PAGE_SIZE"]
