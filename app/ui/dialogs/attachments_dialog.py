"""نافذة «📎 المرفقات» الموحّدة لكلّ الشاشات (المرحلة 8-ب) — **النموذج 1 الذي اختاره المستخدم (2026-12-02)**.

```
┌ 📎 المرفقات — حركة البنك رقم 1134 · إيداع · 300,000.00 · 01/12/2026 ─────────────────────────────┐
│ [➕ إضافة ملفات][📋 لصق صورة (Ctrl+V)][📂 فتح][⬇ تنزيل][⬇ تنزيل الكلّ][📝 ملاحظة][🗑 حذف]   3 ملفات │
├──────────────────────────────┬───────────────────────────────────────────────────────────────┤
│ [JPG] صورة الشيك.jpg          │  [JPG] صورة الشيك.jpg                         📝 الوجه الأمامي │
│       صورة · 1.2 م.ب · …      │                                                                 │
│ [PDF] إشعار البنك.pdf          │                   (معاينة الصورة أو صفحات PDF)                   │
│ ┌ اسحب الملفات وأفلتها هنا ┐  │                                                                 │
│ └──────────────────────────┘  │            [➖] 100% [➕] [⤢ ملء] [⟳ تدوير]                     │
├──────────────────────────────┴───────────────────────────────────────────────────────────────┤
│ 🗄 محفوظة داخل قاعدة البيانات — تُفتح وتُنزَّل من أيّ جهاز متّصل        صور و PDF · أكثر من ملف │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```
* **الملفات داخل قاعدة البيانات** (``AttachmentService``)، والقائمة دون المحتوى؛ ويُجلب الملف عند اختياره فقط.
* إضافة **أكثر من ملف في المرّة**: «➕ إضافة ملفات» (Ctrl / Shift)، أو **السحب والإفلات** في أيّ مكان من النافذة،
  أو **لصق صورة** من الحافظة (Ctrl+V) — أو لصق ملفات منسوخة.
* «📂 فتح» = نسخة مؤقّتة تُفتح بالبرنامج الافتراضي في الجهاز؛ و«⬇ تنزيل» = نسخة في مجلّد تختاره.
"""

from __future__ import annotations

import datetime as dt
import tempfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QItemSelectionModel, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage, QKeySequence, QPixmap, QShortcut, QTransform
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.services.attachment_service import FILE_FILTER, FILE_TYPES, MAX_FILE_MB, AttachmentService, size_text
from app.ui.common import messages
from app.ui.common.theme import BORDER_CARD, GREEN, GREEN_DARK, TEXT_MUTED, toolbar_button_style

KIND_COLORS = {"pdf": "#DC2626", "image": "#2563EB"}
ZOOM_STEPS = (0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)


def _badge(row: dict[str, Any], size: QSize = QSize(34, 40)) -> QLabel:
    """شارة النوع (PDF / JPG / PNG…) بلونها."""
    ext = Path(row["file_name"]).suffix.lstrip(".").upper()[:4] or row["file_kind"].upper()
    badge = QLabel(ext)
    badge.setFixedSize(size)
    badge.setAlignment(Qt.AlignCenter)
    badge.setStyleSheet(f"background:{KIND_COLORS.get(row['file_kind'], '#64748B')}; color:#FFFFFF; "
                        "border-radius:4px; font-size:10px; font-weight:900;")
    return badge


def files_text(n: int) -> str:
    """العدد مع «ملف» بالعربية الصحيحة."""
    if n == 1:
        return "ملف واحد"
    if n == 2:
        return "ملفّان"
    return f"{n} {'ملفات' if 3 <= n % 100 <= 10 else 'ملفًا'}" if n else "لا ملفات"


def _when(value: Any) -> str:
    if isinstance(value, dt.datetime):
        return value.astimezone().strftime("%d/%m/%Y %H:%M") if value.tzinfo else value.strftime("%d/%m/%Y %H:%M")
    return str(value or "")


class FileCard(QFrame):
    """سطر الملف في القائمة: الشارة، والاسم، والنوع والحجم والتاريخ والمستخدم، والملاحظة."""

    def __init__(self, row: dict[str, Any]) -> None:
        super().__init__()
        self.setObjectName("fileCard")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)
        layout.addWidget(_badge(row))
        text = QVBoxLayout()
        text.setSpacing(1)
        name = QLabel(row["file_name"])
        name.setStyleSheet("font-size:14px; font-weight:900;")
        meta = QLabel(f"{row.get('kind_text', '')} · {row.get('size_text', '')} · {_when(row.get('created_at'))}"
                      f" · {row.get('created_by_name') or '—'}")
        meta.setStyleSheet(f"color:{TEXT_MUTED}; font-size:12px;")
        text.addWidget(name)
        text.addWidget(meta)
        if row.get("note"):
            note = QLabel(f"📝 {row['note']}")
            note.setStyleSheet(f"color:{GREEN}; font-size:12px;")
            text.addWidget(note)
        layout.addLayout(text, 1)


class DropZone(QLabel):
    def __init__(self) -> None:
        super().__init__(f"⬆\nاسحب الملفات وأفلتها هنا\nأو «➕ إضافة ملفات» واختر أكثر من ملف (Ctrl / Shift)\n"
                         f"صور (JPG · PNG · BMP · GIF) أو PDF — حتى {MAX_FILE_MB} م.ب للملف")
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumHeight(120)
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        bg, border = ("#DCFCE7", "#1E8A41") if active else ("#F0FAF4", "#9FD8B5")
        self.setStyleSheet(f"QLabel {{ background:{bg}; border:2px dashed {border}; border-radius:8px; "
                           f"color:{GREEN_DARK}; font-size:13px; font-weight:800; padding:10px; }}")


class AttachmentsDialog(QDialog):
    changed = Signal(int)                         # العدد بعد أيّ إضافة أو حذف

    def __init__(self, service: AttachmentService, record_id: int, caption: str = "", record_label: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = service
        self.record_id = int(record_id)
        self.caption = caption
        self.record_label = record_label or caption
        self.rows: list[dict[str, Any]] = []
        self._cache: dict[int, dict[str, Any]] = {}  # المحتوى الذي جُلب (حتى لا يُجلب مرّتين)
        self._pdf_buffer: QBuffer | None = None
        self._pixmap: QPixmap | None = None
        self.zoom = 1.0
        self.fit = True
        self.rotation = 0
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle("📎 المرفقات" + (f" — {caption}" if caption else ""))
        self.setAcceptDrops(True)
        self.resize(1180, 680)
        self.setMinimumSize(900, 520)
        self._build()
        self.paste_shortcut = QShortcut(QKeySequence.Paste, self)
        self.paste_shortcut.activated.connect(self.paste_from_clipboard)
        self.reload()

    # ---- البناء ------------------------------------------------------------
    def _button(self, text: str, kind: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(toolbar_button_style(kind))
        button.setFixedHeight(36)
        button.clicked.connect(slot)
        return button

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setObjectName("attHeader")
        header.setStyleSheet(f"QFrame#attHeader {{ background:{GREEN}; }} QLabel {{ color:#FFFFFF; }}")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 10, 16, 10)
        title = QLabel("📎 المرفقات")
        title.setStyleSheet("font-size:19px; font-weight:900;")
        self.caption_label = QLabel(f"— {self.caption}" if self.caption else "")
        self.caption_label.setStyleSheet("font-size:13px; font-weight:800;")
        hl.addWidget(title)
        hl.addWidget(self.caption_label, 1)
        root.addWidget(header)

        bar = QFrame()
        bar.setObjectName("attBar")
        bar.setStyleSheet(f"QFrame#attBar {{ background:#FAFBFC; border-bottom:1px solid {BORDER_CARD}; }}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(6)
        self.add_button = self._button("➕ إضافة ملفات", "new", self.choose_files)
        self.paste_button = self._button("📋 لصق صورة (Ctrl+V)", "refresh", self.paste_from_clipboard)
        self.open_button = self._button("📂 فتح", "export", self.open_selected)
        self.download_button = self._button("⬇ تنزيل", "refresh", lambda: self.download(all_files=False))
        self.download_all_button = self._button("⬇ تنزيل الكلّ", "refresh", lambda: self.download(all_files=True))
        self.note_button = self._button("📝 ملاحظة", "refresh", self.edit_note)
        self.delete_button = self._button("🗑 حذف", "delete", self.delete_selected)
        for b in (self.add_button, self.paste_button, self.open_button, self.download_button,
                  self.download_all_button, self.note_button, self.delete_button):
            bl.addWidget(b)
        bl.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(f"color:{TEXT_MUTED}; font-weight:800;")
        bl.addWidget(self.count_label)
        root.addWidget(bar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        # يمين: القائمة ومنطقة الإفلات
        side = QWidget()
        side.setFixedWidth(430)
        side.setObjectName("attSide")
        side.setStyleSheet(f"QWidget#attSide {{ border-left:1px solid {BORDER_CARD}; background:#FFFFFF; }}")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 10, 10, 10)
        sl.setSpacing(8)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setSpacing(3)
        self.list.setStyleSheet(
            "QListWidget { border:none; background:transparent; outline:0; }"
            "QListWidget::item { border:1px solid #E5E7EB; border-radius:6px; background:#FFFFFF; }"
            "QListWidget::item:selected { background:#E7F6EE; border:1px solid #9FD8B5; color:#111827; }")
        self.list.itemSelectionChanged.connect(self._on_selection)
        self.list.itemDoubleClicked.connect(lambda _i: self.open_selected())
        sl.addWidget(self.list, 3)
        self.drop_zone = DropZone()
        sl.addWidget(self.drop_zone, 1)
        body.addWidget(side)

        # يسار: المعاينة
        view = QWidget()
        vl = QVBoxLayout(view)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(12, 8, 12, 8)
        self.preview_title = QLabel("")
        self.preview_title.setStyleSheet("font-size:15px; font-weight:900;")
        self.preview_note = QLabel("")
        self.preview_note.setStyleSheet("background:#ECFDF3; color:#137A38; border:1px solid #B7E4C7; "
                                        "border-radius:4px; padding:2px 8px; font-size:12px;")
        top.addWidget(self.preview_title, 1)
        top.addWidget(self.preview_note)
        vl.addLayout(top)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background:#E5E7EB; }")
        self.empty_label = QLabel("لا مرفقات بعد.\nأضف صورًا أو ملفات PDF من «➕ إضافة ملفات» أو اسحبها إلى النافذة.")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setStyleSheet(f"color:{TEXT_MUTED}; font-size:15px;")
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_scroll = QScrollArea()
        self.image_scroll.setWidget(self.image_label)
        self.image_scroll.setWidgetResizable(True)
        self.image_scroll.setAlignment(Qt.AlignCenter)
        self.pdf_document = QPdfDocument(self)
        self.pdf_view = QPdfView()
        self.pdf_view.setDocument(self.pdf_document)
        self.pdf_view.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        for w in (self.empty_label, self.image_scroll, self.pdf_view):
            self.stack.addWidget(w)
        vl.addWidget(self.stack, 1)
        zoom = QHBoxLayout()
        zoom.setContentsMargins(8, 6, 8, 6)
        zoom.addStretch(1)
        self.zoom_out_button = self._button("➖", "refresh", lambda: self.step_zoom(-1))
        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(52)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_in_button = self._button("➕", "refresh", lambda: self.step_zoom(1))
        self.fit_button = self._button("⤢ ملء", "refresh", self.fit_to_view)
        self.rotate_button = self._button("⟳ تدوير", "refresh", self.rotate)
        for w in (self.zoom_out_button, self.zoom_label, self.zoom_in_button, self.fit_button, self.rotate_button):
            zoom.addWidget(w)
        zoom.addStretch(1)
        vl.addLayout(zoom)
        body.addWidget(view, 1)
        root.addLayout(body, 1)

        foot = QFrame()
        foot.setObjectName("attFoot")
        foot.setStyleSheet(f"QFrame#attFoot {{ background:#FAFBFC; border-top:1px solid {BORDER_CARD}; }}")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(14, 6, 14, 6)
        storage = QLabel("🗄 محفوظة داخل قاعدة البيانات — تُفتح وتُنزَّل من أيّ جهاز متّصل (الشبكة أو Tailscale)")
        storage.setStyleSheet(f"color:{GREEN}; font-size:12px;")
        self.status_label = QLabel("صور (JPG · PNG) و PDF · أكثر من ملف في المرّة الواحدة")
        self.status_label.setStyleSheet(f"color:{TEXT_MUTED}; font-size:12px;")
        fl.addWidget(storage, 1)
        fl.addWidget(self.status_label)
        root.addWidget(foot)

    # ---- التحميل -------------------------------------------------------------
    def reload(self, select_names: list[str] | None = None) -> None:
        try:
            self.rows = self.service.list(self.record_id)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر تحميل المرفقات", exc)
            self.rows = []
        ids = {r["id"] for r in self.rows}
        self._cache = {k: v for k, v in self._cache.items() if k in ids}
        self.list.blockSignals(True)
        self.list.clear()
        for row in self.rows:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, row["id"])
            card = FileCard(row)
            item.setSizeHint(card.sizeHint() + QSize(0, 4))
            self.list.addItem(item)
            self.list.setItemWidget(item, card)
        self.list.blockSignals(False)
        total = sum(int(r["size_bytes"]) for r in self.rows)
        self.count_label.setText(files_text(len(self.rows)) + (f" · {size_text(total)}" if self.rows else ""))
        wanted = set(select_names or [])
        target = next((i for i, r in enumerate(self.rows) if r["file_name"] in wanted), 0 if self.rows else -1)
        if target >= 0:
            if wanted:
                for i, r in enumerate(self.rows):
                    self.list.item(i).setSelected(r["file_name"] in wanted)
                self.list.setCurrentRow(target, QItemSelectionModel.NoUpdate)
            else:
                self.list.setCurrentRow(target)
        self._on_selection()
        self.changed.emit(len(self.rows))

    def selected_rows(self) -> list[dict[str, Any]]:
        ids = {item.data(Qt.UserRole) for item in self.list.selectedItems()}
        return [r for r in self.rows if r["id"] in ids]

    def current_row(self) -> dict[str, Any] | None:
        item = self.list.currentItem()
        if item is None or not item.isSelected():
            selected = self.selected_rows()
            return selected[0] if selected else None
        return next((r for r in self.rows if r["id"] == item.data(Qt.UserRole)), None)

    def _update_buttons(self) -> None:
        selected = bool(self.selected_rows())
        can_attach = self.service.can_attach()
        self.add_button.setEnabled(can_attach)
        self.paste_button.setEnabled(can_attach)
        self.note_button.setEnabled(can_attach and len(self.selected_rows()) == 1)
        self.delete_button.setEnabled(selected and self.service.can_delete())
        self.open_button.setEnabled(len(self.selected_rows()) == 1)
        self.download_button.setEnabled(selected)
        self.download_all_button.setEnabled(bool(self.rows))
        self.drop_zone.setEnabled(can_attach)
        if not can_attach:
            self.drop_zone.setText("لا تملك صلاحية «إرفاق» في هذه الشاشة — يمكنك العرض والتنزيل فقط.")

    # ---- المعاينة -------------------------------------------------------------
    def _content(self, row: dict[str, Any]) -> dict[str, Any] | None:
        if row["id"] not in self._cache:
            try:
                self._cache[row["id"]] = self.service.content(row["id"])
            except Exception as exc:  # noqa: BLE001
                messages.show_error(self, "تعذّر فتح الملف", exc)
                return None
        return self._cache[row["id"]]

    def _on_selection(self) -> None:
        self._update_buttons()
        row = self.current_row()
        if row is None:
            self.preview_title.setText("")
            self.preview_note.hide()
            self.stack.setCurrentWidget(self.empty_label)
            self._set_zoom_tools(False)
            return
        self.preview_title.setText(row["file_name"])
        self.preview_note.setText(f"📝 {row['note']}" if row.get("note") else "")
        self.preview_note.setVisible(bool(row.get("note")))
        data = self._content(row)
        if data is None:
            self.stack.setCurrentWidget(self.empty_label)
            return
        self.rotation = 0
        self.fit = True
        if row["file_kind"] == "pdf":
            self._show_pdf(data["content"])
        else:
            self._show_image(data["content"])

    def _set_zoom_tools(self, enabled: bool, rotate: bool = False) -> None:
        for w in (self.zoom_out_button, self.zoom_in_button, self.fit_button):
            w.setEnabled(enabled)
        self.rotate_button.setEnabled(enabled and rotate)

    def _show_image(self, content: bytes) -> None:
        pixmap = QPixmap()
        if not pixmap.loadFromData(content):
            self.empty_label.setText("تعذّر عرض الصورة هنا — استخدم «📂 فتح».")
            self.stack.setCurrentWidget(self.empty_label)
            self._set_zoom_tools(False)
            return
        self._pixmap = pixmap
        self.stack.setCurrentWidget(self.image_scroll)
        self._set_zoom_tools(True, rotate=True)
        self._render_image()

    def _render_image(self) -> None:
        if self._pixmap is None:
            return
        pixmap = self._pixmap.transformed(QTransform().rotate(self.rotation), Qt.SmoothTransformation)
        if self.fit:
            area = self.image_scroll.viewport().size() - QSize(20, 20)
            if area.width() > 50 and area.height() > 50:
                self.zoom = min(1.0, area.width() / pixmap.width(), area.height() / pixmap.height())
            else:
                self.zoom = 1.0
        size = pixmap.size() * self.zoom
        self.image_label.setPixmap(pixmap.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.zoom_label.setText(f"{round(self.zoom * 100)}%")

    def _show_pdf(self, content: bytes) -> None:
        self.pdf_document.close()
        buffer = QBuffer(self)
        buffer.setData(QByteArray(content))
        buffer.open(QIODevice.ReadOnly)
        self._pdf_buffer = buffer                         # يبقى حيًّا ما دام الملف معروضًا
        self.pdf_document.load(buffer)
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.stack.setCurrentWidget(self.pdf_view)
        self._set_zoom_tools(True)
        pages = self.pdf_document.pageCount()
        self.zoom_label.setText("ملء")
        self.status_label.setText(f"PDF · عدد الصفحات: {pages}")

    def step_zoom(self, direction: int) -> None:
        current = self.zoom
        if self.stack.currentWidget() is self.pdf_view:
            current = self.pdf_view.zoomFactor() if self.pdf_view.zoomMode() == QPdfView.ZoomMode.Custom else 1.0
        steps = [z for z in ZOOM_STEPS if (z > current + 0.001 if direction > 0 else z < current - 0.001)]
        if not steps:
            return
        self.zoom = steps[0] if direction > 0 else steps[-1]
        self.fit = False
        if self.stack.currentWidget() is self.pdf_view:
            self.pdf_view.setZoomMode(QPdfView.ZoomMode.Custom)
            self.pdf_view.setZoomFactor(self.zoom)
            self.zoom_label.setText(f"{round(self.zoom * 100)}%")
        else:
            self._render_image()

    def fit_to_view(self) -> None:
        self.fit = True
        if self.stack.currentWidget() is self.pdf_view:
            self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.zoom_label.setText("ملء")
        else:
            self._render_image()

    def rotate(self) -> None:
        self.rotation = (self.rotation + 90) % 360
        self._render_image()

    def resizeEvent(self, event) -> None:  # noqa: ANN001, N802
        super().resizeEvent(event)
        if self.fit and self.stack.currentWidget() is self.image_scroll:
            self._render_image()

    # ---- الإضافة -------------------------------------------------------------
    def choose_files(self) -> None:
        if not self.service.can_attach():
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "اختر صورًا أو ملفات PDF", "", FILE_FILTER)
        if paths:
            self.add_paths(paths)

    def add_paths(self, paths: list[str]) -> list[str]:
        try:
            names = self.service.add_files(self.record_id, paths, self.record_label)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر إرفاق الملفات", exc)
            return []
        self.reload(select_names=names)
        self.status_label.setText(f"✔ أُرفق: {files_text(len(names))}")
        return names

    def add_image(self, image: QImage, name: str | None = None) -> list[str]:
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        name = name or f"صورة ملصوقة {dt.datetime.now():%Y-%m-%d %H-%M-%S}.png"
        try:
            names = self.service.add_data(self.record_id, [(name, bytes(buffer.data()))], self.record_label)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر لصق الصورة", exc)
            return []
        self.reload(select_names=names)
        self.status_label.setText("✔ لُصقت الصورة")
        return names

    def paste_from_clipboard(self) -> None:
        if not self.service.can_attach():
            return
        data = QApplication.clipboard().mimeData()
        if data is not None and data.hasUrls():
            paths = [u.toLocalFile() for u in data.urls() if u.isLocalFile()]
            if paths:
                self.add_paths(paths)
                return
        image = QApplication.clipboard().image()
        if image is None or image.isNull():
            messages.info(self, "لصق صورة", "لا توجد صورة في الحافظة.\nانسخ صورة أو لقطة شاشة أوّلًا ثم اضغط Ctrl+V.")
            return
        self.add_image(image)

    @staticmethod
    def _local_files(event) -> list[str]:  # noqa: ANN001
        data = event.mimeData()
        if data is None or not data.hasUrls():
            return []
        return [u.toLocalFile() for u in data.urls()
                if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in FILE_TYPES]

    def dragEnterEvent(self, event) -> None:  # noqa: ANN001, N802
        if self.service.can_attach() and self._local_files(event):
            self.drop_zone.set_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: ANN001, N802
        self.drop_zone.set_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: ANN001, N802
        self.drop_zone.set_active(False)
        paths = self._local_files(event)
        if paths:
            event.acceptProposedAction()
            self.add_paths(paths)

    # ---- الفتح والتنزيل -------------------------------------------------------
    def temp_copy(self, row: dict[str, Any]) -> Path | None:
        data = self._content(row)
        if data is None:
            return None
        folder = Path(tempfile.gettempdir()) / "AHHR_Attachments" / str(row["id"])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / row["file_name"]
        path.write_bytes(data["content"])
        return path

    def open_selected(self) -> None:
        row = self.current_row()
        if row is None:
            return
        try:
            path = self.temp_copy(row)
        except OSError as exc:
            messages.show_error(self, "تعذّر فتح الملف", exc)
            return
        if path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def download(self, all_files: bool = False, folder: str | None = None) -> list[Path]:
        rows = self.rows if all_files else self.selected_rows()
        if not rows:
            return []
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self, "اختر مجلّد التنزيل")
            if not folder:
                return []
        try:
            saved = self.service.save_copies([r["id"] for r in rows], folder)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر التنزيل", exc)
            return []
        messages.info(self, "التنزيل", f"تمّ التنزيل ({files_text(len(saved))}) في:\n{folder}")
        return saved

    # ---- الملاحظة والحذف -------------------------------------------------------
    def ask_note(self, current: str) -> str | None:
        text, ok = QInputDialog.getText(self, "ملاحظة على الملف", "الملاحظة:", text=current)
        return text if ok else None

    def edit_note(self) -> None:
        rows = self.selected_rows()
        if len(rows) != 1 or not self.service.can_attach():
            return
        row = rows[0]
        note = self.ask_note(row.get("note") or "")
        if note is None:
            return
        try:
            self.service.set_note(row["id"], note, self.record_label)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر حفظ الملاحظة", exc)
            return
        self.reload(select_names=[row["file_name"]])

    def delete_selected(self) -> int:
        rows = self.selected_rows()
        if not rows or not self.service.can_delete():
            return 0
        names = "\n".join(f"• {r['file_name']}" for r in rows[:8]) + ("\n…" if len(rows) > 8 else "")
        if not messages.ask_yes_no(self, "حذف مرفق", f"هل تريد حذف {len(rows)} من المرفقات؟\n{names}\n\n"
                                                    "لا يمكن التراجع عن الحذف."):
            return 0
        try:
            count = self.service.delete([r["id"] for r in rows], self.record_label)
        except Exception as exc:  # noqa: BLE001
            messages.show_error(self, "تعذّر الحذف", exc)
            return 0
        self.reload()
        self.status_label.setText(f"✔ حُذف {count}")
        return count


__all__ = ["AttachmentsDialog"]
