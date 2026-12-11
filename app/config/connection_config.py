"""ملف الاتصال (connection.json) — المصدر الوحيد لطريقة وصول هذا الجهاز إلى القاعدة (على غرار Itec).

شكل الملف (JSON)::

    {
      "schema_version": 1,
      "server": {"address": "localhost", "port": 5432},
      "database": {"name": "HrEmarats", "user": "postgres",
                   "password": "dpapi:...", "sslmode": "prefer"},
      "updated_at": "2026-12-01T18:00:00"
    }

كلمة المرور في الملف مشفّرة دائمًا بـ Windows DPAPI (``app.config.crypto``) — ولا تُكتب نصًّا صريحًا أبدًا.

ترتيب البحث عن الملف (يُعتمَد أوّل ملف موجود):

1. ``%AHHR_CONFIG_PATH%`` (للاختبارات والتثبيت).
2. ``%ProgramData%\\AHCODE_HR\\connection.json`` (على مستوى الجهاز — يبقى بعد التحديثات).
3. ``<جذر البرنامج>\\config\\connection.json`` (للتطوير / النسخة المحمولة).

الكتابة: إذا لم يوجد ملف كُتب في ``%ProgramData%\\AHCODE_HR``، فإن لم تتوافر الصلاحية كُتب في
``config\\`` بجوار البرنامج.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app import APP_DIRNAME
from app.config import crypto
from app.config.paths import app_root

SCHEMA_VERSION = 1
CONFIG_FILENAME = "connection.json"
CONFIG_PATH_ENV = "AHHR_CONFIG_PATH"
DEFAULT_PORT = 5432
DEFAULT_DB_NAME = "HrEmarats"
SSL_MODES = ("prefer", "require", "disable", "verify-full")


def _programdata_dir() -> Path | None:
    program_data = os.getenv("ProgramData")
    if os.name == "nt" and program_data:
        return Path(program_data) / APP_DIRNAME
    return None


def _local_config_path() -> Path:
    return app_root() / "config" / CONFIG_FILENAME


def _candidate_paths() -> list[Path]:
    paths: list[Path] = []
    machine = _programdata_dir()
    if machine is not None:
        paths.append(machine / CONFIG_FILENAME)
    paths.append(_local_config_path())
    return paths


def config_path() -> Path:
    """مسار ملف الاتصال (دون إجراء أيّ تغيير على القرص)."""
    override = os.getenv(CONFIG_PATH_ENV)
    if override:
        return Path(override)
    for candidate in _candidate_paths():
        if candidate.exists():
            return candidate
    machine = _programdata_dir()
    return (machine / CONFIG_FILENAME) if machine is not None else _local_config_path()


def config_exists() -> bool:
    return config_path().exists()


@dataclass
class ConnectionProfile:
    server_address: str = "localhost"
    server_port: int = DEFAULT_PORT
    db_name: str = DEFAULT_DB_NAME
    db_user: str = "postgres"
    db_password: str = ""  # نصّ صريح في الذاكرة فقط، ويُشفَّر عند الحفظ
    sslmode: str = "prefer"
    updated_at: str = ""

    def validate(self) -> list[str]:
        """قائمة الأخطاء بالعربية (فارغة = سليم)."""
        errors: list[str] = []
        if not str(self.server_address).strip():
            errors.append("عنوان الخادم مطلوب.")
        try:
            port = int(self.server_port)
        except (TypeError, ValueError):
            port = 0
        if not 1 <= port <= 65535:
            errors.append("يجب أن يكون المنفذ بين 1 و65535.")
        if not str(self.db_name).strip():
            errors.append("اسم قاعدة البيانات مطلوب.")
        if not str(self.db_user).strip():
            errors.append("اسم مستخدم قاعدة البيانات مطلوب.")
        if self.sslmode not in SSL_MODES:
            errors.append("وضع SSL غير معروف.")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "server": {"address": self.server_address, "port": int(self.server_port)},
            "database": {
                "name": self.db_name,
                "user": self.db_user,
                "password": crypto.encrypt(self.db_password),
                "sslmode": self.sslmode,
            },
            "updated_at": self.updated_at or _now_iso(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConnectionProfile":
        server = data.get("server") or {}
        database = data.get("database") or {}
        try:
            password = crypto.decrypt(database.get("password") or "")
        except Exception:  # noqa: BLE001
            # ملف من جهاز آخر (DPAPI مرتبط بالجهاز) ← نتركها فارغة لتطلبها الشاشة.
            password = ""
        return cls(
            server_address=server.get("address") or "localhost",
            server_port=int(server.get("port") or DEFAULT_PORT),
            db_name=database.get("name") or DEFAULT_DB_NAME,
            db_user=database.get("user") or "postgres",
            db_password=password,
            sslmode=database.get("sslmode") or "prefer",
            updated_at=data.get("updated_at") or "",
        )

    def conninfo(self) -> dict[str, Any]:
        """معاملات psycopg.connect (دون وضع كلمة المرور في عنوان URL)."""
        return {
            "host": self.server_address,
            "port": int(self.server_port),
            "dbname": self.db_name,
            "user": self.db_user,
            "password": self.db_password,
            "sslmode": self.sslmode,
        }


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def load() -> ConnectionProfile | None:
    """يقرأ ملف الاتصال، أو يعيد None إذا كان غير موجود أو تالفًا."""
    path = config_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return ConnectionProfile.from_dict(data)


def save(profile: ConnectionProfile, path: Path | None = None) -> Path:
    """يحفظ الملف (كتابة ذرّية). إذا كان %ProgramData% مغلقًا كتب بجوار البرنامج."""
    profile.updated_at = _now_iso()
    payload = json.dumps(profile.to_dict(), indent=2, ensure_ascii=False)
    targets = [path] if path is not None else [config_path(), _local_config_path()]
    last_error: Exception | None = None
    for target in dict.fromkeys(targets):  # دون تكرار وبالترتيب نفسه
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, target)
            return target
        except OSError as exc:
            last_error = exc
    raise OSError(f"تعذّر حفظ ملف الاتصال: {last_error}")
