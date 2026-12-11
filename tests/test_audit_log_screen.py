"""اختبارات شاشة «سجلّ التعديلات» (شاشة جديدة على نمط سجلّ الدخول) على قاعدة اختبار مؤقّتة."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QDate

from app.database import migrator
from app.security.session import SESSION
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.errors import PermissionDenied
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin


@pytest.fixture()
def env(qapp, temp_db, monkeypatch):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)                                   # سطر «إضافة» للمدير الأوّل (دون مستخدم)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    users = UserService(temp_db, hasher=FAST)
    uid = users.create_user({"username": "mona", "full_name": "منى"}, "pw")
    users.update_user(uid, {"full_name": "منى علي"}, password="pw2")
    users.set_user_active(uid, False)
    PermissionService(temp_db).create_role({"role_code": "ACC", "role_name_ar": "المحاسبون"})
    shown: list[str] = []
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(str(exc)))
    yield {"db": temp_db, "users": users, "uid": uid, "shown": shown}
    SESSION.clear()


def make_screen(env):
    from app.ui.screens.audit_log_screen import AuditLogScreen

    return AuditLogScreen(AuditService(env["db"]), UserService(env["db"], hasher=FAST))


def test_screen_registered_and_read_only(env):
    from app.ui.screen_registry import SCREEN_FACTORIES

    assert "audit_log" in SCREEN_FACTORIES
    screen = make_screen(env)
    for button in (screen.new_button, screen.edit_button, screen.save_button, screen.delete_button,
                   screen.cancel_button):
        assert button.isHidden()                          # للقراءة فقط
    assert not screen.export_button.isHidden() and screen.export_button.isEnabled()
    assert screen.date_to.text() == QDate.currentDate().toString("dd/MM/yyyy")
    assert screen.windowTitle().endswith("سجلّ التعديلات")


def test_rows_newest_first_with_arabic_actions(env):
    screen = make_screen(env)
    rows = screen.table.rows
    assert [r["action"] for r in rows] == ["create", "deactivate", "update", "create", "create"]
    assert [r["action_ar"] for r in rows[:3]] == ["إضافة", "إيقاف", "تعديل"]
    assert rows[0]["entity_label"] == "مجموعة صلاحيات" and rows[0]["record_label"] == "المحاسبون"
    assert rows[-1]["record_label"] == ADMIN and rows[-1]["user_display"] == ""   # المدير الأوّل قبل أيّ دخول
    assert screen.count_label.text() == "عدد السجلّات المعروضة: 5"
    action_col = [k for k, _t in screen.COLUMNS].index("action_ar")
    assert screen.table.item(1, action_col).foreground().color().name() == "#dc2626"   # الإيقاف بالأحمر
    assert screen.table.item(2, action_col).text() == "تعديل"


def test_selecting_a_row_shows_details(env):
    screen = make_screen(env)
    assert screen.details.toPlainText() == ""
    screen.table.select_index(2)                          # سطر «تعديل»
    text = screen.details.toPlainText()
    assert "العملية: تعديل" in text and "السجلّ: mona" in text
    assert "• الاسم الكامل: منى ← منى علي" in text and "• تغيّرت كلمة المرور" in text
    assert "password_hash" not in text and screen.mode == "view"


def test_filters_and_search(env):
    screen = make_screen(env)
    screen.action_filter.setCurrentIndex(screen.action_filter.findData("update"))
    assert [r["record_label"] for r in screen.table.rows] == ["mona"]
    screen.action_filter.setCurrentIndex(0)
    screen.entity_filter.setCurrentIndex(screen.entity_filter.findData("sec.roles"))
    assert [r["entity"] for r in screen.table.rows] == ["sec.roles"]
    screen.entity_filter.setCurrentIndex(0)
    admin_index = screen.user_filter.findText(f"{ADMIN} — مدير النظام")
    screen.user_filter.setCurrentIndex(admin_index)
    assert screen.table.rowCount() == 4                   # كلّ ما فعله المدير بعد دخوله
    screen.user_filter.setCurrentIndex(0)
    screen.search.setText("mona")
    assert screen.table.rowCount() == 3
    screen.search.clear()
    tomorrow = QDate.currentDate().addDays(1)
    screen.date_from.setDate(tomorrow)
    screen.date_to.setDate(tomorrow.addDays(3))
    assert screen.table.rowCount() == 0


def test_requires_view_permission(env):
    db = env["db"]
    perms = PermissionService(db)
    role = perms.create_role({"role_code": "U", "role_name_ar": "المستخدمون فقط"})
    view = next(p["id"] for p in perms.repository.list_permissions() if p["permission_code"] == "sys.users.view")
    perms.save_role_permissions(role, {view: True})
    env["users"].create_user({"username": "noaudit", "role_id": role}, "pw")
    SESSION.clear()
    assert AuthService(db, hasher=FAST).login("noaudit", "pw").ok
    with pytest.raises(PermissionDenied):
        AuditService(db).list_entries()
    screen = make_screen(env)                             # لا تتوقّف الشاشة — بل تعرض الرسالة
    assert screen.table.rowCount() == 0 and env["shown"]
