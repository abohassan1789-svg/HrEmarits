"""اختبارات شاشة «إنشاء المدير» عند أوّل تشغيل (شاشة جديدة) على قاعدة اختبار مؤقّتة — دون أن تظهر.

كلمات المرور هنا قيم اختبار عشوائية تتولّد عند كلّ تشغيل، وليست كلمات مرور حقيقية.
"""

from __future__ import annotations

import secrets

import pytest
from PySide6.QtWidgets import QDialog, QFrame, QLabel

from app import APP_NAME, APP_SUBTITLE
from app.database import migrator
from app.repositories.security_repository import SecurityRepository
from app.security.session import SESSION
from app.services.auth_service import AuthService
from app.services.permissions_sync_service import PermissionsSyncService
from app.ui.common import messages
from tests.sec_helpers import FAST

PW = secrets.token_hex(8)


@pytest.fixture()
def screen(qapp, temp_db, monkeypatch):
    from app.ui.screens.first_admin_screen import FirstAdminWindow

    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    SESSION.clear()
    shown: list[str] = []
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    window = FirstAdminWindow(AuthService(temp_db, hasher=FAST))
    window.shown = shown
    window.db = temp_db
    yield window
    window.deleteLater()
    SESSION.clear()


def fill(window, username="manager", password=PW, confirm=PW):
    window.username.setText(username)
    window.full_name.setText("مدير النظام")
    window.job_title.setText("المدير")
    window.password.setText(password)
    window.confirm.setText(confirm)


def test_validation_messages_and_nothing_saved(screen):
    screen.attempt_create()
    assert screen.error_label.text() == "اكتب اسم المستخدم"
    screen.username.setText("manager")
    screen.attempt_create()
    assert screen.error_label.text() == "اكتب كلمة المرور"
    fill(screen, confirm="different")
    screen.attempt_create()
    assert screen.error_label.text() == "كلمة المرور وتأكيدها غير متطابقتين"
    assert screen.confirm.text() == "" and screen.result() == 0
    assert AuthService(screen.db).needs_first_admin()                # لم يُحفظ شيء
    screen.username.textEdited.emit("x")                             # الكتابة تمسح رسالة الخطأ
    assert screen.error_label.text() == ""


def test_creates_admin_then_login_works(screen):
    fill(screen)
    screen.confirm.returnPressed.emit()                              # Enter في التأكيد = إنشاء
    assert screen.result() == QDialog.Accepted and screen.created_username == "manager"
    assert "تمّ إنشاء المدير بنجاح" in screen.shown[-1]
    assert screen.password.text() == "" and screen.confirm.text() == ""
    (user,) = SecurityRepository(screen.db).list_users()
    assert user["username"] == "manager" and user["full_name"] == "مدير النظام"
    assert user["job_title"] == "المدير" and user["is_admin"] and user["full_access"]
    assert not SESSION.is_authenticated                              # الإنشاء لا يُدخل المستخدم
    assert AuthService(screen.db).login("manager", PW).ok and SESSION.is_admin


def test_refuses_when_users_already_exist(screen):
    AuthService(screen.db, hasher=FAST).create_first_admin("first", PW)
    fill(screen, username="second")
    screen.attempt_create()
    assert "بالفعل" in screen.error_label.text() and screen.result() == 0
    assert [u["username"] for u in SecurityRepository(screen.db).list_users()] == ["first"]


def test_layout_matches_login_with_brand_on_right(screen):
    from app.ui.screens.login_screen import BRAND_PANEL_WIDTH

    screen.show()
    panel = screen.findChild(QFrame, "brandPanel")
    assert panel is not None and panel.width() == BRAND_PANEL_WIDTH
    assert panel.geometry().x() > screen.username.mapTo(screen, screen.username.rect().topLeft()).x()
    texts = {label.text() for label in panel.findChildren(QLabel)}
    assert APP_NAME in texts and APP_SUBTITLE in texts and "ITEC" not in texts
    screen.hide()
