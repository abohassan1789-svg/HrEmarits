r"""إعداد الاتصال من سطر الأوامر — يستدعيه مثبّت البرنامج بعد النسخ (دون واجهة).

    AH-CODE-HR.exe --setup-connection --host localhost --port 5432 --db HrEmarats --user postgres
                --password-file <ملف مؤقّت>

* يكتب ملف الاتصال ``%ProgramData%AHCODE_HR\connection.json`` وكلمة المرور فيه مشفّرة بـDPAPI
  (لا تُكتب نصًّا صريحًا في أيّ مكان؛ وملفّ كلمة المرور المؤقّت يحذفه المثبّت فور الانتهاء).
* يختبر الاتصال؛ وإن كان الخادم **على الجهاز نفسه** والخادم يعمل لكنّ القاعدة غير موجودة **أنشأها** (UTF8) —
  فيبدأ البرنامج على الجهاز الرئيسي دون إنشاء يدويّ؛ وعلى جهاز الشبكة لا يُنشئ شيئًا على الخادم البعيد.
* لا يلمس بيانات القاعدة أبدًا: تنفيذ سكريبتات الهيكل يتمّ عند أوّل فتح للبرنامج (``prepare_database``).

**النسخ الاحتياطي (منقول من HrGAD، 2026-12-03):**

* ``--backup-dir <مجلّد>`` (المختار في صفحة «مجلّد النسخ الاحتياطي» بالمثبّت) يُكتب ``backup_dir`` في
  ``%ProgramData%\AHCODE_HR\backup_settings.json`` — فيصير مجلّد **كلّ** النسخ على هذا الجهاز (اليدوية
  والتلقائية وزرّ «فتح مجلّد النسخ»)، مع إبقاء بقيّة إعدادات النسخ كما هي.
* **نسخة قبل التحديث:** إن كانت القاعدة موجودة وفيها جداول، تُؤخذ نسخة كاملة ``pg_dump -Fc`` إلى ذلك المجلّد
  (``before_update_<القاعدة>_<الوقت>.dump``) ويُتحقَّق منها بـ``pg_restore --list`` — لأنّ البرنامج الجديد يحدّث
  هيكل القاعدة عند أوّل فتح. وإن فشلت يرجع الرمز 4 فلا يفتح المثبّت البرنامج.
  ``--pgbin <مجلّد>`` = أدوات PostgreSQL المرفقة بالبرنامج (pgtools)، وتُجرَّب أوّلًا ثم المثبّتة على الجهاز.
* ``--prepare-update``: للترقية فوق تثبيت قديم (لا يُسأل عن الاتصال): يأخذ النسخة قبل التحديث بملف الاتصال الموجود
  في مجلّد النسخ الحالي (**مجلّد النسخ يُختار مرّة واحدة**، قرار المستخدم 2026-12-03، فلا يُمرَّر ``--backup-dir``
  في الترقية ولا يتغيّر). وإن تعذّر الاتصال فلا نسخة (والبرنامج نفسه لن يتّصل فلن يغيّر شيئًا).
* ``--result <ملف>``: يكتب فيه سطرًا (مسار النسخة أو سبب الفشل) يعرضه المثبّت.

رموز الخروج (يترجمها المثبّت إلى رسائل عربية):
0 تمّ الحفظ والاتصال ناجح · 1 أُنشئت القاعدة ثم نجح الاتصال · 10 الخادم غير متاح · 11 بيانات الدخول خاطئة ·
12 القاعدة غير موجودة (ولم تُنشأ) · 13 فشل آخر · 2 معاملات خاطئة · 3 تعذّر حفظ ملف الاتصال ·
**4 فشلت النسخة الاحتياطية قبل التحديث** (لا يُفتح البرنامج).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Callable

import psycopg
from psycopg import sql

from app.config import connection_config as cc
from app.config.db_errors import is_missing_database

OK = 0
OK_CREATED = 1
BAD_USAGE = 2
SAVE_FAILED = 3
UNREACHABLE = 10
AUTH_FAILED = 11
DB_MISSING = 12
OTHER_FAILURE = 13
BACKUP_FAILED = 4

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}
_TIMEOUT = 8


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="AH-CODE-HR", add_help=False)
    p.add_argument("--setup-connection", action="store_true")
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", default=str(cc.DEFAULT_PORT))
    p.add_argument("--db", default=cc.DEFAULT_DB_NAME)
    p.add_argument("--user", default="postgres")
    p.add_argument("--password-file", default="")
    p.add_argument("--prepare-update", action="store_true")
    p.add_argument("--backup-dir", default="")
    p.add_argument("--pgbin", default="")
    p.add_argument("--result", default="")
    return p


def _is_local(host: str) -> bool:
    return host.strip().lower() in _LOCAL_HOSTS


def _probe(profile: cc.ConnectionProfile) -> int:
    """يجرّب الاتصال بالقاعدة المطلوبة ويصنّف النتيجة برمز."""
    try:
        psycopg.connect(connect_timeout=_TIMEOUT, **profile.conninfo()).close()
    except psycopg.Error as exc:
        sqlstate = getattr(exc, "sqlstate", None)
        low = str(exc).lower()
        if sqlstate in {"28P01", "28000"} or "authentication failed" in low or "no password supplied" in low:
            return AUTH_FAILED
        if is_missing_database(exc):
            return DB_MISSING
        if sqlstate is None:        # لا استجابة من الخادم (غير متاح / عنوان خاطئ / منفذ مغلق)
            return UNREACHABLE
        return OTHER_FAILURE
    return OK


def _create_database(profile: cc.ConnectionProfile) -> None:
    """ينشئ القاعدة (باسمها كما كُتب، بعلامات تنصيص) عبر القاعدة الصيانة ``postgres``."""
    info = {**profile.conninfo(), "dbname": "postgres", "connect_timeout": _TIMEOUT}
    with psycopg.connect(autocommit=True, **info) as conn:
        name = sql.Identifier(profile.db_name)
        try:
            conn.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(name))
        except psycopg.Error:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(name))     # احتياط: ترميز الخادم الافتراضي


def run_setup(argv: list[str], runner: "Runner | None" = None) -> int:
    args, _unknown = _parser().parse_known_args(argv)
    if args.prepare_update:
        return run_prepare_update(args, runner)
    password = ""
    if args.password_file:
        try:   # utf-8-sig: المثبّت يكتب الملف بعلامة BOM
            password = Path(args.password_file).read_text(encoding="utf-8-sig").rstrip("\r\n")
        except OSError:
            return BAD_USAGE
    try:
        port = int(args.port)
    except ValueError:
        port = 0
    profile = cc.ConnectionProfile(
        server_address=args.host.strip(), server_port=port, db_name=args.db.strip(),
        db_user=args.user.strip(), db_password=password,
    )
    if profile.validate():
        return BAD_USAGE
    try:
        cc.save(profile)
    except OSError:
        return SAVE_FAILED
    _record_backup_dir(args.backup_dir)

    code = _probe(profile)
    if code == DB_MISSING and _is_local(profile.server_address):
        try:
            _create_database(profile)
        except Exception:  # noqa: BLE001 — يبقى الرمز «القاعدة غير موجودة»
            return DB_MISSING
        code = _probe(profile)
        return OK_CREATED if code == OK else code
    if code == OK:
        return _backup_if_needed(profile, args, runner, code)
    return code


def run_prepare_update(args, runner: "Runner | None" = None) -> int:  # noqa: ANN001
    """الترقية فوق تثبيت قديم: مجلّد النسخ + نسخة قبل التحديث بملف الاتصال الموجود."""
    _record_backup_dir(args.backup_dir)
    profile = cc.load()
    if profile is None:
        return OK                       # لا اتصال محفوظ ← لا قاعدة يغيّرها البرنامج
    code = _probe(profile)
    if code != OK:
        _write_result(args.result, "")
        return code                     # لا اتصال ← لا نسخة (والبرنامج لن يتّصل فلن يغيّر شيئًا)
    return _backup_if_needed(profile, args, runner, OK)


# ---- النسخ الاحتياطي (منقول من HrGAD) ------------------------------------------
Runner = Callable[[list], subprocess.CompletedProcess]
_CREATE_NO_WINDOW = 0x08000000


class BackupError(RuntimeError):
    """تعذّرت النسخة قبل التحديث — فلا يُكمل التحديث."""


def _default_runner(cmd: list, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL,
                          creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0)


def _write_result(path: str, text: str) -> None:
    if path:
        try:
            Path(path).write_text(text, encoding="utf-8")
        except OSError:
            pass


def _record_backup_dir(backup_dir: str) -> Path | None:
    """يجعل المجلّد المختار في المثبّت مجلّد كلّ النسخ على هذا الجهاز (يُدمج مع بقيّة إعدادات النسخ)."""
    if not backup_dir or not backup_dir.strip():
        return None
    from app.services.backup_service import default_settings_path

    target = default_settings_path()
    data: dict = {}
    try:
        existing = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(existing, dict):
            data = existing
    except (OSError, ValueError):
        pass
    data["backup_dir"] = str(Path(backup_dir.strip()))
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        return None
    return target


def _has_tables(profile: cc.ConnectionProfile) -> bool:
    """هل في القاعدة جداول (أيّ مخطّط غير مخطّطات النظام)؟ — وإن تعذّر الفحص فلا نُكمل دون نسخة."""
    try:
        with psycopg.connect(connect_timeout=_TIMEOUT, **profile.conninfo()) as conn:
            return conn.execute(
                "SELECT count(*) FROM information_schema.tables WHERE table_type = 'BASE TABLE' "
                "AND table_schema NOT IN ('pg_catalog', 'information_schema')").fetchone()[0] > 0
    except Exception as exc:  # noqa: BLE001
        raise BackupError(f"تعذّرت قراءة القاعدة ({exc})") from exc


def _pg_dump_candidates(pgbin: str) -> list[Path]:
    """pg_dump المرفق بالبرنامج أوّلًا، ثم المثبّت على الجهاز (الأحدث أوّلًا) — فـpg_dump يرفض خادمًا أحدث منه
    فيُجرَّب التالي."""
    from app.services.backup_service import local_pg_tools

    found: list[Path] = []
    if pgbin:
        found.append(Path(pgbin) / "pg_dump.exe")
    found += [p for p in local_pg_tools("pg_dump.exe") if p not in found]
    return [p for p in found if p.exists()]


def backup_before_update(profile: cc.ConnectionProfile, backup_dir: str, pgbin: str = "",
                         runner: "Runner | None" = None) -> Path:
    """نسخة كاملة من القاعدة الموجودة قبل أن يمسّها البرنامج الجديد (``pg_dump -Fc``، يُتحقَّق منها)."""
    run = runner or _default_runner
    folder = Path(backup_dir)
    try:   # المجلّد مختار في المثبّت (قرص USB أو مجلّد شبكة قد يغيب) ← لا نسخة ← لا نُكمل
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(f"تعذّر إنشاء مجلّد النسخ: {folder} ({exc})") from exc
    out = folder / f"before_update_{profile.db_name}_{time.strftime('%Y%m%d_%H%M%S')}.dump"
    env = dict(os.environ, PGPASSWORD=profile.db_password, PGCONNECT_TIMEOUT="15", PGSSLMODE=profile.sslmode)
    candidates = _pg_dump_candidates(pgbin)
    if not candidates:
        raise BackupError("لم يُعثر على pg_dump")
    last = ""
    for pg_dump in candidates:
        res = run([pg_dump, "-h", profile.server_address, "-p", str(profile.server_port), "-U", profile.db_user,
                   "--no-password", "-Fc", "-f", out, profile.db_name], env)
        if res.returncode == 0 and out.exists() and out.stat().st_size > 0:
            restore = pg_dump.parent / "pg_restore.exe"
            check = run([restore, "--list", out], None) if restore.exists() else None
            entries = (sum(1 for ln in (check.stdout or "").splitlines() if ln and not ln.startswith(";"))
                       if check is not None and check.returncode == 0 else -1)
            if check is not None and entries <= 0:
                last = f"تعذّرت قراءة ملف النسخة ({(check.stderr or '').strip()[:300]})"
                continue
            return out
        lines = (res.stderr or "").strip().splitlines()
        last = lines[-1] if lines else f"رمز الخروج {res.returncode}"
    try:
        out.unlink()
    except OSError:
        pass
    if profile.db_password:
        last = last.replace(profile.db_password, "******")
    raise BackupError(last)


def _backup_if_needed(profile: cc.ConnectionProfile, args, runner: "Runner | None", code: int) -> int:  # noqa: ANN001
    """إن كانت في القاعدة جداول: نسخة قبل التحديث في مجلّد النسخ، وإلا فلا شيء. ومجلّد النسخ = المختار في هذا
    التثبيت، وإلا مجلّد البرنامج الحالي (الذي اختاره المستخدم من قبل أو غيّره من البرنامج) — فالتحديث لا يسأل عنه."""
    from app.services.backup_service import BackupService

    folder = args.backup_dir.strip() or BackupService(repository=object(), pg_dump_path="pg_dump").backup_dir
    try:
        if not _has_tables(profile):
            _write_result(args.result, "")
            return code
        out = backup_before_update(profile, folder, args.pgbin, runner)
    except BackupError as exc:
        _write_result(args.result, str(exc))
        return BACKUP_FAILED
    _write_result(args.result, str(out))
    return code
