"""مساعدات اختبارات نظام الصلاحيات: المدير الأوّل بقيم اختبار عشوائية (ليست كلمات مرور حقيقية).

لا يوجد في البرنامج مدير افتراضي (قرار المستخدم 2026-12-01)، فتُنشئ الاختبارات المدير بنفسها
بـ ``AuthService.create_first_admin`` على قاعدة الاختبار المؤقّتة.
"""

from __future__ import annotations

import secrets

from app.security.password_hasher import PasswordHasher
from app.services.auth_service import AuthService

FAST = PasswordHasher(iterations=1_000)   # أسرع في الاختبارات
ADMIN = "manager"
ADMIN_PW = secrets.token_hex(8)           # قيمة اختبار عشوائية تتولّد عند كلّ تشغيل


def seed_admin(db) -> int:  # noqa: ANN001 - Database
    """ينشئ المدير الأوّل على قاعدة الاختبار (بعد تنفيذ السكريبتات)."""
    return AuthService(db, hasher=FAST).create_first_admin(ADMIN, ADMIN_PW, "مدير النظام", "المدير")
