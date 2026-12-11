"""إعداد الاختبارات: Qt دون شاشة (offscreen) وتطبيق واحد لكلّ الجلسة.

* كلّ اختبار يعمل على ملف اتصال في مجلّد مؤقّت (``AHHR_CONFIG_PATH``) — فلا يمسّ ملف الاتصال الحقيقي
  في %ProgramData% أبدًا، ولا يحتاج أيّ اختبار كلمة مرور حقيقية.
* **اختبارات القاعدة (integration) لا تمسّ HrEmarats ولا خادم المستخدم أبدًا:** يُنشأ لها خادم PostgreSQL
  مؤقّت خاصّ (``initdb`` في مجلّد مؤقّت، على منفذ حرّ، بمصادقة trust محلّية فقط)، ويُحذف في آخر الجلسة؛
  ولكلّ اختبار قاعدة فارغة جديدة فيه. وإن لم توجد أدوات PostgreSQL على الجهاز تُتخطّى هذه الاختبارات.
  ويمكن تحديد مجلّد الأدوات بالمتغيّر ``AHHR_PG_BIN``.
"""

from __future__ import annotations

import glob
import os
import shutil
import socket
import subprocess
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import psycopg  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import connection_config as cc  # noqa: E402


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance() or QApplication([])
    from app.ui.common.theme import apply_app_theme

    apply_app_theme(app)
    return app


@pytest.fixture(autouse=True)
def temp_config(tmp_path, monkeypatch):
    path = tmp_path / "connection.json"
    monkeypatch.setenv(cc.CONFIG_PATH_ENV, str(path))
    return path


@pytest.fixture(autouse=True)
def temp_backup_settings(tmp_path, monkeypatch):
    """النسخ الاحتياطي في الاختبارات: إعدادات ومجلّد مؤقّتان (لا يُمسّ %ProgramData%)، والنسخ التلقائي
    عند الفتح والإغلاق متوقّف (اختبارات الواجهة الرئيسية تُغلقها) إلا في اختباراته."""
    import json as _json

    settings = tmp_path / "backup_settings.json"
    settings.write_text(_json.dumps({"backup_on_startup": False, "backup_on_shutdown": False}), encoding="utf-8")
    monkeypatch.setenv("AHHR_BACKUP_SETTINGS_PATH", str(settings))
    monkeypatch.setenv("AHHR_BACKUP_DIR", str(tmp_path / "Backups"))
    return settings


# ---- خادم PostgreSQL مؤقّت للاختبارات ----------------------------------------
def _pg_bin() -> Path | None:
    explicit = os.environ.get("AHHR_PG_BIN")
    candidates = [explicit] if explicit else []
    candidates += sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin"), reverse=True)
    which = shutil.which("initdb")
    if which:
        candidates.append(str(Path(which).parent))
    for folder in candidates:
        if folder and (Path(folder) / ("initdb.exe" if os.name == "nt" else "initdb")).exists():
            return Path(folder)
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def pg_server(tmp_path_factory):
    """خادم مؤقّت: يُعيد معاملات الاتصال بقاعدة postgres فيه."""
    bin_dir = _pg_bin()
    if bin_dir is None:
        pytest.skip("أدوات PostgreSQL (initdb) غير موجودة على الجهاز — تُتخطّى اختبارات القاعدة")
    data = tmp_path_factory.mktemp("pgdata")
    port = _free_port()
    # دون التقاط المخرجات: الخادم يرث مقابض المخرجات فيبقى subprocess منتظرًا إلى الأبد على ويندوز.
    run = dict(check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
               timeout=180)
    subprocess.run([str(bin_dir / "initdb"), "-D", str(data), "-U", "postgres", "-A", "trust",
                    "-E", "UTF8", "--locale=C", "--no-sync"], **run)
    log = data / "server.log"
    subprocess.run([str(bin_dir / "pg_ctl"), "-D", str(data), "-l", str(log), "-w", "-t", "60",
                    "-o", f"-p {port} -c listen_addresses=127.0.0.1 -c fsync=off", "start"], **run)
    try:
        yield {"host": "127.0.0.1", "port": port, "user": "postgres", "dbname": "postgres"}
    finally:
        subprocess.run([str(bin_dir / "pg_ctl"), "-D", str(data), "-m", "immediate", "-w", "stop"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=60)


@pytest.fixture()
def temp_db(pg_server):
    """قاعدة فارغة جديدة لكلّ اختبار على الخادم المؤقّت."""
    from app.database.db import Database

    name = f"ahn_test_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(**pg_server, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}" ENCODING \'UTF8\' TEMPLATE template0')
    profile = cc.ConnectionProfile(server_address=pg_server["host"], server_port=pg_server["port"],
                                   db_name=name, db_user=pg_server["user"], db_password="", sslmode="disable")
    db = Database(profile)
    try:
        yield db
    finally:
        db.close()
        with psycopg.connect(**pg_server, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
