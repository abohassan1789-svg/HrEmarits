"""اختبارات نظام الأمان والصلاحيات (المرحلة 6) — منقولة من اختبارات Itec ومكيَّفة للمشروع.

اختبارات القاعدة تعمل على خادم PostgreSQL مؤقّت خاصّ بالاختبارات (``conftest.pg_server``)،
ولا تمسّ HrEmarats أبدًا. وكلمات المرور هنا قيم اختبار عشوائية تتولّد عند كلّ تشغيل.
"""

from __future__ import annotations

import secrets

import psycopg
import pytest

from app.database import migrator
from app.repositories.security_repository import SecurityRepository
from app.security.password_hasher import PasswordHasher
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.audit_service import AuditService, describe_details, snapshot
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, PermissionDenied
from app.services.permission_service import ALLOW, DENY, INHERIT, PermissionService, resolve_effective
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.startup_service import prepare_database
from app.services.user_service import UserService

FAST = PasswordHasher(iterations=1_000)   # أسرع في الاختبارات
ADMIN = "manager"
ADMIN_PW = secrets.token_hex(8)           # قيمة اختبار عشوائية (ليست كلمة مرور حقيقية)


@pytest.fixture(autouse=True)
def _clear_session():
    SESSION.clear()
    yield
    SESSION.clear()


@pytest.fixture()
def sec_db(temp_db):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    AuthService(temp_db, hasher=FAST).create_first_admin(ADMIN, ADMIN_PW, "مدير النظام", "المدير")
    return temp_db


def login_admin(db):
    result = AuthService(db, hasher=FAST).login(ADMIN, ADMIN_PW)
    assert result.ok, result.message
    return result.user


def perm_ids(db, *codes):
    rows = {p["permission_code"]: int(p["id"]) for p in SecurityRepository(db).list_permissions()}
    return [rows[c] for c in codes]


def audit_rows(db, entity, entity_id):
    return AuditService(db).history(entity, entity_id)


# ---- دون قاعدة ---------------------------------------------------------------

def test_password_hasher_roundtrip():
    stored = FAST.hash("سر123")
    assert stored.startswith("pbkdf2_sha256$1000$")
    assert FAST.verify("سر123", stored)
    assert not FAST.verify("خطأ", stored)
    assert not FAST.verify("x", None)
    assert not FAST.verify("x", "garbage")
    assert FAST.hash("a") != FAST.hash("a")          # ملح مختلف في كلّ مرّة


def test_resolve_effective_most_specific_wins():
    perms = [{"id": 1}, {"id": 2}, {"id": 3}]
    result = resolve_effective(perms, {1: True, 2: True}, {2: False, 3: True}, is_full_access=False)
    assert result[1] == {"allowed": True, "source": "role"}
    assert result[2] == {"allowed": False, "source": "override"}   # المنع يغلب المجموعة
    assert result[3] == {"allowed": True, "source": "override"}    # السماح دون المجموعة
    full = resolve_effective(perms, {}, {1: False}, is_full_access=True)
    assert all(v["allowed"] for v in full.values())


def test_registry_rows_are_unique_and_well_formed():
    rows = reg.build_permission_rows()
    codes = [r["permission_code"] for r in rows]
    assert len(codes) == len(set(codes))
    for r in rows:
        assert r["permission_code"] == f"{r['module_code']}.{r['target_code']}.{r['action_code']}"
    assert "sys.users.view" in codes and "sys.login_logs.export" in codes and "sys.audit_log.view" in codes
    assert "sys.login_logs.create" not in codes and "sys.audit_log.edit" not in codes   # عرض/تصدير فقط
    assert [r["sort_order"] for r in rows] == sorted(r["sort_order"] for r in rows)


def test_session_denies_everything_without_login():
    assert not SESSION.can("sys.users.view")
    SESSION.start({"id": 5, "username": "x", "is_admin": False, "full_access": False,
                   "password_hash": "secret"}, {"sys.users.view"})
    assert SESSION.can("sys.users.view") and not SESSION.can("sys.users.edit")
    assert "password_hash" not in SESSION.user
    SESSION.start({"id": 1, "username": "a", "is_admin": True}, set())
    assert SESSION.can("anything.at.all")


def test_audit_snapshot_hides_secrets():
    snap = snapshot({"id": 1, "username": "u", "password_hash": "h", "photo": b"x", "notes": "n"})
    assert snap == {"id": 1, "username": "u", "notes": "n"}


def test_describe_details_in_arabic():
    lines = describe_details({"before": {"full_name": "منى", "is_active": True},
                              "after": {"full_name": "منى علي", "is_active": False},
                              "changed": ["full_name", "is_active"], "extra": {"password_changed": True}})
    assert lines == ["الاسم الكامل: منى ← منى علي", "فعّال: نعم ← لا", "تغيّرت كلمة المرور"]
    assert describe_details({"extra": {"added": ["a.b.view"], "removed": []}}) == ["صلاحيات أُضيفت: a.b.view"]


# ---- القاعدة ------------------------------------------------------------------

def test_migration_creates_security_tables(sec_db):
    tables = {r["tablename"] for r in sec_db.fetch_all("SELECT tablename FROM pg_tables WHERE schemaname='sec'")}
    assert {"roles", "app_users", "permissions", "role_permissions", "user_permissions",
            "user_login_logs", "audit_log"} <= tables
    assert migrator.current_version(sec_db) == 10  # 0003 = المرفقات، 0004 = النسخ الاحتياطي، 0005 = فهارس الصلاحيات، 0006 = جداول hr، 0007 = سجلّ الراتب، 0008 = لوحة السيارة فريدة، 0009 = اسم سجلّ المنشأة فريد، 0010 = اسم العقد فريد


def test_every_reference_column_is_indexed(sec_db):
    """0004: كلّ عمود رقم مرجعي (_id) في biz و sec أوّلُ عمودٍ في فهرس — للعمل على عدّة أجهزة وعبر الشبكة."""
    missing = sec_db.fetch_all("""
        SELECT c.table_schema || '.' || c.table_name || '.' || c.column_name AS col
          FROM information_schema.columns c
          JOIN information_schema.tables t
            ON t.table_schema = c.table_schema AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE'
         WHERE c.table_schema IN ('biz', 'sec') AND right(c.column_name, 3) = '_id' AND c.column_name <> 'id'
           AND NOT EXISTS (
                 SELECT 1 FROM pg_index i
                   JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = i.indkey[0]
                  WHERE i.indrelid = (quote_ident(c.table_schema) || '.' || quote_ident(c.table_name))::regclass
                    AND a.attname = c.column_name)
         ORDER BY 1""")
    # entity_id في سجلّ التعديلات لا يُبحث به وحده، بل مع الكيان: فهرسه (entity, entity_id, occurred_at).
    assert [r["col"] for r in missing] == ["sec.audit_log.entity_id"]


def test_startup_reports_first_admin_needed(temp_db):
    first = prepare_database(temp_db)
    assert first.ok, first.message
    assert first.needs_admin and first.applied_now == ["0001_schemas", "0002_security", "0003_attachments", "0004_backup_logs",
                                                        "0005_security_indexes", "0006_hr_tables",
                                                            "0007_salary_history", "0008_vehicles_plate_unique",
                                                            "0009_establishment_records_name_unique",
                                                            "0010_company_contracts_name_unique"]
    assert first.permissions["total"] == len(reg.build_permission_rows())
    again = prepare_database(temp_db)                     # المرّة الثانية: لا سكريبتات جديدة
    assert again.ok and again.applied_now == [] and again.needs_admin


def test_first_admin_only_once_and_no_default(temp_db):
    migrator.migrate(temp_db)
    auth = AuthService(temp_db, hasher=FAST)
    assert auth.needs_first_admin()
    assert not auth.login("user", "123123").ok          # لا مدير افتراضيًّا كما في Itec
    with pytest.raises(BusinessError, match="اسم المستخدم مطلوب"):
        auth.create_first_admin("  ", ADMIN_PW)
    with pytest.raises(BusinessError, match="كلمة المرور مطلوبة"):
        auth.create_first_admin(ADMIN, "")
    uid = auth.create_first_admin(ADMIN, ADMIN_PW, "مدير النظام", "المدير")
    assert not auth.needs_first_admin()
    with pytest.raises(BusinessError, match="بالفعل"):
        auth.create_first_admin("other", ADMIN_PW)
    users = SecurityRepository(temp_db).list_users()
    assert [u["username"] for u in users] == [ADMIN]
    assert users[0]["is_admin"] and users[0]["full_access"] and users[0]["is_active"]
    assert users[0]["password_hash"] != ADMIN_PW and FAST.verify(ADMIN_PW, users[0]["password_hash"])
    (row,) = audit_rows(temp_db, "sec.app_users", uid)
    assert row["action"] == "create" and row["details"]["extra"] == {"first_admin": True}
    assert "password_hash" not in str(row["details"])


def test_sync_adds_deactivates_and_keeps_grants(sec_db, monkeypatch):
    repo = SecurityRepository(sec_db)
    total = len(reg.build_permission_rows())
    assert len(repo.list_permissions()) == total
    again = PermissionsSyncService(sec_db).sync()
    assert again["added"] == 0 and again["deactivated"] == 0

    role_id = repo.create_role({"role_code": "R1", "role_name_ar": "مجموعة"})
    (pid,) = perm_ids(sec_db, "sys.users.view")
    repo.save_role_permissions(role_id, {pid: True})

    rows = [r for r in reg.build_permission_rows() if r["target_code"] != "users"]
    monkeypatch.setattr("app.services.permissions_sync_service.build_permission_rows", lambda: rows)
    summary = PermissionsSyncService(sec_db).sync()
    assert summary["deactivated"] > 0
    assert len(repo.list_permissions(active_only=False)) == total            # لم يُحذف شيء
    assert repo.get_role_permission_map(role_id) == {pid: True}              # المنح كما هو


def test_login_success_failure_and_logs(sec_db):
    auth = AuthService(sec_db, hasher=FAST)
    bad = auth.login(ADMIN, "wrong")
    assert not bad.ok and bad.message == "كلمة المرور غير صحيحة"
    assert not auth.login("nobody", "x").ok
    assert not SESSION.is_authenticated

    ok = auth.login(ADMIN.upper(), ADMIN_PW)                                 # دون حساسية للأحرف
    assert ok.ok and SESSION.is_admin and SESSION.username == ADMIN
    logs = SecurityRepository(sec_db).list_login_logs()
    assert [log["status"] for log in logs] == ["success", "failed", "failed"]
    assert logs[1]["notes"] == "اسم المستخدم غير موجود"

    log_id = SESSION.login_log_id
    auth.logout()
    assert not SESSION.is_authenticated
    row = sec_db.fetch_one("SELECT logout_time FROM sec.user_login_logs WHERE id=%s", [log_id])
    assert row["logout_time"] is not None


def test_inactive_user_cannot_login(sec_db):
    login_admin(sec_db)
    users = UserService(sec_db, hasher=FAST)
    uid = users.create_user({"username": "ali"}, "pw")
    users.set_user_active(uid, False)
    SESSION.clear()
    result = AuthService(sec_db, hasher=FAST).login("ali", "pw")
    assert not result.ok and "موقوف" in result.message


def test_user_admin_rules_and_audit(sec_db):
    users = UserService(sec_db, hasher=FAST)
    with pytest.raises(PermissionDenied):                  # دون دخول: ممنوع
        users.create_user({"username": "x"}, "pw")
    login_admin(sec_db)

    uid = users.create_user({"username": "Mona", "full_name": "منى"}, "pw1")
    with pytest.raises(BusinessError, match="مستخدم بالفعل"):
        users.create_user({"username": "mona"}, "pw2")
    with pytest.raises(BusinessError):
        users.create_user({"username": "  "}, "pw")

    users.update_user(uid, {"full_name": "منى علي", "job_title": "محاسبة"}, password="newpw")
    history = audit_rows(sec_db, "sec.app_users", uid)
    assert [h["action"] for h in history] == ["update", "create"]
    upd = history[0]
    assert upd["username"] == ADMIN
    assert upd["details"]["before"]["full_name"] == "منى"
    assert upd["details"]["after"]["full_name"] == "منى علي"
    assert {"full_name", "job_title"} <= set(upd["details"]["changed"])
    assert upd["details"]["extra"] == {"password_changed": True}
    assert "password_hash" not in str(upd["details"])
    assert AuthService(sec_db, hasher=FAST).authenticate("mona", "newpw")[0] is not None


def test_last_admin_is_protected(sec_db):
    admin = login_admin(sec_db)
    users = UserService(sec_db, hasher=FAST)
    before = len(audit_rows(sec_db, "sec.app_users", admin["id"]))
    with pytest.raises(BusinessError, match="آخر مستخدم مدير"):
        users.update_user(admin["id"], {"is_admin": False, "full_access": False, "is_active": True})
    with pytest.raises(BusinessError):
        users.set_user_active(admin["id"], False)
    # والقاعدة نفسها تمنع ذلك إن عُدِّل من خارج البرنامج:
    with pytest.raises(psycopg.errors.RaiseException):
        sec_db.execute("UPDATE sec.app_users SET is_active=false")
    assert len(audit_rows(sec_db, "sec.app_users", admin["id"])) == before   # لا سطر لعملية فشلت


def test_non_admin_cannot_escalate(sec_db):
    login_admin(sec_db)
    users = UserService(sec_db, hasher=FAST)
    perms = PermissionService(sec_db)
    role_id = perms.create_role({"role_code": "HR", "role_name_ar": "شؤون"})
    perms.save_role_permissions(role_id, dict.fromkeys(
        perm_ids(sec_db, "sys.users.view", "sys.users.create", "sys.users.edit"), True))
    uid = users.create_user({"username": "clerk", "role_id": role_id}, "pw")
    SESSION.clear()
    assert AuthService(sec_db, hasher=FAST).login("clerk", "pw").ok
    assert SESSION.can("sys.users.create") and not SESSION.can("sys.roles.view")
    with pytest.raises(PermissionDenied):
        users.create_user({"username": "boss", "is_admin": True}, "pw")
    with pytest.raises(PermissionDenied):
        users.update_user(uid, {"role_id": role_id, "full_access": True})
    users.create_user({"username": "helper", "role_id": role_id}, "pw")      # العادي مسموح


def test_roles_permissions_and_overrides(sec_db):
    login_admin(sec_db)
    perms = PermissionService(sec_db)
    users = UserService(sec_db, hasher=FAST)
    view, edit, logs = perm_ids(sec_db, "sys.users.view", "sys.users.edit", "sys.login_logs.view")

    role_id = perms.create_role({"role_code": "acc", "role_name_ar": "المحاسبون"})
    with pytest.raises(BusinessError, match="مستخدم من قبل"):
        perms.create_role({"role_code": "ACC", "role_name_ar": "أخرى"})
    perms.save_role_permissions(role_id, {view: True, edit: True, logs: False})
    uid = users.create_user({"username": "ahmed", "role_id": role_id}, "pw")
    user = SecurityRepository(sec_db).get_user(uid)
    assert perms.effective_codes(user) == {"sys.users.view", "sys.users.edit"}

    perms.set_user_overrides(uid, {edit: DENY, logs: ALLOW})
    assert perms.effective_codes(user) == {"sys.users.view", "sys.login_logs.view"}
    matrix = perms.user_matrix(uid)
    assert matrix[edit] == {"role": True, "override": DENY, "effective": False,
                            "source": "override", "has_password": False, "role_has_password": False}
    perms.set_user_overrides(uid, {edit: INHERIT})
    assert "sys.users.edit" in perms.effective_codes(user)
    perms.reset_user_overrides(uid)
    assert perms.effective_codes(user) == {"sys.users.view", "sys.users.edit"}

    perms.update_role(role_id, {"role_code": "acc", "role_name_ar": "المحاسبون", "is_active": False})
    assert perms.effective_codes(user) == set()                       # المجموعة الموقوفة = لا شيء

    actions = [h["action"] for h in audit_rows(sec_db, "sec.roles", role_id)]
    assert actions == ["update", "permissions", "create"]
    granted = audit_rows(sec_db, "sec.roles", role_id)[1]["details"]["extra"]
    assert granted == {"added": ["sys.users.edit", "sys.users.view"], "removed": []}

    with pytest.raises(BusinessError, match="فيها مستخدمون"):
        perms.delete_role(role_id)


def test_grouped_matrix_follows_sidebar(sec_db):
    entries = PermissionService(sec_db).grouped_matrix()
    # «الموظفون» أوّل قسم بعد «الرئيسية»: ملف الموظفين.
    assert entries[0] == {"kind": "header", "gid": "emp", "level": 0, "title": "👥  الموظفون", "count": 1}
    trx_header = next(e for e in entries if e["kind"] == "header" and e["gid"] == "trx")
    # الغيابات · الإضافي · المكافآت · الخصومات · السلف · الأجازات
    assert trx_header == {"kind": "header", "gid": "trx", "level": 0, "title": "🔁  الحركات", "count": 6}
    sys_header = next(e for e in entries if e["kind"] == "header" and e["gid"] == "sys")
    assert sys_header["count"] == 6      # + النسخ الاحتياطي (2026-12-03)
    targets = [e["row"]["target_code"] for e in entries if e["kind"] == "target"]
    assert targets == [t.code for s in reg.SECTIONS for t in s.targets()]


def test_action_password(sec_db, monkeypatch):
    # شاشة وهمية فيها «حذف الكلّ» لتجربة كلمة مرور الإجراء (لا شاشة في الأكسس فيها هذا الإجراء).
    demo = reg.Section("demo", "تجربة", "Demo", "🧪", groups=(
        reg.Group(None, (reg.Target("journal", "القيود", "Journal"),)),))
    monkeypatch.setattr(reg, "SECTIONS", (demo, *reg.SECTIONS))
    PermissionsSyncService(sec_db).sync()
    login_admin(sec_db)
    perms = PermissionService(sec_db)
    (delete_all, view) = perm_ids(sec_db, "demo.journal.delete_all", "demo.journal.view")

    role_id = perms.create_role({"role_code": "J", "role_name_ar": "قيود"})
    uid = UserService(sec_db, hasher=FAST).create_user({"username": "j", "role_id": role_id}, "pw")
    user = SecurityRepository(sec_db).get_user(uid)

    with pytest.raises(BusinessError, match="ليس لهذه الصلاحية كلمة مرور"):
        perms.set_role_action_password(role_id, view, "x")
    assert perms.verify_action_password(user, "demo.journal.delete_all", "x") is None
    perms.set_role_action_password(role_id, delete_all, "9999")
    assert perms.get_role_password_ids(role_id) == {delete_all}
    assert perms.verify_action_password(user, "demo.journal.delete_all", "9999") is True
    assert perms.verify_action_password(user, "demo.journal.delete_all", "1") is False

    perms.set_user_overrides(uid, {delete_all: DENY})                  # المنع يُلغي كلمة مرور المجموعة
    assert perms.verify_action_password(user, "demo.journal.delete_all", "9999") is None
    assert perms.set_user_delete_all_password(uid, "7777") == 1        # كلمة مرور المستخدم نفسه
    assert perms.verify_action_password(user, "demo.journal.delete_all", "7777") is True

    perms.save_role_permissions(role_id, {delete_all: False})          # سحب الصلاحية يحذف كلمة مرورها
    assert perms.get_role_password_ids(role_id) == set()


def test_audit_is_in_same_transaction_and_append_only(sec_db):
    login_admin(sec_db)
    audit = AuditService(sec_db)
    with pytest.raises(RuntimeError):
        with sec_db.atomic() as tx:
            audit.record(tx, action="create", entity="demo", entity_id=1, after={"a": 1})
            raise RuntimeError("فشل الحفظ")
    assert audit.history("demo", 1) == []                              # أُلغي مع الحفظ

    with sec_db.atomic() as tx:
        audit.record(tx, action="update", entity="demo", entity_id=2, before={"a": 1}, after={"a": 2},
                     lines={"demo_lines": {"before": [{"n": 1}], "after": [{"n": 1}, {"n": 2}]}})
    (row,) = audit.history("demo", 2)
    assert row["details"]["lines"]["demo_lines"]["after"] == [{"n": 1}, {"n": 2}]
    assert row["details"]["changed"] == ["a"]
    with pytest.raises(psycopg.errors.RaiseException, match="للقراءة فقط"):
        sec_db.execute("UPDATE sec.audit_log SET action='delete'")
    with pytest.raises(psycopg.errors.RaiseException):
        sec_db.execute("DELETE FROM sec.audit_log")


def test_audit_log_list_filters_and_permission(sec_db):
    audit = AuditService(sec_db)
    with pytest.raises(PermissionDenied):                              # دون دخول: ممنوع
        audit.list_entries()
    admin = login_admin(sec_db)
    users = UserService(sec_db, hasher=FAST)
    uid = users.create_user({"username": "sara", "full_name": "سارة"}, "pw")
    users.update_user(uid, {"full_name": "سارة أحمد"})
    PermissionService(sec_db).create_role({"role_code": "G", "role_name_ar": "مجموعة"})

    rows = audit.list_entries()
    assert [r["action"] for r in rows[:3]] == ["create", "update", "create"]   # الأحدث أوّلًا
    assert rows[0]["entity_label"] == "مجموعة صلاحيات" and rows[0]["action_ar"] == "إضافة"
    assert rows[1]["change_lines"] == ["الاسم الكامل: سارة ← سارة أحمد"]
    assert rows[1]["user_display"] == "مدير النظام"
    assert [r["record_label"] for r in audit.list_entries(action="update")] == ["sara"]
    assert {r["entity"] for r in audit.list_entries(entity="sec.roles")} == {"sec.roles"}
    assert len(audit.list_entries(keyword="sara")) == 2
    assert all(r["user_id"] == admin["id"] for r in audit.list_entries(user_id=admin["id"]))
    kinds = {k["entity"]: k["entity_label"] for k in audit.list_entity_kinds()}
    assert kinds == {"sec.app_users": "مستخدم", "sec.roles": "مجموعة صلاحيات"}
