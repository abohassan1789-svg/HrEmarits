"""مشغّل سكريبتات القاعدة (migrations): ملفات SQL مرقَّمة في ``app/database/migrations/`` — كما في Itec.

* اسم الملف: ``NNNN_وصف_إنجليزي.sql`` (مثل ``0001_schemas.sql``)، وتُنفَّذ بالترتيب.
* يُنفَّذ كلّ سكريبت **مرّة واحدة** داخل معاملة مستقلّة، ويُسجَّل ما نُفِّذ في
  ``core.schema_migrations`` (الرقم، والاسم، والبصمة، والوقت، والمنفِّذ).
* **يُمنع تعديل سكريبت نُفِّذ**: إذا تغيّرت بصمته يرفض البرنامج المتابعة — والتعديل يكون في سكريبت
  جديد برقم أكبر.
* قفل استشاري (advisory lock) حتى لا يشغّل جهازان السكريبت نفسه مرّتين إذا فُتح البرنامج عليهما معًا.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.config.paths import resource_root
from app.database.db import Database

logger = logging.getLogger(__name__)

_FILE_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
_LOCK_KEY = 7_420_261_201  # رقم ثابت لقفل السكريبتات

_BOOTSTRAP_SQL = """
CREATE SCHEMA IF NOT EXISTS core;
CREATE TABLE IF NOT EXISTS core.schema_migrations (
    version     integer PRIMARY KEY,
    name        text        NOT NULL,
    checksum    char(64)    NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now(),
    applied_by  text        NOT NULL DEFAULT current_user
);
COMMENT ON TABLE core.schema_migrations IS 'سجلّ سكريبتات قاعدة البيانات التي نُفِّذت';
"""


class MigrationError(RuntimeError):
    """خطأ في سكريبتات القاعدة (رسالته بالعربية)."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path

    @property
    def sql(self) -> str:
        return self.path.read_text(encoding="utf-8")

    @property
    def checksum(self) -> str:
        # توحيد نهايات الأسطر حتى يعطي الملف نفسه البصمة نفسها على أيّ جهاز.
        normalized = self.sql.replace("\r\n", "\n").encode("utf-8")
        return hashlib.sha256(normalized).hexdigest()


def migrations_dir() -> Path:
    return resource_root() / "app" / "database" / "migrations"


def discover(folder: Path | None = None) -> list[Migration]:
    folder = folder or migrations_dir()
    found: dict[int, Migration] = {}
    for path in sorted(folder.glob("*.sql")):
        match = _FILE_RE.match(path.name)
        if not match:
            raise MigrationError(f"اسم ملف سكريبت غير صحيح: {path.name} (يجب أن يكون NNNN_name.sql)")
        version = int(match.group(1))
        if version in found:
            raise MigrationError(f"رقم سكريبت مكرَّر: {version:04d}")
        found[version] = Migration(version, match.group(2), path)
    return [found[v] for v in sorted(found)]


def applied(db: Database) -> dict[int, str]:
    rows = db.fetch_all("SELECT version, checksum FROM core.schema_migrations ORDER BY version")
    return {int(r["version"]): str(r["checksum"]).strip() for r in rows}


def pending(db: Database, folder: Path | None = None) -> list[Migration]:
    db.execute_script(_BOOTSTRAP_SQL)
    done = applied(db)
    return [m for m in discover(folder) if m.version not in done]


ProgressFn = Callable[[int, int, str], None]


def migrate(db: Database, folder: Path | None = None, progress: ProgressFn | None = None) -> list[Migration]:
    """ينفّذ كلّ السكريبتات التي لم تُنفَّذ بعد، ويُعيد ما نُفِّذ."""
    db.execute_script(_BOOTSTRAP_SQL)
    # إذا كان جهاز آخر يحدّث القاعدة الآن ننتظره حتى ينتهي، ثم نعيد المهلة.
    db.execute("SET lock_timeout = 0")
    try:
        db.fetch_one("SELECT pg_advisory_lock(%s)", (_LOCK_KEY,))
    finally:
        db.execute("RESET lock_timeout")
    try:
        all_migrations = discover(folder)
        done = applied(db)

        for m in all_migrations:
            if m.version in done and done[m.version] != m.checksum:
                raise MigrationError(
                    f"السكريبت {m.path.name} عُدِّل بعد تنفيذه على القاعدة.\n"
                    "يُمنع تعديل سكريبت نُفِّذ — أنشئ سكريبتًا جديدًا برقم أكبر."
                )
        known = {m.version for m in all_migrations}
        unknown = sorted(v for v in done if v not in known)
        if unknown:
            raise MigrationError(
                "في القاعدة سكريبتات أحدث من نسخة البرنامج هذه "
                f"({', '.join(f'{v:04d}' for v in unknown)}). حدِّث البرنامج."
            )

        todo = [m for m in all_migrations if m.version not in done]
        for index, m in enumerate(todo, start=1):
            if progress:
                progress(index, len(todo), m.name)
            logger.info("تنفيذ السكريبت %04d_%s", m.version, m.name)
            try:
                with db.transaction() as cur:
                    # سكريبت على بيانات كثيرة قد يطول ← دون مهلة (داخل هذه المعاملة فقط).
                    cur.execute("SET LOCAL statement_timeout = 0; SET LOCAL lock_timeout = 0")
                    cur.execute(m.sql)
                    cur.execute(
                        "INSERT INTO core.schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                        (m.version, m.name, m.checksum),
                    )
            except MigrationError:
                raise
            except Exception as exc:
                raise MigrationError(f"فشل تنفيذ السكريبت {m.path.name}:\n{exc}") from exc
        return todo
    finally:
        try:
            db.fetch_one("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))
        except Exception:  # noqa: BLE001 — قد يكون الاتصال انقطع، والقفل يُفكّ تلقائيًّا مع إغلاق الجلسة
            pass


def current_version(db: Database) -> int:
    db.execute_script(_BOOTSTRAP_SQL)
    return int(db.fetch_value("SELECT COALESCE(MAX(version), 0) FROM core.schema_migrations") or 0)
