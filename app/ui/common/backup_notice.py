"""إظهار نتيجة النسخة الاحتياطية التلقائية عند الفتح وعند الإغلاق (طلب المستخدم 2026-12-09).

* النسخة تُؤخذ **عند كلّ فتح وكلّ إغلاق** (حسب الإعداد)، وتُفحَص بعد إنشائها (``verify_backup_file``).
* **عند الفتح:** سطر في شاشة التحميل نفسها؛ **وعند الإغلاق:** شاشة بالشكل نفسه عنوانها «جارٍ إغلاق البرنامج».
* **النجاح:** سطر أخضر «✓ …» باسم الملف يبقى لحظة (``OK_HOLD_MS``) ثمّ يكمل البرنامج وحده.
* **الفشل:** سطر أحمر «✗ …»، ثمّ رسالة بالسبب ومجلّد النسخ وزرّ «موافق» — ولا يمنع الفتح ولا الإغلاق.
* كلّ محاولة (ناجحة أو فاشلة) مسجّلة كالعادة في سجلّ شاشة «النسخ الاحتياطي».
"""

from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtWidgets import QMessageBox, QWidget

from app.services.backup_service import BackupResult

logger = logging.getLogger(__name__)

OK_HOLD_MS = 1500
FAIL_HOLD_MS = 800

WHEN_TEXT = {"startup": "عند الفتح", "shutdown": "عند الإغلاق"}


def ok_text(result: BackupResult) -> str:
    return f"✓ تمّت النسخة الاحتياطية {WHEN_TEXT.get(result.backup_type, '')} وفُحص ملفّها:\n{result.file_name}"


def fail_text(result: BackupResult) -> str:
    return f"✗ تعذّرت النسخة الاحتياطية {WHEN_TEXT.get(result.backup_type, '')}."


def warn_failure(result: BackupResult, folder: str, parent: QWidget | None = None) -> None:
    """رسالة الفشل بالسبب — تنتظر «موافق» حتى لا تفوت المستخدم."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle("النسخ الاحتياطي")
    box.setText(f"{fail_text(result)}\n\nالسبب: {result.error_message or 'غير معروف'}\n\n"
                f"مجلّد النسخ: {folder}\n\nسُجّلت المحاولة في سجلّ شاشة «النسخ الاحتياطي».")
    box.addButton("موافق", QMessageBox.AcceptRole)
    box.exec()


def run_with_notice(splash, job: Callable[[], BackupResult | None], folder: Callable[[], str],
                    working_text: str, ok_hold_ms: int = OK_HOLD_MS) -> BackupResult | None:  # noqa: ANN001
    """يشغّل النسخة التلقائية (``job``) ويُظهر نتيجتها في ``splash`` (``LoadingSplash``). لا يرفع خطأً أبدًا."""
    try:
        splash.set_step(100, working_text)
        result = job()
    except Exception:  # noqa: BLE001
        logger.warning("تعذّرت النسخة الاحتياطية التلقائية", exc_info=True)
        return None
    if result is None:                      # الإعداد موقوف
        return None
    when = WHEN_TEXT.get(result.backup_type, result.backup_type)
    if result.success:
        logger.info("النسخة الاحتياطية %s: ناجحة ومفحوصة %s", when, result.file_name)
        splash.show_result(True, ok_text(result))
        splash.hold(ok_hold_ms)
        return result
    logger.warning("النسخة الاحتياطية %s: فاشلة — %s", when, result.error_message)
    splash.show_result(False, fail_text(result))
    splash.hold(FAIL_HOLD_MS)
    splash.hide()                           # الشاشة «فوق الكلّ» فلا تغطّي الرسالة
    try:
        target = folder()
    except Exception:  # noqa: BLE001
        target = ""
    warn_failure(result, target)
    return result
