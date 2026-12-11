"""تجهيز القاعدة عند فتح البرنامج (منقول من Itec):
الاتصال ← تنفيذ سكريبتات القاعدة ← مزامنة الصلاحيات ← معرفة هل يلزم إنشاء المدير الأوّل.

الفروق عن Itec: الإعدادات من ``db.profile`` (ملف الاتصال)، ولا مدير افتراضيًّا (تظهر شاشة إنشاء
المدير بدلًا منه)، ولا خطوة لدفتر المخزون.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from typing import Callable

from app.config.db_errors import describe_connection_error
from app.database import migrator
from app.database.db import Database

logger = logging.getLogger(__name__)

StepFn = Callable[[int, str], None]


@dataclass
class StartupResult:
    ok: bool
    message: str = ""
    db_name: str = ""
    server: str = ""
    server_version: str = ""
    schema_version: int = 0
    applied_now: list[str] = field(default_factory=list)
    needs_admin: bool = False
    permissions: dict = field(default_factory=dict)


def prepare_database(db: Database, step: StepFn | None = None) -> StartupResult:
    step = step or (lambda _p, _t: None)
    p = db.profile
    try:
        step(15, "الاتصال بقاعدة البيانات…")
        version = db.server_version()

        step(40, "تحديث هيكل قاعدة البيانات…")
        todo = migrator.pending(db)

        def progress(index: int, total: int, name: str) -> None:
            step(40 + int(45 * index / max(total, 1)), f"تنفيذ السكريبت {index} من {total}: {name}")

        applied = migrator.migrate(db, progress=progress) if todo else []
        schema_version = migrator.current_version(db)

        from app.services.auth_service import AuthService
        from app.services.permissions_sync_service import PermissionsSyncService

        step(88, "تحديث الرواتب السارية…")
        from app.repositories.salary_history_repository import SalaryHistoryRepository

        synced = SalaryHistoryRepository(db).sync_current(dt.date.today())
        if synced:
            logger.info("الراتب الأساسي الساري اليوم حُدِّث لـ %s موظف (سجلّ الراتب)", synced)

        step(90, "مزامنة الصلاحيات…")
        sync = PermissionsSyncService(db).sync()
        logger.info("مزامنة الصلاحيات: %s", sync)
        step(96, "تجهيز المستخدمين…")
        needs_admin = AuthService(db).needs_first_admin()
        step(100, "جاهز")
    except migrator.MigrationError as exc:
        logger.exception("فشل تحديث هيكل القاعدة")
        return StartupResult(False, str(exc), p.db_name)
    except Exception as exc:  # noqa: BLE001
        logger.exception("فشل تجهيز القاعدة")
        return StartupResult(False, describe_connection_error(
            exc, host=p.server_address, port=p.server_port, db_name=p.db_name, password=p.db_password,
            fallback_prefix="تعذّر تجهيز قاعدة البيانات",
        ), p.db_name)

    return StartupResult(
        True,
        "تمّ الاتصال وتجهيز القاعدة.",
        db_name=p.db_name,
        server=f"{p.server_address}:{p.server_port}",
        server_version=version,
        schema_version=schema_version,
        applied_now=[f"{m.version:04d}_{m.name}" for m in applied],
        needs_admin=needs_admin,
        permissions=sync,
    )
