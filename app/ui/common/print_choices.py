"""نافذة «ما الذي يظهر في الطباعة؟» — مشتركة بين طباعات الشاشات (المرحلة 9-ب، قرار المستخدم 2026-12-03).

تُفتح عند الضغط على «طباعة» في الشاشة: أقسام من خانات اختيار (مثلًا «بيانات الفاتورة» و«أعمدة البنود»)، **الكلّ محدَّد
افتراضيًّا**، ولكلّ قسم «تحديد الكل» و«إلغاء الكل»، وأزرار «👁 معاينة» و«🖨 طباعة» و«📄 حفظ PDF» و«إلغاء».
وصورتها المعتمدة: ``design_review/purchase_invoice/print_v2/dialog.png``.

* **يُحفظ الاختيار لكلّ مستخدم ولكلّ طباعة** في ملفّ على الجهاز (``%LOCALAPPDATA%\\AHCODE_HR\\print_choices.json``)
  — لا جدول ولا حقل في قاعدة البيانات. ويُحفظ **المُخفى** فقط؛ فأيّ خانة تُضاف لاحقًا تظهر افتراضيًّا.
* بعض الخانات **مقفلة** (تبقى ظاهرة دائمًا، مثل «م» والإجمالى).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config.paths import resource_root, user_data_dir

GREEN, GREEN_DARK, BLUE, GRAY = "#137A38", "#0F6B30", "#2563EB", "#6B7280"
COLUMNS_PER_ROW = 3
PREVIEW, PRINT, PDF = "preview", "print", "pdf"


@dataclass(frozen=True)
class ChoiceItem:
    """خانة اختيار: مفتاحها (فريد في الطباعة كلّها) وتسميتها، و``locked`` تبقى ظاهرة دائمًا."""

    key: str
    label: str
    locked: bool = False


@dataclass(frozen=True)
class ChoiceSection:
    key: str
    title: str
    icon: str
    items: tuple[ChoiceItem, ...]


def choices_path() -> Path:
    return user_data_dir() / "print_choices.json"


def _read() -> dict:
    try:
        data = json.loads(choices_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class PrintChoices:
    """اختيار مستخدم لطباعة: ``hidden`` = المفاتيح المُخفاة (والباقي ظاهر)."""

    def __init__(self, print_id: str, username: str, sections: Sequence[ChoiceSection]) -> None:
        self.print_id, self.username, self.sections = print_id, username or "", list(sections)
        self.items = {item.key: item for section in self.sections for item in section.items}
        self.hidden: set[str] = set()
        self.load()

    @property
    def store_key(self) -> str:
        return f"{self.username}|{self.print_id}"

    def load(self) -> None:
        saved = _read().get(self.store_key)
        hidden = saved.get("hidden", []) if isinstance(saved, dict) else []
        self.hidden = {k for k in hidden if k in self.items and not self.items[k].locked}

    def save(self) -> None:
        data = _read()
        if self.hidden:
            data[self.store_key] = {"hidden": sorted(self.hidden)}
        else:
            data.pop(self.store_key, None)
        path = choices_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    def set_shown(self, shown: set[str]) -> None:
        self.hidden = {k for k, item in self.items.items() if not item.locked and k not in shown}

    def shown(self, key: str) -> bool:
        return key not in self.hidden


def _qss() -> str:
    tick = (resource_root() / "app" / "assets" / "check_white.svg").as_posix()
    return f"""
    QDialog {{ background: #F3F4F6; }}
    QFrame#head {{ background: {GREEN}; border-top-left-radius: 14px; border-top-right-radius: 14px; }}
    QLabel#title {{ color: #FFFFFF; font-size: 20px; font-weight: 900; }}
    QLabel#sub {{ color: #FFFFFF; font-size: 12px; font-weight: 700; }}
    QLabel#section {{ color: {GREEN}; font-size: 15px; font-weight: 900; }}
    QLabel#note {{ color: #6B7280; font-size: 11px; font-weight: 700; }}
    QPushButton#link {{ color: {BLUE}; background: transparent; border: none; font-size: 11px; font-weight: 700; padding: 2px 4px; }}
    QPushButton#link:hover {{ text-decoration: underline; }}
    QCheckBox {{ background: #F8FAFC; border: 1px solid #D1D5DB; border-radius: 9px; padding: 9px 10px; font-size: 13px;
                 font-weight: 900; color: #111827; spacing: 8px; }}
    QCheckBox:disabled {{ color: #4B5563; }}
    QCheckBox::indicator {{ width: 20px; height: 20px; border-radius: 5px; border: 1px solid #9CA3AF; background: #FFFFFF; }}
    QCheckBox::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; image: url({tick}); }}
    QCheckBox::indicator:checked:disabled {{ background: #6FB88A; border-color: #6FB88A; }}
    """


class PrintChoiceDialog(QDialog):
    """النافذة؛ بعد ``exec()`` يكون ``action`` أحد ``preview`` / ``print`` / ``pdf`` (أو ``None`` عند الإلغاء)،
    والاختيار محفوظ في ``choices``."""

    def __init__(self, choices: PrintChoices, title: str = "ما الذي يظهر في الطباعة؟", subtitle: str = "",
                 parent: QWidget | None = None, locked_note: str = "«م» والإجمالى") -> None:
        super().__init__(parent)
        self.choices = choices
        self.action: str | None = None
        self.boxes: dict[str, QCheckBox] = {}
        self.setWindowTitle(title)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setStyleSheet(_qss())
        self.setMinimumWidth(640)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QFrame()
        head.setObjectName("head")
        head_box = QVBoxLayout(head)
        head_box.setContentsMargins(22, 16, 22, 16)
        head_box.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("title")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("sub")
        head_box.addWidget(self.title_label)
        head_box.addWidget(self.subtitle_label)
        self.subtitle_label.setVisible(bool(subtitle))
        root.addWidget(head)

        body = QVBoxLayout()
        body.setContentsMargins(22, 16, 22, 10)
        body.setSpacing(10)
        for section in choices.sections:
            body.addLayout(self._section(section))
        note = QLabel("الافتراضي: الكلّ محدَّد، ويُحفظ اختيارك لهذا المستخدم ولهذه الطباعة، "
                      f"ويبقى {locked_note} ظاهرًا دائمًا.")
        note.setObjectName("note")
        note.setWordWrap(True)
        body.addWidget(note)
        root.addLayout(body, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(22, 12, 22, 16)
        bar.setSpacing(10)
        self.preview_button = self._button("👁 معاينة", GREEN, lambda: self._finish(PREVIEW))
        self.print_button = self._button("🖨 طباعة", BLUE, lambda: self._finish(PRINT))
        self.pdf_button = self._button("📄 حفظ PDF", "#0F766E", lambda: self._finish(PDF))
        self.cancel_button = self._button("إلغاء", GRAY, self.reject)
        for button in (self.preview_button, self.print_button, self.pdf_button):
            bar.addWidget(button)
        bar.addStretch(1)
        bar.addWidget(self.cancel_button)
        root.addLayout(bar)

    @staticmethod
    def _button(text: str, color: str, slot) -> QPushButton:  # noqa: ANN001
        button = QPushButton(text)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(f"QPushButton {{ background: {color}; color: #FFFFFF; border: none; border-radius: 9px; "
                             "padding: 10px 22px; font-size: 14px; font-weight: 900; }"
                             "QPushButton:hover { background: #111827; }")
        button.clicked.connect(slot)
        return button

    def _section(self, section: ChoiceSection) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(8)
        row = QHBoxLayout()
        title = QLabel(f"{section.icon} {section.title}")
        title.setObjectName("section")
        row.addWidget(title)
        row.addStretch(1)
        for text, on in (("تحديد الكل", True), ("إلغاء الكل", False)):
            link = QPushButton(text)
            link.setObjectName("link")
            link.setCursor(Qt.PointingHandCursor)
            link.clicked.connect(lambda _c=False, s=section, v=on: self.set_section(s.key, v))
            row.addWidget(link)
        box.addLayout(row)
        grid = QGridLayout()
        grid.setSpacing(8)
        for index, item in enumerate(section.items):
            check = QCheckBox(item.label)
            check.setChecked(True if item.locked else self.choices.shown(item.key))
            check.setEnabled(not item.locked)
            check.setLayoutDirection(Qt.RightToLeft)
            self.boxes[item.key] = check
            grid.addWidget(check, index // COLUMNS_PER_ROW, index % COLUMNS_PER_ROW)
        for column in range(COLUMNS_PER_ROW):
            grid.setColumnStretch(column, 1)
        box.addLayout(grid)
        return box

    def set_section(self, section_key: str, on: bool) -> None:
        """«تحديد الكل» / «إلغاء الكل» لقسم (المقفلة تبقى محدَّدة)."""
        for section in self.choices.sections:
            if section.key == section_key:
                for item in section.items:
                    if not item.locked:
                        self.boxes[item.key].setChecked(on)

    def shown(self) -> set[str]:
        return {key for key, check in self.boxes.items() if check.isChecked()}

    def _finish(self, action: str) -> None:
        self.choices.set_shown(self.shown())
        try:
            self.choices.save()
        except OSError:
            pass                                      # تعذّر الحفظ لا يمنع الطباعة
        self.action = action
        self.accept()


__all__ = ["ChoiceItem", "ChoiceSection", "PDF", "PREVIEW", "PRINT", "PrintChoiceDialog", "PrintChoices", "choices_path"]
