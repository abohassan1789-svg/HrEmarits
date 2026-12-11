"""المرحلة 5 — ملف الاتصال، وتشفير كلمة المرور، ورسائل الأخطاء، واختبار الاتصال، وشاشة الاتصال، وتسلسل الفتح.

لا يتصل أيّ اختبار هنا بقاعدة حقيقية: فالاتصال نفسه مستبدَل بدالة وهمية.
"""

from __future__ import annotations

import json
import os

import pytest
from PySide6.QtWidgets import QDialog, QLabel

from app.config import connection_config as cc
from app.config import crypto
from app.config.db_errors import describe_connection_error, describe_db_error
from app.services import connection_service as cs
from app.ui.screens import connection_screen as scr

SECRET = "dummy-test-secret-123"     # قيمة اختبار فقط، وليست كلمة مرور حقيقية


class FakePgError(Exception):
    def __init__(self, message: str, sqlstate: str | None = None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


def missing_db(name: str) -> FakePgError:
    return FakePgError(f'connection failed: FATAL:  database "{name}" does not exist', "3D000")


# ---- التشفير --------------------------------------------------------------
def test_password_round_trips_and_is_never_plain():
    token = crypto.encrypt(SECRET)
    assert SECRET not in token
    assert crypto.is_encrypted(token)
    if os.name == "nt":
        assert token.startswith(crypto.DPAPI_PREFIX)
    assert crypto.decrypt(token) == SECRET
    assert crypto.decrypt("") == ""


# ---- ملف الاتصال -----------------------------------------------------------
def test_defaults_point_to_hremarats():
    profile = cc.ConnectionProfile()
    assert profile.db_name == cc.DEFAULT_DB_NAME == "HrEmarats"
    assert (profile.server_address, profile.server_port, profile.db_user) == ("localhost", 5432, "postgres")
    assert profile.validate() == []


def test_save_and_load_keep_the_password_encrypted(temp_config):
    assert cc.config_path() == temp_config and not cc.config_exists()
    assert cc.load() is None
    saved_to = cc.save(cc.ConnectionProfile(db_password=SECRET))
    assert saved_to == temp_config and cc.config_exists()
    text = temp_config.read_text(encoding="utf-8")
    assert SECRET not in text                                       # لا كلمة مرور بنصّ صريح في الملف
    data = json.loads(text)
    assert data["database"]["name"] == "HrEmarats"
    assert crypto.is_encrypted(data["database"]["password"])
    loaded = cc.load()
    assert loaded.db_password == SECRET and loaded.db_name == "HrEmarats"


def test_broken_or_foreign_file(temp_config):
    temp_config.write_text("{not json", encoding="utf-8")
    assert cc.load() is None
    data = cc.ConnectionProfile().to_dict()
    data["database"]["password"] = crypto.DPAPI_PREFIX + "AAAA"     # مشفَّر على جهاز آخر
    temp_config.write_text(json.dumps(data), encoding="utf-8")
    assert cc.load().db_password == ""                              # ستطلبها الشاشة مرّة أخرى


def test_validation_messages():
    bad = cc.ConnectionProfile(server_address=" ", server_port=0, db_name="", db_user="", sslmode="x")
    assert len(bad.validate()) == 5


def test_default_location_is_programdata(monkeypatch):
    monkeypatch.delenv(cc.CONFIG_PATH_ENV)
    if os.name == "nt":
        assert "AHCODE_HR" in str(cc.config_path())
        assert "ITEC" not in str(cc.config_path()).upper().split(os.sep)


# ---- رسائل الأخطاء ----------------------------------------------------------
def test_error_messages_are_arabic_and_hide_the_password():
    auth = describe_connection_error(FakePgError(f"password authentication failed {SECRET}", "28P01"),
                                     password=SECRET)
    assert "كلمة المرور" in auth and SECRET not in auth
    assert "HrEmarats" in describe_connection_error(missing_db("HrEmarats"), db_name="HrEmarats")
    down = describe_connection_error(FakePgError("connection refused"), host="localhost", port=5432)
    assert "PostgreSQL" in down and "localhost" in down
    other = describe_db_error(FakePgError(f"weird {SECRET}", "XX000"), password=SECRET)
    assert SECRET not in other
    assert "تكرارها" in describe_db_error(FakePgError("dup", "23505"))


# ---- اختبار الاتصال --------------------------------------------------------
def test_test_connection_success(monkeypatch):
    monkeypatch.setattr(cs, "_server_version", lambda profile: "18.1")
    result = cs.test_connection(cc.ConnectionProfile(db_password=SECRET))
    assert result.ok and "HrEmarats" in result.message and result.server_version == "18.1"


def test_test_connection_validation_does_not_connect(monkeypatch):
    def boom(_profile):
        raise AssertionError("يُفترض ألّا يتصل")

    monkeypatch.setattr(cs, "_server_version", boom)
    result = cs.test_connection(cc.ConnectionProfile(db_name=""))
    assert not result.ok and "مطلوب" in result.message


def test_lowercase_database_is_detected(monkeypatch):
    tried: list[str] = []

    def fake(profile):
        tried.append(profile.db_name)
        if profile.db_name == "hremarats":
            return "18.1"
        raise missing_db(profile.db_name)

    monkeypatch.setattr(cs, "_server_version", fake)
    result = cs.test_connection(cc.ConnectionProfile(db_password=SECRET))
    assert tried == ["HrEmarats", "hremarats"]
    assert not result.ok and result.suggested_db_name == "hremarats" and "hremarats" in result.message


def test_missing_database_everywhere(monkeypatch):
    def fake(profile):
        raise missing_db(profile.db_name)

    monkeypatch.setattr(cs, "_server_version", fake)
    result = cs.test_connection(cc.ConnectionProfile())
    assert not result.ok and not result.suggested_db_name and "غير موجودة" in result.message


# ---- شاشة الاتصال ------------------------------------------------------------
@pytest.fixture
def ok_server(monkeypatch):
    monkeypatch.setattr(scr, "test_connection", lambda p: cs.ConnectionTestResult(True, "تمّ الاتصال", "18.1"))
    monkeypatch.setattr(scr.messages, "info", lambda *a: None)


def test_widget_defaults_labels_right_and_bold(qapp):
    widget = scr.ConnectionSettingsWidget()
    widget.resize(620, 480)
    widget.show()
    qapp.processEvents()
    assert widget.txt_db.text() == "HrEmarats" and widget.txt_address.text() == "localhost"
    assert widget.spn_port.value() == 5432 and widget.txt_password.text() == ""
    assert widget.txt_password.echoMode() == widget.txt_password.EchoMode.Password
    for row in range(widget.form.rowCount()):
        label = widget.form.itemAt(row, widget.form.ItemRole.LabelRole).widget()
        field = widget.form.itemAt(row, widget.form.ItemRole.FieldRole).widget()
        assert isinstance(label, QLabel) and label.text() == scr.FIELD_LABELS[row]
        assert label.geometry().left() > field.geometry().right()       # التسمية على يمين الحقل
        assert label.font().bold()
    widget.close()


def test_save_writes_encrypted_file(qapp, temp_config, ok_server):
    widget = scr.ConnectionSettingsWidget()
    widget.txt_password.setText(SECRET)
    assert widget.save(require_reachable=True)
    assert SECRET not in temp_config.read_text(encoding="utf-8")
    assert cc.load().db_password == SECRET


def test_unreachable_server_is_not_saved(qapp, temp_config, monkeypatch):
    monkeypatch.setattr(scr, "test_connection", lambda p: cs.ConnectionTestResult(False, "غير متاح"))
    widget = scr.ConnectionSettingsWidget()
    assert not widget.save(require_reachable=True)
    assert not temp_config.exists()
    assert "غير متاح" in widget.status.text()


def test_lowercase_suggestion_is_asked_before_use(qapp, temp_config, monkeypatch):
    def fake(profile):
        if profile.db_name == "hremarats":
            return cs.ConnectionTestResult(True, "تمّ الاتصال", "18.1")
        return cs.ConnectionTestResult(False, "موجودة باسم hremarats", suggested_db_name="hremarats")

    monkeypatch.setattr(scr, "test_connection", fake)
    widget = scr.ConnectionSettingsWidget()
    monkeypatch.setattr(scr.messages, "ask_yes_no", lambda *a: False)
    assert not widget.run_test() and widget.txt_db.text() == "HrEmarats"       # «لا» ← لا يتغيّر الاسم
    monkeypatch.setattr(scr.messages, "ask_yes_no", lambda *a: True)
    assert widget.save(require_reachable=True)
    assert cc.load().db_name == "hremarats"


def test_ensure_connection(qapp, monkeypatch, ok_server):
    shown: list[str] = []

    def fake_exec(dialog):
        shown.append(dialog.intro.text())
        return QDialog.Rejected

    monkeypatch.setattr(scr.FirstRunConnectionDialog, "exec", fake_exec)
    assert scr.ensure_connection() is False                  # لا ملف ← تُفتح الشاشة، ويغلقها المستخدم
    assert shown == [scr.FIRST_RUN_TEXT]

    cc.save(cc.ConnectionProfile(db_password=SECRET))
    assert scr.ensure_connection() is True                   # ملف صالح ← دون شاشة
    assert len(shown) == 1

    monkeypatch.setattr(scr, "test_connection", lambda p: cs.ConnectionTestResult(False, "الخادم متوقّف"))
    assert scr.ensure_connection() is False                  # الملف موجود لكنّ الاتصال فشل ← الشاشة مع السبب
    assert "الخادم متوقّف" in shown[-1]


def test_dialog_save_accepts_only_when_reachable(qapp, ok_server):
    dialog = scr.FirstRunConnectionDialog()
    dialog.widget.btn_save.click()
    assert dialog.result() == QDialog.Accepted and cc.config_exists()


# ---- تسلسل الفتح --------------------------------------------------------------
def test_run_app_sequence(qapp, monkeypatch):
    """الاتصال ← التحميل والسكريبتات ← إنشاء المدير (إن لزم) ← الدخول ← الواجهة — كلّه ببدائل وهمية."""
    import app.main as main_mod
    from app.services import startup_service
    from app.ui import main_window as mw
    from app.ui.common import loading_splash
    from app.ui.screens import connection_screen, first_admin_screen, login_screen

    monkeypatch.setattr(main_mod, "setup_logging", lambda *a: None)
    steps: list[str] = []
    state = {"needs_admin": False, "ok": True, "admin": QDialog.Accepted, "login": QDialog.Accepted}

    class FakeSplash:
        def show(self):
            steps.append("splash")

        def set_step(self, *_a):
            pass

        def close(self):
            pass

    def fake_prepare(_db, step=None):
        steps.append("prepare")
        return startup_service.StartupResult(state["ok"], "خطأ تجريبي", needs_admin=state["needs_admin"])

    class FakeFirstAdmin:
        Accepted = QDialog.Accepted

        def __init__(self, _auth):
            self.created_username = "manager"

        def exec(self):
            steps.append("first_admin")
            return state["admin"]

    class FakeField:
        def __init__(self):
            self.text = ""

        def setText(self, text):  # noqa: N802
            self.text = text
            steps.append(f"username={text}")

        def setFocus(self):  # noqa: N802
            pass

    class FakeLogin:
        Accepted = QDialog.Accepted

        def __init__(self, _auth):
            self.username, self.password = FakeField(), FakeField()

        def exec(self):
            steps.append("login")
            return state["login"]

    class FakeMain:
        def __init__(self, _auth):
            pass

        def showMaximized(self):  # noqa: N802
            steps.append("main")

    monkeypatch.setattr(loading_splash, "LoadingSplash", FakeSplash)
    monkeypatch.setattr(startup_service, "prepare_database", fake_prepare)
    monkeypatch.setattr(first_admin_screen, "FirstAdminWindow", FakeFirstAdmin)
    monkeypatch.setattr(login_screen, "LoginWindow", FakeLogin)
    monkeypatch.setattr(mw, "MainWindow", FakeMain)
    monkeypatch.setattr(main_mod, "_critical", lambda title, text: steps.append(f"critical:{text}"))
    monkeypatch.setattr(type(qapp), "exec", lambda self: 0)

    monkeypatch.setattr(connection_screen, "ensure_connection", lambda: False)
    assert main_mod.run_app() == 0 and steps == []                 # أُغلقت شاشة الاتصال ← يُغلق البرنامج

    monkeypatch.setattr(connection_screen, "ensure_connection", lambda: True)
    assert main_mod.run_app() == 0
    assert steps == ["splash", "prepare", "login", "main"]         # يوجد مستخدمون ← الدخول مباشرةً

    steps.clear()
    state["needs_admin"] = True
    assert main_mod.run_app() == 0
    assert steps == ["splash", "prepare", "first_admin", "username=manager", "login", "main"]

    steps.clear()
    state["admin"] = QDialog.Rejected                              # أُغلقت شاشة إنشاء المدير ← لا دخول
    assert main_mod.run_app() == 0 and steps == ["splash", "prepare", "first_admin"]

    steps.clear()
    state.update(needs_admin=False, login=QDialog.Rejected)       # أُغلقت شاشة الدخول ← لا واجهة
    assert main_mod.run_app() == 0 and steps == ["splash", "prepare", "login"]

    steps.clear()
    state["ok"] = False                                            # فشل تجهيز القاعدة ← رسالة ويُغلق
    assert main_mod.run_app() == 1 and steps == ["splash", "prepare", "critical:خطأ تجريبي"]
