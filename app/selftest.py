"""فحص ذاتيّ للحزمة المثبّتة: ``AH-CODE-HR.exe --selftest <مجلّد النتيجة>`` (للاختبار قبل التسليم، لا يراه المستخدم العاديّ).

يتحقّق — داخل الحزمة نفسها لا بيئة التطوير — من: الموارد (الأيقونة والشعار والسكريبتات) · الاتصال وتنفيذ سكريبتات القاعدة ·
فتح كلّ الشاشات · تحويل HTML عربيّ إلى PDF بمحرّك Chromium المدمج · كتابة ملف Excel · قراءة PDF.
يكتب ``selftest.txt`` في المجلّد (سطر لكلّ فحص: OK/FAIL) ويرجع 0 إن نجحت كلّها.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path


def run(argv: list[str]) -> int:
    out = Path(argv[argv.index("--selftest") + 1]) if argv.index("--selftest") + 1 < len(argv) else Path.cwd()
    out.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    failed = 0

    def check(name: str, fn) -> None:  # noqa: ANN001
        nonlocal failed
        try:
            detail = fn()
            lines.append(f"OK   {name}" + (f" — {detail}" if detail else ""))
        except Exception:  # noqa: BLE001
            failed += 1
            lines.append(f"FAIL {name}\n{traceback.format_exc()}")
        (out / "selftest.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")   # تدريجيًّا لتتبّع التعليق

    from PySide6.QtWidgets import QApplication, QMessageBox

    popups: list[str] = []

    def _record_popup(self) -> int:  # noqa: ANN001 — لا نوافذ حاجبة في الفحص: نسجّل نصّها ونكمل
        popups.append(self.text())
        return 0

    QMessageBox.exec = _record_popup

    app = QApplication.instance() or QApplication(sys.argv)
    from app.config.paths import resource_root
    from app.ui.common.theme import apply_app_theme

    apply_app_theme(app)

    def resources() -> str:
        root = resource_root() / "app"
        need = [root / "assets" / "app_icon.ico", root / "assets" / "app_icon_desktop.ico",
                root / "assets" / "home" / "company_logo.png", root / "assets" / "check_white.svg",
                root / "database" / "migrations" / "0001_schemas.sql"]
        missing = [str(p) for p in need if not p.exists()]
        if missing:
            raise FileNotFoundError(missing)
        return f"{len(list((root / 'database' / 'migrations').glob('*.sql')))} سكريبتات"

    check("الموارد", resources)

    from app.database.db import get_db, reset_db
    from app.services.startup_service import prepare_database

    reset_db()
    db = get_db()

    def database() -> str:
        result = prepare_database(db)
        if not result.ok:
            raise RuntimeError(result.message)
        return f"{result.server_version} · هيكل {result.schema_version} · نُفِّذ الآن {len(result.applied_now)}"

    check("قاعدة البيانات", database)

    def screens() -> str:
        import secrets

        from app.services.auth_service import AuthService
        from app.ui.screen_registry import SCREEN_FACTORIES

        auth = AuthService(db)
        if not auth.needs_first_admin():
            return "تخطّي — القاعدة فيها مستخدمون (يُجرى هذا الفحص على قاعدة فارغة فقط)"
        # لا يُنشأ مدير مؤقّت إلا بطلب صريح: فقاعدة العمل الجديدة الفارغة يجب أن يُنشئ صاحبها المدير الأوّل بنفسه
        # (حدث 2026-12-11: أنشأ الفحص المدير «selftest» على HrEmarats فلم تظهر شاشة المدير الأوّل).
        if "--selftest-temp-admin" not in sys.argv[1:]:
            return "تخطّي — القاعدة بلا مستخدمين؛ أضف --selftest-temp-admin للفحص على قاعدة اختبار فارغة"
        pw = secrets.token_hex(8)            # مدير مؤقّت بكلمة عشوائية على قاعدة الفحص الفارغة
        auth.create_first_admin("selftest", pw, "فحص ذاتي", "المدير")
        if not auth.login("selftest", pw).ok:
            raise RuntimeError("تعذّر دخول مدير الفحص")

        bad = []
        for key, factory in SCREEN_FACTORIES.items():
            try:
                popups.clear()
                widget = factory()
                widget.show()
                app.processEvents()
                widget.close()
                widget.deleteLater()
                if popups:
                    bad.append(f"{key}: رسالة خطأ: {popups[0][:160]}")
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{key}: {exc!r}")
        if bad:
            raise RuntimeError("; ".join(bad))
        return f"{len(SCREEN_FACTORIES)} شاشة"

    check("فتح الشاشات", screens)

    pdf = out / "selftest.pdf"

    def pdf_check() -> str:
        from app.ui.common.html_print import html_to_pdf, pdf_pages

        html = ("<html dir='rtl'><body style='font-family:Segoe UI'><h1>اختبار الطباعة — AH-CODE HR</h1>"
                "<table border=1><tr><td>بند</td><td>1,234.50</td></tr></table></body></html>")
        pages = html_to_pdf(html, pdf)
        if pages < 1 or pdf.stat().st_size < 1000:
            raise RuntimeError("PDF فارغ")
        return f"{pages} صفحة · {pdf.stat().st_size:,} بايت · {pdf_pages(pdf)} عند القراءة"

    check("طباعة PDF (Chromium)", pdf_check)

    def excel() -> str:
        from openpyxl import Workbook, load_workbook

        path = out / "selftest.xlsx"
        wb = Workbook()
        wb.active["A1"] = "اختبار"
        wb.save(path)
        return load_workbook(path).active["A1"].value

    check("Excel", excel)

    def backup() -> str:
        from app.config.paths import app_root
        from app.services.backup_service import BackupService

        service = BackupService(backup_dir=str(out / "Backups"), settings_path=str(out / "backup_settings.json"))
        result = service.create_backup("manual")
        if not result.success:
            raise RuntimeError(result.error_message)
        bundled = app_root() / "pgtools" / "pg_dump.exe"
        return (f"{result.file_name} ({Path(result.file_path).stat().st_size / 1024:,.0f} ك.ب) · pg_dump: "
                f"{service.pg_dump_path} · المرفق: {'موجود' if bundled.exists() else 'غير موجود'}")

    check("النسخ الاحتياطي (pg_dump)", backup)

    reset_db()
    (out / "selftest.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failed else 0
