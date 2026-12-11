"""اختبارات المرفقات (المرحلة 3-ب) — نظام أحمد نور بالضبط، على كيانات الموارد البشرية ``hr.*``.

* الملف نفسه داخل القاعدة (``core.attachments``) — لا مسار ولا مجلّد.
* صور أو PDF، وأكثر من ملف في المرّة الواحدة، والاسم المكرَّر «نسخة_1_…».
* الصلاحيات: بلا «المرفقات» لا تُفتح أصلًا؛ ومعها العرض والإضافة، والحذف = «حذف» (أو «المرفقات» في شاشة بلا حذف).
* حذف السجلّ يحذف مرفقاته في المعاملة نفسها؛ وكلّ إضافة وحذف وملاحظة في سجلّ التعديلات.
* زرّ «📎 المرفقات N» في صفّ الأزرار قبل «خروج» (ويسع الصفّ عند 1366)، ونافذة المرفقات.

السجلّات في جدول ``hr.departments`` الحقيقي (السكريبت 0006)، وشاشة اختبار صغيرة على ``BaseScreen`` بصلاحيات
«الأقسام» — بالطريقة نفسها التي ستعمل بها شاشات المرحلة 5.
"""

from __future__ import annotations

import hashlib
import struct
import zlib

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QGroupBox, QLineEdit

from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import attachment_service as att
from app.services import permission_registry as reg
from app.services.attachment_service import (AttachmentService, AttachTarget, TARGETS, clean_name,
                                             delete_record_attachments, size_text, unique_name)
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, PermissionDenied
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.common.base_screen import BaseScreen
from app.ui.common.theme import form_layout
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

ENTITY = "hr.departments"

SEED = """
INSERT INTO hr.departments (id, name) VALUES (11, 'المحاسبة'), (12, 'المخازن');
SELECT setval(pg_get_serial_sequence('hr.departments', 'id'), 12);
"""


class DepartmentsTestScreen(BaseScreen):
    """شاشة اختبار على نمط شاشات المرحلة 5 (الأقسام): كلّ ما يخصّ المرفقات يأتي من ``BaseScreen``."""

    MODULE, TARGET, TITLE = "set", "departments", "الأقسام"
    COLUMNS = [("id", "الرقم"), ("name", "القسم")]
    ATTACH_ENTITY = ENTITY

    def __init__(self, db) -> None:  # noqa: ANN001 - Database
        self.db = db
        super().__init__()

    def build_form(self, box: QGroupBox) -> None:
        form = form_layout(box)
        self.name = QLineEdit()
        form.addRow("القسم", self.name)

    def fetch_rows(self, keyword: str) -> list[dict]:
        return self.db.fetch_all("SELECT id, name FROM hr.departments WHERE name ILIKE %s ORDER BY id",
                                 [f"%{keyword}%"])

    def fetch_record(self, record_id):  # noqa: ANN001, ANN201
        return self.db.fetch_one("SELECT id, name, row_version FROM hr.departments WHERE id = %s", [record_id])

    def fill_form(self, record: dict) -> None:
        self.name.setText(record["name"])

    def clear_form(self) -> None:
        self.name.clear()

    def collect(self) -> dict:
        return {"name": self.name.text().strip()}

    def editable_widgets(self):  # noqa: ANN201
        return [self.name]

    def save_record(self, payload: dict, record_id):  # noqa: ANN001, ANN201
        if record_id is None:
            return self.db.fetch_value("INSERT INTO hr.departments (name) VALUES (%s) RETURNING id",
                                       [payload["name"]])
        self.db.execute("UPDATE hr.departments SET name = %s WHERE id = %s", [payload["name"], record_id])
        return record_id

    def delete_record(self, record_id) -> None:  # noqa: ANN001
        with self.db.atomic() as tx:                     # كخدمات المرحلة 5: المرفقات تُحذف في معاملة السجلّ
            delete_record_attachments(tx, ENTITY, record_id)
            tx.execute("DELETE FROM hr.departments WHERE id = %s", [record_id])


def png_bytes(width: int = 40, height: int = 20) -> bytes:
    """صورة PNG صغيرة صحيحة (دون مكتبات)."""
    raw = b"".join(b"\x00" + bytes([30, 140, 60]) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def pdf_bytes() -> bytes:
    """ملف PDF صحيح من صفحتين (بـ QPdfWriter)."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QPageSize, QPainter, QPdfWriter

    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setPageSize(QPageSize(QPageSize.A5))
    painter = QPainter(writer)
    painter.drawText(100, 100, "page 1")
    writer.newPage()
    painter.drawText(100, 100, "page 2")
    painter.end()
    return bytes(buffer.data())


@pytest.fixture()
def env(qapp, temp_db, monkeypatch, tmp_path):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    temp_db.execute_script(SEED)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)          # خدمة المرفقات في الشاشة تستعمل قاعدة الاختبار
    shown: list[str] = []
    asked: list[str] = []
    monkeypatch.setattr(messages, "ask_save", lambda _p: True)
    monkeypatch.setattr(messages, "ask_yes_no", lambda _p, _t, text: asked.append(text) or True)
    monkeypatch.setattr(messages, "show_saved", lambda _p: shown.append("saved"))
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "warn", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    files = tmp_path / "files"
    files.mkdir()
    (files / "صورة الإقامة.png").write_bytes(png_bytes())
    (files / "عقد العمل.pdf").write_bytes(pdf_bytes())
    yield {"db": temp_db, "shown": shown, "asked": asked, "tmp": tmp_path, "files": files,
           "service": AttachmentService(ENTITY, temp_db)}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def login_with(db, codes: list[str], username: str = "u1") -> None:
    SESSION.clear()                                     # المدير يُنشئ الدور والمستخدم
    assert AuthService(db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    perms = PermissionService(db)
    role = perms.create_role({"role_code": username.upper(), "role_name_ar": f"دور {username}"})
    ids = {p["permission_code"]: p["id"] for p in perms.repository.list_permissions()}
    perms.save_role_permissions(role, {ids[c]: True for c in codes})
    UserService(db, hasher=FAST).create_user({"username": username, "role_id": role}, "pw")
    SESSION.clear()
    assert AuthService(db, hasher=FAST).login(username, "pw").ok


# ---- الجدول والربط بالصلاحيات ---------------------------------------------------------------
def test_table_no_path_and_every_hr_target_has_attach_permission(env):
    db = env["db"]
    cols = {r["column_name"]: r["data_type"] for r in db.fetch_all(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'core' AND table_name = 'attachments'")}
    assert cols["content"] == "bytea" and not any("path" in c for c in cols)      # الملف نفسه، لا مسار
    # كلّ شاشات الموارد البشرية لها مرفقات: الكيان جدول hr.*، وللشاشة إجراء «إرفاق» بالبادئة نفسها
    assert len(TARGETS) == 16 and all(e.startswith("hr.") for e in TARGETS)
    perms = {p["permission_code"] for p in PermissionService(db).repository.list_permissions()}
    for entity, target in TARGETS.items():
        module, screen = target.perm.split(".")
        assert "attach" in reg.find_target(module, screen).action_codes(), entity
        assert {f"{target.perm}.{a}" for a in ("view", "attach", "delete")} <= perms, entity
    assert reg.ACTION_NAMES_AR["attach"] == "المرفقات"
    with pytest.raises(ValueError):
        AttachmentService("biz.bank_transactions", db)                            # لا كيانات أحمد نور


def test_helpers():
    assert unique_name("a.pdf", set()) == "a.pdf"
    assert unique_name("a.pdf", {"a.pdf", "نسخة_1_a.pdf"}) == "نسخة_2_a.pdf"
    assert clean_name(r"C:\x\ملف:1?.pdf") == "ملف_1_.pdf"
    assert size_text(384 * 1024) == "384 ك.ب" and size_text(1.2 * 1024 * 1024) == "1.2 م.ب"


# ---- الخدمة -------------------------------------------------------------------------------------
def test_add_many_files_in_db_with_copies_and_audit(env):
    service, files, db = env["service"], env["files"], env["db"]
    names = service.add_files(11, [files / "صورة الإقامة.png", files / "عقد العمل.pdf"], "قسم المحاسبة")
    assert names == ["صورة الإقامة.png", "عقد العمل.pdf"]
    assert service.add_files(11, [files / "صورة الإقامة.png"], "قسم المحاسبة") == ["نسخة_1_صورة الإقامة.png"]
    assert service.count(11) == 3 and service.count(12) == 0 and service.counts() == {11: 3}
    rows = service.list(11)
    assert "content" not in rows[0]                                            # القائمة دون المحتوى
    assert {r["kind_text"] for r in rows} == {"صورة", "PDF"}
    pdf = next(r for r in rows if r["file_kind"] == "pdf")
    data = service.content(pdf["id"])
    assert data["content"] == (files / "عقد العمل.pdf").read_bytes()
    assert data["sha256"] == hashlib.sha256(data["content"]).hexdigest()
    assert db.fetch_value("SELECT created_by_name FROM core.attachments LIMIT 1") == ADMIN
    log = db.fetch_all("SELECT action, entity, entity_id, details FROM sec.audit_log "
                       "WHERE entity = %s ORDER BY id", [ENTITY])
    assert [r["action"] for r in log] == ["update", "update"] and log[0]["entity_id"] == "11"
    assert log[0]["details"]["extra"]["attached_files"][0].startswith("صورة الإقامة.png")


def test_rejects_bad_files(env, monkeypatch):
    service, tmp = env["service"], env["tmp"]
    txt = tmp / "x.txt"
    txt.write_text("x")
    with pytest.raises(BusinessError, match="غير مسموح"):
        service.add_files(11, [txt])
    fake = tmp / "fake.pdf"
    fake.write_bytes(b"not a pdf")
    with pytest.raises(BusinessError, match="ليس PDF"):
        service.add_files(11, [fake])
    with pytest.raises(BusinessError, match="السجلّ غير موجود"):
        service.add_files(99999, [env["files"] / "صورة الإقامة.png"])
    monkeypatch.setattr(att, "MAX_FILE_BYTES", 10)
    with pytest.raises(BusinessError, match="أكبر من"):
        service.add_files(11, [env["files"] / "صورة الإقامة.png"])
    # ملف سيّئ مع ملف سليم في المرّة نفسها: لا يُحفظ شيء
    monkeypatch.setattr(att, "MAX_FILE_BYTES", 25 * 1024 * 1024)
    with pytest.raises(BusinessError):
        service.add_files(11, [env["files"] / "صورة الإقامة.png", fake])
    assert service.count(11) == 0


def test_note_delete_and_download(env):
    service, files, tmp = env["service"], env["files"], env["tmp"]
    service.add_files(11, [files / "صورة الإقامة.png", files / "عقد العمل.pdf"])
    rows = service.list(11)
    service.set_note(rows[0]["id"], "النسخة الموقَّعة", "قسم المحاسبة")
    assert service.list(11)[0]["note"] == "النسخة الموقَّعة"
    with pytest.raises(BusinessError, match="أطول"):
        service.set_note(rows[0]["id"], "x" * 301)
    out = tmp / "out"
    out.mkdir()
    (out / "صورة الإقامة.png").write_bytes(b"old")                             # لا يُكتب فوق ملف موجود
    saved = service.save_copies([r["id"] for r in rows], out)
    assert sorted(p.name for p in saved) == ["عقد العمل.pdf", "نسخة_1_صورة الإقامة.png"]
    assert (out / "نسخة_1_صورة الإقامة.png").read_bytes() == (files / "صورة الإقامة.png").read_bytes()
    assert service.delete([rows[0]["id"]], "قسم المحاسبة") == 1 and service.count(11) == 1
    extras = [r["details"]["extra"] for r in env["db"].fetch_all(
        "SELECT details FROM sec.audit_log WHERE entity = %s ORDER BY id", [ENTITY])]
    assert any("attachment_note" in e for e in extras) and any("removed_files" in e for e in extras)


def test_deleting_record_deletes_its_attachments(env):
    service, db = env["service"], env["db"]
    service.add_files(12, [env["files"] / "صورة الإقامة.png"])
    service.add_files(11, [env["files"] / "صورة الإقامة.png"])
    with db.atomic() as tx:
        assert delete_record_attachments(tx, ENTITY, 12) == ["صورة الإقامة.png"]
        tx.execute("DELETE FROM hr.departments WHERE id = 12")
    assert service.count(12) == 0 and service.count(11) == 1


def test_permissions_view_attach_delete(env, monkeypatch):
    db, files = env["db"], env["files"]
    AttachmentService(ENTITY, db).add_files(11, [files / "صورة الإقامة.png"])
    # بلا صلاحية «المرفقات» لا تُفتح المرفقات أصلًا (قرار المستخدم 2026-12-11) — ولو كان له «عرض» الشاشة.
    login_with(db, ["set.departments.view"], "viewer")
    service = AttachmentService(ENTITY, db)
    assert not service.can_view() and not service.can_attach() and not service.can_delete()
    for call in (lambda: service.count(11), lambda: service.list(11), lambda: service.counts()):
        with pytest.raises(PermissionDenied):
            call()
    with pytest.raises(PermissionDenied):
        service.add_files(11, [files / "عقد العمل.pdf"])
    login_with(db, ["set.departments.view", "set.departments.attach"], "adder")
    service = AttachmentService(ENTITY, db)
    assert service.can_view() and service.can_attach() and not service.can_delete()
    assert service.count(11) == 1 and service.content(service.list(11)[0]["id"])      # العرض والتنزيل
    service.add_files(11, [files / "عقد العمل.pdf"])
    with pytest.raises(PermissionDenied):                                     # الحذف يحتاج «حذف»
        service.delete([service.list(11)[0]["id"]])
    # شاشة لا حذف فيها: الحذف بـ«المرفقات»
    monkeypatch.setitem(att.TARGETS, ENTITY, AttachTarget(ENTITY, "set.departments", "قسم", has_delete=False))
    no_delete = AttachmentService(ENTITY, db)
    assert no_delete.delete_code() == "set.departments.attach"
    assert no_delete.delete([no_delete.list(11)[0]["id"]]) == 1
    with pytest.raises(PermissionDenied):                                     # شاشة أخرى بلا صلاحية
        AttachmentService("hr.employees", db).count(1)


# ---- الشاشة والنافذة ---------------------------------------------------------------------------
def test_button_in_toolbar_before_exit_and_fits_1366(env):
    """قرار المستخدم (أحمد نور 2026-12-02): الزرّ في صفّ الأزرار قبل «خروج» — ويسع الصفّ عند 1366."""
    from PySide6.QtCore import Qt

    from app.ui.common.base_screen import _layout_of

    screen = DepartmentsTestScreen(env["db"])
    button = screen.attach_button
    assert button is not None and screen.attachment_service.entity == ENTITY
    layout = _layout_of(screen.layout(), screen.exit_button)
    assert layout.indexOf(button) == layout.indexOf(screen.exit_button) - 1
    screen.attachment_count = 12
    screen._paint_attach_button()
    screen.setAttribute(Qt.WA_DontShowOnScreen, True)
    screen.resize(1366, 768)
    screen.show()
    assert layout.minimumSize().width() <= screen.exit_button.parentWidget().width()
    screen.close()


def test_screen_button_count_dialog_and_delete_note(env):
    env["service"].add_files(11, [env["files"] / "صورة الإقامة.png", env["files"] / "عقد العمل.pdf"])
    screen = DepartmentsTestScreen(env["db"])
    screen.load(11)
    assert screen.attach_button.isEnabled() and screen.attach_button.text() == "📎 المرفقات 2"
    assert screen.attachment_caption() == "قسم رقم 11"
    screen.edit_record()
    assert not screen.attach_button.isEnabled()                              # في التعديل لا يُفتح
    screen.cancel()
    dialog = screen.make_attachments_dialog()
    assert dialog.list.count() == 2 and "قسم رقم 11" in dialog.caption_label.text()
    # المختار أوّلًا الأحدث (PDF) — معاينته في عارض PDF، ثم الصورة في عارض الصور
    assert dialog.stack.currentWidget() is dialog.pdf_view and dialog.pdf_document.pageCount() == 2
    dialog.list.setCurrentRow(1)
    assert dialog.stack.currentWidget() is dialog.image_scroll and dialog.image_label.pixmap() is not None
    dialog.rotate()
    assert dialog.rotation == 90
    # لصق صورة من الحافظة (QImage) + إضافة ملفات متعدّدة
    image = QImage(30, 30, QImage.Format_RGB32)
    image.fill(QColor("#1E8A41"))
    assert dialog.add_image(image, "لقطة.png") == ["لقطة.png"]
    assert dialog.add_paths([str(env["files"] / "عقد العمل.pdf")]) == ["نسخة_1_عقد العمل.pdf"]
    assert screen.attach_button.text() == "📎 المرفقات 4"                  # العدد يتحدّث من النافذة
    assert [r["file_name"] for r in dialog.selected_rows()] == ["نسخة_1_عقد العمل.pdf"]
    # ملاحظة، وتنزيل، وحذف
    dialog.ask_note = lambda _current: "نسخة ثانية"
    dialog.edit_note()
    assert dialog.rows[0]["note"] == "نسخة ثانية"
    out = env["tmp"] / "dl"
    out.mkdir()
    assert len(dialog.download(all_files=True, folder=str(out))) == 4
    assert dialog.delete_selected() == 1 and dialog.list.count() == 3
    assert screen.attachment_count == 3
    # رسالة حذف السجلّ تذكر المرفقات، وتُحذف معه
    screen.delete()
    assert "ومعه 3 من المرفقات" in env["asked"][-1]
    assert env["service"].count(11) == 0 and screen.current_id is None


def test_without_attach_permission_button_is_closed(env):
    """قرار المستخدم 2026-12-11: بلا صلاحية «المرفقات» لا تُفتح المرفقات (ولو كان له «عرض» الشاشة)."""
    env["service"].add_files(11, [env["files"] / "صورة الإقامة.png"])
    login_with(env["db"], ["set.departments.view"], "viewer")
    screen = DepartmentsTestScreen(env["db"])
    screen.load(11)
    assert not screen.attach_button.isEnabled() and screen.attach_button.text() == "📎 المرفقات"
    assert "صلاحية «المرفقات»" in screen.attach_button.toolTip()
    screen.open_attachments()                                     # لا يفتح شيئًا
    login_with(env["db"], ["set.departments.view", "set.departments.attach"], "adder")
    screen = DepartmentsTestScreen(env["db"])
    screen.load(11)
    assert screen.attach_button.isEnabled() and screen.attach_button.text() == "📎 المرفقات 1"
    dialog = screen.make_attachments_dialog()
    assert dialog.list.count() == 1 and dialog.add_button.isEnabled() and not dialog.delete_button.isEnabled()


def test_new_record_must_be_saved_first(env):
    screen = DepartmentsTestScreen(env["db"])
    screen.new_record()
    assert not screen.attach_button.isEnabled() and "احفظ السجلّ أوّلًا" in screen.attach_button.toolTip()
    screen.name.setText("الموارد البشرية")
    screen.save()
    assert screen.current_id is not None and screen.attach_button.isEnabled()
    assert screen.attach_button.text() == "📎 المرفقات"
