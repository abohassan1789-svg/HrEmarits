"""اختبارات شاشة «سجلات المنشأة» (المرحلة 5 — النموذج 1 = تصميم «الغيابات» والسيارات، القرار 30).

* الحساب الوحيد في الأكسس (تقرير REPALLNAF): **الأيام المتبقّية = تاريخ النهاية − اليوم**، وحالتها
  (سارية · باقٍ ≤ 60 يومًا · منتهية) — بأرقام حقيقية من نسخة الأكسس (TbSeglat2، 19 سجلًّا).
* الخدمة: **الاسم مطلوب ولا يتكرّر** (بصرف النظر عن الأحرف والمسافات)، **والنهاية مطلوبة ولا تسبق البداية**،
  وسجلّ التعديلات و``row_version``، والحذف مع المرفقات، والصلاحيات.
* القائمة: بحث «يحتوي» (و``%`` تُبحث حرفيًّا) وفلتر الحالة وأوّل 300 + «عرض المزيد»، والبطاقات الأربع.
* الشاشة: النموذج بالمتبقّي والحالة، والتنقّل، والتصدير، و«كشف سجلات المنشأة» المطبوع، والبحث F1.
* النقل من الأكسس (TbSeglat2 ← hr.establishment_records) بالمطابقة، والاسم المكرَّر أو الفارغ يُنقل بعلامة.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import psycopg
import pytest

from app.data_import.access_source import MemorySource
from app.data_import.table_import import ESTABLISHMENT_RECORDS_MAP, run_import
from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.attachment_service import AttachmentService
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, ConcurrentEditError, PermissionDenied
from app.services.establishment_record_service import (STATUS_EXPIRED, STATUS_SOON, EstablishmentRecordService,
                                                       days_left, record_status)
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import messages
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import establishment_records_screen as es
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_attachments import png_bytes

TODAY = dt.date(2026, 12, 12)
D = dt.date


@pytest.fixture()
def env(qapp, temp_db, monkeypatch, tmp_path):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)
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


# سجلات حقيقية من نسخة الأكسس: الأولى سارية، والثانية باقٍ عليها 60 يومًا اليوم، والثالثة منتهية.
def rec_a(**extra) -> dict:
    data = {"name": "شهادة سجل تجارية", "start_date": D(2018, 8, 5), "end_date": D(2027, 8, 5)}
    data.update(extra)
    return data


def rec_b(**extra) -> dict:
    return rec_a(**{**dict(name="فرع مويلح / شهادة تركيب مصيدة الشحوم", start_date=D(2026, 3, 2),
                           end_date=D(2027, 2, 10)), **extra})


def rec_c(**extra) -> dict:
    return rec_a(**{**dict(name="تصريح قديم", start_date=D(2024, 1, 1), end_date=D(2026, 12, 1)), **extra})


def seed3(service: EstablishmentRecordService) -> list[int]:
    return [service.create(rec_a()), service.create(rec_b()), service.create(rec_c())]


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


def screen_for(service: EstablishmentRecordService | None = None) -> es.EstablishmentRecordsScreen:
    return es.EstablishmentRecordsScreen(service, today=TODAY)


# ---- دوالّ خالصة ---------------------------------------------------------------------------------------
def test_days_left_and_status_match_access_report():
    assert days_left(D(2027, 3, 1), TODAY) == 79 and days_left(D(2026, 12, 1), TODAY) == -11
    assert days_left(TODAY, TODAY) == 0 and days_left(None, TODAY) is None
    assert record_status(rec_a(), TODAY) == ("ok", "سارية", 236)
    assert record_status({"end_date": D(2027, 2, 10)}, TODAY) == ("soon", "باقٍ 60 يومًا", 60)
    assert record_status({"end_date": D(2027, 2, 11)}, TODAY)[0] == "ok"
    assert record_status(rec_c(), TODAY) == ("expired", "منتهية منذ 11 يومًا", -11)
    assert record_status(None, TODAY) == ("none", "—", None)
    assert "establishment_records" in SCREEN_FACTORIES
    assert (es.EstablishmentRecordsScreen.MODULE, es.EstablishmentRecordsScreen.TARGET,
            es.EstablishmentRecordsScreen.ATTACH_ENTITY) == ("org", "establishment_records", "hr.establishment_records")
    actions = set(reg.find_target("org", "establishment_records").action_codes())
    assert actions >= {"view", "create", "edit", "save", "delete", "print", "export", "attach"}


# ---- الخدمة --------------------------------------------------------------------------------------------
def test_create_trims_and_audits(env):
    db = env["db"]
    service = EstablishmentRecordService(db)
    a = service.create(rec_a(name="  شهادة   سجل تجارية "))
    row = service.get(a)
    assert (row["name"], row["start_date"], row["end_date"], row["row_version"]) == (
        "شهادة سجل تجارية", D(2018, 8, 5), D(2027, 8, 5), 1)
    audit = db.fetch_all("SELECT action, record_label FROM sec.audit_log WHERE entity = 'hr.establishment_records'")
    assert [x["action"] for x in audit] == ["create"] and "شهادة سجل تجارية" in audit[0]["record_label"]
    assert service.create(rec_b(start_date=None))                     # البداية اختيارية


def test_name_required_unique_ignoring_case_and_spaces(env):
    db = env["db"]
    service = EstablishmentRecordService(db)
    a = service.create(rec_a(name="License AB"))
    with pytest.raises(BusinessError, match="اسم السجلّ «License AB» مسجَّل من قبل"):
        service.create(rec_b(name="  license ab "))
    b = service.create(rec_b())
    with pytest.raises(BusinessError, match="مسجَّل من قبل"):
        service.update(b, rec_b(name="LICENSE ab"), expected_version=1)
    service.update(a, rec_a(name="License AB", end_date=D(2030, 1, 1)), expected_version=1)     # اسمه هو اسمه
    assert service.get(a)["end_date"] == D(2030, 1, 1)
    with pytest.raises(psycopg.errors.UniqueViolation):                                          # الفهرس يحميها
        db.execute("INSERT INTO hr.establishment_records (name) VALUES (' license ab')")


@pytest.mark.parametrize("bad, message", [
    ({"name": " "}, "اسم السجلّ مطلوب"), ({"name": None}, "اسم السجلّ مطلوب"),
    ({"name": "س" * 101}, "اسم السجلّ أطول من المسموح"),
    ({"end_date": None}, "تاريخ النهاية مطلوب"),
    ({"end_date": D(2018, 8, 4)}, "تاريخ النهاية قبل تاريخ البداية"),
    ({"start_date": "غير تاريخ"}, "تاريخ البداية غير صحيح"), ({"end_date": "x"}, "تاريخ النهاية غير صحيح"),
])
def test_validation(env, bad, message):
    with pytest.raises(BusinessError, match=message):
        EstablishmentRecordService(env["db"]).create({**rec_a(), **bad})


def test_update_concurrency_and_delete_with_attachments(env):
    db = env["db"]
    service = EstablishmentRecordService(db)
    a = service.create(rec_a())
    service.update(a, rec_a(start_date=None), expected_version=1)
    row = service.get(a)
    assert (row["start_date"], row["row_version"]) == (None, 2)
    with pytest.raises(ConcurrentEditError):
        service.update(a, rec_a(), expected_version=1)
    AttachmentService("hr.establishment_records", db=db).add_data(a, [("سجل.png", png_bytes())])
    service.delete(a, expected_version=2)
    assert service.get(a) is None
    assert db.fetch_value("SELECT count(*) FROM core.attachments WHERE entity = 'hr.establishment_records'") == 0
    assert db.fetch_value("SELECT count(*) FROM sec.audit_log WHERE entity = 'hr.establishment_records' "
                          "AND action = 'delete'") == 1
    with pytest.raises(BusinessError, match="غير موجود"):
        service.delete(a)


def test_listing_filters_paging_and_totals(env):
    service = EstablishmentRecordService(env["db"])
    a, b, c = seed3(service)
    assert [r["id"] for r in service.listing(today=TODAY)] == [a, b, c] and service.count(today=TODAY) == 3
    assert [r["id"] for r in service.listing("مويلح", today=TODAY)] == [b]
    assert service.listing("%", today=TODAY) == [] and service.listing("_", today=TODAY) == []
    assert [r["id"] for r in service.listing(status=STATUS_SOON, today=TODAY)] == [b]       # باقٍ 60 يومًا بالضبط
    assert [r["id"] for r in service.listing(status=STATUS_EXPIRED, today=TODAY)] == [c]
    assert service.count(status=STATUS_EXPIRED, today=TODAY) == 1
    assert [r["id"] for r in service.listing(today=D(2027, 1, 1), status=STATUS_SOON)] == [b]
    assert [r["id"] for r in service.listing(offset=1, limit=1, today=TODAY)] == [b]
    t = service.totals(service.get(b), TODAY)
    assert (t.records, t.expired, t.soon) == (3, 1, 1)
    assert t.expired_text == "تصريح قديم" and "مصيدة الشحوم" in t.soon_text
    assert (t.selected_left, t.selected_end, t.selected_name) == (60, D(2027, 2, 10), rec_b()["name"])
    assert service.totals(None, TODAY).selected_left is None
    ordered = service.print_rows(today=TODAY)
    assert [r["id"] for r in ordered] == [c, b, a]                                          # الأقرب انتهاءً أوّلًا
    for i in range(310):
        service.create(rec_a(name=f"سجلّ {i}"))
    assert len(service.listing(today=TODAY)) == 300 and service.count(today=TODAY) == 313
    assert len(service.listing(offset=300, today=TODAY)) == 13


def test_permissions_view_only(env):
    db = env["db"]
    EstablishmentRecordService(db).create(rec_a())
    login_with(db, ["org.establishment_records.view"])
    service = EstablishmentRecordService(db)
    assert service.count(today=TODAY) == 1
    with pytest.raises(PermissionDenied):
        service.create(rec_b())
    with pytest.raises(PermissionDenied):
        service.export_rows()
    with pytest.raises(PermissionDenied):
        service.print_rows()
    screen = screen_for(service)
    assert not screen.new_button.isEnabled() and not screen.delete_button.isEnabled()
    assert not screen.export_button.isEnabled() and not screen.list_print_button.isEnabled()
    assert screen.lookup_button.isEnabled() and not screen.attach_button.isEnabled()
    screen.close()


# ---- الشاشة --------------------------------------------------------------------------------------------
def test_screen_opens_on_first_cards_and_status(env):
    service = EstablishmentRecordService(env["db"])
    a, b, c = seed3(service)
    screen = screen_for(service)
    assert screen.current_id == a and len(screen.table.rows) == 3 and screen.position_label.text() == "1 من 3"
    assert (screen.record_no.text(), screen.name.text()) == (str(a), "شهادة سجل تجارية")
    assert screen.card_records.value.text() == "3" and screen.card_expired.value.text() == "1"
    assert screen.card_soon.value.text() == "1" and screen.card_expired.sub.text() == "تصريح قديم"
    assert screen.card_selected.value.text() == "236 يومًا"
    assert [c.text() for c in screen.chips.values()] == ["الكلّ 3", "تنتهي قريبًا 1", "منتهية 1"]
    assert screen.status_label.text() == "✔ سارية" and screen.left_label.text() == "236"
    screen.go_next()                                                              # باقٍ 60 يومًا
    assert screen.current_id == b and screen.status_label.text() == "⏳ باقٍ 60 يومًا"
    assert screen.left_label.text() == "60" and screen.card_selected.value.text() == "60 يومًا"
    screen.go_last()
    assert screen.current_id == c and screen.status_label.text() == "✖ منتهية منذ 11 يومًا"
    assert screen.left_label.text() == "-11" and screen.card_selected.value.text() == "منتهٍ منذ 11 يومًا"
    assert not screen.next_button.isEnabled() and screen.prev_button.isEnabled()
    assert screen.table.item(2, 4).text() == "منتهٍ منذ 11 يومًا" and screen.table.item(1, 4).text() == "60 يومًا"
    screen.close()


def test_screen_filters_search_status_and_more(env):
    service = EstablishmentRecordService(env["db"])
    a, b, c = seed3(service)
    screen = screen_for(service)
    screen.search.setText("مصيدة")
    assert [r["id"] for r in screen.table.rows] == [b] and screen.current_id == b
    assert screen.count_label.text() == "المعروض 1 من 1"
    screen.search.setText("")
    screen.chips[STATUS_SOON].click()
    assert [r["id"] for r in screen.table.rows] == [b] and screen.status_filter == STATUS_SOON
    screen.chips[STATUS_EXPIRED].click()
    assert [r["id"] for r in screen.table.rows] == [c]
    screen.chips[None].click()
    assert len(screen.table.rows) == 3
    for i in range(310):
        service.create(rec_a(name=f"سجلّ {i}"))
    screen.refresh_screen()
    assert len(screen.table.rows) == 300 and screen.count_label.text() == "المعروض 300 من 313"
    screen.show_more()
    assert len(screen.table.rows) == 313 and not screen.more_button.isEnabled()
    screen.close()


def test_screen_new_save_edit_and_live_status(env):
    service = EstablishmentRecordService(env["db"])
    seed3(service)
    screen = screen_for(service)
    screen.new_record()
    assert screen.mode == "new" and screen.record_no.text() == "" and screen.status_label.text() == "—"
    screen.name.setText("شهادة سجل تجارية")                                       # مكرَّر
    screen.end_date.set_value(D(2027, 1, 1))
    screen.save()
    assert env["shown"][-1].startswith("ERR") and "مسجَّل من قبل" in env["shown"][-1] and screen.mode == "new"
    screen.name.setText("شهادة جديدة")
    screen.start_date.set_value(D(2026, 1, 1))
    screen.end_date.set_value(D(2025, 12, 31))                                   # نهاية قبل بداية ← تنبيه
    assert not screen.warning.isHidden() and "تاريخ النهاية قبل تاريخ البداية" in screen.warning.text()
    screen.end_date.set_value(TODAY + dt.timedelta(days=30))                     # قريبة
    assert screen.warning.isHidden() and screen.status_label.text() == "⏳ باقٍ 30 يومًا"
    assert screen.card_selected.value.text() == "30 يومًا"                       # البطاقة ④ تتبع ما يُكتب
    screen.save()
    assert env["shown"][-1] == "saved" and screen.mode == "view"
    row = service.get(screen.current_id)
    assert (row["name"], row["start_date"], row["end_date"]) == ("شهادة جديدة", D(2026, 1, 1), TODAY + dt.timedelta(days=30))
    assert len(screen.table.rows) == 4 and screen.card_records.value.text() == "4"
    screen.edit_record()
    screen.name.setText("شهادة جديدة معدّلة")
    screen.save()
    assert service.get(screen.current_id)["name"] == "شهادة جديدة معدّلة" and service.get(screen.current_id)["row_version"] == 2
    screen.close()


def test_screen_export_print_lookup_delete(env):
    service = EstablishmentRecordService(env["db"])
    a, b, c = seed3(service)
    screen = screen_for(service)
    path = env["tmp"] / "سجلات.xlsx"
    assert screen.export_to(path) and path.exists()
    from openpyxl import load_workbook

    sheet = load_workbook(path).active
    head = [x.value for x in sheet[1]]
    assert head == ["الرقم", "اسم السجلّ", "تاريخ البداية", "تاريخ النهاية", "الأيام المتبقّية", "الحالة"]
    assert sheet.max_row == 4 and sheet.cell(2, 5).value == 236 and sheet.cell(4, 5).value == -11
    assert sheet.cell(2, 4).value == "05/08/2027" and sheet.cell(4, 6).value == "منتهية منذ 11 يومًا"
    page = screen.list_html()                                                    # «كشف سجلات المنشأة»
    assert "كشف سجلات المنشأة" in page and "عدد السجلات" in page and "حتى 12/12/2026" in page
    assert page.index("تصريح قديم") < page.index("مصيدة الشحوم") < page.index("شهادة سجل تجارية")   # الأقرب أوّلًا
    assert "-11" in page and "st-soon" in page and "st-expired" in page and "class=co src='data:image/png;base64," in page
    screen.chips[STATUS_EXPIRED].click()
    from tests.test_vehicles_screen import _choices

    only = screen.list_html(_choices(screen.list_choices(), hide=("summary",)))
    assert "تصريح قديم" in only and "مصيدة الشحوم" not in only and "المنتهية فقط" in only and "عدد السجلات" not in only
    screen.chips[None].click()
    dialog = screen.make_lookup_dialog()
    assert dialog.total == 3
    dialog.close()
    AttachmentService("hr.establishment_records", db=env["db"]).add_data(a, [("سجل.png", png_bytes())])
    screen.go_first()
    screen.delete()
    assert service.get(a) is None and screen.current_id == b
    assert "مرفقات" in env["asked"][-1] and "ستُحذف" in env["asked"][-1]
    screen.close()


# ---- النقل من الأكسس --------------------------------------------------------------------------------------
def records_source(rows: list[dict]) -> MemorySource:
    cols = ["id"] + [f.access for f in ESTABLISHMENT_RECORDS_MAP.fields]
    return MemorySource({"TbSeglat2": (cols, [tuple(r.get(c) for c in cols) for r in rows])})


def access_row(rid: int, name: str | None, **extra) -> dict:
    row = {"id": rid, "NameBand": name, "DateFrist": dt.datetime(2018, 8, 5), "DateFinish": dt.datetime(2027, 8, 5)}
    row.update(extra)
    return row


def test_import_reconciles_keeps_ids_and_flags_name_problems(env, tmp_path):
    db = env["db"]
    rows = [access_row(7, "الرخصة التجارية / الصجعة"), access_row(8, "شهادة سجل تجارية ", DateFrist=None),
            access_row(15, "شهادة سجل تجارية"),                                     # اسم مكرَّر (حتى مع المسافة)
            access_row(20, None)]                                                  # بلا اسم
    result = run_import(db, records_source(rows), (ESTABLISHMENT_RECORDS_MAP,), report_dir=tmp_path)
    table = result.tables[0]
    assert result.committed and table.ok and table.access_count == 4 and table.inserted == 4
    assert len(table.anomalies) == 2
    service = EstablishmentRecordService(db)
    one = service.get(7)
    assert (one["name"], one["start_date"], one["end_date"]) == ("الرخصة التجارية / الصجعة", D(2018, 8, 5), D(2027, 8, 5))
    assert service.get(8)["start_date"] is None and service.get(8)["name"] == "شهادة سجل تجارية"
    assert service.get(15)["name"] == "شهادة سجل تجارية (15)" and service.get(20)["name"] == "بدون اسم 20"
    report = result.report_path.read_text(encoding="utf-8")
    assert "سجلات المنشأة" in report
    assert db.fetch_value("INSERT INTO hr.establishment_records (name) VALUES ('جديد') RETURNING id") == 21   # التسلسل بعد المنقول
    again = run_import(db, records_source(rows), (ESTABLISHMENT_RECORDS_MAP,))
    assert again.committed and again.tables[0].unchanged == 4
