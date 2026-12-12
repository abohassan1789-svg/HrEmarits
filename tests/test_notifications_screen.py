"""اختبارات «تقارير الإشعارات» الأربعة عشر (المرحلة 6 — النموذج 2 + الطباعة بالقالب «ب»، القرار 32).

* الحساب الوحيد في الأكسس (Report3): **الأيام المتبقّية = تاريخ الانتهاء − اليوم**، وحالتها (سارية · باقٍ ≤ 60 يومًا · منتهية ·
  بلا تاريخ) — بأرقام حقيقية من نسخة الأكسس (إقامة موظفين ورخصة سيارة وسجلات).
* الأزرار الأربعة عشر في القائمة = **زرّ واحد** يفتح اللوحة لمن له «عرض» على أيّ تقرير؛ ولكلّ تقرير صلاحياته المستقلّة.
* الخدمة: النشطون فقط افتراضيًّا، الأقرب انتهاءً، «بلا تاريخ» في الآخر، بحث «يحتوي»، فلتر الحالة، وأوّل 300 + «عرض المزيد»؛
  «انتهاء الهوية» برقم الهوية و«انتهاء الإقامة» برقم الإقامة (الأكسس كان يطبع حقلًا فارغًا).
* الشاشة: الأزرار مقفولة لمن لا صلاحية له، والجدول والكروت والأعمدة، والمعاينة والطباعة وPDF وExcel كلٌّ بصلاحيته،
  والطباعة HTML بقالب «ب».

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.database import db as dbm
from app.database import migrator
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.auth_service import AuthService
from app.services.errors import PermissionDenied
from app.services.navigation_service import find_item, menu_tree
from app.services.notification_service import (DEF_BY_KEY, DEFS, STATE_EXPIRED, STATE_NONE, STATE_OK, STATE_SOON,
                                               NotificationService, days_left, decorate)
from app.services.permission_service import PermissionService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.user_service import UserService
from app.ui.common import html_print, messages
from app.ui.common import report_columns as rc
from app.ui.common.notification_columns import columns_for
from app.ui.common.notification_print import NotificationPrint, build_notification_html
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import notifications_screen as ns
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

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
    monkeypatch.setattr(rc, "prefs_path", lambda: tmp_path / "report_columns.json")
    shown: list[str] = []
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "warn", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    yield {"db": temp_db, "shown": shown, "tmp": tmp_path}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def seed(db) -> None:  # noqa: ANN001
    """موظفون (بأقسام وحالات) وسيارات وسجلات من الأكسس: واحد منتهٍ وواحد قريب وواحد سارٍ وواحد بلا تاريخ وواحد غير نشط."""
    db.execute("INSERT INTO hr.employee_statuses (name) VALUES ('نشط'), ('غير نشط')")
    db.execute("INSERT INTO hr.departments (name) VALUES ('الإدارة - M'), ('المطبخ - K')")
    rows = [  # الاسم، القسم، الحالة، رقم الهوية، انتهاء الهوية، رقم الإقامة، انتهاء الإقامة
        ("أنور مصطفى يحيى", 1, 1, "784200751935378", D(2027, 1, 1), "301/2025/2/1", D(2026, 12, 16)),
        ("جاهد الإسلام", 2, 1, "784200015560038", D(2027, 2, 10), "301/2023/2/20718", D(2027, 2, 10)),
        ("صلاح الدين مشتاق", 2, 1, "784200000000001", None, "301/2023/2/98718", D(2027, 4, 10)),
        ("حسن حسين محمد", 1, 1, None, None, None, None),
        ("عبد اللا محمد حسين", 2, 2, "784200000000009", D(2026, 12, 1), "301/9", D(2026, 12, 1)),     # غير نشط ومنتهي
        ("محمد النور ميرغني", 1, None, "784199065332852", D(2026, 12, 15), "3012024215", D(2026, 12, 15)),   # بلا حالة
    ]
    for name, dept, status, idn, idexp, resn, resexp in rows:
        db.execute("INSERT INTO hr.employees (full_name, department_id, status_id, id_number, id_expiry_date, "
                   "residence_no, residence_expiry_date) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                   [name, dept, status, idn, idexp, resn, resexp])
    db.execute("INSERT INTO hr.vehicles (entry_no, vehicle_name, vehicle_type, plate_no, driver_name, license_start_date, "
               "license_end_date, driving_license_end_date) VALUES "
               "(3, 'سي أم سي', 'باص فابريكا', '95952', 'الباص الصينى', %s, %s, NULL), "
               "(7, 'تويوتا', 'ياريس', '73183', 'أحمد عبد السلام', NULL, %s, %s)",
               [D(2021, 11, 30), D(2027, 2, 10), D(2027, 9, 26), D(2025, 8, 23)])
    db.execute("INSERT INTO hr.establishment_records (name, start_date, end_date) VALUES "
               "('الرخصة التجارية', %s, %s), ('تصريح قديم', %s, %s)", [D(2018, 1, 1), D(2027, 8, 5), D(2020, 1, 1), D(2026, 12, 1)])
    db.execute("INSERT INTO hr.company_contracts (name, start_date, end_date) VALUES ('عقد مكافحة الحشرات', %s, %s)",
               [D(2026, 1, 8), D(2027, 1, 7)])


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


def keys(rows) -> list[str]:
    return [r["owner"] for r in rows]


# ---- القائمة والصلاحيات ---------------------------------------------------------------------------------
def test_fourteen_notification_targets_are_one_menu_button():
    group = next(g for g in reg.section("rep").groups if g.title == "تقارير الإشعارات")
    assert len(group.targets) == 14 == len(DEFS) and not any(t.menu for t in group.targets)
    assert group.entry == ("notifications", "تقارير الإشعارات", "🔔")
    assert all(t.action_codes() == ("view", "preview", "print", "export") for t in group.targets)
    assert [d.key for d in DEFS] == [t.code for t in group.targets]
    assert "notifications" in SCREEN_FACTORIES

    tree = menu_tree()
    rep = next(s for s in tree if s["id"] == "rep")
    titles = [i["title"] for g in rep["groups"] for i in g["items"]]
    assert titles.count("تقارير الإشعارات") == 1 and "انتهاء الإقامة" not in titles          # زرّ واحد بدل الأربعة عشر
    item = find_item(tree, "notifications")
    assert item["module"] == "rep" and len(item["view_codes"]) == 14


def test_menu_button_shows_for_anyone_who_can_view_one_report_only():
    only = {"rep.ntf_residence.view"}
    tree = menu_tree(lambda code: code in only)
    item = find_item(tree, "notifications")
    assert item is not None and item["view_codes"] == ["rep.ntf_residence.view"]
    assert find_item(menu_tree(lambda code: code == "rep.rep_absences.view"), "notifications") is None


def test_days_left_and_states_match_access_reports():
    assert days_left(D(2027, 2, 10), TODAY) == 60 and days_left(D(2025, 8, 23), TODAY) == -476
    assert days_left(TODAY, TODAY) == 0 and days_left(None, TODAY) is None
    assert decorate({"id": 1, "end_date": D(2027, 2, 10)}, TODAY)["kind"] == "soon"            # 60 يومًا بالضبط = قريبة
    assert decorate({"id": 1, "end_date": D(2027, 2, 11)}, TODAY)["kind"] == "ok"
    row = decorate({"id": 1, "end_date": D(2025, 8, 23)}, TODAY)
    assert (row["kind"], row["state"], row["left"]) == ("expired", "منتهية منذ 476 يومًا", -476)
    assert decorate({"id": 4, "end_date": None}, TODAY)["kind"] == "none"
    assert decorate({"id": 4, "entry_no": 7, "end_date": None}, TODAY)["code"] == 7


# ---- الخدمة ----------------------------------------------------------------------------------------------
def test_residence_report_active_only_nearest_first_and_no_date_last(env):
    seed(env["db"])
    service = NotificationService(env["db"])
    rows = service.listing("ntf_residence", today=TODAY)
    assert keys(rows) == ["محمد النور ميرغني", "أنور مصطفى يحيى", "جاهد الإسلام", "صلاح الدين مشتاق", "حسن حسين محمد"]
    assert [r["left"] for r in rows] == [3, 4, 60, 119, None]
    assert [r["kind"] for r in rows] == ["soon", "soon", "soon", "ok", "none"]
    assert rows[0]["number"] == "3012024215" and rows[0]["sub"] == "الإدارة - M"                   # رقم الإقامة لا الهوية
    all_rows = service.listing("ntf_residence", active_only=False, today=TODAY)
    assert keys(all_rows)[0] == "عبد اللا محمد حسين" and all_rows[0]["kind"] == "expired" and len(all_rows) == 6
    assert service.listing("ntf_identity", today=TODAY)[0]["number"] == "784199065332852"          # رقم الهوية (784…)


def test_counts_and_state_filters(env):
    seed(env["db"])
    service = NotificationService(env["db"])
    assert service.counts("ntf_residence", today=TODAY) == {"total": 5, "expired": 0, "soon": 3, "ok": 1, "none": 1}
    assert service.counts("ntf_residence", active_only=False, today=TODAY)["expired"] == 1
    assert keys(service.listing("ntf_residence", state=STATE_SOON, today=TODAY)) == [
        "محمد النور ميرغني", "أنور مصطفى يحيى", "جاهد الإسلام"]
    assert keys(service.listing("ntf_residence", state=STATE_OK, today=TODAY)) == ["صلاح الدين مشتاق"]
    assert keys(service.listing("ntf_residence", state=STATE_NONE, today=TODAY)) == ["حسن حسين محمد"]
    assert service.listing("ntf_residence", state=STATE_EXPIRED, today=TODAY) == []
    assert service.count("ntf_residence", state=STATE_SOON, today=TODAY) == 3
    tiles = service.tile_counts(TODAY)
    assert set(tiles) == {d.key for d in DEFS} and tiles["ntf_residence"]["soon"] == 3


def test_search_contains_name_number_and_percent_literal(env):
    seed(env["db"])
    service = NotificationService(env["db"])
    assert keys(service.listing("ntf_residence", search="النور", today=TODAY)) == ["محمد النور ميرغني"]
    assert keys(service.listing("ntf_residence", search="20718", today=TODAY)) == ["جاهد الإسلام"]
    assert keys(service.listing("ntf_residence", search="المطبخ", today=TODAY)) == ["جاهد الإسلام", "صلاح الدين مشتاق"]
    assert service.listing("ntf_residence", search="%", today=TODAY) == []                       # % تُبحث حرفيًّا


def test_pagination_first_page_then_more(env):
    seed(env["db"])
    service = NotificationService(env["db"])
    first = service.listing("ntf_residence", today=TODAY, limit=2)
    more = service.listing("ntf_residence", today=TODAY, offset=2, limit=2)
    assert keys(first + more) == keys(service.listing("ntf_residence", today=TODAY))[:4]
    assert service.count("ntf_residence", today=TODAY) == 5


def test_vehicle_and_band_reports(env):
    seed(env["db"])
    service = NotificationService(env["db"])
    lic = service.listing("ntf_vehicle_license", today=TODAY)
    assert [(r["code"], r["number"], r["left"]) for r in lic] == [(3, "95952", 60), (7, "73183", 288)]
    assert lic[0]["owner"] == "سي أم سي — باص فابريكا" and lic[0]["sub"] == "الباص الصينى"
    drv = service.listing("ntf_driving_license", today=TODAY)
    assert [(r["owner"], r["left"], r["kind"]) for r in drv] == [("أحمد عبد السلام", -476, "expired"), ("الباص الصينى", None, "none")]
    assert drv[0]["sub"] == "تويوتا — ياريس" and drv[0]["number"] == "73183"
    est = service.listing("ntf_establishment", today=TODAY)
    assert [(r["owner"], r["kind"]) for r in est] == [("تصريح قديم", "expired"), ("الرخصة التجارية", "ok")]
    assert service.listing("ntf_company_contracts", today=TODAY)[0]["left"] == 26
    assert service.listing("ntf_employee_contracts", today=TODAY)[0]["number"] is None


def test_every_report_runs_and_orders_by_nearest_end(env):
    seed(env["db"])
    service = NotificationService(env["db"])
    for d in DEFS:
        rows = service.listing(d.key, today=TODAY)
        ends = [r["end_date"] for r in rows]
        dated = [e for e in ends if e is not None]
        assert dated == sorted(dated), d.key
        assert ends == dated + [None] * (len(ends) - len(dated)), d.key                          # بلا تاريخ في الآخر
        assert service.counts(d.key, today=TODAY)["total"] == len(rows)


def test_permissions_are_separate_per_report(env):
    seed(env["db"])
    login_with(env["db"], ["rep.ntf_residence.view", "rep.ntf_residence.print", "rep.ntf_identity.view"])
    service = NotificationService(env["db"])
    assert [d.key for d in service.viewable()] == ["ntf_identity", "ntf_residence"]
    assert service.listing("ntf_residence", today=TODAY)
    with pytest.raises(PermissionDenied):
        service.listing("ntf_passport", today=TODAY)                                             # لا «عرض» عليه
    assert service.full_rows("ntf_residence", "print", today=TODAY)
    with pytest.raises(PermissionDenied):
        service.full_rows("ntf_residence", "preview", today=TODAY)
    with pytest.raises(PermissionDenied):
        service.full_rows("ntf_residence", "export", today=TODAY)
    with pytest.raises(PermissionDenied):
        service.full_rows("ntf_identity", "print", today=TODAY)
    assert set(service.tile_counts(TODAY)) == {"ntf_identity", "ntf_residence"}
    with pytest.raises(ValueError):
        service.full_rows("ntf_residence", "delete", today=TODAY)


# ---- الأعمدة والطباعة --------------------------------------------------------------------------------------
def test_columns_per_report():
    ident = columns_for(DEF_BY_KEY["ntf_identity"])
    assert [c.key for c in ident if c.screen] == ["seq", "code", "owner", "sub", "number", "end_date", "left", "state"]
    assert [c.key for c in ident if not c.screen] == ["start_date", "employee_no", "nationality", "profession"]
    car = columns_for(DEF_BY_KEY["ntf_vehicle_insurance"])
    assert [c.key for c in car if c.print] == ["seq", "code", "owner", "number", "start_date", "end_date", "left", "state"]
    assert next(c.title for c in car if c.key == "number") == "رقم اللوحة"
    assert [c.title for c in columns_for(DEF_BY_KEY["ntf_driving_license"])][2:5] == ["اسم السائق", "السيارة", "رقم اللوحة"]
    org = columns_for(DEF_BY_KEY["ntf_establishment"])
    assert [c.key for c in org if c.screen] == ["seq", "code", "owner", "start_date", "end_date", "left", "state"]
    assert "number" not in [c.key for c in columns_for(DEF_BY_KEY["ntf_employee_contracts"])]


def test_print_html_uses_navy_template_and_status_colors(env):
    seed(env["db"])
    service = NotificationService(env["db"])
    rows = service.listing("ntf_residence", active_only=False, today=TODAY)
    d = DEF_BY_KEY["ntf_residence"]
    cols = [c for c in columns_for(d) if c.print]
    html = build_notification_html(NotificationPrint(d, cols, rows, TODAY, "حتى 12/12/2026", "admin",
                                                     dt.datetime(2026, 12, 12, 10, 15)))
    assert "انتهاء الإقامة" in html and "طُبع بواسطة: admin" in html and "A-H CODE" in html
    assert "st-expired" in html and "st-soon" in html and "st-none" in html
    assert "<span>العدد</span>6" in html and "<span>منتهية</span>1" in html
    assert "3012024215" in html and "منتهية منذ 11 يومًا" in html and "01/12/2026" in html
    empty = build_notification_html(NotificationPrint(d, cols, [], TODAY))
    assert "لا توجد سجلات بهذا الفلتر" in empty


# ---- الشاشة -------------------------------------------------------------------------------------------------
def screen_for(service=None) -> ns.NotificationsScreen:
    return ns.NotificationsScreen(service, today=TODAY)


def test_screen_tiles_table_cards_and_filters(env, qapp):
    seed(env["db"])
    screen = screen_for()
    assert len(screen.tiles) == 14 and not any(t.locked for t in screen.tiles.values())
    assert screen.key == "ntf_identity"                                            # يُفتح على أوّل تقرير مسموح
    assert "منتهية" in screen.tiles["ntf_employee_contracts"].badges.text() or "سليمة" in screen.tiles["ntf_employee_contracts"].badges.text()
    screen.select("ntf_residence")
    assert screen.report_title.text().endswith("انتهاء الإقامة") and screen.tiles["ntf_residence"].selected
    assert [r["owner"] for r in screen.rows][:2] == ["محمد النور ميرغني", "أنور مصطفى يحيى"]
    assert screen.table.rowCount() == 5 and screen.table.horizontalHeaderItem(0).text() == "م"
    texts = [screen.table.item(0, c).text() for c in range(screen.table.columnCount())]
    assert "3" in texts and any("باقٍ 3 يومًا" in t for t in texts)
    assert screen.count_label.text() == "المعروض 5 من 5" and not screen.more_button.isVisible()
    assert screen.chips["soon"].text().endswith("3") and screen.chips["all"].isChecked()
    screen.set_state("soon")
    assert screen.table.rowCount() == 3 and screen.chips["soon"].isChecked() and not screen.chips["all"].isChecked()
    screen.search.setText("الإسلام")
    screen._search_timer.stop()
    screen.refresh()
    assert screen.table.rowCount() == 1
    screen.reset_filters()
    assert screen.table.rowCount() == 5 and screen.search.text() == "" and screen.state == "all"
    screen.active_only.setChecked(False)
    assert screen.table.rowCount() == 6 and screen.rows[0]["kind"] == "expired"
    assert screen.table.item(0, 0).background().color().name().upper() == "#FEF2F2"
    screen.select("ntf_establishment")
    assert not screen.active_only.isVisible() or screen.active_only.isHidden()
    assert screen.table.rowCount() == 2


def test_screen_more_button_and_limit(env, qapp, monkeypatch):
    seed(env["db"])
    monkeypatch.setattr(ns, "FIRST_PAGE", 2)
    monkeypatch.setattr(ns, "MORE_STEP", 2)
    screen = screen_for()
    screen.select("ntf_residence")
    screen.limit = 2
    screen.refresh()
    assert screen.table.rowCount() == 2 and screen.count_label.text() == "المعروض 2 من 5"
    assert not screen.more_button.isHidden()
    screen.show_more()
    assert screen.table.rowCount() == 4
    screen.show_more()
    assert screen.table.rowCount() == 5 and screen.more_button.isHidden()


def test_screen_locks_what_the_user_cannot_view_and_gates_buttons(env, qapp):
    seed(env["db"])
    login_with(env["db"], ["rep.ntf_residence.view", "rep.ntf_residence.print", "rep.ntf_identity.view"])
    screen = screen_for()
    assert {k for k, t in screen.tiles.items() if not t.locked} == {"ntf_identity", "ntf_residence"}
    assert "🔒" in screen.tiles["ntf_passport"].title.text() and "لا صلاحية" in screen.tiles["ntf_passport"].badges.text()
    screen.select("ntf_passport")                                                  # مقفول: لا يُفتح
    assert screen.key == "ntf_identity"
    assert not screen.print_button.isEnabled() and not screen.preview_button.isEnabled()      # لا طباعة على الهوية
    screen.select("ntf_residence")
    assert screen.print_button.isEnabled() and not screen.preview_button.isEnabled()
    assert not screen.pdf_button.isEnabled() and not screen.excel_button.isEnabled()
    screen.output("preview")                                                       # بلا صلاحية: لا شيء يحدث
    assert env["shown"] == []


def test_screen_print_preview_pdf_and_excel(env, qapp, monkeypatch):
    seed(env["db"])
    calls: list[tuple] = []
    monkeypatch.setattr(html_print, "warm_up", lambda: None)
    monkeypatch.setattr(html_print, "preview_pdf", lambda t, p: calls.append(("preview", t, p)))
    monkeypatch.setattr(html_print, "print_dialog", lambda _w, t, p: calls.append(("print", t, p)))
    monkeypatch.setattr(html_print, "save_pdf_dialog", lambda _w, t, p, name=None: calls.append(("pdf", t, p, name)))
    screen = screen_for()
    screen.select("ntf_residence")
    screen.set_state("soon")
    for action in ("preview", "print", "pdf"):
        screen.output(action)
    assert [c[0] for c in calls] == ["preview", "print", "pdf"] and all(c[1] == "انتهاء الإقامة" for c in calls)
    page = calls[0][2]
    assert "محمد النور ميرغني" in page and "صلاح الدين مشتاق" not in page          # بفلتر الحالة (كلّ السطور لا المعروض)
    assert "الحالة: خلال 60 يومًا" in page and "الموظفون النشطون" in page and "عبد اللا" not in page
    assert calls[2][3] == "انتهاء الإقامة.pdf"

    from openpyxl import load_workbook

    path = env["tmp"] / "out.xlsx"
    screen.reset_filters()
    assert screen.export_to(path) and env["shown"][-1] == "صُدِّر 5 سطرًا."
    ws = load_workbook(path).active
    values = [[c.value for c in row] for row in ws.iter_rows(min_row=1)]
    header = next(r for r in values if r and r[0] == "م")
    assert header[:4] == ["م", "الكود", "اسم الموظف", "القسم"]
    body = [r for r in values if r and isinstance(r[0], int)]
    assert len(body) == 5 and body[0][2] == "محمد النور ميرغني" and body[0][header.index("المتبقّي (يوم)")] == 3
    assert any(isinstance(c, dt.date) for c in body[0])                             # تواريخ حقيقية


def test_column_choice_is_saved_per_user_and_report(env, qapp):
    seed(env["db"])
    screen = screen_for()
    screen.select("ntf_residence")
    assert screen.table.columnCount() == 8
    order, shown, printed = screen.prefs.order, set(screen.prefs.screen), set(screen.prefs.print)
    screen.prefs.set(order, shown | {"nationality", "employee_no"}, printed - {"sub"})
    screen.prefs.save()
    again = screen_for()
    again.select("ntf_residence")
    assert again.table.columnCount() == 10 and "sub" not in again.prefs.print
    other = screen_for()
    other.select("ntf_identity")
    assert other.table.columnCount() == 8                                            # لكلّ تقرير اختياره
