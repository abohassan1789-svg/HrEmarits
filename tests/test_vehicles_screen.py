"""اختبارات شاشة «السيارات» (المرحلة 5 — النموذج 1 = تصميم «الغيابات» والأجازات، القرار 29).

* الحساب الوحيد في الأكسس (تقارير الإشعارات الخمسة): **الأيام المتبقّية = تاريخ النهاية − اليوم** لكلّ وثيقة، وحالتها
  (سارية · باقٍ ≤ 60 يومًا · منتهية) — بأرقام حقيقية من نسخة الأكسس (8 سيارات).
* الخدمة: الرقم المقترح واليدوي والفريد، **رقم اللوحة مطلوب ولا يتكرّر** (بصرف النظر عن الأحرف والمسافات)، والتحقّق من
  التواريخ، وسجلّ التعديلات و``row_version``، والحذف مع المرفقات، والصلاحيات.
* القائمة: بحث «يحتوي» (و``%`` تُبحث حرفيًّا) وفلتر النوع والحالة وأوّل 300 + «عرض المزيد»، والبطاقات الأربع.
* الشاشة: النموذج والوثائق بالمتبقّي والحالة، والتنقّل، والتصدير، و«بيانات سيارة» و«كشف السيارات والوثائق» المطبوعان،
  والبحث F1.
* النقل من الأكسس (TbCAR ← hr.vehicles) بالمطابقة، ورقم اللوحة المكرَّر أو الفارغ يُنقل بعلامة ويُذكر في التقرير.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import psycopg
import pytest

from app.data_import.access_source import MemorySource
from app.data_import.table_import import VEHICLES_MAP, run_import
from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.attachment_service import AttachmentService
from app.services.auth_service import AuthService
from app.services.errors import BusinessError, ConcurrentEditError, PermissionDenied
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.services.vehicle_service import (DOCS, STATUS_EXPIRED, STATUS_SOON, VehicleService, days_left, nearest_document,
                                          vehicle_documents, vehicle_state)
from app.ui.common import messages
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import vehicles_screen as vs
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


# سيارات حقيقية من نسخة الأكسس (3 من 8): الأولى سارية كلّها، والثانية ترخيصها باقٍ 60 يومًا، والثالثة رخصة سائقها منتهية.
def car_a(**extra) -> dict:
    data = {"vehicle_name": "تويوتا", "vehicle_type": "باص هايس / أنس", "plate_no": "90338", "category": "1",
            "emirate": "الشارقة", "model_year": "2015", "driver_name": "أنس", "insurance_company": "ادمجی انشورنس",
            "license_start_date": D(2023, 9, 4), "license_end_date": D(2027, 9, 26),
            "insurance_start_date": D(2026, 9, 26), "insurance_end_date": D(2027, 10, 26),
            "ad_permit_start_date": D(2026, 9, 11), "ad_permit_end_date": D(2027, 9, 10),
            "food_permit_start_date": D(2025, 9, 25), "food_permit_end_date": D(2027, 10, 26),
            "driving_license_end_date": D(2029, 9, 4)}
    data.update(extra)
    return data


def car_b(**extra) -> dict:
    base = dict(vehicle_name="سي أم سي", vehicle_type="باص فابريكا", plate_no="95952", driver_name="الباص الصينى",
                model_year="2022", license_start_date=D(2021, 11, 30), license_end_date=D(2027, 2, 10),
                insurance_start_date=D(2026, 2, 11), insurance_end_date=D(2027, 3, 10))
    return car_a(**{**base, **extra})


def car_c(**extra) -> dict:
    base = dict(vehicle_name="تويوتا", vehicle_type="ياريس", plate_no="73183", category="4",
                driver_name="أحمد عبد السلام", ad_permit_start_date=None, ad_permit_end_date=None,
                food_permit_start_date=None, food_permit_end_date=None, driving_license_end_date=D(2025, 8, 23))
    return car_a(**{**base, **extra})


def seed3(service: VehicleService) -> list[int]:
    return [service.create(car_a()), service.create(car_b()), service.create(car_c())]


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


def screen_for(service: VehicleService | None = None) -> vs.VehiclesScreen:
    return vs.VehiclesScreen(service, today=TODAY)


# ---- دوالّ خالصة ---------------------------------------------------------------------------------------
def test_days_left_and_states_match_access_reports():
    assert days_left(D(2027, 2, 10), TODAY) == 60 and days_left(D(2025, 8, 23), TODAY) == -476
    assert days_left(TODAY, TODAY) == 0 and days_left(None, TODAY) is None
    docs = {r["key"]: r for r in vehicle_documents(car_b(), TODAY)}
    assert (docs["license"]["kind"], docs["license"]["text"], docs["license"]["left"]) == ("soon", "باقٍ 60 يومًا", 60)
    assert (docs["insurance"]["kind"], docs["insurance"]["left"]) == ("ok", 88)
    assert docs["driving"]["start"] is None                                       # رخصة القيادة: نهاية فقط كالأكسس
    only_c = {r["key"]: r for r in vehicle_documents(car_c(), TODAY)}
    assert only_c["driving"]["kind"] == "expired" and only_c["driving"]["text"] == "منتهية منذ 476 يومًا"
    assert only_c["ad"]["kind"] == "none" and only_c["ad"]["text"] == "—"
    assert [vehicle_state(c, TODAY) for c in (car_a(), car_b(), car_c())] == ["ok", "soon", "expired"]
    assert vehicle_state(None, TODAY) == "none"
    assert nearest_document(car_a(), TODAY)["key"] == "ad" and nearest_document(car_b(), TODAY)["left"] == 60
    assert nearest_document({}, TODAY) is None
    assert [d.key for d in DOCS] == ["license", "insurance", "ad", "food", "driving"]
    assert "vehicles" in SCREEN_FACTORIES
    assert (vs.VehiclesScreen.MODULE, vs.VehiclesScreen.TARGET, vs.VehiclesScreen.ATTACH_ENTITY) == (
        "org", "vehicles", "hr.vehicles")
    actions = set(reg.find_target("org", "vehicles").action_codes())
    assert actions >= {"view", "create", "edit", "save", "delete", "print", "export", "attach"}


# ---- الخدمة --------------------------------------------------------------------------------------------
def test_create_entry_number_and_audit(env):
    db = env["db"]
    service = VehicleService(db)
    assert service.next_entry_no() == 1
    a = service.create(car_a(vehicle_name="  تويوتا  "))
    row = service.get(a)
    assert (row["entry_no"], row["vehicle_name"], row["plate_no"], row["row_version"]) == (1, "تويوتا", "90338", 1)
    assert (row["near_key"], row["near_date"]) == ("ad", D(2027, 9, 10))             # أقرب انتهاء
    b = service.create(car_b(entry_no="20"))
    assert service.get(b)["entry_no"] == 20 and service.next_entry_no() == 21
    with pytest.raises(BusinessError, match="الرقم 20 مسجَّل"):
        service.create(car_c(entry_no=20))
    with pytest.raises(BusinessError, match="رقمًا صحيحًا"):
        service.create(car_c(entry_no="x"))
    audit = db.fetch_all("SELECT action, record_label FROM sec.audit_log WHERE entity = 'hr.vehicles' ORDER BY id")
    assert [x["action"] for x in audit] == ["create", "create"] and "90338" in audit[0]["record_label"]


def test_plate_required_unique_ignoring_case_and_spaces(env):
    db = env["db"]
    service = VehicleService(db)
    a = service.create(car_a(plate_no="AB 123"))
    with pytest.raises(BusinessError, match="رقم اللوحة «ab 123» مسجَّل من قبل لسيارة «تويوتا باص هايس"):
        service.create(car_b(plate_no=" ab 123 "))
    b = service.create(car_b())
    with pytest.raises(BusinessError, match="مسجَّل من قبل"):
        service.update(b, car_b(plate_no="Ab 123"), expected_version=1)
    service.update(a, car_a(plate_no="AB 123", driver_name="سائق جديد"), expected_version=1)   # لوحته هي لوحته
    assert service.get(a)["driver_name"] == "سائق جديد"
    # الفهرس في القاعدة يحميها حتى لو تجاوز أحدٌ الخدمة
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("INSERT INTO hr.vehicles (vehicle_name, plate_no) VALUES ('x', ' ab 123')")


@pytest.mark.parametrize("bad, message", [
    ({"vehicle_name": " "}, "اسم السيارة مطلوب"), ({"plate_no": None}, "رقم اللوحة مطلوب"),
    ({"license_end_date": D(2023, 1, 1)}, "نهاية الترخيص قبل بدايتها"),
    ({"insurance_end_date": D(2026, 1, 1)}, "نهاية التأمين قبل بدايتها"),
    ({"ad_permit_end_date": D(2026, 1, 1)}, "نهاية تصريح إعلان المركبة قبل بدايتها"),
    ({"food_permit_end_date": D(2025, 1, 1)}, "نهاية تصريح نقل المواد الغذائية قبل بدايتها"),
    ({"vehicle_name": "س" * 51}, "اسم السيارة أطول من المسموح"), ({"plate_no": "1" * 21}, "رقم اللوحة أطول"),
    ({"model_year": "1" * 13}, "سنة الصنع أطول"), ({"driver_name": "س" * 101}, "اسم السائق أطول"),
    ({"license_end_date": "غير تاريخ"}, "غير صحيح"),
])
def test_validation(env, bad, message):
    with pytest.raises(BusinessError, match=message):
        VehicleService(env["db"]).create({**car_a(), **bad})


def test_update_concurrency_and_delete_with_attachments(env):
    db = env["db"]
    service = VehicleService(db)
    a = service.create(car_a())
    service.update(a, car_a(emirate="دبي", food_permit_end_date=None), expected_version=1)
    row = service.get(a)
    assert (row["emirate"], row["food_permit_end_date"], row["row_version"], row["entry_no"]) == ("دبي", None, 2, 1)
    with pytest.raises(ConcurrentEditError):
        service.update(a, car_a(), expected_version=1)
    AttachmentService("hr.vehicles", db=db).add_data(a, [("ملكية.png", png_bytes())])
    service.delete(a, expected_version=2)
    assert service.get(a) is None
    assert db.fetch_value("SELECT count(*) FROM core.attachments WHERE entity = 'hr.vehicles'") == 0
    assert db.fetch_value("SELECT count(*) FROM sec.audit_log WHERE entity = 'hr.vehicles' AND action = 'delete'") == 1
    with pytest.raises(BusinessError, match="غير موجودة"):
        service.delete(a)


def test_listing_filters_paging_and_totals(env):
    service = VehicleService(env["db"])
    a, b, c = seed3(service)
    assert [r["id"] for r in service.listing(today=TODAY)] == [a, b, c] and service.count(today=TODAY) == 3
    assert [r["id"] for r in service.listing("أنس", today=TODAY)] == [a]            # النوع والسائق معًا
    assert [r["id"] for r in service.listing("95952", today=TODAY)] == [b]
    assert [r["id"] for r in service.listing("عبد السلام", today=TODAY)] == [c]
    assert service.listing("%", today=TODAY) == [] and service.listing("_", today=TODAY) == []   # حرفيّان لا أحرف بدل
    assert [r["id"] for r in service.listing(vehicle_type="ياريس", today=TODAY)] == [c]
    assert service.types() == ["باص فابريكا", "باص هايس / أنس", "ياريس"]
    assert [r["id"] for r in service.listing(status=STATUS_SOON, today=TODAY)] == [b]      # باقٍ 60 يومًا بالضبط
    assert [r["id"] for r in service.listing(status=STATUS_EXPIRED, today=TODAY)] == [c]
    assert service.count(status=STATUS_EXPIRED, today=TODAY) == 1
    assert [r["id"] for r in service.listing(today=dt.date(2027, 1, 1), status=STATUS_SOON)] == [b]   # 40 يومًا
    assert [r["id"] for r in service.listing(offset=1, limit=1, today=TODAY)] == [b]
    t = service.totals(service.get(b), TODAY)
    assert (t.vehicles, t.expired_docs, t.soon_docs, t.expired_cars, t.soon_cars) == (3, 1, 1, 1, 1)
    assert "رخصة القيادة" in t.expired_text and "73183" in t.expired_text and "الترخيص سي أم سي" in t.soon_text
    assert (t.nearest_label, t.nearest_date, t.nearest_left) == ("الترخيص", D(2027, 2, 10), 60)
    assert service.totals(None, TODAY).nearest_left is None
    for i in range(310):
        service.create(car_a(plate_no=f"X{i}", vehicle_name=f"سيارة {i}"))
    assert len(service.listing(today=TODAY)) == 300 and service.count(today=TODAY) == 313
    assert len(service.listing(offset=300, today=TODAY)) == 13


def test_permissions_view_only(env):
    db = env["db"]
    VehicleService(db).create(car_a())
    login_with(db, ["org.vehicles.view"])
    service = VehicleService(db)
    assert service.count(today=TODAY) == 1
    with pytest.raises(PermissionDenied):
        service.create(car_b())
    with pytest.raises(PermissionDenied):
        service.export_rows()
    with pytest.raises(PermissionDenied):
        service.print_rows()
    screen = screen_for(service)
    assert not screen.new_button.isEnabled() and not screen.delete_button.isEnabled()
    assert not screen.export_button.isEnabled() and not screen.print_button.isEnabled()
    assert not screen.list_print_button.isEnabled()
    assert screen.lookup_button.isEnabled() and not screen.attach_button.isEnabled()
    screen.close()


# ---- الشاشة --------------------------------------------------------------------------------------------
def test_screen_opens_on_first_cards_and_documents(env):
    service = VehicleService(env["db"])
    a, b, c = seed3(service)
    screen = screen_for(service)
    assert screen.current_id == a and len(screen.table.rows) == 3 and screen.position_label.text() == "1 من 3"
    assert (screen.entry_no.text(), screen.vehicle_name.text(), screen.plate_no.text()) == ("1", "تويوتا", "90338")
    assert screen.card_cars.value.text() == "3" and screen.card_expired.value.text() == "1"
    assert screen.card_soon.value.text() == "1" and "رخصة القيادة" in screen.card_expired.sub.text()
    near = (D(2027, 9, 10) - TODAY).days
    assert screen.card_near.value.text() == f"{near} يومًا"
    assert screen.card_near.sub.text() == "تصريح إعلان المركبة — 10/09/2027"
    assert [c.text() for c in screen.chips.values()] == ["الكلّ 3", "تنتهي قريبًا 1", "منتهية 1"]
    f = screen.doc_fields
    assert f["license"]["status"].text() == "✔ سارية" and f["license"]["left"].text() == str((D(2027, 9, 26) - TODAY).days)
    assert f["driving"]["start"] is None and f["driving"]["end"].value() == D(2029, 9, 4)
    screen.go_next()                                                                 # سي أم سي: الترخيص باقٍ 60 يومًا
    assert screen.current_id == b and f["license"]["status"].text() == "⏳ باقٍ 60 يومًا"
    assert f["license"]["left"].text() == "60" and screen.card_near.value.text() == "60 يومًا"
    screen.go_last()
    assert screen.current_id == c and f["driving"]["status"].text() == "✖ منتهية منذ 476 يومًا"
    assert f["driving"]["left"].text() == "-476" and f["ad"]["status"].text() == "—"
    assert screen.card_near.value.text() == "منتهية منذ 476 يومًا"
    assert not screen.next_button.isEnabled() and screen.prev_button.isEnabled()
    # الصفّ الأحمر/البرتقالي في القائمة (أقرب انتهاء)
    assert screen.table.item(2, 4).text() == "رخصة القيادة · منتهية منذ 476 يومًا"
    assert screen.table.item(1, 4).text() == "الترخيص · 60 يومًا"
    screen.close()


def test_screen_filters_search_type_status_and_more(env):
    service = VehicleService(env["db"])
    a, b, c = seed3(service)
    screen = screen_for(service)
    screen.search.setText("فابريكا")
    assert [r["id"] for r in screen.table.rows] == [b] and screen.current_id == b
    assert screen.count_label.text() == "المعروض 1 من 1"
    screen.search.setText("")
    screen.type_filter.setCurrentIndex(screen.type_filter.findData("ياريس"))
    assert [r["id"] for r in screen.table.rows] == [c]
    screen.type_filter.setCurrentIndex(0)
    screen.chips[STATUS_SOON].click()
    assert [r["id"] for r in screen.table.rows] == [b] and screen.status_filter == STATUS_SOON
    screen.chips[STATUS_EXPIRED].click()
    assert [r["id"] for r in screen.table.rows] == [c]
    screen.chips[None].click()
    assert len(screen.table.rows) == 3
    for i in range(310):
        service.create(car_a(plate_no=f"X{i}", vehicle_name=f"سيارة {i}"))
    screen.refresh_screen()
    assert len(screen.table.rows) == 300 and screen.count_label.text() == "المعروض 300 من 313"
    screen.show_more()
    assert len(screen.table.rows) == 313 and not screen.more_button.isEnabled()
    screen.close()


def test_screen_new_save_edit_and_live_status(env):
    service = VehicleService(env["db"])
    seed3(service)
    screen = screen_for(service)
    screen.new_record()
    assert screen.mode == "new" and screen.entry_no.text() == "4"
    assert screen.doc_fields["license"]["status"].text() == "—"
    screen.vehicle_name.setText("نيسان")
    screen.plate_no.setText("90338")                                                 # مكرَّرة
    screen.save()
    assert env["shown"][-1].startswith("ERR") and "رقم اللوحة «90338» مسجَّل من قبل" in env["shown"][-1]
    assert screen.mode == "new"
    screen.plate_no.setText("11111")
    screen.vehicle_type.setText("صالون")
    f = screen.doc_fields
    f["license"]["start"].set_value(D(2026, 1, 1))
    f["license"]["end"].set_value(D(2025, 12, 31))                                   # نهاية قبل بداية ← تنبيه
    assert not screen.warning.isHidden() and "نهاية الترخيص قبل بدايتها" in screen.warning.text()
    f["license"]["end"].set_value(TODAY + dt.timedelta(days=30))                     # قريبة
    assert screen.warning.isHidden() and f["license"]["status"].text() == "⏳ باقٍ 30 يومًا"
    assert screen.card_near.value.text() == "30 يومًا"                               # البطاقة ④ تتبع ما يُكتب
    f["driving"]["end"].set_value(TODAY - dt.timedelta(days=5))
    assert f["driving"]["status"].text() == "✖ منتهية منذ 5 يومًا"
    screen.save()
    assert env["shown"][-1] == "saved" and screen.mode == "view"
    row = service.get(screen.current_id)
    assert (row["entry_no"], row["vehicle_name"], row["plate_no"], row["license_end_date"]) == (
        4, "نيسان", "11111", TODAY + dt.timedelta(days=30))
    assert len(screen.table.rows) == 4 and screen.card_cars.value.text() == "4"
    screen.edit_record()
    screen.driver_name.setText("سائق جديد")
    screen.save()
    assert service.get(screen.current_id)["driver_name"] == "سائق جديد" and service.get(screen.current_id)["row_version"] == 2
    screen.close()


def test_screen_export_print_lookup_delete(env):
    service = VehicleService(env["db"])
    a, b, c = seed3(service)
    screen = screen_for(service)
    path = env["tmp"] / "سيارات.xlsx"
    assert screen.export_to(path) and path.exists()
    from openpyxl import load_workbook

    sheet = load_workbook(path).active
    head = [x.value for x in sheet[1]]
    assert head[:4] == ["الرقم", "اسم السيارة", "نوع المركبة", "رقم اللوحة"] and sheet.max_row == 4
    assert sheet.cell(4, head.index("المتبقّي: رخصة القيادة") + 1).value == -476
    assert sheet.cell(3, head.index("المتبقّي: الترخيص") + 1).value == 60
    assert sheet.cell(2, head.index("نهاية الترخيص") + 1).value == "26/09/2027"
    # «بيانات سيارة»
    screen.go_last()
    page = screen.vehicle_html()
    assert "بيانات سيارة" in page and "73183" in page and "ياريس" in page and "منتهية منذ 476 يومًا" in page
    assert "الوثائق والتصاريح" in page and "class=co src='data:image/png;base64," in page
    assert "تاريخ بداية الترخيص" not in page                                           # العنوان «تاريخ البداية»
    only_docs = screen.vehicle_html(_choices(screen.card_choices(), hide=("basics",)))
    assert "بيانات السيارة" not in only_docs and "الوثائق والتصاريح" in only_docs
    # «كشف السيارات والوثائق» بفلتر القائمة
    listing = screen.list_html()
    assert "كشف السيارات والوثائق" in listing and all(p in listing for p in ("90338", "95952", "73183"))
    assert "عدد السيارات" in listing and "الباص الصينى" in listing and "حتى 12/12/2026" in listing
    assert "-476" in listing and "st-soon" in listing and "st-expired" in listing
    screen.chips[STATUS_EXPIRED].click()
    expired_only = screen.list_html(_choices(screen.list_choices(), hide=("driver", "summary")))
    assert "73183" in expired_only and "90338" not in expired_only and "المنتهية فقط" in expired_only
    assert "الباص الصينى" not in expired_only and "عدد السيارات" not in expired_only
    screen.chips[None].click()
    dialog = screen.make_lookup_dialog()
    assert dialog.total == 3
    dialog.close()
    AttachmentService("hr.vehicles", db=env["db"]).add_data(a, [("تأمين.png", png_bytes())])
    screen.go_first()
    screen.delete()
    assert service.get(a) is None and screen.current_id == b
    assert "مرفقات" in env["asked"][-1] and "ستُحذف" in env["asked"][-1]
    screen.close()


def _choices(choices, hide: tuple[str, ...]):
    choices.hidden = set(hide)
    return choices


# ---- النقل من الأكسس --------------------------------------------------------------------------------------
def vehicles_source(rows: list[dict]) -> MemorySource:
    cols = ["id"] + [f.access for f in VEHICLES_MAP.fields]
    return MemorySource({"TbCAR": (cols, [tuple(r.get(c) for c in cols) for r in rows])})


def access_row(rid: int, number: int, plate: str | None, **extra) -> dict:
    row = {"id": rid, "number": number, "NameCar": "تويوتا", "Typemark": "باص هايس / أنس", "Numberlouh": plate,
           "feeah": "1", "emara": "الشارقة", "year1": "2015", "Delivery": "أنس ", "Comptaam": "ادمجی انشورنس",
           "datetarkhis": dt.datetime(2023, 9, 4), "datetarkhisFin": dt.datetime(2027, 9, 26),
           "datefirsTaa": dt.datetime(2026, 9, 26), "datetfinTaam": dt.datetime(2027, 10, 26),
           "dateE3lanMarkF": dt.datetime(2026, 9, 11), "dateE3lanMarkFinish": dt.datetime(2027, 9, 10),
           "dateFoodF": None, "dateFoodFInish": None, "dateROKiadaInish": dt.datetime(2029, 9, 4)}
    row.update(extra)
    return row


def test_import_vehicles_reconciles_and_flags_plate_problems(env, tmp_path):
    db = env["db"]
    rows = [access_row(1, 1, "90338"), access_row(2, 2, "89796", dateE3lanMarkF=None, dateE3lanMarkFinish=None),
            access_row(9, 6, "89796 "),                                                # لوحة مكرَّرة (حتى مع المسافة)
            access_row(10, 7, None, Delivery="الباص الصينى", dateROKiadaInish=None)]   # بلا لوحة
    result = run_import(db, vehicles_source(rows), (VEHICLES_MAP,), report_dir=tmp_path)
    table = result.tables[0]
    assert result.committed and table.ok and table.access_count == 4 and table.inserted == 4
    assert len(table.anomalies) == 2 and "مكرَّر" in table.anomalies[0] and "فارغ" in table.anomalies[1]
    service = VehicleService(db)
    one = service.get(1)
    assert (one["vehicle_name"], one["plate_no"], one["driver_name"], one["license_end_date"]) == (
        "تويوتا", "90338", "أنس", D(2027, 9, 26))                                      # المسافة الزائدة تُحذف
    assert service.get(2)["ad_permit_end_date"] is None and service.get(10)["driving_license_end_date"] is None
    assert service.get(9)["plate_no"] == "89796 (9)"
    report = result.report_path.read_text(encoding="utf-8")
    assert "السيارات" in report and "مكرَّر" in report
    assert service.next_entry_no() == 8 and VehicleService(db).count(today=TODAY) == 4
    again = run_import(db, vehicles_source(rows), (VEHICLES_MAP,))
    assert again.committed and again.tables[0].unchanged == 4


def test_import_vehicles_updates_existing_row_by_key(env):
    env["db"].execute("INSERT INTO hr.vehicles (id, entry_no, vehicle_name, plate_no) VALUES (1, 5, 'قديم', 'OLD')")
    result = run_import(env["db"], vehicles_source([access_row(1, 1, "90338")]), (VEHICLES_MAP,))
    assert result.committed and result.tables[0].updated == 1
    assert VehicleService(env["db"]).get(1)["plate_no"] == "90338"
