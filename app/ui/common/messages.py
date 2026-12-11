"""الرسائل الموحَّدة بالعربية (كما في Itec): سؤال «نعم / لا» والافتراضي «لا»، ومعلومة، وتحذير، وخطأ؛
وقبل الحفظ «هل تريد الحفظ؟» ثم «تمّ الحفظ بنجاح»؛ ورسالة التعارض حين يحفظ جهاز آخر قبلك؛
وأخطاء قواعد العمل وقاعدة البيانات بالعربية."""

from __future__ import annotations

import logging

import psycopg
from PySide6.QtWidgets import QMessageBox, QWidget

from app.config.db_errors import describe_db_error
from app.services.errors import BusinessError

logger = logging.getLogger(__name__)

_WIDE = "QLabel#qt_msgbox_label, QLabel#qt_msgbox_informativelabel { min-width: 430px; }"

SAVE_TITLE = "تأكيد الحفظ"
SAVE_QUESTION = "هل تريد الحفظ؟"
SAVED_TITLE = "تمّ الحفظ"
SAVED_TEXT = "تمّ الحفظ بنجاح"

CONFLICT_TITLE = "عُدِّل السجلّ من جهاز آخر"
CONFLICT_REFRESH = "تحديث"
CONFLICT_STAY = "الرجوع إلى التعديل"
CONFLICT_HELP = ("«تحديث» = تعرض التعديل الجديد (ويُلغى ما كتبته) ثم تعدّل من جديد.\n"
                 "«الرجوع إلى التعديل» = تبقى في الشاشة بما كتبته (لم يُحفظ) — ويمكنك «إلغاء» بعد ذلك.")
CONFLICT_HELP_DELETED = ("«تحديث» = تُحدَّث الشاشة (فهذا السجلّ لم يعد موجودًا).\n"
                         "«الرجوع إلى التعديل» = تبقى في الشاشة بما كتبته (لم يُحفظ) — ويمكنك «إلغاء» بعد ذلك.")
REFRESHED_NOTE = "حُدِّثت الشاشة بآخر نسخة."


def _box(parent: QWidget | None, icon: QMessageBox.Icon, title: str, text: str) -> QMessageBox:
    box = QMessageBox(parent)
    box.setIcon(icon)
    if len(text) > 80:                      # الرسالة الطويلة ← أعرض حتى لا تنكسر أسطرها
        box.setStyleSheet(_WIDE)
    box.setWindowTitle(title)
    box.setText(text)
    return box


def ask_yes_no(parent: QWidget | None, title: str, text: str) -> bool:
    """سؤال بـ «نعم / لا» — والافتراضي «لا»."""
    box = _box(parent, QMessageBox.Question, title, text)
    yes = box.addButton("نعم", QMessageBox.YesRole)
    no = box.addButton("لا", QMessageBox.NoRole)
    box.setDefaultButton(no)
    box.setEscapeButton(no)
    box.exec()
    return box.clickedButton() is yes


def ask_save(parent: QWidget | None) -> bool:
    return ask_yes_no(parent, SAVE_TITLE, SAVE_QUESTION)


def info(parent: QWidget | None, title: str, text: str) -> None:
    box = _box(parent, QMessageBox.Information, title, text)
    box.addButton("موافق", QMessageBox.AcceptRole)
    box.exec()


def warn(parent: QWidget | None, title: str, text: str) -> None:
    box = _box(parent, QMessageBox.Warning, title, text)
    box.addButton("موافق", QMessageBox.AcceptRole)
    box.exec()


def error(parent: QWidget | None, title: str, text: str) -> None:
    box = _box(parent, QMessageBox.Critical, title, text)
    box.addButton("موافق", QMessageBox.AcceptRole)
    box.exec()


def show_saved(parent: QWidget | None) -> None:
    info(parent, SAVED_TITLE, SAVED_TEXT)


def ask_conflict(parent: QWidget | None, exc: BaseException) -> bool:
    """حفظ جهاز آخر قبلك: True = «تحديث» · False = «الرجوع إلى التعديل» (الافتراضي، حتى لا يضيع ما كُتب)."""
    box = _box(parent, QMessageBox.Warning, CONFLICT_TITLE, error_text(exc))
    box.setStyleSheet(_WIDE)
    box.setInformativeText(CONFLICT_HELP_DELETED if getattr(exc, "deleted", False) else CONFLICT_HELP)
    refresh = box.addButton(CONFLICT_REFRESH, QMessageBox.AcceptRole)
    stay = box.addButton(CONFLICT_STAY, QMessageBox.RejectRole)
    box.setDefaultButton(stay)
    box.setEscapeButton(stay)
    box.exec()
    return box.clickedButton() is refresh


def _db_password() -> str:
    try:
        from app.database.db import get_db

        return get_db().profile.db_password
    except Exception:  # noqa: BLE001 — لا تتوقّف الرسالة على قراءة ملف الاتصال
        return ""


def error_text(exc: BaseException) -> str:
    """نصّ الخطأ الذي يُعرض للمستخدم (وتُحذف منه كلمة مرور القاعدة إن وُجدت)."""
    if isinstance(exc, BusinessError):
        return str(exc)
    if isinstance(exc, psycopg.Error):
        return describe_db_error(exc, password=_db_password())
    logger.exception("خطأ غير متوقَّع", exc_info=exc)
    return f"حدث خطأ غير متوقَّع:\n{exc}"


def show_error(parent: QWidget | None, title: str, exc: BaseException) -> None:
    if isinstance(exc, BusinessError):
        warn(parent, title, error_text(exc))
    else:
        error(parent, title, error_text(exc))
