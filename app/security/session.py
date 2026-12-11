"""جلسة المستخدم الحالي (SESSION) — كما في Itec.

بعد الدخول تُحمَّل كلّ رموز الصلاحيات المسموحة للمستخدم، وتسأل أيّ شاشة
``SESSION.can("module.target.action")``. وإذا لم يكن أحد قد دخل فكلّ شيء ممنوع.
"""

from __future__ import annotations

from typing import Any

_PRIVATE = ("password_hash", "photo")


class SessionContext:
    def __init__(self) -> None:
        self.user: dict[str, Any] | None = None
        self.login_log_id: int | None = None
        self._allowed: frozenset[str] = frozenset()

    def start(self, user: dict[str, Any], allowed_codes: set[str], login_log_id: int | None = None) -> None:
        # لا حاجة إلى الصورة ولا إلى كلمة المرور في الجلسة.
        self.user = {k: v for k, v in user.items() if k not in _PRIVATE}
        self._allowed = frozenset(allowed_codes)
        self.login_log_id = login_log_id

    def refresh_user(self, user: dict[str, Any]) -> None:
        """حين يعدّل المستخدم بياناته هو (فتتحدّث الترويسة)."""
        if self.user and int(user["id"]) == int(self.user["id"]):
            self.user = {k: v for k, v in user.items() if k not in _PRIVATE}

    def reload_permissions(self, allowed_codes: set[str]) -> None:
        self._allowed = frozenset(allowed_codes)

    def clear(self) -> None:
        self.user = None
        self.login_log_id = None
        self._allowed = frozenset()

    @property
    def is_authenticated(self) -> bool:
        return self.user is not None

    @property
    def user_id(self) -> int | None:
        return int(self.user["id"]) if self.user else None

    @property
    def username(self) -> str:
        return str(self.user.get("username") or "") if self.user else ""

    @property
    def is_admin(self) -> bool:
        return bool(self.user and (self.user.get("is_admin") or self.user.get("full_access")))

    def can(self, permission_code: str) -> bool:
        if self.user is None:
            return False
        if self.is_admin:
            return True
        return permission_code in self._allowed

    def can_any(self, permission_codes: list[str]) -> bool:
        return any(self.can(code) for code in permission_codes)

    @property
    def allowed_codes(self) -> frozenset[str]:
        return self._allowed


SESSION = SessionContext()
