"""الدخول والخروج وإنشاء المدير الأوّل — منقول من Itec مع تعديل واحد بقرار المستخدم (2026-12-01):

**لا يوجد مدير افتراضي بكلمة مرور ثابتة.** إذا لم يوجد أيّ مستخدم في القاعدة تظهر شاشة
«إنشاء المدير» عند أوّل تشغيل، فيُدخل المستخدم بنفسه اسم المدير وكلمة مروره
(``needs_first_admin`` ثم ``create_first_admin``)، ولا تعمل هذه الدالة إلا إذا كانت القاعدة بلا مستخدمين.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.security_repository import SecurityRepository
from app.security.password_hasher import PasswordHasher
from app.security.session import SESSION
from app.services.audit_service import AuditService, device_name
from app.services.errors import BusinessError
from app.services.permission_service import PermissionService

logger = logging.getLogger(__name__)

MAX_USERNAME = 60


@dataclass
class LoginResult:
    ok: bool
    message: str = ""
    user: dict[str, Any] | None = None


class AuthService:
    def __init__(self, db: Database | None = None, repository: SecurityRepository | None = None,
                 hasher: PasswordHasher | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or SecurityRepository(self.db)
        self.hasher = hasher or PasswordHasher()
        self.permissions = PermissionService(self.db, self.repository)
        self.audit = AuditService(self.db)

    # ---- أوّل تشغيل --------------------------------------------------------
    def needs_first_admin(self) -> bool:
        """هل القاعدة بلا أيّ مستخدم (فتظهر شاشة إنشاء المدير)؟"""
        return self.repository.count_users() == 0

    def create_first_admin(self, username: str, password: str, full_name: str = "",
                           job_title: str = "") -> int:
        """ينشئ المدير الأوّل (مدير + صلاحية كاملة) — ولا يعمل إلا إذا لم يوجد أيّ مستخدم.

        يُقفَل جدول المستخدمين داخل المعاملة حتى لا يُنشئ جهازان مديرًا أوّل في اللحظة نفسها.
        """
        username = (username or "").strip()
        if not username:
            raise BusinessError("اسم المستخدم مطلوب.")
        if len(username) > MAX_USERNAME:
            raise BusinessError(f"اسم المستخدم أطول من المسموح ({MAX_USERNAME} حرفًا).")
        if not password:
            raise BusinessError("كلمة المرور مطلوبة.")
        clean = {
            "username": username,
            "password_hash": self.hasher.hash(password),
            "full_name": (full_name or "").strip() or None,
            "job_title": (job_title or "").strip() or None,
            "language": "ar",
            "is_active": True,
            "is_admin": True,
            "full_access": True,
            "notes": "المدير الأوّل (أُنشئ عند أوّل تشغيل)",
        }
        with self.db.atomic() as tx:
            tx.execute("LOCK TABLE sec.app_users IN SHARE ROW EXCLUSIVE MODE")
            if self.repository.count_users(ex=tx) > 0:
                raise BusinessError("يوجد مستخدمون في النظام بالفعل — لا يمكن إنشاء المدير الأوّل مرّة أخرى.")
            user_id = self.repository.create_user(clean, ex=tx)
            self.audit.record(tx, action="create", entity="sec.app_users", entity_id=user_id,
                              entity_label="مستخدم", record_label=username,
                              after=self.repository.get_user(user_id, ex=tx), extra={"first_admin": True})
        logger.info("أُنشئ المدير الأوّل (%s)", username)
        return user_id

    # ---- الدخول ------------------------------------------------------------
    def authenticate(self, username: str, password: str) -> tuple[dict[str, Any] | None, str | None]:
        username = (username or "").strip()
        if not username:
            return None, "اكتب اسم المستخدم"
        if not password:
            return None, "اكتب كلمة المرور"
        user = self.repository.get_user_by_username(username)
        if user is None:
            return None, "اسم المستخدم غير موجود"
        if not user.get("is_active"):
            return None, "هذا المستخدم موقوف، تواصل مع المدير"
        if not self.hasher.verify(password, user.get("password_hash")):
            return None, "كلمة المرور غير صحيحة"
        return user, None

    def login(self, username: str, password: str) -> LoginResult:
        """تحقّق ← تسجيل في سجلّ الدخول ← تحميل الصلاحيات في SESSION."""
        user, error = self.authenticate(username, password)
        device = device_name()
        if user is None:
            if (username or "").strip():
                self.repository.insert_login_log(None, username.strip()[:MAX_USERNAME], "failed",
                                                 device_name=device, notes=error)
            return LoginResult(False, error or "تعذّر الدخول")
        with self.db.atomic() as tx:
            self.repository.update_last_login(user["id"], ex=tx)
            log_id = self.repository.insert_login_log(user["id"], user["username"], "success",
                                                      device_name=device, ex=tx)
        user = self.repository.get_user(user["id"]) or user
        SESSION.start(user, self.permissions.effective_codes(user), log_id)
        logger.info("دخول المستخدم %s", user["username"])
        return LoginResult(True, "", user)

    def logout(self) -> None:
        if SESSION.login_log_id is not None:
            try:
                self.repository.set_logout(SESSION.login_log_id)
            except Exception:  # noqa: BLE001 — لا يتوقّف الخروج على السجلّ
                logger.exception("تعذّر تسجيل وقت الخروج")
        logger.info("خروج المستخدم %s", SESSION.username)
        SESSION.clear()

    def reload_session_permissions(self) -> None:
        """بعد تعديل الصلاحيات: يأخذ المستخدم الحالي صلاحياته الجديدة فورًا."""
        if SESSION.user_id is None:
            return
        user = self.repository.get_user(SESSION.user_id)
        if user is not None:
            SESSION.refresh_user(user)
            SESSION.reload_permissions(self.permissions.effective_codes(user))

    def current_user_photo(self) -> bytes | None:
        """صورة المستخدم الحالي للترويسة (أو None)."""
        if SESSION.user_id is None:
            return None
        data, _mime = self.repository.get_user_photo(SESSION.user_id)
        return data
