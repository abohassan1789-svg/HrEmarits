"""اختبارات النسخ الاحتياطي (منقول من HrGAD): الخدمة بمشغّل وهمي، ثم pg_dump حقيقي على قاعدة مؤقّتة،
والشاشة، والصلاحيات، والنسخة قبل التحديث في المثبّت (setup_cli)."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from app.config import connection_config as cc
from app.services import backup_service as bs
from app.services.backup_service import BackupService

PASSWORD = "s3cret-كلمة"


class FakeRepo:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def insert_log(self, backup_type, file_name, file_path, status, error_message=None, created_by=None):
        row = {"id": len(self.rows) + 1, "backup_type": backup_type, "file_name": file_name, "file_path": file_path,
               "status": status, "error_message": error_message, "created_by": created_by,
               "created_at": datetime.now()}
        self.rows.append(row)
        return {"id": row["id"], "created_at": row["created_at"]}

    def list_logs(self, limit=500):
        return sorted(self.rows, key=lambda r: -r["id"])[:limit]

    def get_log(self, log_id):
        return next((r for r in self.rows if r["id"] == log_id), None)

    def delete_log(self, log_id):
        self.rows = [r for r in self.rows if r["id"] != log_id]

    def oldest_success_logs(self, keep):
        ok = [r for r in sorted(self.rows, key=lambda r: -r["id"]) if r["status"] == "success" and r["file_path"]]
        return ok[keep:]


def _profile() -> cc.ConnectionProfile:
    return cc.ConnectionProfile(server_address="127.0.0.1", server_port=5999, db_name="HrEmarats",
                                db_user="postgres", db_password=PASSWORD)


COMPLETE_DUMP = ("-- dump\nCREATE TABLE x();\n\n--\n-- PostgreSQL database dump complete\n--\n\n"
                 "\\unrestrict abc123\n")          # آخر ملف pg_dump 18: العلامة ثمّ سطر \unrestrict


def _writing_runner(calls: list, content: str = COMPLETE_DUMP):
    def run(command, env):
        calls.append((command, env))
        Path(command[command.index("--file") + 1]).write_text(content, encoding="utf-8")
        return 0, ""
    return run


@pytest.fixture()
def svc_env(tmp_path):
    repo = FakeRepo()
    calls: list = []
    service = BackupService(repository=repo, backup_dir=tmp_path / "B", settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=_writing_runner(calls), profile=_profile())
    return service, repo, calls, tmp_path


# ---- الخدمة (دون قاعدة) ---------------------------------------------------------
def test_file_name_format():
    assert BackupService.build_file_name("manual", datetime(2026, 12, 3, 9, 5, 7)) == "backup_manual_20261203_090507.sql"


def test_successful_backup_writes_file_logs_success_and_keeps_password_off_the_command(svc_env):
    service, repo, calls, tmp = svc_env
    result = service.create_backup("manual", created_by=7)
    assert result.success and result.error_message is None
    assert Path(result.file_path).is_file() and Path(result.file_path).parent == tmp / "B"
    assert repo.rows[0]["status"] == "success" and repo.rows[0]["created_by"] == 7
    command, env = calls[0]
    assert env["PGPASSWORD"] == PASSWORD and PASSWORD not in " ".join(command)
    assert command[command.index("--format") + 1] == "plain" and "--no-password" in command
    assert command[command.index("--dbname") + 1] == "HrEmarats"


def test_failed_dump_is_logged_scrubbed_and_partial_file_removed(tmp_path):
    repo = FakeRepo()

    def failing(command, env):
        Path(command[command.index("--file") + 1]).write_text("partial", encoding="utf-8")
        return 1, f'connection failed: password "{PASSWORD}" rejected'

    service = BackupService(repository=repo, backup_dir=tmp_path, settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=failing, profile=_profile())
    result = service.create_backup("manual")
    assert not result.success and PASSWORD not in result.error_message and "******" in result.error_message
    assert not list(tmp_path.glob("*.sql"))
    assert repo.rows[0]["status"] == "failed" and PASSWORD not in repo.rows[0]["error_message"]


def test_missing_pg_dump_gives_arabic_message(tmp_path):
    def missing(command, env):
        raise FileNotFoundError(command[0])

    service = BackupService(repository=FakeRepo(), backup_dir=tmp_path, settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=missing, profile=_profile())
    result = service.create_backup("manual")
    assert not result.success and "pg_dump" in result.error_message and "تعذّر العثور" in result.error_message


def test_empty_file_counts_as_failure(tmp_path):
    service = BackupService(repository=FakeRepo(), backup_dir=tmp_path, settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=_writing_runner([], content=""), profile=_profile())
    assert not service.create_backup("manual").success
    assert not list(tmp_path.glob("*.sql"))


def test_incomplete_file_fails_verification_and_is_removed(tmp_path):
    """«اختبار إن النسخة اتحطت» (طلب المستخدم 2026-12-09): ملف بلا علامة اكتمال pg_dump = نسخة فاشلة."""
    repo = FakeRepo()
    service = BackupService(repository=repo, backup_dir=tmp_path, settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=_writing_runner([], content="-- dump\nCREATE TABLE x("),
                            profile=_profile())
    result = service.run_shutdown_backup()
    assert not result.success and "غير مكتمل" in result.error_message
    assert not list(tmp_path.glob("*.sql"))                                  # الملف الناقص حُذف
    assert repo.rows[-1]["status"] == "failed" and repo.rows[-1]["backup_type"] == "shutdown"


def test_verify_backup_file(tmp_path):
    good = tmp_path / "good.sql"
    good.write_text("x" * 200_000 + COMPLETE_DUMP, encoding="utf-8")         # العلامة في آخر ملف كبير
    assert bs.verify_backup_file(good) is None
    bad = tmp_path / "bad.sql"
    bad.write_text(COMPLETE_DUMP + "x" * 200_000, encoding="utf-8")          # العلامة ليست في آخره
    assert "غير مكتمل" in bs.verify_backup_file(bad)
    empty = tmp_path / "empty.sql"
    empty.write_text("", encoding="utf-8")
    assert "فارغ" in bs.verify_backup_file(empty)
    assert "لم يُنشأ" in bs.verify_backup_file(tmp_path / "missing.sql")


def test_no_connection_file_fails_without_crash(tmp_path):
    service = BackupService(repository=FakeRepo(), backup_dir=tmp_path, settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=_writing_runner([]))
    result = service.create_backup("manual")            # لا ملف اتصال في مجلّد الاختبار المؤقّت
    assert not result.success and "ملف اتصال" in result.error_message


def test_same_second_never_overwrites(svc_env, monkeypatch):
    service, repo, _calls, _tmp = svc_env
    monkeypatch.setattr(BackupService, "build_file_name", staticmethod(lambda t, m=None: f"backup_{t}_X.sql"))
    first = service.create_backup("manual")
    second = service.create_backup("manual")
    assert first.file_name == "backup_manual_X.sql" and second.file_name == "backup_manual_X_2.sql"


def test_unknown_type_rejected(svc_env):
    with pytest.raises(ValueError):
        svc_env[0].create_backup("weekly")


def test_settings_defaults_roundtrip_and_backup_dir_kept(tmp_path):
    path = tmp_path / "s.json"
    service = BackupService(repository=FakeRepo(), settings_path=path, pg_dump_path="pg_dump")
    assert service.get_settings() == {"backup_on_startup": True, "backup_on_shutdown": True, "max_backups": 20}
    path.write_text(json.dumps({"backup_dir": r"D:\X"}), encoding="utf-8")      # كما يكتبه المثبّت
    saved = service.save_settings({"backup_on_startup": 0, "max_backups": -5})
    assert saved["backup_on_startup"] is False and saved["max_backups"] == 0 and saved["backup_dir"] == r"D:\X"
    assert json.loads(path.read_text(encoding="utf-8"))["backup_dir"] == r"D:\X"


def test_backup_dir_precedence(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"backup_dir": str(tmp_path / "chosen")}), encoding="utf-8")
    monkeypatch.delenv(bs.ENV_BACKUP_DIR, raising=False)
    service = BackupService(repository=FakeRepo(), settings_path=path, pg_dump_path="pg_dump")
    assert service.backup_dir == str(tmp_path / "chosen")                   # المختار في المثبّت
    monkeypatch.setenv(bs.ENV_BACKUP_DIR, str(tmp_path / "env"))
    assert service.backup_dir == str(tmp_path / "env")
    assert BackupService(repository=FakeRepo(), backup_dir=tmp_path / "arg", settings_path=path,
                         pg_dump_path="pg_dump").backup_dir == str(tmp_path / "arg")
    monkeypatch.delenv(bs.ENV_BACKUP_DIR)
    path.write_text("{}", encoding="utf-8")
    assert service.backup_dir == str(bs.default_backup_dir())


def test_auto_backups_every_open_and_close_and_honor_settings(svc_env):
    """عند كلّ فتح وكلّ إغلاق — لا «مرّة في اليوم» (قرار المستخدم 2026-12-09)."""
    service, repo, calls, _tmp = svc_env
    for _ in range(3):                                                      # الإعداد الافتراضي: مفعّلة
        assert service.run_startup_backup().success
        assert service.run_shutdown_backup().success
    assert len(calls) == 6
    assert [r["backup_type"] for r in repo.rows] == ["startup", "shutdown"] * 3
    service.save_settings({"backup_on_startup": False, "backup_on_shutdown": False})
    assert service.run_startup_backup() is None and service.run_shutdown_backup() is None
    assert len(calls) == 6


def test_auto_backup_never_raises(tmp_path):
    class Broken(FakeRepo):
        def insert_log(self, *a, **k):
            raise RuntimeError("db down")

    def boom(command, env):
        raise RuntimeError("unexpected")

    service = BackupService(repository=Broken(), backup_dir=tmp_path, settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=boom, profile=_profile())
    result = service.run_shutdown_backup()
    assert result is not None and not result.success and result.log_id is None


def test_retention_keeps_newest_and_zero_keeps_all(svc_env):
    service, repo, _calls, tmp = svc_env
    service.save_settings({"max_backups": 0})
    for _ in range(3):
        service.create_backup("manual")
    assert len(repo.rows) == 3
    service.save_settings({"max_backups": 2})
    service.create_backup("manual")
    assert len(repo.rows) == 2 and len(list((tmp / "B").glob("*.sql"))) == 2
    assert [r["id"] for r in repo.rows] == [3, 4]


def test_delete_never_touches_files_outside_backup_folder(svc_env):
    service, repo, _calls, tmp = svc_env
    outside = tmp / "important.sql"
    outside.write_text("data", encoding="utf-8")
    repo.insert_log("manual", "important.sql", str(outside), "success")
    service.delete_backup(1)
    assert outside.exists() and repo.rows == []
    ok = service.create_backup("manual")
    service.delete_backup(ok.log_id)
    assert not Path(ok.file_path).exists()


def test_bundled_pg_dump_used_when_no_local_postgres(monkeypatch, tmp_path):
    monkeypatch.delenv(bs.ENV_PG_DUMP_PATH, raising=False)
    monkeypatch.setattr(bs, "local_pg_tools", lambda name: [])
    tools = tmp_path / "pgtools"
    tools.mkdir()
    (tools / "pg_dump.exe").write_bytes(b"x")
    monkeypatch.setattr(bs, "app_root", lambda: tmp_path)
    assert BackupService(repository=FakeRepo()).pg_dump_path == str(tools / "pg_dump.exe")


# ---- pg_dump حقيقي على قاعدة مؤقّتة ------------------------------------------------
@pytest.fixture()
def real(temp_db, tmp_path):
    from app.database import migrator
    from app.repositories.backup_repository import BackupRepository

    migrator.migrate(temp_db)
    service = BackupService(repository=BackupRepository(temp_db), backup_dir=tmp_path / "Backups",
                            settings_path=tmp_path / "s.json", profile=temp_db.profile)
    return service, temp_db


def test_real_pg_dump_plain_sql_and_log(real):
    service, db = real
    result = service.create_backup("manual")
    assert result.success, result.error_message
    text = Path(result.file_path).read_text(encoding="utf-8")
    assert "PostgreSQL database dump" in text and "CREATE TABLE core.backup_logs" in text
    rows = service.list_backups()
    assert rows[0]["file_name"] == result.file_name and rows[0]["status"] == "success"
    assert db.fetch_value("SELECT count(*) FROM core.backup_logs") == 1


def test_real_every_open_and_close_retention_and_delete(real):
    service, db = real
    assert service.run_startup_backup().success
    assert service.run_shutdown_backup().success                     # كلّ إغلاق — لا «مرّة في اليوم»
    assert service.run_startup_backup().success
    assert service.repository.has_successful_backup_today("startup")
    assert db.fetch_value("SELECT count(*) FROM core.backup_logs WHERE status = 'success'") == 3
    service.save_settings({"max_backups": 1})
    newest = service.create_backup("manual")
    assert [r["id"] for r in service.list_backups()] == [newest.log_id]
    assert len(list(Path(service.backup_dir).glob("*.sql"))) == 1
    service.delete_backup(newest.log_id)
    assert service.list_backups() == [] and not Path(newest.file_path).exists()


def test_real_dump_passes_verification(real):
    service, _db = real
    result = service.run_startup_backup()
    assert result.success, result.error_message
    assert bs.verify_backup_file(result.file_path) is None
    assert bs.DUMP_COMPLETE_MARK in Path(result.file_path).read_text(encoding="utf-8")


def test_created_by_shows_username(real):
    service, db = real
    from tests.sec_helpers import seed_admin

    seed_admin(db)
    uid = db.fetch_value("SELECT id FROM sec.app_users LIMIT 1")
    service.create_backup("manual", created_by=uid)
    assert service.list_backups()[0]["created_by_name"]


# ---- الصلاحيات والقائمة --------------------------------------------------------------
def test_permissions_and_menu_entry():
    from app.services.permission_registry import build_permission_rows
    from app.ui.screen_registry import SCREEN_FACTORIES

    codes = {r["permission_code"] for r in build_permission_rows()}
    assert {"sys.backup.view", "sys.backup.create", "sys.backup.save", "sys.backup.delete"} <= codes
    assert "sys.backup.edit" not in codes and "backup" in SCREEN_FACTORIES


# ---- الشاشة ------------------------------------------------------------------------
class FakeService:
    def __init__(self, tmp_path) -> None:
        self.backup_dir = str(tmp_path)
        self.rows = [{"id": 2, "backup_type": "manual", "file_name": "b2.sql", "file_path": "p", "status": "failed",
                      "error_message": "خطأ", "created_at": "2026-12-03 10:00:00.123", "created_by": 1,
                      "created_by_name": "admin"},
                     {"id": 1, "backup_type": "startup", "file_name": "b1.sql", "file_path": "p", "status": "success",
                      "error_message": None, "created_at": "2026-12-03 09:00:00", "created_by": None,
                      "created_by_name": None}]
        self.settings = {"backup_on_startup": True, "backup_on_shutdown": False, "max_backups": 7}
        self.created: list = []
        self.deleted: list = []

    def list_backups(self):
        return self.rows

    def get_settings(self):
        return dict(self.settings)

    def save_settings(self, s):
        self.settings.update(s)
        return self.settings

    def create_backup(self, t, created_by=None):
        self.created.append(t)
        return bs.BackupResult(True, t, "new.sql", "x")

    def delete_backup(self, log_id):
        self.deleted.append(log_id)

    def ensure_backup_dir(self):
        return self.backup_dir


def test_screen_shows_history_settings_and_actions(qapp, tmp_path, monkeypatch):
    from app.ui.common import messages
    from app.ui.screens.backup_screen import BackupManagementScreen

    monkeypatch.setattr(messages, "info", lambda *a, **k: None)
    monkeypatch.setattr(messages, "ask_yes_no", lambda *a, **k: True)
    service = FakeService(tmp_path)
    screen = BackupManagementScreen(service, can=lambda code: True)
    assert screen.table.rowCount() == 2
    assert [screen.table.item(0, c).text() for c in (0, 1, 2, 5, 7)] == \
        ["2", "2026-12-03 10:00:00", "يدوي", "فاشلة", "admin"]
    assert screen.table.item(1, 2).text() == "بدء التشغيل" and screen.table.item(1, 7).text() == "—"
    assert screen.startup_checkbox.isChecked() and not screen.shutdown_checkbox.isChecked()
    assert screen.max_spin.value() == 7
    screen.manual_backup()
    assert service.created == ["manual"]
    screen.table.setCurrentCell(1, 0)                 # كنقرة المستخدم على الصفّ
    screen.delete_selected()
    assert service.deleted == [1]
    screen.max_spin.setValue(3)
    screen.save_settings()
    assert service.settings["max_backups"] == 3
    screen.close()


def test_screen_buttons_follow_permissions(qapp, tmp_path):
    from app.ui.screens.backup_screen import BackupManagementScreen

    screen = BackupManagementScreen(FakeService(tmp_path), can=lambda code: code == "sys.backup.view")
    assert not screen.backup_button.isEnabled() and not screen.delete_button.isEnabled()
    assert not screen.save_settings_button.isEnabled() and screen.open_folder_button.isEnabled()
    screen.close()


# ---- المثبّت: مجلّد النسخ والنسخة قبل التحديث (setup_cli) --------------------------------
def test_installer_records_backup_dir_and_keeps_other_settings(tmp_path):
    from app import setup_cli

    settings = Path(os.environ[bs.ENV_SETTINGS_PATH])
    settings.write_text(json.dumps({"max_backups": 5}), encoding="utf-8")
    setup_cli._record_backup_dir(str(tmp_path / "USB"))
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data == {"max_backups": 5, "backup_dir": str(tmp_path / "USB")}


def test_backup_before_update_with_fake_tools(tmp_path):
    import subprocess

    from app import setup_cli

    pgbin = tmp_path / "pgtools"
    pgbin.mkdir()
    (pgbin / "pg_dump.exe").write_bytes(b"x")
    (pgbin / "pg_restore.exe").write_bytes(b"x")
    calls = []

    def runner(cmd, env):
        calls.append([str(c) for c in cmd])
        if Path(cmd[0]).name == "pg_dump.exe":
            Path(cmd[cmd.index("-f") + 1]).write_bytes(b"PGDMP...")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 0, "; header\n1; TABLE core x\n", "")

    out = setup_cli.backup_before_update(_profile(), str(tmp_path / "B"), str(pgbin), runner)
    assert out.name.startswith("before_update_HrEmarats_") and out.suffix == ".dump" and out.exists()
    assert calls[0][0] == str(pgbin / "pg_dump.exe") and "-Fc" in calls[0] and PASSWORD not in " ".join(calls[0])
    assert calls[1][1] == "--list"


def test_backup_before_update_failure_removes_file_and_hides_password(tmp_path, monkeypatch):
    import subprocess

    from app import setup_cli
    from app.services import backup_service

    monkeypatch.setattr(backup_service, "local_pg_tools", lambda name: [])
    pgbin = tmp_path / "pgtools"
    pgbin.mkdir()
    (pgbin / "pg_dump.exe").write_bytes(b"x")

    def runner(cmd, env):
        Path(cmd[cmd.index("-f") + 1]).write_bytes(b"half")
        return subprocess.CompletedProcess(cmd, 1, "", f"FATAL: password {PASSWORD} wrong")

    with pytest.raises(setup_cli.BackupError) as err:
        setup_cli.backup_before_update(_profile(), str(tmp_path / "B"), str(pgbin), runner)
    assert PASSWORD not in str(err.value) and not list((tmp_path / "B").glob("*.dump"))


def test_prepare_update_real_dump_on_temp_server(temp_db, tmp_path):
    """ترقية فوق قاعدة فيها جداول: نسخة -Fc حقيقية يُتحقَّق منها بـpg_restore --list (أدوات الجهاز)."""
    from app import setup_cli
    from app.database import migrator

    migrator.migrate(temp_db)
    cc.save(temp_db.profile)
    result = tmp_path / "res.txt"
    rc = setup_cli.run_setup(["--prepare-update", "--backup-dir", str(tmp_path / "B"), "--result", str(result)])
    assert rc == setup_cli.OK
    dumps = list((tmp_path / "B").glob("before_update_*.dump"))
    assert len(dumps) == 1 and dumps[0].stat().st_size > 0
    assert result.read_text(encoding="utf-8") == str(dumps[0])
    settings = json.loads(Path(os.environ[bs.ENV_SETTINGS_PATH]).read_text(encoding="utf-8"))
    assert settings["backup_dir"] == str(tmp_path / "B")


def test_prepare_update_on_empty_database_takes_no_backup(temp_db, tmp_path):
    from app import setup_cli

    cc.save(temp_db.profile)
    rc = setup_cli.run_setup(["--prepare-update", "--backup-dir", str(tmp_path / "B")])
    assert rc == setup_cli.OK
    assert not list((tmp_path / "B").glob("*.dump"))


def test_prepare_update_without_server_is_not_fatal(tmp_path):
    from app import setup_cli

    cc.save(cc.ConnectionProfile(server_address="127.0.0.1", server_port=1, db_password=""))
    rc = setup_cli.run_setup(["--prepare-update", "--backup-dir", str(tmp_path / "B")])
    assert rc == setup_cli.UNREACHABLE


# ---- مجلّد النسخ يُختار مرّة واحدة ويُغيَّر متى شاء المستخدم (قرار المستخدم 2026-12-03) ----------
def test_set_backup_dir_validates_and_is_remembered(tmp_path, monkeypatch):
    monkeypatch.delenv(bs.ENV_BACKUP_DIR, raising=False)
    service = BackupService(repository=FakeRepo(), settings_path=tmp_path / "s.json", pg_dump_path="pg_dump")
    assert not service.has_chosen_backup_dir()
    chosen = service.set_backup_dir(tmp_path / "new" / "folder")
    assert chosen == str(tmp_path / "new" / "folder") and service.has_chosen_backup_dir()
    assert service.backup_dir == chosen and not list(Path(chosen).iterdir())          # ملف الاختبار حُذف
    blocker = tmp_path / "file.txt"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(bs.BackupError):
        service.set_backup_dir(blocker / "sub")                                          # لا يمكن الكتابة
    assert service.backup_dir == chosen


def test_first_time_question_only_once(qapp, tmp_path, monkeypatch):
    from app.ui.common import messages
    from app.ui.screens import backup_screen

    monkeypatch.delenv(bs.ENV_BACKUP_DIR, raising=False)
    monkeypatch.setattr(messages, "info", lambda *a, **k: None)
    picked = []
    monkeypatch.setattr(backup_screen, "pick_backup_dir", lambda parent, start: picked.append(start) or str(tmp_path / "D"))
    service = BackupService(repository=FakeRepo(), settings_path=tmp_path / "s.json", pg_dump_path="pg_dump")
    assert backup_screen.ask_backup_dir_first_time(None, service, can=lambda c: False) is None   # دون صلاحية الحفظ
    assert backup_screen.ask_backup_dir_first_time(None, service, can=lambda c: True) == str(tmp_path / "D")
    assert backup_screen.ask_backup_dir_first_time(None, service, can=lambda c: True) is None    # لا يُسأل مرّة ثانية
    assert len(picked) == 1


def test_first_time_cancel_keeps_default_and_stops_asking(qapp, tmp_path, monkeypatch):
    from app.ui.common import messages
    from app.ui.screens import backup_screen

    monkeypatch.delenv(bs.ENV_BACKUP_DIR, raising=False)
    monkeypatch.setattr(messages, "info", lambda *a, **k: None)
    monkeypatch.setattr(backup_screen, "pick_backup_dir", lambda parent, start: "")
    monkeypatch.setattr(backup_screen, "default_backup_dir", lambda: tmp_path / "Default")
    service = BackupService(repository=FakeRepo(), settings_path=tmp_path / "s.json", pg_dump_path="pg_dump")
    assert backup_screen.ask_backup_dir_first_time(None, service, can=lambda c: True) == str(tmp_path / "Default")
    assert service.has_chosen_backup_dir()


def test_change_folder_button(qapp, tmp_path, monkeypatch):
    from app.ui.screens import backup_screen

    monkeypatch.delenv(bs.ENV_BACKUP_DIR, raising=False)
    monkeypatch.setattr(backup_screen, "pick_backup_dir", lambda parent, start: str(tmp_path / "Other"))
    service = BackupService(repository=FakeRepo(), settings_path=tmp_path / "s.json", pg_dump_path="pg_dump")
    screen = backup_screen.BackupManagementScreen(service, can=lambda c: True)
    screen.change_backup_dir()
    assert service.backup_dir == str(tmp_path / "Other") and str(tmp_path / "Other") in screen.folder_label.text()
    viewer = backup_screen.BackupManagementScreen(service, can=lambda c: c == "sys.backup.view")
    assert not viewer.change_folder_button.isEnabled()
    screen.close()
    viewer.close()


def test_upgrade_backup_goes_to_the_current_program_folder(temp_db, tmp_path, monkeypatch):
    """التحديث لا يمرّر مجلّدًا: النسخة قبل التحديث في المجلّد الذي اختاره المستخدم (أو غيّره) من قبل."""
    from app import setup_cli
    from app.database import migrator

    monkeypatch.delenv(bs.ENV_BACKUP_DIR, raising=False)
    migrator.migrate(temp_db)
    cc.save(temp_db.profile)
    BackupService(repository=FakeRepo(), pg_dump_path="pg_dump").set_backup_dir(tmp_path / "MyChoice")
    assert setup_cli.run_setup(["--prepare-update"]) == setup_cli.OK
    assert len(list((tmp_path / "MyChoice").glob("before_update_*.dump"))) == 1


# ---- إظهار النتيجة عند الفتح وعند الإغلاق (طلب المستخدم 2026-12-09) ----------------------------
class _FakeSplash:
    def __init__(self):
        self.steps, self.results, self.held, self.hidden = [], [], [], False

    def set_step(self, percent, text):
        self.steps.append(text)

    def show_result(self, ok, text):
        self.results.append((ok, text))

    def hold(self, ms):
        self.held.append(ms)

    def hide(self):
        self.hidden = True


def test_notice_success_shows_green_line_and_no_message(svc_env, monkeypatch):
    from app.ui.common import backup_notice

    service, _repo, _calls, _tmp = svc_env
    warned = []
    monkeypatch.setattr(backup_notice, "warn_failure", lambda *a, **k: warned.append(a))
    splash = _FakeSplash()
    result = backup_notice.run_with_notice(splash, service.run_startup_backup, lambda: service.backup_dir, "جارٍ…")
    assert result.success and splash.steps == ["جارٍ…"]
    ok, text = splash.results[0]
    assert ok and text.startswith("✓ تمّت النسخة الاحتياطية عند الفتح") and result.file_name in text
    assert splash.held == [backup_notice.OK_HOLD_MS] and not warned and not splash.hidden


def test_notice_failure_shows_red_line_and_reason(tmp_path, monkeypatch):
    from app.ui.common import backup_notice

    service = BackupService(repository=FakeRepo(), backup_dir=tmp_path, settings_path=tmp_path / "s.json",
                            pg_dump_path="pg_dump", dump_runner=_writing_runner([], content="ناقص"),
                            profile=_profile())
    warned = []
    monkeypatch.setattr(backup_notice, "warn_failure", lambda result, folder, parent=None: warned.append((result, folder)))
    splash = _FakeSplash()
    result = backup_notice.run_with_notice(splash, service.run_shutdown_backup, lambda: service.backup_dir, "جارٍ…")
    assert not result.success
    assert splash.results == [(False, "✗ تعذّرت النسخة الاحتياطية عند الإغلاق.")] and splash.hidden
    assert warned and warned[0][1] == str(tmp_path) and "غير مكتمل" in warned[0][0].error_message


def test_notice_disabled_or_crash_is_silent(svc_env):
    from app.ui.common import backup_notice

    splash = _FakeSplash()
    assert backup_notice.run_with_notice(splash, lambda: None, lambda: "", "جارٍ…") is None
    assert backup_notice.run_with_notice(splash, lambda: 1 / 0, lambda: "", "جارٍ…") is None
    assert splash.results == []


def test_splash_result_line_colors(qapp):
    from app.ui.common.loading_splash import RESULT_FAIL_COLOR, RESULT_OK_COLOR, LoadingSplash

    splash = LoadingSplash(heading="جارٍ إغلاق البرنامج")
    assert splash.heading.text() == "جارٍ إغلاق البرنامج"
    splash.show_result(True, "✓ تمّت")
    assert RESULT_OK_COLOR in splash.status.styleSheet() and splash.bar.value() == 100
    splash.show_result(False, "✗ تعذّرت")
    assert RESULT_FAIL_COLOR in splash.status.styleSheet() and splash.status.text() == "✗ تعذّرت"
    splash.hold(10)
    splash.close()
