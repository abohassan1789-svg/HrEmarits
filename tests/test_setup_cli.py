"""اختبارات إعداد الاتصال من سطر الأوامر (يستدعيه المثبّت): الحفظ المشفَّر ورموز الخروج — دون أيّ خادم حقيقي."""

from __future__ import annotations

import json
import socket

import pytest

from app import setup_cli
from app.config import connection_config as cc


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    path = tmp_path / "connection.json"
    monkeypatch.setenv(cc.CONFIG_PATH_ENV, str(path))
    return path


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _args(tmp_path, port, password="secret-pw", host="127.0.0.1"):
    pw = tmp_path / "pw.tmp"
    pw.write_bytes(b"\xef\xbb\xbf" + password.encode("utf-8") + b"\r\n")   # كما يكتبه المثبّت: UTF-8 مع BOM وسطر جديد
    return ["--setup-connection", "--host", host, "--port", str(port), "--db", "HrEmarats",
            "--user", "postgres", "--password-file", str(pw)]


def test_unreachable_server_saves_file_and_returns_10(cfg, tmp_path):
    assert setup_cli.run_setup(_args(tmp_path, _free_port())) == setup_cli.UNREACHABLE
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["server"]["address"] == "127.0.0.1"
    assert data["database"]["name"] == "HrEmarats" and data["database"]["user"] == "postgres"


def test_password_is_never_stored_plain_and_roundtrips(cfg, tmp_path):
    setup_cli.run_setup(_args(tmp_path, _free_port(), password="كلمة-سر 123"))
    text = cfg.read_text(encoding="utf-8")
    assert "كلمة-سر" not in text and "123" not in json.loads(text)["database"]["password"].split(":")[0]
    assert cc.load().db_password == "كلمة-سر 123"          # BOM والسطر الجديد لا يدخلان كلمة المرور


def test_bad_port_returns_2_and_writes_nothing(cfg, tmp_path):
    assert setup_cli.run_setup(_args(tmp_path, "abc")) == setup_cli.BAD_USAGE
    assert not cfg.exists()


def test_missing_password_file_returns_2(cfg):
    assert setup_cli.run_setup(["--setup-connection", "--password-file", "Z:\no\such.tmp"]) == setup_cli.BAD_USAGE


def test_only_local_hosts_may_create_the_database():
    assert setup_cli._is_local("localhost") and setup_cli._is_local("127.0.0.1")
    assert not setup_cli._is_local("192.168.1.10")


def test_version_is_0_1_0():
    from app import APP_VERSION
    assert APP_VERSION == "0.1.0"
