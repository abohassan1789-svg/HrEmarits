"""نقطة تشغيل البرنامج: ``python -m app.main`` (أو اختصار سطح المكتب بـ pythonw).

تسلسل الفتح (كما في Itec، مع شاشة إنشاء المدير بدل المدير الافتراضي):

    هل ملف الاتصال موجود ويعمل؟ لا ← شاشة إعداد الاتصال (حتى يُحفظ اتصال يعمل)
            ↓
    شاشة التحميل ← الاتصال ← تنفيذ سكريبتات القاعدة ← مزامنة الصلاحيات
            ↓
    لا يوجد أيّ مستخدم؟ ← شاشة «إنشاء المدير» (يُدخل المستخدم اسمه وكلمة مروره بنفسه)
            ↓
    شاشة الدخول ← الواجهة الرئيسية (مكبَّرة) بالمستخدم الفعلي، والقائمة حسب صلاحياته
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from app import APP_TITLE
from app.logging_setup import setup_logging

logger = logging.getLogger(__name__)


def _set_windows_app_id() -> None:
    """دونها يعرض ويندوز شعار بايثون في شريط المهامّ (فالبرنامج يعمل بـ pythonw)."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AHCODE.HR.Emarats")
        except Exception:  # noqa: BLE001 — للشكل فقط
            logger.debug("تعذّر ضبط AppUserModelID", exc_info=True)


def _critical(title: str, text: str) -> None:
    box = QMessageBox()
    box.setIcon(QMessageBox.Critical)
    box.setWindowTitle(title)
    box.setText(text)
    box.addButton("موافق", QMessageBox.AcceptRole)
    box.exec()


def _startup_backup(splash) -> None:  # noqa: ANN001
    """النسخة الاحتياطية عند الفتح (منقولة من HrGAD): بعد تجهيز القاعدة وقبل الدخول، **عند كلّ فتح** حسب الإعداد
    (قرار المستخدم 2026-12-09)، وتُفحَص بعد إنشائها وتظهر نتيجتها في شاشة التحميل (✓ / ✗ ورسالة بالسبب)،
    وتُسجَّل في سجلّ النسخ. **لا تمنع فتح البرنامج أبدًا** مهما حدث."""
    try:
        from app.services.backup_service import BackupService
        from app.ui.common.backup_notice import run_with_notice

        service = BackupService()
        if not service.is_backup_on_startup_enabled():
            return
        run_with_notice(splash, service.run_startup_backup, lambda: service.backup_dir,
                        "جارٍ أخذ نسخة احتياطية لقاعدة البيانات…")
    except Exception:  # noqa: BLE001
        logger.warning("تعذّرت النسخة الاحتياطية عند الفتح", exc_info=True)


def run_app() -> int:
    setup_logging()
    logger.info("تشغيل %s", APP_TITLE)

    _set_windows_app_id()
    if QApplication.instance() is None:
        from PySide6.QtCore import QCoreApplication, Qt

        # متصفّح واتساب ويب المدمج (11-5: «إرسال واتساب») يحتاج هذا قبل إنشاء التطبيق.
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication(sys.argv)
    from app.ui.common import no_wheel
    from app.ui.common.theme import apply_app_theme

    apply_app_theme(app)
    no_wheel.install(app)
    from PySide6.QtGui import QIcon

    from app.config.paths import resource_root

    icon = resource_root() / "app" / "assets" / "app_icon.ico"
    if icon.exists():                      # أيقونة البرنامج لكلّ النوافذ ولشريط المهامّ
        app.setWindowIcon(QIcon(str(icon)))

    from app.ui.screens.connection_screen import ensure_connection

    if not ensure_connection():
        logger.info("أغلق المستخدم شاشة الاتصال دون حفظ")
        return 0

    from app.database.db import get_db, reset_db
    from app.services.startup_service import prepare_database
    from app.ui.common.loading_splash import LoadingSplash

    reset_db()  # حتى يأخذ ملف الاتصال الذي حُفظ للتوّ
    splash = LoadingSplash()
    splash.show()
    app.processEvents()
    result = prepare_database(get_db(), step=splash.set_step)
    if result.ok:
        _startup_backup(splash)
    splash.close()
    if not result.ok:
        _critical("تنبيه قاعدة البيانات", result.message)
        get_db().close()
        return 1
    if result.applied_now:
        logger.info("نُفِّذت سكريبتات القاعدة: %s", ", ".join(result.applied_now))

    from app.services.auth_service import AuthService
    from app.ui.screens.login_screen import LoginWindow

    auth = AuthService(get_db())
    created_username = None
    if result.needs_admin:
        from app.ui.screens.first_admin_screen import FirstAdminWindow

        first = FirstAdminWindow(auth)
        if first.exec() != FirstAdminWindow.Accepted:
            logger.info("أغلق المستخدم شاشة إنشاء المدير دون إنشائه")
            get_db().close()
            return 0
        created_username = first.created_username

    login = LoginWindow(auth)
    if created_username:                   # بعد إنشاء المدير: اسمه جاهز وتبقى كلمة المرور
        login.username.setText(created_username)
        login.password.setFocus()
    if login.exec() != LoginWindow.Accepted:
        logger.info("أغلق المستخدم شاشة الدخول")
        get_db().close()
        return 0

    from app.ui.main_window import MainWindow

    window = MainWindow(auth)
    window.showMaximized()
    from PySide6.QtCore import QTimer

    from app.ui.screens.backup_screen import ask_backup_dir_first_time

    # مجلّد النسخ الاحتياطي: يختاره المستخدم مرّة واحدة إن لم يُختر في المثبّت (قرار المستخدم 2026-12-03).
    QTimer.singleShot(400, lambda: ask_backup_dir_first_time(window))
    code = app.exec()
    auth.logout()          # إن أُغلق بطريقة أخرى (إطفاء الجهاز) يُسجَّل وقت الخروج أيضًا
    reset_db()
    return code


def open_backups_folder() -> int:
    """يفتح مجلّد النسخ الحالي في المستكشف (المختار في المثبّت أو المغيَّر من البرنامج)."""
    import os

    from app.services.backup_service import BackupService

    try:
        os.startfile(BackupService().ensure_backup_dir())  # noqa: S606 — مجلّد على الجهاز
    except OSError:
        return 1
    return 0


def main() -> None:
    if {"--setup-connection", "--prepare-update"} & set(sys.argv[1:]):   # يستدعيه المثبّت دون واجهة (app/setup_cli.py)
        from app.setup_cli import run_setup

        sys.exit(run_setup(sys.argv[1:]))
    if "--open-backups" in sys.argv[1:]:          # اختصار «مجلّد النسخ الاحتياطي» في قائمة ابدأ: المجلّد الحالي دائمًا
        sys.exit(open_backups_folder())
    if "--selftest" in sys.argv[1:]:              # فحص الحزمة المثبّتة (انظر app/selftest.py)
        from app.selftest import run as run_selftest

        sys.exit(run_selftest(sys.argv[1:]))
    sys.exit(run_app())


if __name__ == "__main__":
    main()
