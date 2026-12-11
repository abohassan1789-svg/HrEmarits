"""الشاشة الأساسية (Base Screen) — منقولة من Itec كما هي (شكل Itec للشاشات).

```
┌──────────────────────────────────────────────────────────────────────┐
│ [جديد][تعديل][حفظ][حذف][إلغاء][تحديث][خروج] [إضافي…]        (عرض) │ ← شريط أدوات أبيض
├──────────────────────────────────────┬───────────────────────────────┤
│ ┌ البيانات ───────────────────────┐   │ ┌ البحث والتسجيل ──────────┐ │
│ │ الحقول                          │   │ │ [بحث…] [تصفية]             │ │
│ └─────────────────────────────────┘   │ │ ╔═ ترويسة خضراء ════════╗ │ │
│                                        │ │ عدد السجلّات المعروضة: N  │ │
└──────────────────────────────────────┴───────────────────────────────┘
```
* ثلاثة أوضاع: **عرض / جديد / تعديل** — والحقول مقفلة في وضع العرض.
* **F1** = نافذة البحث عن السجلّ.
* كلّ زرّ يُفعَّل أو يُعطَّل حسب الوضع **وحسب صلاحية المستخدم** (``module.target.action``)، والزرّ الذي
  لم يُسجَّل إجراؤه للشاشة في ``permission_registry`` لا يظهر أصلًا.
* قبل الحفظ «هل تريد الحفظ؟» (والافتراضي «لا») ← ثم «تمّ الحفظ بنجاح».
* **كلّ ما في النموذج محاذًى إلى اليمين**: التسميات، والنصّ داخل الحقول ولو كان إنجليزيًّا (اسم المستخدم،
  والبريد، والهاتف) — ويتمّ ذلك وحده بعد ``build_form`` في ``align_form_right``.

* **حماية التعديل المتزامن (أكثر من جهاز على الشاشة نفسها):** عند فتح السجلّ تحفظ الشاشة الأساسية إصداره
  (``current_version`` = العمود ``VERSION_FIELD`` في السجلّ، والافتراضي ``row_version``)، و«تعديل» يجلب
  السجلّ من جديد أوّلًا لتعدّل على آخر نسخة. وترسل الشاشة ``expected_version=self.current_version``
  إلى الخدمة مع الحفظ والحذف وأيّ إجراء على السجلّ. فإن حفظ جهاز آخر قبلك أطلقت الخدمة
  ``ConcurrentEditError`` ← تظهر الرسالة **وتبقى الشاشة في وضع التعديل بما كتبته** وتسألك:
  «تحديث» (لترى التعديل الجديد) أم «الرجوع إلى التعديل» (فتبقى، ويمكنك «إلغاء» لاحقًا). وفي وضع العرض
  (حذف / إيقاف…) تظهر الرسالة ويُحدَّث السجلّ وحده (``report_error``).

الشاشة الفعلية ترث هذا الصنف وتعرّف: ``MODULE`` و``TARGET`` و``TITLE`` و``COLUMNS`` والدوال
``build_form`` / ``fetch_rows`` / ``fetch_record`` / ``fill_form`` / ``clear_form`` / ``collect`` /
``save_record`` (و``delete_record`` إن كان في الشاشة حذف). والشاشة واجهة فقط — وكلّ شيء عبر الخدمة.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.errors import ConcurrentEditError
from app.ui.common import messages
from app.ui.common.data_table import Column, DataTable, default_format
from app.ui.common.theme import BADGE_BG, BADGE_BORDER, BADGE_TEXT, BORDER_CARD, TEXT_MUTED, toolbar_button_style

MODE_NAMES = {"view": "عرض", "new": "جديد", "edit": "تعديل"}
EDITING = ("new", "edit")
# يمين «مطلق»: دون AlignAbsolute يقلب الاتجاهُ من اليمين AlignRight إلى اليسار (في التسميات)، والنصّ
# الإنجليزي يُحاذى حسب اتجاهه هو (في الحقول) — فكان كلاهما يظهر على اليسار.
RIGHT = Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter


def align_form_right(box: QWidget) -> None:
    """التسميات والنصّ داخل الحقول كلّها إلى اليمين في النموذج (بأيّ لغة)."""
    for form in box.findChildren(QFormLayout):
        form.setLabelAlignment(RIGHT)
    for edit in box.findChildren(QLineEdit):
        edit.setAlignment(RIGHT)
    for edit in box.findChildren(QPlainTextEdit) + box.findChildren(QTextEdit):
        option = edit.document().defaultTextOption()
        option.setAlignment(Qt.AlignRight | Qt.AlignAbsolute)
        option.setTextDirection(Qt.RightToLeft)
        edit.document().setDefaultTextOption(option)


_PADDING = re.compile(r"padding:\s*(\d+)px\s+(\d+)px")


def _compact_toolbar(layout) -> None:  # noqa: ANN001 - QBoxLayout
    """يُفسح لزرّ المرفقات في صفّ الأزرار نفسه (قرار المستخدم 2026-12-02) عند عرض 1366: مسافات أقلّ بين
    الأزرار وحشوة أفقية أقلّ داخلها — الأزرار والنصوص والألوان والترتيب كما هي، ولا يُقصّ نصّ."""
    layout.setSpacing(max(2, layout.spacing() - 3))
    for i in range(layout.count()):
        widget = layout.itemAt(i).widget()
        if isinstance(widget, QPushButton):
            style = widget.styleSheet()
            match = _PADDING.search(style)
            if match:
                vertical, horizontal = int(match.group(1)), int(match.group(2))
                horizontal = max(5, horizontal - 5)
                widget.setStyleSheet(_PADDING.sub(f"padding:{vertical}px {horizontal}px", style))
            else:
                horizontal = 9
            if widget.minimumWidth() > 0 and widget.text():
                need = widget.fontMetrics().horizontalAdvance(widget.text()) + 2 * horizontal + 8
                widget.setMinimumWidth(max(need, 30))
        elif isinstance(widget, QLabel) and widget.minimumWidth() >= 100:     # شارة الوضع
            widget.setMinimumWidth(78)


def _layout_of(layout, widget: QWidget):  # noqa: ANN001, ANN202 - QLayout
    """التخطيط الذي يحتوي العنصر مباشرةً (بحثًا في التخطيطات المتداخلة وتخطيطات العناصر)."""
    if layout is None:
        return None
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return layout
        child = item.layout() or (item.widget().layout() if item.widget() is not None else None)
        found = _layout_of(child, widget)
        if found is not None:
            return found
    return None


def _parent_layout(layout, target):  # noqa: ANN001, ANN202 - QLayout
    """التخطيط الأب الذي يحتوي التخطيط ``target`` عنصرًا فيه."""
    if layout is None:
        return None
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.layout() is target:
            return layout
        child = item.layout() or (item.widget().layout() if item.widget() is not None else None)
        found = _parent_layout(child, target)
        if found is not None:
            return found
    return None


class BaseScreen(QWidget):
    MODULE = ""
    TARGET = ""
    TITLE = ""
    ICON = ""
    FORM_TITLE = "البيانات"
    LIST_TITLE = "البحث والتسجيل"
    SEARCH_PLACEHOLDER = "🔍 بحث…"
    NEW_TEXT = "جديد"
    COLUMNS: list[Column] = []
    FORM_STRETCH, LIST_STRETCH = 11, 10
    EXIT_LAST = False              # True = «خروج» آخر زرّ (بعد الأزرار الإضافية و«تصدير إكسل»)
    VERSION_FIELD = "row_version"  # عمود الإصدار في السجلّ (حماية التعديل المتزامن)
    # المرحلة 8-ب: جدول السجلّ إن كان للشاشة مرفقات (مثل "hr.employees") — فيظهر زرّ «📎 المرفقات (N)»
    # في شريط الأزرار قبل «خروج»، وتُفتح نافذة المرفقات الموحّدة (الملفات داخل قاعدة البيانات).
    ATTACH_ENTITY = ""

    record_saved = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.mode = "view"
        self.current_id: Any = None
        self.current_record: dict | None = None
        self.current_version: int | None = None    # الإصدار الذي فُتح به السجلّ (يُرسل مع الحفظ والحذف)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(f"{self.ICON}  {self.TITLE}".strip())
        self.setMinimumSize(1000, 600)
        self._actions = set(reg.find_target(self.MODULE, self.TARGET).action_codes())
        self.attachment_service = None
        self.attach_button: QPushButton | None = None
        self.attachment_count = 0
        self._attach_counts: dict[int, int] | None = None   # None = لم تُحمَّل بعد
        self._build_ui()
        self._install_attachments()
        self.lookup_shortcut = QShortcut(QKeySequence("F1"), self)
        self.lookup_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.lookup_shortcut.activated.connect(self.open_lookup)
        self.refresh_list()
        self.set_mode("view")

    # ---- الصلاحيات ---------------------------------------------------------
    def code(self, action: str) -> str:
        return reg.permission_code(self.MODULE, self.TARGET, action)

    def has_action(self, action: str) -> bool:
        return action in self._actions

    def can(self, action: str) -> bool:
        return self.has_action(action) and SESSION.can(self.code(action))

    # ---- البناء ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.addWidget(self._build_toolbar())
        content = QHBoxLayout()
        content.setSpacing(10)
        form_box = QGroupBox(self.FORM_TITLE)
        form_box.setObjectName("formBox")
        self.build_form(form_box)
        align_form_right(form_box)
        self.arrange_content(content, form_box, self._build_list_box())
        root.addLayout(content, 1)

    def arrange_content(self, content: QHBoxLayout, form_box: QGroupBox, list_box: QGroupBox) -> None:
        """ترتيب النموذج والقائمة (الافتراضي: النموذج يمينًا والقائمة يسارًا)، ويمكن للشاشة تغييره."""
        content.addWidget(form_box, self.FORM_STRETCH)            # من اليمين: العنصر الأوّل = اليمين
        content.addWidget(list_box, self.LIST_STRETCH)

    def _button(self, text: str, kind: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setFixedHeight(38)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(toolbar_button_style(kind))
        bold = button.font()
        bold.setBold(True)
        button.setFont(bold)                     # يُحسب العرض على الخطّ العريض حتى لا يُقصّ النصّ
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
        self.new_button = self._button(self.NEW_TEXT, "new", self.new_record)
        self.edit_button = self._button("تعديل", "edit", self.edit_record)
        self.save_button = self._button("حفظ", "save", self.save)
        self.delete_button = self._button("حذف", "delete", self.delete)
        self.cancel_button = self._button("إلغاء", "cancel", self.cancel)
        self.refresh_button = self._button("تحديث", "refresh", self.refresh_screen)
        self.exit_button = self._button("خروج", "exit", self.close)
        self.export_button = self._button("تصدير إكسل", "export", self.export_excel)
        shown = [
            (self.new_button, self.has_action("create")),
            (self.edit_button, self.has_action("edit")),
            (self.save_button, self.has_action("save")),
            (self.delete_button, self.has_action("delete")),
            (self.cancel_button, self.has_action("create") or self.has_action("edit")),
            (self.refresh_button, True),
        ]
        if not self.EXIT_LAST:
            shown.append((self.exit_button, True))
        for button, visible in shown:
            layout.addWidget(button)
            button.setVisible(visible)
        self.add_toolbar_buttons(layout)
        layout.addWidget(self.export_button)
        self.export_button.setVisible(self.has_action("export"))
        if self.EXIT_LAST:
            layout.addWidget(self.exit_button)
        layout.addStretch(1)
        self.mode_badge = QLabel(MODE_NAMES["view"])
        self.mode_badge.setAlignment(Qt.AlignCenter)
        self.mode_badge.setMinimumWidth(100)
        self.mode_badge.setStyleSheet(
            f"background:{BADGE_BG}; color:{BADGE_TEXT}; border:1px solid {BADGE_BORDER}; "
            "border-radius:7px; padding:8px 12px; font-weight:900;")
        layout.addWidget(self.mode_badge)
        return bar

    def _build_list_box(self) -> QGroupBox:
        box = QGroupBox(self.LIST_TITLE)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 16, 10, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.SEARCH_PLACEHOLDER)
        self.search.textChanged.connect(self.refresh_list)
        layout.addWidget(self.search)
        self.add_list_filters(layout)
        self.table = DataTable(self.COLUMNS, formatter=self.format_cell)
        self.table.itemSelectionChanged.connect(self._on_selection)
        layout.addWidget(self.table, 1)
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:700;")
        layout.addWidget(self.count_label)
        return box

    # ---- نقاط تعرّفها الشاشة ---------------------------------------------
    def build_form(self, box: QGroupBox) -> None:
        raise NotImplementedError

    def add_toolbar_buttons(self, layout: QHBoxLayout) -> None:
        """أزرار إضافية للشاشة (بعد الأزرار الأساسية)."""

    def add_list_filters(self, layout: QVBoxLayout) -> None:
        """فلاتر إضافية تحت خانة البحث."""

    def fetch_rows(self, keyword: str) -> list[dict]:
        raise NotImplementedError

    def lookup_rows(self) -> list[dict]:
        """صفوف نافذة البحث F1 (الافتراضي = القائمة نفسها دون كلمة بحث)."""
        return self.fetch_rows("")

    def fetch_record(self, record_id: Any) -> dict | None:
        raise NotImplementedError

    def fill_form(self, record: dict) -> None:
        raise NotImplementedError

    def clear_form(self) -> None:
        raise NotImplementedError

    def collect(self) -> dict:
        raise NotImplementedError

    def save_record(self, payload: dict, record_id: Any) -> Any:
        """يحفظ ويُعيد id السجلّ."""
        raise NotImplementedError

    def delete_record(self, record_id: Any) -> None:
        raise NotImplementedError

    def editable_widgets(self) -> list[QWidget]:
        """الحقول التي تُفتح في «جديد/تعديل»."""
        return []

    def new_only_widgets(self) -> list[QWidget]:
        """حقول تُفتح في «جديد» فقط (مثل اسم المستخدم)."""
        return []

    def update_extra_buttons(self) -> None:
        """تفعيل الأزرار الإضافية أو تعطيلها حسب الوضع والصلاحية."""

    def format_cell(self, key: str, value: Any, row: dict) -> str:
        return default_format(key, value, row)

    # ---- المرفقات (المرحلة 8-ب) ----------------------------------------------
    def _install_attachments(self) -> None:
        """زرّ «📎 المرفقات (N)» في شريط الأزرار (قبل «خروج») في كلّ شاشة لها ``ATTACH_ENTITY`` وإجراء «المرفقات»."""
        if not self.ATTACH_ENTITY or not self.has_action("attach"):
            return
        from app.services.attachment_service import AttachmentService

        db = getattr(getattr(self, "service", None), "db", None)      # قاعدة خدمة الشاشة نفسها
        self.attachment_service = AttachmentService(self.ATTACH_ENTITY, db=db)
        button = QPushButton("📎 المرفقات")
        button.setCursor(Qt.PointingHandCursor)
        bold = button.font()
        bold.setBold(True)
        button.setFont(bold)
        button.clicked.connect(self.open_attachments)
        self.attach_button = button
        self._paint_attach_button()
        # في شريط الأزرار مع بقيّة الأزرار، قبل «خروج» (قرار المستخدم 2026-12-02).
        button.setFixedHeight(max(self.exit_button.minimumHeight(), 38))
        layout = _layout_of(self.layout(), self.exit_button)
        if layout is not None:
            layout.insertWidget(layout.indexOf(self.exit_button), button)
            _compact_toolbar(layout)


    def _paint_attach_button(self) -> None:
        if self.attach_button is None:
            return
        count = self.attachment_count
        text = f"📎 المرفقات {count}" if count else "📎 المرفقات"
        self.attach_button.setText(text)
        self.attach_button.setMinimumWidth(self.attach_button.fontMetrics().horizontalAdvance(text) + 18)
        bg, border = ("#FDE7B0", "#F59E0B") if count else ("#FFF7E6", "#F5C26B")
        self.attach_button.setStyleSheet(
            f"QPushButton {{ background:{bg}; color:#7C4A03; border:1px solid {border}; border-radius:6px; "
            "font-weight:900; padding:5px 7px; min-height:24px; } QPushButton:hover { background:#FCD98A; }"
            "QPushButton:disabled { background:#F1F5F9; color:#CBD5E1; border-color:#E2E8F0; }")

    def _update_attach_button(self) -> None:
        """العدد من خريطة الأعداد (لا استعلام عند التنقّل)؛ والزرّ يعمل في وضع العرض فقط وبصلاحيتَي «عرض» و«المرفقات»."""
        if self.attach_button is None or self.attachment_service is None:
            return
        has_record = self.current_id is not None
        can_view = self.attachment_service.can_view()
        if not has_record or not can_view:
            self.attachment_count = 0
        else:
            if self._attach_counts is None:
                self.load_attachment_counts()
            self.attachment_count = (self._attach_counts or {}).get(int(self.current_id), 0)
        self._paint_attach_button()
        self.attach_button.setEnabled(self.mode == "view" and has_record and can_view)
        self.attach_button.setToolTip("ليس لك صلاحية «المرفقات» في هذه الشاشة" if not can_view
                                      else "احفظ السجلّ أوّلًا ثم أرفق الملفات" if self.mode == "new"
                                      else "المرفقات: صور و PDF محفوظة داخل قاعدة البيانات")

    def load_attachment_counts(self) -> None:
        """أعداد المرفقات لكلّ سجلّات الشاشة في استعلام واحد — مع تحميل القائمة و«تحديث»."""
        if self.attachment_service is None:
            return
        try:
            self._attach_counts = self.attachment_service.counts() if self.attachment_service.can_view() else {}
        except Exception:  # noqa: BLE001 - العدد للعرض فقط
            self._attach_counts = {}

    def _set_attachment_count(self, count: int) -> None:
        self.attachment_count = int(count)
        if self._attach_counts is not None and self.current_id is not None:
            self._attach_counts[int(self.current_id)] = int(count)
        self._paint_attach_button()

    def attachment_caption(self) -> str:
        """وصف السجلّ في رأس نافذة المرفقات وفي سجلّ التعديلات (الشاشة تغيّره إن شاءت)."""
        from app.services.attachment_service import TARGETS

        record = self.current_record or {}
        target = TARGETS.get(self.ATTACH_ENTITY)
        label = target.label if target else self.TITLE
        number = next((record[k] for k in ("invoice_no", "voucher_no", "serial_no") if record.get(k) not in
                       (None, "")), self.current_id)
        parts = [label if target is not None and not target.has_delete else f"{label} رقم {number}"]
        for keys in (("company_name", "customer_name", "contractor_name", "worker_name", "item_name",
                      "project_name", "paid_to"),
                     ("amount", "opening_balance", "net_total"),
                     ("transaction_date", "invoice_date", "voucher_date", "work_date", "entry_date",
                      "balance_date")):
            value = next((record[k] for k in keys if record.get(k) not in (None, "")), None)
            if value is None:
                continue
            if hasattr(value, "strftime"):
                value = value.strftime("%d/%m/%Y")
            elif isinstance(value, (int, float)) or type(value).__name__ == "Decimal":
                value = f"{float(value):,.2f}"
            parts.append(str(value))
        return " · ".join(parts)

    def attachments_delete_note(self) -> str:
        """سطر يُضاف إلى رسالة تأكيد حذف السجلّ إن كانت له مرفقات (تُحذف معه)."""
        count = self.attachment_count if self.attachment_service is not None and self.current_id is not None else 0
        return ("\n\n" f"📎 ومعه {count} من المرفقات ستُحذف أيضًا.") if count else ""

    def make_attachments_dialog(self):  # noqa: ANN201 - AttachmentsDialog
        from app.ui.dialogs.attachments_dialog import AttachmentsDialog

        caption = self.attachment_caption()
        dialog = AttachmentsDialog(self.attachment_service, int(self.current_id), caption, caption, self)
        dialog.changed.connect(self._set_attachment_count)
        return dialog

    def open_attachments(self) -> None:
        if self.attachment_service is None or self.current_id is None or self.mode != "view":
            return
        if not self.attachment_service.can_view():        # بلا صلاحية «المرفقات» لا تُفتح
            return
        self.attachments_dialog = self.make_attachments_dialog()
        self.attachments_dialog.exec()

    # ---- الأوضاع -----------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        editing = mode in EDITING
        for widget in self.editable_widgets():
            widget.setEnabled(editing)
        for widget in self.new_only_widgets():
            widget.setEnabled(mode == "new")
        has_record = self.current_id is not None
        self.new_button.setEnabled(not editing and self.can("create"))
        self.edit_button.setEnabled(not editing and has_record and self.can("edit"))
        self.save_button.setEnabled(editing and self.can("save")
                                    and self.can("create" if mode == "new" else "edit"))
        self.delete_button.setEnabled(not editing and has_record and self.can("delete"))
        self.cancel_button.setEnabled(editing)
        self.refresh_button.setEnabled(not editing)
        self.export_button.setEnabled(not editing and self.can("export"))
        self.search.setEnabled(not editing)
        self.table.setEnabled(not editing)
        self.mode_badge.setText(MODE_NAMES.get(mode, mode))
        self.update_extra_buttons()
        self._update_attach_button()

    # ---- القائمة -----------------------------------------------------------
    def refresh_list(self) -> None:
        self._attach_counts = None                 # تُحمَّل أعداد المرفقات من جديد عند أوّل عرض لسجلّ
        try:
            rows = self.fetch_rows(self.search.text().strip())
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل البيانات", exc)
            rows = []
        self.table.blockSignals(True)
        self.table.set_rows(rows)
        self.table.blockSignals(False)
        self.count_label.setText(f"عدد السجلّات المعروضة: {len(rows)}")
        if self.current_id is not None and self.mode == "view":
            self.table.blockSignals(True)
            self.table.select_id(self.current_id)
            self.table.blockSignals(False)

    def refresh_screen(self) -> None:
        self.refresh_list()
        if self.current_id is not None and self.mode == "view":
            self.load(self.current_id)

    def _on_selection(self) -> None:
        if self.mode in EDITING:
            return
        record_id = self.table.current_id()
        if record_id is not None and record_id != self.current_id:
            self.load(record_id)

    def load(self, record_id: Any) -> bool:
        try:
            record = self.fetch_record(record_id)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل السجلّ", exc)
            return False
        if record is None:
            self.show_empty()
            return False
        self.current_id = record_id
        self.current_record = record
        version = record.get(self.VERSION_FIELD)
        self.current_version = None if version is None else int(version)
        self.fill_form(record)
        self.set_mode("view")
        return True

    def show_empty(self) -> None:
        self.current_id = None
        self.current_record = None
        self.current_version = None
        self.clear_form()
        self.table.clearSelection()
        self.set_mode("view")

    # ---- الأزرار -----------------------------------------------------------
    def new_record(self) -> None:
        if not self.can("create"):
            return
        self.current_id = None
        self.current_record = None
        self.current_version = None
        self.table.blockSignals(True)          # دون إشارة: كان مسح التحديد يُعيد تحميل الصفّ الحالي (current_id قديم)
        self.table.clearSelection()
        self.table.blockSignals(False)
        self.clear_form()
        self.set_mode("new")

    def edit_record(self) -> None:
        """يجلب السجلّ من جديد أوّلًا (آخر نسخة + آخر إصدار) ثم يفتح التعديل."""
        if self.current_id is None or not self.can("edit"):
            return
        if self.load(self.current_id):
            self.set_mode("edit")

    def cancel(self) -> None:
        if self.mode not in EDITING:
            return
        if self.current_id is not None:
            self.load(self.current_id)
        else:
            self.show_empty()

    def save(self) -> None:
        if self.mode not in EDITING or not self.save_button.isEnabled():
            return
        try:
            payload = self.collect()
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر الحفظ", exc)
            return
        if not messages.ask_save(self):
            return
        try:
            saved_id = self.save_record(payload, None if self.mode == "new" else self.current_id)
        except ConcurrentEditError as exc:
            self.on_conflict(exc)                      # يبقى النموذج كما هو (لم يُحفظ شيء ولم يُحذف شيء)
            return
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر الحفظ", exc)
            return
        self.current_id = saved_id
        self.mode = "view"
        self.refresh_list()
        if not self.load(saved_id):
            self.show_empty()
        messages.show_saved(self)
        self.record_saved.emit(saved_id)

    def delete(self) -> None:
        if self.current_id is None or not self.can("delete"):
            return
        if not messages.ask_yes_no(self, "تأكيد الحذف", "هل تريد حذف السجلّ المحدَّد؟" + self.attachments_delete_note()):
            return
        try:
            self.delete_record(self.current_id)
        except Exception as exc:  # noqa: BLE001
            self.report_error("تعذّر الحذف", exc)
            return
        self.show_empty()
        self.refresh_list()

    # ---- التعارض (حفظ جهاز آخر قبلك) ---------------------------------------
    def on_conflict(self, exc: ConcurrentEditError) -> None:
        """عند الحفظ: الرسالة + «تحديث» أم «الرجوع إلى التعديل»؛ والرجوع = تبقى الشاشة في التعديل بما كتبته."""
        if messages.ask_conflict(self, exc):
            self.reload_after_conflict()

    def reload_after_conflict(self) -> None:
        """«تحديث» بعد التعارض: القائمة + آخر نسخة من السجلّ (أو نموذج فارغ إن حُذف)."""
        self.mode = "view"
        self.refresh_list()
        if self.current_id is None or not self.load(self.current_id):
            self.show_empty()

    def report_error(self, title: str, exc: BaseException) -> None:
        """أخطاء الإجراءات في وضع العرض (حذف / إيقاف…): الرسالة، وإن كان تعارضًا ← يُحدَّث السجلّ وحده."""
        if isinstance(exc, ConcurrentEditError) and self.mode not in EDITING:
            self.reload_after_conflict()
            messages.warn(self, title, f"{messages.error_text(exc)}\n\n{messages.REFRESHED_NOTE}")
            return
        messages.show_error(self, title, exc)

    def open_lookup(self) -> None:
        if self.mode in EDITING:
            return
        from app.ui.dialogs.lookup_dialog import LookupDialog

        try:
            rows = self.lookup_rows()
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر البحث", exc)
            return
        dialog = LookupDialog(self.TITLE, self.COLUMNS, rows, self.format_cell, self)
        if dialog.exec() and dialog.selected_id is not None:
            self.load(dialog.selected_id)
            if not self.table.select_id(dialog.selected_id):
                self.table.clearSelection()

    def export_excel(self) -> None:
        if not self.can("export"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "تصدير إكسل", f"{self.TITLE}.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        try:
            export_rows_to_excel(Path(path), self.TITLE, self.COLUMNS, self.table.rows, self.format_cell)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التصدير", exc)
            return
        messages.info(self, "تصدير إكسل", f"صُدِّر {len(self.table.rows)} سجلًّا.")

    # ---- الإغلاق -------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: ANN001 - Qt
        if self.mode in EDITING and not messages.ask_yes_no(
                self, "خروج", "توجد بيانات لم تُحفظ بعد. هل تريد الخروج دون حفظ؟"):
            event.ignore()
            return
        super().closeEvent(event)


def export_rows_to_excel(path: Path, title: str, columns: list[Column], rows: list[dict], formatter) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = title[:31] or "Sheet1"
    ws.sheet_view.rightToLeft = True
    ws.append([t for _k, t in columns])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="137A38")
        cell.alignment = Alignment(horizontal="center")
    for row in rows:
        ws.append([formatter(k, row.get(k), row) for k, _t in columns])
    for index, (key, t) in enumerate(columns, start=1):
        width = max([len(t)] + [len(str(formatter(key, r.get(key), r))) for r in rows])
        ws.column_dimensions[ws.cell(1, index).column_letter].width = min(max(10, width + 2), 50)
    wb.save(path)
