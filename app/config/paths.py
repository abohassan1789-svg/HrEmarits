"""مسارات البرنامج (تعمل في وضع التطوير وفي ملف exe المجمَّع)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from app import APP_DIRNAME


def app_root() -> Path:
    """جذر البرنامج: مجلّد ملف exe إن كان مجمَّعًا، وإلا فمجلّد المشروع."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def resource_root() -> Path:
    """موضع الملفات المرفقة (الصور…) — داخل _MEIPASS إن كان البرنامج مجمَّعًا."""
    bundle = getattr(sys, "_MEIPASS", None)
    return Path(bundle) if bundle else app_root()


def user_data_dir() -> Path:
    """%LOCALAPPDATA%\\AHCODE_HR (للسجلّات) — وإلا فمجلّد بجوار البرنامج."""
    local = os.getenv("LOCALAPPDATA")
    return Path(local) / APP_DIRNAME if local else app_root() / "data"


def logs_dir() -> Path:
    return user_data_dir() / "logs"


def machine_data_dir() -> Path:
    """%ProgramData%\\AHCODE_HR (على مستوى الجهاز: ملف الاتصال وإعدادات النسخ الاحتياطي ومجلّد النسخ)
    — وإلا فمجلّد ``data`` بجوار البرنامج."""
    program_data = os.getenv("ProgramData")
    if os.name == "nt" and program_data:
        return Path(program_data) / APP_DIRNAME
    return app_root() / "data"


# المرفقات داخل قاعدة البيانات (المرحلة 8-ب — القرار 11): لا مجلّد مرفقات على الجهاز.
