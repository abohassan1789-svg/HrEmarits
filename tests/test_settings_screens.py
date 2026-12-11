"""اختبارات شاشات «الإعدادات» الستّ (المرحلة 5، النموذج 1): الأقسام · المهن · أنواع التعيين · الجنسيات ·
حالات الموظف · أنواع الأجازات — خدمة واحدة وشاشة واحدة عامّة، فتُختبر كلّها بالاختبارات نفسها.

* الخدمة: الحفظ والتعديل، ومنع تكرار الاسم، ومنع حذف المستعمل (برسالة بالعدد)، وسجلّ التعديلات، و``row_version``،
  والصلاحيات، والمرفقات تُحذف مع السجلّ.
* الشاشة: الأزرار حسب الصلاحيات، وجديد ← حفظ، وتعديل، وحذف، والاستعمال، والبحث بأيّ جزء من الاسم، وأوّل 300 +
  «عرض المزيد»، ونافذة F1، وتصدير إكسل، والمرفقات.
* أنواع الأجازات: «تخصم / لا تخصم من الراتب» متعاكسان، والاختيار اختياري كالأكسس.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest
from PySide6.QtWidgets import QPushButton

from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services.attachment_service import AttachmentService
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, ConcurrentEditError, PermissionDenied
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.settings_service import SCREENS, SettingsService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import settings_screens as ss
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_attachments import png_bytes

TARGETS = list(SCREENS)
ALL_ACTIONS = ("view", "create", "edit", "save", "delete", "export", "attach")


@pytest.fixture()
def env(qapp, temp_db, monkeypatch, tmp_path):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)          # الخدمات الافتراضية في الشاشة على قاعدة الاختبار
    monkeypatch.setattr(ss.SettingsScreen, "search_delay_ms", 0)
    shown: list[str] = []
    asked: list[str] = []
    monkeypatch.setattr(messages, "ask_save", lambda _p: True)
    monkeypatch.setattr(messages, "ask_yes_no", lambda _p, _t, text: asked.append(text) or True)
    monkeypatch.setattr(messages, "show_saved", lambda _p: shown.append("saved"))
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "warn", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    yield {"db": temp_db, "shown": shown, "asked": asked, "tmp": tmp_path}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def payload(target: str, name: str, deduct: bool = False) -> dict:
    data = {"name": name}
    if SCREENS[target].has_deduction:
        data["is_deducted"] = deduct
    return data


def use_value(db, target: str, record_id: int, times: int = 1) -> None:  # noqa: ANN001 - Database
    """يجعل القيمة مستعملة: موظفون (أو أجازات لنوع الأجازة) يشيرون إليها."""
    d = SCREENS[target]
    for i in range(times):
        if target == "leave_types":
            emp = db.fetch_value("INSERT INTO hr.employees (full_name) VALUES (%s) RETURNING id", [f"موظف {i}"])
            db.execute("INSERT INTO hr.leaves (entry_date, employee_id, leave_type_id) VALUES (%s, %s, %s)",
                       [dt.date(2026, 1, 1), emp, record_id])
        else:
            db.execute(f"INSERT INTO hr.employees (full_name, {d.table.usage_column}) VALUES (%s, %s)",
                       [f"موظف {i}", record_id])


def login_with(db, codes: list[str], username: str = "u1") -> None:  # noqa: ANN001
    SESSION.clear()
    assert AuthService(db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    perms = PermissionService(db)
    role = perms.create_role({"role_code": username.upper(), "role_name_ar": f"دور {username}"})
    ids = {p["permission_code"]: p["id"] for p in perms.repository.list_permissions()}
    perms.save_role_permissions(role, {ids[c]: True for c in codes})
    UserService(db, hasher=FAST).create_user({"username": username, "role_id": role}, "pw")
    SESSION.clear()
    assert AuthService(db, hasher=FAST).login(username, "pw").ok


def audit_actions(db, entity: str, record_id: int) -> list[str]:  # noqa: ANN001
    return [r["action"] for r in db.fetch_all(
        "SELECT action FROM sec.audit_log WHERE entity = %s AND entity_id = %s ORDER BY id",
        [entity, str(record_id)])]


# ---- التسجيل ---------------------------------------------------------------------------------------
def test_six_screens_registered_with_their_permissions():
    assert set(TARGETS) == {"departments", "professions", "employment_types", "nationalities",
                            "employee_statuses", "leave_types"}
    for target in TARGETS:
        assert target in SCREEN_FACTORIES
        cls = ss.SCREEN_CLASSES[target]
        assert cls.MODULE == "set" and cls.TARGET == target and cls.ATTACH_ENTITY == SCREENS[target].entity
    assert [k for k, _t in ss.LeaveTypesScreen.COLUMNS] == ["id", "name", "deduction_text", "usage_count"]
    assert [k for k, _t in ss.DepartmentsScreen.COLUMNS] == ["id", "name", "usage_count"]


# ---- الخدمة -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("target", TARGETS)
def test_save_edit_delete_with_audit_and_version(env, target):
    db = env["db"]
    service = SettingsService(target, db)
    rid = service.create(payload(target, "  قيمة   أولى  ", deduct=True))
    row = service.get(rid)
    assert row["name"] == "قيمة أولى" and row["usage_count"] == 0 and row["row_version"] == 1
    service.update(rid, payload(target, "قيمة معدّلة"), expected_version=1)
    row = service.get(rid)
    assert row["name"] == "قيمة معدّلة" and row["row_version"] == 2
    with pytest.raises(ConcurrentEditError):                                 # نسخة قديمة (جهاز آخر حفظ قبلك)
        service.update(rid, payload(target, "قيمة ثالثة"), expected_version=1)
    with pytest.raises(BusinessError):
        service.create(payload(target, "   "))                               # الاسم إجباري
    service.delete(rid, expected_version=2)
    assert service.get(rid) is None
    assert audit_actions(db, SCREENS[target].entity, rid) == ["create", "update", "delete"]


@pytest.mark.parametrize("target", TARGETS)
def test_name_is_unique(env, target):
    service = SettingsService(target, env["db"])
    first = service.create(payload(target, "Admin"))
    second = service.create(payload(target, "ثانية"))
    for duplicate in ("Admin", " admin ", "ADMIN"):
        with pytest.raises(BusinessError, match="موجود من قبل"):
            service.create(payload(target, duplicate))
    with pytest.raises(BusinessError, match="موجود من قبل"):
        service.update(second, payload(target, "admin"))
    service.update(first, payload(target, "admin"))                          # اسمه هو نفسه (بحالة أحرف أخرى)
    assert service.name_taken("ADMIN") and not service.name_taken("admin", exclude_id=first)
    assert service.count() == 2


@pytest.mark.parametrize("target", TARGETS)
def test_value_in_use_cannot_be_deleted(env, target):
    db = env["db"]
    service = SettingsService(target, db)
    rid = service.create(payload(target, "مستعمل"))
    use_value(db, target, rid, times=3)
    assert service.get(rid)["usage_count"] == 3
    assert service.list_page()[0]["usage_count"] == 3
    with pytest.raises(BusinessError) as err:
        service.delete(rid)
    assert f"عدد {SCREENS[target].usage_title}: 3" in str(err.value)
    service.update(rid, payload(target, "مستعمل بعد التعديل"))               # تعديل الاسم مسموح
    assert service.get(rid)["name"] == "مستعمل بعد التعديل"


@pytest.mark.parametrize("target", TARGETS)
def test_permissions(env, target):
    db = env["db"]
    rid = SettingsService(target, db).create(payload(target, "قيمة"))
    login_with(db, [f"set.{target}.view"])
    service = SettingsService(target, db)
    assert service.get(rid)["name"] == "قيمة"
    for call in (lambda: service.create(payload(target, "جديدة")),
                 lambda: service.update(rid, payload(target, "معدّلة")),
                 lambda: service.delete(rid),
                 lambda: service.export_rows()):
        with pytest.raises(PermissionDenied):
            call()
    screen = ss.SCREEN_CLASSES[target](service)
    assert screen.current_id == rid
    assert not screen.new_button.isEnabled() and not screen.edit_button.isEnabled()
    assert not screen.delete_button.isEnabled() and not screen.export_button.isEnabled()
    assert screen.lookup_button.isEnabled() and not screen.attach_button.isEnabled()  # بلا «المرفقات» لا تُفتح
    screen.close()
    login_with(db, [], username="u2")                                        # دون «عرض»
    with pytest.raises(PermissionDenied):
        SettingsService(target, db).list_page()


@pytest.mark.parametrize("target", TARGETS)
def test_attachments_and_delete_with_record(env, target):
    db = env["db"]
    service = SettingsService(target, db)
    rid = service.create(payload(target, "بمرفقات"))
    image = env["tmp"] / "صورة.png"
    image.write_bytes(png_bytes())
    attachments = AttachmentService(SCREENS[target].entity, db)
    attachments.add_files(rid, [image], "بمرفقات")
    screen = ss.SCREEN_CLASSES[target](service)
    assert screen.current_id == rid and screen.attach_button.text() == "📎 المرفقات 1"
    layout = screen.exit_button.parentWidget().layout()
    order = [layout.itemAt(i).widget() for i in range(layout.count()) if isinstance(layout.itemAt(i).widget(),
                                                                                    QPushButton)]
    assert order.index(screen.attach_button) == order.index(screen.exit_button) - 1     # قبل «خروج»
    screen.delete()
    assert "📎 ومعه 1 من المرفقات ستُحذف أيضًا." in env["asked"][-1]
    assert service.get(rid) is None and attachments.count(rid) == 0
    screen.close()


# ---- الشاشة -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("target", TARGETS)
def test_screen_new_edit_delete_and_usage(env, target):
    db, shown = env["db"], env["shown"]
    screen = ss.SCREEN_CLASSES[target]()
    assert screen.current_id is None and screen.count_label.text() == "عدد السجلّات: 0"
    assert screen.windowTitle().endswith(SCREENS[target].title)
    screen.new_record()
    assert screen.mode == "new" and screen.name.isEnabled()
    screen.name.setText("الأولى")
    if screen.deduct_yes is not None:
        screen.deduct_yes.setChecked(True)
    screen.save()
    assert shown[-1] == "saved" and screen.mode == "view"
    first = screen.current_id
    assert screen.number.text() == str(first) and screen.table.current_id() == first

    screen.new_record()
    screen.name.setText("الأولى ")
    assert not screen.name_warning.isHidden()                                 # تنبيه فوريّ بالتكرار
    screen.name.setText("الثانية")
    assert screen.name_warning.isHidden()
    if screen.deduct_no is not None:
        screen.deduct_no.setChecked(True)
    screen.save()
    second = screen.current_id
    assert [r["name"] for r in screen.table.rows] == ["الأولى", "الثانية"]

    screen.edit_record()
    screen.name.setText("الثانية المعدّلة")
    screen.save()
    assert SettingsService(target, db).get(second)["name"] == "الثانية المعدّلة"

    use_value(db, target, first, times=2)
    screen.load(first)
    assert screen.usage_label.text() == f"عدد {SCREENS[target].usage_title}: 2"
    asked_before = len(env["asked"])
    screen.delete()
    assert len(env["asked"]) == asked_before                                 # دون سؤال: الرسالة بالعدد مباشرةً
    assert f"عدد {SCREENS[target].usage_title}: 2" in shown[-1] and screen.current_id == first

    screen.load(second)
    screen.delete()
    assert SettingsService(target, db).get(second) is None
    assert [r["id"] for r in screen.table.rows] == [first] and screen.current_id == first
    screen.close()


def test_leave_type_deduction_options(env):
    db = env["db"]
    service = SettingsService("leave_types", db)
    paid = service.create({"name": "إجازة مدفوعة (براتب)", "is_deducted": True})
    sick = service.create({"name": "مرضية", "is_deducted": False})
    unset = service.create({"name": "إدارية", "is_deducted": None})              # دون اختيار: مسموح كالأكسس
    rows = {r["id"]: r for r in db.fetch_all("SELECT id, is_deducted, is_not_deducted FROM hr.leave_types")}
    assert (rows[paid]["is_deducted"], rows[paid]["is_not_deducted"]) == (True, False)   # متعاكسان (z1 / z2)
    assert (rows[sick]["is_deducted"], rows[sick]["is_not_deducted"]) == (False, True)
    assert (rows[unset]["is_deducted"], rows[unset]["is_not_deducted"]) == (False, False)
    service.delete(unset)
    legacy = db.fetch_value("INSERT INTO hr.leave_types (name) VALUES ('قديمة') RETURNING id")   # كالأكسس: لا هذا ولا ذاك
    screen = ss.LeaveTypesScreen()
    assert [r["deduction_text"] for r in screen.table.rows] == ["تخصم", "لا تخصم", ""]
    assert screen.deduct_yes.isChecked() and not screen.deduct_no.isChecked()
    screen.load(sick)
    assert screen.deduct_no.isChecked() and not screen.deduct_yes.isChecked()
    screen.load(legacy)
    assert not screen.deduct_yes.isChecked() and not screen.deduct_no.isChecked()
    assert not screen.deduct_yes.isEnabled()                                 # مقفلة في وضع العرض
    screen.edit_record()
    screen.deduct_yes.setChecked(True)
    assert not screen.deduct_no.isChecked()
    screen.save()
    assert service.get(legacy)["deduction_text"] == "تخصم"
    screen.new_record()                                                      # من الشاشة دون اختيار: يُحفظ
    screen.name.setText("دون اختيار")
    screen.save()
    assert env["shown"][-1] == "saved" and service.get(screen.current_id)["deduction_text"] == ""
    screen.close()


def test_search_any_part_and_first_300_then_more(env):
    db = env["db"]
    db.execute("INSERT INTO hr.departments (name) SELECT 'قسم رقم ' || g FROM generate_series(1, 650) g")
    db.execute("INSERT INTO hr.departments (name) VALUES ('المطبخ - K'), ('الخدمات - S')")
    screen = ss.DepartmentsScreen()
    assert len(screen.table.rows) == 300 and screen.count_label.text() == "المعروض 300 من 652"
    assert screen.more_button.isEnabled()
    assert screen.load_more() == 300 and len(screen.table.rows) == 600
    assert screen.load_more() == 52 and screen.count_label.text() == "عدد السجلّات: 652"
    assert not screen.more_button.isEnabled()
    screen.search.setText("طب")                                              # جزء من وسط الاسم
    assert [r["name"] for r in screen.table.rows] == ["المطبخ - K"]
    screen.search.setText("k")                                               # بصرف النظر عن حالة الأحرف
    assert [r["name"] for r in screen.table.rows] == ["المطبخ - K"]
    screen.search.setText("رقم 65")
    assert {r["name"] for r in screen.table.rows} == {"قسم رقم 65", "قسم رقم 650"}
    screen.search.setText("100%")                                            # محارف LIKE تُبحث حرفيًّا
    assert screen.table.rows == []
    screen.close()


def test_f1_lookup_dialog_and_export(env, tmp_path):
    db = env["db"]
    service = SettingsService("nationalities", db)
    ids = [service.create({"name": n}) for n in ("مصري", "سوداني", "هندي")]
    use_value(db, "nationalities", ids[1], times=4)
    screen = ss.NationalitiesScreen()
    dialog = screen.make_lookup_dialog()
    assert dialog.total == 3
    dialog.search.setText("سود")
    dialog.run_search()
    assert [r["name"] for r in dialog.loaded] == ["سوداني"] and dialog.loaded[0]["usage_count"] == 4
    dialog.close()
    path = tmp_path / "الجنسيات.xlsx"
    assert screen.export_to(path)
    from openpyxl import load_workbook

    sheet = load_workbook(path).active
    values = [[c.value for c in row] for row in sheet.iter_rows()]
    assert values[0] == ["الرقم", "الجنسية", "الموظفون"]
    assert values[1:] == [[str(ids[0]), "مصري", "0"], [str(ids[1]), "سوداني", "4"], [str(ids[2]), "هندي", "0"]]
    screen.close()


def test_conflict_on_screen_keeps_edit(env, monkeypatch):
    """حفظ جهاز آخر قبلك: رسالة التعارض، وتبقى الشاشة في التعديل بما كتبته (كأحمد نور)."""
    db = env["db"]
    rid = SettingsService("professions", db).create({"name": "نجّار"})
    screen = ss.ProfessionsScreen()
    screen.edit_record()
    SettingsService("professions", db).update(rid, {"name": "نجّار مسلّح"})     # جهاز آخر
    conflicts: list[str] = []
    monkeypatch.setattr(messages, "ask_conflict", lambda _p, exc: conflicts.append(str(exc)) or False)
    screen.name.setText("نجّار أثاث")
    screen.save()
    assert conflicts and "عُدِّل هذا السجلّ من جهاز آخر" in conflicts[0]
    assert screen.mode == "edit" and screen.name.text() == "نجّار أثاث"
    assert SettingsService("professions", db).get(rid)["name"] == "نجّار مسلّح"
    screen.cancel()
    screen.close()
