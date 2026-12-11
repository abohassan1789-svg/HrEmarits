"""اختبار الاتصال بقاعدة البيانات (تستخدمه شاشة إعداد الاتصال وتسلسل فتح البرنامج).

إضافة على Itec: إذا كانت القاعدة «غير موجودة» بالاسم المكتوب، نجرّب الاسم نفسه بحروف صغيرة —
لأنّ ``CREATE DATABASE HrEmarats`` دون علامات تنصيص تُنشئ القاعدة باسم ``hremarats``. فإذا وجدناها بالاسم
الصغير أخبرنا المستخدم واقترحنا الاسم الفعلي (``suggested_db_name``) دون أن نغيّر شيئًا من تلقاء أنفسنا.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import psycopg

from app.config import connection_config as cc
from app.config.db_errors import describe_connection_error, is_missing_database
from app.database.db import APPLICATION_NAME, CONNECT_TIMEOUT_SECONDS


@dataclass(frozen=True)
class ConnectionTestResult:
    ok: bool
    message: str
    server_version: str = ""
    suggested_db_name: str = ""     # الاسم الفعلي إذا كانت القاعدة موجودة بحروف صغيرة


def _server_version(profile: cc.ConnectionProfile) -> str:
    with psycopg.connect(connect_timeout=CONNECT_TIMEOUT_SECONDS, application_name=APPLICATION_NAME,
                         **profile.conninfo()) as conn:
        return str(conn.execute("SHOW server_version").fetchone()[0])


def _describe(exc: BaseException, profile: cc.ConnectionProfile) -> str:
    return describe_connection_error(exc, host=profile.server_address, port=profile.server_port,
                                     db_name=profile.db_name, password=profile.db_password)


def test_connection(profile: cc.ConnectionProfile) -> ConnectionTestResult:
    errors = profile.validate()
    if errors:
        return ConnectionTestResult(False, " | ".join(errors))
    try:
        version = _server_version(profile)
    except Exception as exc:  # noqa: BLE001 — تتحوّل الأخطاء كلّها إلى رسالة عربية
        lower = profile.db_name.lower()
        if is_missing_database(exc) and lower != profile.db_name:
            try:
                _server_version(replace(profile, db_name=lower))
            except Exception:  # noqa: BLE001 — غير موجودة بالاسم الصغير أيضًا ← الرسالة الأصلية
                pass
            else:
                return ConnectionTestResult(
                    False,
                    f"قاعدة البيانات «{profile.db_name}» غير موجودة بالحروف الكبيرة، لكنها موجودة باسم «{lower}» "
                    "(يُصغِّر PostgreSQL الاسم إذا أُنشئت القاعدة دون علامات تنصيص).\n"
                    f"غيّر اسم قاعدة البيانات إلى «{lower}» ثم اضغط «اختبار الاتصال» مرّة أخرى.",
                    suggested_db_name=lower,
                )
        return ConnectionTestResult(False, _describe(exc, profile))
    return ConnectionTestResult(
        True,
        f"تمّ الاتصال بقاعدة «{profile.db_name}» بنجاح (PostgreSQL {version}).",
        version,
    )
