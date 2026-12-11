"""AH-CODE HR — برنامج الموارد البشرية (تحويل برنامج الأكسس HR03 إلى PySide6 + PostgreSQL، على أساس مشروع أحمد نور)."""

APP_NAME = "AH-CODE HR"
APP_SUBTITLE = "برنامج الموارد البشرية"
APP_TITLE = f"{APP_NAME} — {APP_SUBTITLE}"
APP_VERSION = "0.1.0"
# اسم مجلّد البرنامج في %ProgramData% (ملف الاتصال والنسخ الاحتياطي) و%LOCALAPPDATA% (السجلّات) — خاصّ بهذا المشروع،
# ومختلف عن مجلّد برنامج أحمد نور حتى لا يختلط ملفّا الاتصال على الجهاز نفسه.
APP_DIRNAME = "AHCODE_HR"
# اسم اختصار سطح المكتب (قرار المستخدم 2026-12-11).
DESKTOP_SHORTCUT_NAME = "HR AHCODE"
