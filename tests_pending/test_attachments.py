"""اختبارات المرفقات لكلّ الشاشات (المرحلة 8-ب) على قاعدة اختبار مؤقّتة.

* الملف نفسه داخل القاعدة (``core.attachments``) — لا مسار ولا مجلّد (قرار المستخدم 2026-12-02).
* صور أو PDF، وأكثر من ملف في المرّة الواحدة، والاسم المكرَّر «نسخة_1_…».
* الصلاحيات: العرض = «عرض»، الإضافة = «إرفاق»، الحذف = «حذف» (أو «إرفاق» في شاشة بلا حذف).
* حذف السجلّ يحذف مرفقاته؛ وكلّ إضافة وحذف في سجلّ التعديلات.
* زرّ «📎 المرفقات N» في صفّ الأزرار قبل «خروج» في الشاشات الثلاث عشرة (ويسع الصفّ عند 1366)، ونافذة النموذج 1.
"""

from __future__ import annotations

import hashlib
import struct
import zlib

import pytest
from PySide6.QtGui import QColor, QImage

from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import attachment_service as att
from app.services import permission_registry as reg
from app.services.attachment_service import AttachmentService, TARGETS, clean_name, size_text, unique_name
from app.services.auth_service import AuthService
from app.services.bank_service import BankService
from app.services.errors import BusinessError, PermissionDenied
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

ENTITY = "biz.bank_transactions"

SEED = """
INSERT INTO biz.bank_transactions (id, transaction_date, cheque_no, amount, is_expense, description) VALUES
  (1134, '2026-12-01', '1000930', 300000, false, 'من شيكات فواز'),
  (1135, '2026-12-01', 'تحويل', 500, true, 'مصروفات');
SELECT setval(pg_get_serial_sequence('biz.bank_transactions', 'id'), 1135);
INSERT INTO biz.bank_opening_balances (balance_date, opening_balance) VALUES ('2025-01-01', 1000);
"""

# الشاشات الثلاث عشرة: (الملف، الصنف، الجدول)
SCREENS = [
    ("suppliers_screen", "SuppliersScreen", "biz.suppliers"),
    ("purchase_items_screen", "PurchaseItemsScreen", "biz.purchase_items"),
    ("customers_screen", "CustomersScreen", "biz.customers"),
    ("projects_screen", "ProjectsScreen", "biz.projects"),
    ("purchase_invoice_screen", "PurchaseInvoiceScreen", "biz.purchase_invoices"),
    ("extra_works_screen", "ExtraWorksScreen", "biz.project_extra_works"),
    ("contractors_screen", "ContractorsScreen", "biz.contractors"),
    ("subcontracts_screen", "SubcontractsScreen", "biz.contractor_invoices"),
    ("workers_screen", "WorkersScreen", "biz.workers"),
    ("worker_account_screen", "WorkerAccountScreen", "biz.worker_account_entries"),
    ("bank_screen", "BankScreen", "biz.bank_transactions"),
    ("bank_opening_screen", "BankOpeningScreen", "biz.bank_opening_balances"),
    ("receipt_screen", "ReceiptScreen", "biz.payment_vouchers"),
]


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
    monkeypatch.setattr(dbm, "_default", temp_db)          # الشاشات دون خدمة صريحة تستعمل قاعدة الاختبار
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
    (files / "صورة الشيك.png").write_bytes(png_bytes())
    (files / "إشعار البنك.pdf").write_bytes(pdf_bytes())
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


# ---- القواعد والسكريبت -------------------------------------------------------------
def test_migration_table_no_path_and_registry(env):
    db = env["db"]
    assert migrator.current_version(db) == 12    # 0006 = سجلّ النسخ الاحتياطي، 0007–0012 = العقارات
    cols = {r["column_name"]: r["data_type"] for r in db.fetch_all(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'core' AND table_name = 'attachments'")}
    assert cols["content"] == "bytea" and not any("path" in c for c in cols)      # الملف نفسه، لا مسار
    biz_attach = db.fetch_value("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'biz' "
                                "AND table_name LIKE '%attach%'")
    assert biz_attach == 0                                                     # لا جدول ولا حقل في biz
    # الشاشات الثلاث عشرة: الكيان مسجَّل، وللشاشة إجراء «إرفاق»، وبادئة الصلاحيات نفسها.
    assert len(TARGETS) == 15            # الثلاث عشرة + عقار وعقد إيجار (قسم العقارات 11-9)
    for module, cls, entity in SCREENS:
        screen_cls = getattr(__import__(f"app.ui.screens.{module}", fromlist=[cls]), cls)
        assert screen_cls.ATTACH_ENTITY == entity, cls
        assert "attach" in reg.find_target(screen_cls.MODULE, screen_cls.TARGET).action_codes(), cls
        assert TARGETS[entity].perm == f"{screen_cls.MODULE}.{screen_cls.TARGET}", cls
    assert reg.ACTION_NAMES_AR["attach"] == "إرفاق"
    perms = {p["permission_code"] for p in PermissionService(db).repository.list_permissions()}
    assert {f"{t.perm}.attach" for t in TARGETS.values()} <= perms


def test_helpers():
    assert unique_name("a.pdf", set()) == "a.pdf"
    assert unique_name("a.pdf", {"a.pdf", "نسخة_1_a.pdf"}) == "نسخة_2_a.pdf"
    assert clean_name(r"C:\x\ملف:1?.pdf") == "ملف_1_.pdf"
    assert size_text(384 * 1024) == "384 ك.ب" and size_text(1.2 * 1024 * 1024) == "1.2 م.ب"


# ---- الخدمة -------------------------------------------------------------------------
def test_add_many_files_in_db_with_copies_and_audit(env):
    service, files, db = env["service"], env["files"], env["db"]
    names = service.add_files(1134, [files / "صورة الشيك.png", files / "إشعار البنك.pdf"], "حركة 1134")
    assert names == ["صورة الشيك.png", "إشعار البنك.pdf"]
    again = service.add_files(1134, [files / "صورة الشيك.png"], "حركة 1134")
    assert again == ["نسخة_1_صورة الشيك.png"]
    assert service.count(1134) == 3 and service.count(1135) == 0
    rows = service.list(1134)
    assert "content" not in rows[0]                                            # القائمة دون المحتوى
    assert {r["kind_text"] for r in rows} == {"صورة", "PDF"}
    pdf = next(r for r in rows if r["file_kind"] == "pdf")
    data = service.content(pdf["id"])
    assert data["content"] == (files / "إشعار البنك.pdf").read_bytes()
    assert data["sha256"] == hashlib.sha256(data["content"]).hexdigest()
    assert db.fetch_value("SELECT created_by_name FROM core.attachments LIMIT 1") == ADMIN
    log = db.fetch_all("SELECT action, entity, entity_id, details FROM sec.audit_log "
                       "WHERE entity = %s ORDER BY id", [ENTITY])
    assert [r["action"] for r in log] == ["update", "update"] and log[0]["entity_id"] == "1134"
    assert log[0]["details"]["extra"]["attached_files"][0].startswith("صورة الشيك.png")


def test_rejects_bad_files(env, monkeypatch):
    service, tmp = env["service"], env["tmp"]
    txt = tmp / "x.txt"
    txt.write_text("x")
    with pytest.raises(BusinessError, match="غير مسموح"):
        service.add_files(1134, [txt])
    fake = tmp / "fake.pdf"
    fake.write_bytes(b"not a pdf")
    with pytest.raises(BusinessError, match="ليس PDF"):
        service.add_files(1134, [fake])
    with pytest.raises(BusinessError, match="السجلّ غير موجود"):
        service.add_files(99999, [env["files"] / "صورة الشيك.png"])
    monkeypatch.setattr(att, "MAX_FILE_BYTES", 10)
    with pytest.raises(BusinessError, match="أكبر من"):
        service.add_files(1134, [env["files"] / "صورة الشيك.png"])
    # ملف سيّئ مع ملف سليم في المرّة نفسها: لا يُحفظ شيء
    monkeypatch.setattr(att, "MAX_FILE_BYTES", 25 * 1024 * 1024)
    with pytest.raises(BusinessError):
        service.add_files(1134, [env["files"] / "صورة الشيك.png", fake])
    assert service.count(1134) == 0


def test_note_delete_and_download(env):
    service, files, tmp = env["service"], env["files"], env["tmp"]
    service.add_files(1134, [files / "صورة الشيك.png", files / "إشعار البنك.pdf"])
    rows = service.list(1134)
    service.set_note(rows[0]["id"], "الوجه الأمامي", "حركة 1134")
    assert service.list(1134)[0]["note"] == "الوجه الأمامي"
    out = tmp / "out"
    out.mkdir()
    (out / "صورة الشيك.png").write_bytes(b"old")                              # لا يُكتب فوق ملف موجود
    saved = service.save_copies([r["id"] for r in rows], out)
    assert sorted(p.name for p in saved) == ["إشعار البنك.pdf", "نسخة_1_صورة الشيك.png"]
    assert (out / "نسخة_1_صورة الشيك.png").read_bytes() == (files / "صورة الشيك.png").read_bytes()
    assert service.delete([rows[0]["id"]], "حركة 1134") == 1 and service.count(1134) == 1
    log = env["db"].fetch_all("SELECT details FROM sec.audit_log WHERE entity = %s ORDER BY id", [ENTITY])
    extras = [r["details"]["extra"] for r in log]
    assert any("attachment_note" in e for e in extras) and any("removed_files" in e for e in extras)


def test_deleting_record_deletes_its_attachments(env):
    service = env["service"]
    service.add_files(1135, [env["files"] / "صورة الشيك.png"])
    service.add_files(1134, [env["files"] / "صورة الشيك.png"])
    BankService(env["db"]).delete_transaction(1135)
    assert service.count(1135) == 0 and service.count(1134) == 1


def test_permissions_view_attach_delete(env):
    db, files = env["db"], env["files"]
    AttachmentService(ENTITY, db).add_files(1134, [files / "صورة الشيك.png"])
    login_with(db, ["bank.bank.view"], "viewer")
    service = AttachmentService(ENTITY, db)
    assert service.count(1134) == 1 and service.content(service.list(1134)[0]["id"])     # العرض والتنزيل
    with pytest.raises(PermissionDenied):
        service.add_files(1134, [files / "إشعار البنك.pdf"])
    with pytest.raises(PermissionDenied):
        service.delete([service.list(1134)[0]["id"]])
    login_with(db, ["bank.bank.view", "bank.bank.attach"], "adder")
    service = AttachmentService(ENTITY, db)
    service.add_files(1134, [files / "إشعار البنك.pdf"])
    with pytest.raises(PermissionDenied):                                     # الحذف يحتاج «حذف»
        service.delete([service.list(1134)[0]["id"]])
    # رصيد أوّل المدّة لا حذف فيه: الحذف بـ«إرفاق»
    login_with(db, ["bank.bank_opening_balance.view", "bank.bank_opening_balance.attach"], "opener")
    opening = AttachmentService("biz.bank_opening_balances", db)
    record_id = db.fetch_value("SELECT id FROM biz.bank_opening_balances")
    opening.add_files(record_id, [files / "إشعار البنك.pdf"])
    assert opening.delete([opening.list(record_id)[0]["id"]]) == 1
    with pytest.raises(PermissionDenied):
        AttachmentService("biz.suppliers", db).count(1)


# ---- الشاشات --------------------------------------------------------------------------
def test_every_screen_has_the_button_in_toolbar_before_exit_and_fits_1366(env):
    """قرار المستخدم (2026-12-02): الزرّ في صفّ الأزرار نفسه قبل «خروج» — ويسع الصفّ عند عرض 1366 (عدد من رقمين)."""
    from PySide6.QtCore import Qt

    from app.ui.common.base_screen import _layout_of

    for module, cls, _entity in SCREENS:
        screen_cls = getattr(__import__(f"app.ui.screens.{module}", fromlist=[cls]), cls)
        screen = screen_cls()
        button = screen.attach_button
        assert button is not None, cls
        layout = _layout_of(screen.layout(), screen.exit_button)
        assert layout.indexOf(button) == layout.indexOf(screen.exit_button) - 1, cls
        screen.attachment_count = 12
        screen._paint_attach_button()
        screen.setAttribute(Qt.WA_DontShowOnScreen, True)
        screen.resize(1366, 768)
        screen.show()
        assert layout.minimumSize().width() <= screen.exit_button.parentWidget().width(), cls
        screen.close()


def test_bank_screen_button_count_dialog_and_delete_note(env):
    from app.ui.screens.bank_screen import BankScreen

    env["service"].add_files(1134, [env["files"] / "صورة الشيك.png", env["files"] / "إشعار البنك.pdf"])
    screen = BankScreen()
    screen.load(1134)
    assert screen.attach_button.isEnabled() and screen.attach_button.text() == "📎 المرفقات 2"
    assert "حركة بنك رقم 1134" in screen.attachment_caption() and "300,000.00" in screen.attachment_caption()
    screen.edit_record()
    assert not screen.attach_button.isEnabled()                              # في التعديل لا يُفتح
    screen.cancel()
    dialog = screen.make_attachments_dialog()
    assert dialog.list.count() == 2 and "حركة بنك رقم 1134" in dialog.caption_label.text()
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
    assert dialog.add_paths([str(env["files"] / "إشعار البنك.pdf")]) == ["نسخة_1_إشعار البنك.pdf"]
    assert screen.attach_button.text() == "📎 المرفقات 4"                  # العدد يتحدّث من النافذة
    assert [r["file_name"] for r in dialog.selected_rows()] == ["نسخة_1_إشعار البنك.pdf"]
    # ملاحظة، وتنزيل، وحذف
    dialog.ask_note = lambda _current: "نسخة ثانية"
    dialog.edit_note()
    assert dialog.rows[0]["note"] == "نسخة ثانية"
    out = env["tmp"] / "dl"
    out.mkdir()
    assert len(dialog.download(all_files=True, folder=str(out))) == 4
    assert dialog.delete_selected() == 1 and dialog.list.count() == 3
    assert screen.attachment_count == 3
    # رسالة حذف السجلّ تذكر المرفقات
    screen.delete()
    assert "ومعه 3 من المرفقات" in env["asked"][-1]
    assert env["service"].count(1134) == 0


def test_view_only_user_can_open_but_not_add(env):
    from app.ui.screens.bank_screen import BankScreen

    env["service"].add_files(1134, [env["files"] / "صورة الشيك.png"])
    login_with(env["db"], ["bank.bank.view"], "viewer")
    screen = BankScreen()
    screen.load(1134)
    assert screen.attach_button.isEnabled()
    dialog = screen.make_attachments_dialog()
    assert dialog.list.count() == 1 and dialog.download_all_button.isEnabled()
    for button in (dialog.add_button, dialog.paste_button, dialog.note_button, dialog.delete_button):
        assert not button.isEnabled()
    assert "صلاحية «إرفاق»" in dialog.drop_zone.text()


def test_bank_opening_button_and_caption(env):
    from app.ui.screens.bank_opening_screen import BankOpeningScreen

    screen = BankOpeningScreen()
    assert screen.attach_button.isEnabled()                                   # المدير
    assert screen.attachment_caption() == "رصيد أوّل المدّة للبنك · 1,000.00 · 01/01/2025"


def test_new_record_must_be_saved_first(env):
    from app.ui.screens.receipt_screen import ReceiptScreen

    screen = ReceiptScreen()
    screen.new_record()
    assert not screen.attach_button.isEnabled() and "احفظ السجلّ أوّلًا" in screen.attach_button.toolTip()
