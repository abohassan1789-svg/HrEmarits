"""اختبارات «لوحة المؤشرات» (القرار 38): خمس لوحات بأزرارها وصلاحياتها ``dash.<اللوحة>.view / print``.

* كلّ رقم في اللوحة = رقم التقرير الذي يفتحه بنفس الفلاتر (الحركات ← تقارير الحركات · الرواتب ← مجموع مسيّر كلّ شهر).
* الإشعارات بحالتها اليوم بشرائح منتهية · 15 · 16–30 · 31–60 · سارية · بلا تاريخ؛ والقسم/الجنسية/«النشطون» على وثائق الموظفين فقط.
* كلّ كرت يظهر فقط لمن له «عرض» تقريره · الضغط يفتح اللوحة الجانبية + «فتح التقرير» بنفس الفلاتر · الطباعة A4 بالعرض.
كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.database import db as dbm
from app.database import migrator
from app.repositories.dashboard_repository import UNDEFINED, DashFilters
from app.repositories.movement_report_repository import MovementFilters
from app.repositories.overtime_report_repository import OvertimeFilters
from app.repositories.salary_report_repository import SalaryFilters
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.auth_service import AuthService
from app.services.dashboard_service import (BOARD_TITLES, DashboardService, band_of, default_filters, left_text,
                                            period_range)
from app.services.errors import PermissionDenied
from app.services.movement_report_service import SPECS, MovementReportService
from app.services.navigation_service import find_item, menu_tree
from app.services.overtime_report_service import OvertimeReportService
from app.services.permissions_sync_service import PermissionsSyncService
from app.services.salary_report_service import SalaryReportService, totals_of
from app.ui.common import html_print, messages
from app.ui.common.dash_charts import HBarChart, SegmentBar
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import dashboard_screen as ds
from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin
from tests.test_movement_reports import login_with

TODAY = dt.date(2026, 12, 13)
D = dt.date
DEC = DashFilters(D(2026, 12, 1), D(2026, 12, 31))
BOARDS = ("dash_overview", "dash_employees", "dash_notifications", "dash_movements", "dash_salaries")


@pytest.fixture()
def env(qapp, temp_db, monkeypatch):
    migrator.migrate(temp_db)
    PermissionsSyncService(temp_db).sync()
    seed_admin(temp_db)
    seed(temp_db)
    SESSION.clear()
    assert AuthService(temp_db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    monkeypatch.setattr(dbm, "_default", temp_db)
    shown: list[str] = []
    monkeypatch.setattr(messages, "info", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "warn", lambda _p, _t, text: shown.append(text))
    monkeypatch.setattr(messages, "show_error", lambda _p, _t, exc: shown.append(f"ERR {exc}"))
    yield {"db": temp_db, "shown": shown}
    SESSION.clear()
    monkeypatch.setattr(dbm, "_default", None)


def seed(db) -> None:  # noqa: ANN001
    """4 موظفين (1 و2 نشطان، 3 و4 غير نشطين) + وثائق بتواريخ في كلّ شريحة + سيارة وسجلّ منشأة + حركات نوفمبر وديسمبر."""
    db.execute("INSERT INTO hr.employee_statuses (name) VALUES ('نشط'), ('غير نشط')")
    db.execute("INSERT INTO hr.departments (name) VALUES ('المطبخ - K'), ('الإدارة - M')")
    db.execute("INSERT INTO hr.nationalities (name) VALUES ('الهند'), ('مصر')")
    db.execute("INSERT INTO hr.professions (name) VALUES ('طباخ')")
    db.execute("INSERT INTO hr.employment_types (name) VALUES ('دائم')")
    db.execute("INSERT INTO hr.leave_types (name, is_deducted, is_not_deducted) VALUES ('سنوية', true, false)")
    for (name, dept, nat, status, basic, hire, res, passport, ident, hcard, wcard) in (
            ("حنيف الرحمن", 1, 1, 1, 1000, "2024-06-13", "2026-12-01", "2026-12-20", "2027-01-05", "2027-02-01",
             "2027-06-01"),
            ("أحمد عبد السلام", 2, 2, 1, 3000, "2026-11-14", "2027-01-10", None, None, None, None),
            ("خالد مجمل", 1, 1, 2, 500, "2022-10-21", "2026-12-14", None, None, None, None),
            ("سارة علي", None, None, 2, 0, None, None, None, None, None, None)):
        db.execute("INSERT INTO hr.employees (full_name, department_id, nationality_id, status_id, basic_salary, hire_date, "
                   "profession_id, employment_type_id, residence_expiry_date, passport_expiry_date, id_expiry_date, "
                   "health_card_expiry_date, work_card_expiry_date) VALUES (%s,%s,%s,%s,%s,%s,1,1,%s,%s,%s,%s,%s)",
                   [name, dept, nat, status, basic, hire, res, passport, ident, hcard, wcard])
    db.execute("INSERT INTO hr.vehicles (vehicle_name, plate_no, license_end_date) VALUES ('باص', 'A-1', '2026-12-20')")
    db.execute("INSERT INTO hr.establishment_records (name, start_date, end_date) VALUES ('السجلّ التجاري', '2025-11-01', "
               "'2026-11-01')")
    db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days, day_wage) VALUES "
               "('2026-12-03', 1, 'إضافة للراتب', 2, 50), ('2026-12-04', 1, 'إضافة للرصيد', 3, 50), "
               "('2026-11-04', 2, 'إضافة للرصيد', 1, 50)")
    db.execute("INSERT INTO hr.bonuses (entry_date, employee_id, amount) VALUES ('2026-12-05', 1, 200), "
               "('2026-12-06', 3, 10), ('2026-11-20', 2, 70)")
    db.execute("INSERT INTO hr.absences (entry_date, employee_id, absence_days, daily_wage) VALUES ('2026-12-07', 1, 1, 40)")
    db.execute("INSERT INTO hr.deductions (entry_date, employee_id, amount) VALUES ('2026-12-08', 1, 30), "
               "('2026-12-09', 2, 500)")
    db.execute("INSERT INTO hr.advances (entry_date, employee_id, amount, other_amount) VALUES ('2026-12-10', 1, 100, 20)")
    db.execute("INSERT INTO hr.leaves (entry_date, employee_id, leave_type_id, start_date, end_date, daily_wage, salary_advance, "
               "no_salary_advance) VALUES ('2026-12-11', 1, 1, '2026-12-05', '2026-12-06', 50, true, false), "
               "('2026-12-11', 2, 1, '2026-12-15', '2026-12-17', 50, false, true)")


def svc(db, **kw) -> DashboardService:  # noqa: ANN001
    return DashboardService(db, today=TODAY, **kw)


class Opener:
    """بديل الواجهة الرئيسية: يبني شاشة التقرير من سجلّ الشاشات ويحفظها."""

    def __init__(self) -> None:
        self.opened: list[tuple[str, object]] = []

    def __call__(self, key: str):  # noqa: ANN204
        screen = SCREEN_FACTORIES[key]()
        self.opened.append((key, screen))
        return screen

    def close(self) -> None:
        for _k, screen in self.opened:
            screen.close()


def board(key: str, opener=None):  # noqa: ANN001, ANN201
    screen = ds.BOARDS[key](today=TODAY, opener=opener or Opener())
    screen.resize(1366, 900)
    screen.show()
    return screen


# ---- القائمة والصلاحيات -------------------------------------------------------------------------------------
def test_section_has_five_boards_each_with_view_and_print():
    section = reg.section("dash")
    assert section.title == "لوحة المؤشرات"
    assert [t.code for t in section.targets()] == list(BOARDS)
    assert [t.name_ar for t in section.targets()] == ["النظرة العامة", "الموظفون", "الإشعارات", "الحركات", "الرواتب"]
    assert all(t.action_codes() == ("view", "print") and t.menu for t in section.targets())
    assert all(key in SCREEN_FACTORIES for key in BOARDS)
    codes = {r["permission_code"] for r in reg.build_permission_rows()}
    assert {f"dash.{b}.{a}" for b in BOARDS for a in ("view", "print")} <= codes
    for key in BOARDS:
        assert find_item(menu_tree(), key)["module"] == "dash"
        assert find_item(menu_tree(lambda code, k=key: code != f"dash.{k}.view"), key) is None


def test_period_helpers_and_chart_months(env):
    assert period_range("current", TODAY) == (D(2026, 12, 1), D(2026, 12, 31))
    assert period_range("previous", D(2026, 1, 5)) == (D(2025, 12, 1), D(2025, 12, 31))
    assert period_range("year", TODAY) == (D(2026, 1, 1), D(2026, 12, 31))
    assert period_range("all", TODAY) == (None, None)
    assert default_filters(TODAY) == DEC
    s = svc(env["db"])
    # شهر واحد ← الرسم يعرض آخر 12 شهرًا للاتجاه ويقول ذلك
    chart = s.chart(DEC)
    assert chart.trend and len(chart.months) == 12 and chart.months[-1] == D(2026, 12, 1)
    assert chart.caption == "آخر 12 شهرًا حتى ديسمبر 2026"
    # السنة حتى الشهر الحالي فقط · «كل الفترة» من أوّل شهر فيه حركة
    assert s.period_months(DashFilters(D(2026, 1, 1), D(2026, 12, 31)))[-1] == D(2026, 12, 1)
    assert s.period_months(DashFilters(D(2027, 1, 1), D(2027, 12, 31))) == []
    assert s.period_months(DashFilters()) == [D(2026, 11, 1), D(2026, 12, 1)]
    assert not s.chart(DashFilters()).trend
    assert [band_of(x) for x in (None, -1, 0, 15, 16, 30, 31, 60, 61)] == \
        ["none", "expired", "d15", "d15", "d30", "d30", "d60", "d60", "ok"]
    assert left_text(-3) == "منتهية من 3 يوم" and left_text(5) == "باقي 5 يوم"


# ---- الأرقام = أرقام التقارير --------------------------------------------------------------------------------
def test_notifications_bands_are_as_of_today_and_filters_hit_employee_docs_only(env):
    s = svc(env["db"])
    ntf = s.notifications(DEC)
    assert len(ntf["keys"]) == 14
    assert ntf["totals"] == {"expired": 2, "d15": 2, "d30": 2, "d60": 1, "ok": 1, "none": 12, "total": 20}
    assert ntf["per"]["ntf_residence"]["expired"] == 1 and ntf["per"]["ntf_residence"]["d30"] == 1
    assert ntf["per"]["ntf_vehicle_license"]["d15"] == 1 and ntf["per"]["ntf_establishment"]["expired"] == 1
    # الفترة لا تؤثّر على الإشعارات
    assert s.notifications(DashFilters(D(2020, 1, 1), D(2020, 1, 31)))["totals"] == ntf["totals"]
    # القسم = المطبخ ← وثائق الموظف 1 وحده (3 غير نشط)، والسيارة والمنشأة كما هي
    kitchen = s.notifications(DashFilters(department_id=1))
    assert kitchen["per"]["ntf_residence"] == {"total": 1, "expired": 1, "d15": 0, "d30": 0, "d60": 0, "ok": 0, "none": 0}
    assert kitchen["per"]["ntf_vehicle_license"]["d15"] == 1 and kitchen["per"]["ntf_establishment"]["expired"] == 1
    # بدون «النشطون فقط»: إقامة الموظف 3 (غدًا) تدخل «خلال 15»
    assert s.notifications(DashFilters(active_only=False))["per"]["ntf_residence"]["d15"] == 1
    # أقرب الانتهاءات: المنتهية خلال 30 يومًا والقادمة حتى 60 — بالأقرب تاريخًا
    soon = [(r["key"], r["left"], r["band"]) for r in ntf["soon"]]
    assert soon[0] == ("ntf_residence", -12, "expired")                 # المنشأة منتهية من 42 يومًا ← خارج القائمة
    assert ("ntf_residence", -12, "expired") in soon and ("ntf_passport", 7, "d15") in soon
    assert all(-30 <= left <= 60 for _k, left, _b in soon)
    rows = s.notification_list("ntf_residence", "d30", DEC)
    assert [r["owner"] for r in rows] == ["أحمد عبد السلام"] and rows[0]["left"] == 28


def test_employees_counts_groups_and_hires(env):
    s = svc(env["db"])
    emp = s.employees(DEC)
    assert emp["counts"]["total"] == 2 and emp["counts"]["all"] == 4
    assert (emp["counts"]["active"], emp["counts"]["inactive"], emp["counts"]["no_status"]) == (2, 2, 0)
    assert emp["counts"]["hires"] == 0                                 # لا تعيين في ديسمبر
    assert s.employees(DashFilters(D(2026, 11, 1), D(2026, 11, 30)))["counts"]["hires"] == 1
    assert [(g["label"], g["value"]) for g in emp["nationality"]] == [("الهند", 1), ("مصر", 1)]
    every = s.employees(DashFilters(active_only=False))
    assert ("— غير محدّد", 1) in [(g["label"], g["value"]) for g in every["department"]]
    assert [g["key"] for g in every["department"] if g["label"] == "— غير محدّد"] == [UNDEFINED]
    assert [(h["label"], h["value"]) for h in every["hires"]] == [("2022", 1), ("2024", 1), ("2026", 1)]
    names = [r["employee_name"] for r in s.employee_list(DashFilters(active_only=False), dim="department", key=UNDEFINED)]
    assert names == ["سارة علي"]
    assert [r["employee_name"] for r in s.employee_list(DEC, status="not_active")] == ["خالد مجمل", "سارة علي"]


@pytest.mark.parametrize("active", [True, False])
def test_movement_cards_equal_the_movement_reports(env, active):
    s = svc(env["db"])
    f = DashFilters(D(2026, 11, 1), D(2026, 12, 31), active_only=active)
    mov = s.movements(f, details=True)
    mf = MovementFilters(date_from=f.date_from, date_to=f.date_to, active_only=active)
    for key, target in (("absences", "rep_absences"), ("bonuses", "rep_bonuses"), ("deductions", "rep_deductions"),
                        ("advances", "rep_advances"), ("leaves", "rep_leaves")):
        report = MovementReportService(SPECS[target], env["db"]).totals(mf)
        assert mov["totals"][key]["entries"] == report["entries"]
        main = SPECS[target].sql.main.key
        assert mov["totals"][key]["days" if main == "days" else "amount"] == pytest.approx(report[main])
    ot = OvertimeReportService(env["db"]).totals(OvertimeFilters(date_from=f.date_from, date_to=f.date_to,
                                                                 active_only=active))
    assert mov["totals"]["overtime"]["days"] == ot["days"] and mov["totals"]["overtime"]["entries"] == ot["entries"]
    assert mov["totals"]["overtime"]["extra"] == pytest.approx(100.0)        # «إضافة للراتب» 2 × 50
    assert mov["totals"]["bonuses"]["amount"] == (200 + 70 if active else 280)
    # السلسلة الشهرية (نوفمبر، ديسمبر)
    assert not mov["chart"].trend and mov["chart"].months == [D(2026, 11, 1), D(2026, 12, 1)]
    assert [m["entries"] for m in mov["series"]["bonuses"]] == ([1, 1] if active else [1, 2])
    assert mov["leave_types"][0]["label"] == "سنوية"
    assert mov["top_leaves"][0]["label"] in ("حنيف الرحمن", "أحمد عبد السلام")
    rows = s.movement_list("bonuses", f, month=D(2026, 12, 1))
    assert [float(r["amount"]) for r in rows] == ([200.0] if active else [200.0, 10.0])


def test_salaries_are_the_sum_of_each_month_payroll(env):
    s = svc(env["db"])
    report = SalaryReportService(env["db"])
    dec = totals_of(report.listing(SalaryFilters(month=D(2026, 12, 1))))
    nov = totals_of(report.listing(SalaryFilters(month=D(2026, 11, 1))))
    one = s.salaries(DEC)
    assert one["months"] == [D(2026, 12, 1)] and one["total"]["net_salary"] == pytest.approx(dec["net_salary"])
    assert one["last"]["employees"] == dec["employees"] and one["chart"].trend
    two = s.salaries(DashFilters(D(2026, 11, 1), D(2026, 12, 31)))
    for key in ("earnings_total", "deductions_total", "net_salary"):
        assert two["total"][key] == pytest.approx(dec[key] + nov[key])
    assert sum(p["value"] for p in two["parts"]) == pytest.approx(two["total"]["deductions_total"])
    assert sum(d["value"] for d in two["by_department"]) == pytest.approx(two["total"]["net_salary"])
    kitchen = s.salary_department_rows(DEC, "المطبخ - K")
    assert {r["employee_name"] for r in kitchen} <= {"حنيف الرحمن", "خالد مجمل"}
    # الأساسي من سجلّ الراتب، لا من ملف الموظف (نفس دالة التقرير)
    assert {r["employee_name"]: r["basic_salary"] for r in s.salary_rows(D(2026, 12, 1), DEC)} == \
        {r["employee_name"]: r["basic_salary"] for r in report.listing(SalaryFilters(month=D(2026, 12, 1)))}


# ---- الشاشات ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", BOARDS)
def test_every_board_builds_with_full_access(env, key):
    screen = board(key)
    try:
        assert screen.windowTitle().endswith(BOARD_TITLES[key])
        assert screen.row_widgets and not env["shown"]
        assert screen.chips["current"].isChecked() and screen.active_only.isChecked()
        assert screen.date_from.value() == D(2026, 12, 1) and screen.date_to.value() == D(2026, 12, 31)
        assert screen.print_button.isVisibleTo(screen)
        assert screen.date_from.isVisibleTo(screen) == (key != "dash_notifications")   # الإشعارات بحالتها اليوم
    finally:
        screen.close()


def test_overview_cards_follow_report_permissions(env):
    login_with(env["db"], ["dash.dash_overview.view", "rep.rep_bonuses.view", "rep.ntf_passport.view"])
    screen = board("dash_overview")
    try:
        assert list(screen.cards) == ["move_bonuses"]                      # لا موظفون ولا رواتب ولا باقي الحركات
        assert screen.cards["move_bonuses"].value.text() == "200 د"
        assert list(screen.data["notifications"]["keys"]) == ["ntf_passport"]
        assert not screen.print_button.isVisibleTo(screen)                  # بلا «طباعة» اللوحة
        with pytest.raises(PermissionDenied):
            screen.print_html()
    finally:
        screen.close()


def test_board_without_any_report_permission_says_so(env):
    login_with(env["db"], ["dash.dash_salaries.view", "dash.dash_salaries.print"])
    screen = board("dash_salaries")
    try:
        assert not screen.cards and len(screen.row_widgets) == 1
        assert "صلاحياتك" in screen.row_widgets[0].findChildren(ds.QLabel)[0].text()
        assert screen.print_button.isVisibleTo(screen)
    finally:
        screen.close()


def test_period_chip_and_filters_refresh_the_board(env):
    screen = board("dash_movements")
    try:
        assert screen.cards["move_bonuses"].value.text() == "200 د"
        screen.chips["all"].click()
        assert screen.date_from.value() is None and screen.cards["move_bonuses"].value.text() == "270 د"
        screen.active_only.setChecked(False)
        assert screen.cards["move_bonuses"].value.text() == "280 د"
        screen.department.setCurrentIndex(screen.department.findData(2))
        assert screen.cards["move_bonuses"].value.text() == "70 د"
        assert screen.cards["move_overtime"].value.text() == "1 يوم"          # الإضافي بالأيام
    finally:
        screen.close()


def test_card_opens_drawer_and_open_report_uses_same_filters(env):
    opener = Opener()
    screen = board("dash_movements", opener)
    try:
        screen.active_only.setChecked(False)
        screen.cards["move_bonuses"].clicked.emit()
        assert screen.drawer.isVisible() and len(screen.drawer.rows) == 2
        assert "المكافآت" in screen.drawer.title.text()
        screen.drawer.open_button.click()
        key, report = opener.opened[-1]
        assert key == "rep_bonuses"
        assert report.date_from.value() == D(2026, 12, 1) and report.date_to.value() == D(2026, 12, 31)
        assert report.chips["current"].isChecked() and not report.active_only.isChecked()
        assert report.totals["amount"] == 210
        # عمود شهر في الرسم الصغير ← حركات الشهر، والتقرير بتاريخ ذلك الشهر
        chart = screen.charts["mult_bonuses"]
        chart.grab()
        chart.click_region(len(chart.values) - 2)                          # نوفمبر (الزمن من اليمين)
        assert [float(r["amount"]) for r in screen.drawer.rows] == [70.0]
        screen.drawer.open_button.click()
        assert opener.opened[-1][1].date_from.value() == D(2026, 11, 1)
    finally:
        opener.close()
        screen.close()


def test_notifications_matrix_drawer_and_report(env):
    opener = Opener()
    screen = board("dash_notifications", opener)
    try:
        assert screen.cards["band_expired"].value.text() == "2"
        matrix = screen.charts["matrix"]
        row = next(r for r, k in screen.matrix_keys.items() if k == "ntf_residence")
        matrix.cellClicked.emit(row, 1)                                     # الإقامة × منتهية
        assert [r["owner"] for r in screen.drawer.rows] == ["حنيف الرحمن"]
        assert "منتهية من 12 يوم" in screen.drawer.texts()[0][-1]
        screen.drawer.open_button.click()
        key, report = opener.opened[-1]
        assert key == "notifications" and report.key == "ntf_residence" and report.state == "expired"
        screen.cards["band_d15"].clicked.emit()                             # الشريحة في كلّ الإشعارات
        assert sorted(r["kind"] for r in screen.drawer.rows) == ["ترخيص السيارات", "جواز السفر"]
    finally:
        opener.close()
        screen.close()


def test_salaries_and_employees_drawers_open_their_reports(env):
    opener = Opener()
    screen = board("dash_salaries", opener)
    try:
        line = screen.charts["net_line"]
        line.grab()
        line.click_region(len(line.values) - 1)                             # ديسمبر
        assert "ديسمبر 2026" in screen.drawer.title.text() and screen.drawer.rows
        screen.drawer.open_button.click()
        key, report = opener.opened[-1]
        assert key == "rep_salaries" and report.month_value() == D(2026, 12, 1)
        screen.charts["net_department"].clicked.emit("المطبخ - K")
        screen.drawer.open_button.click()
        assert opener.opened[-1][1].department.currentData() == 1
    finally:
        screen.close()
    emp = board("dash_employees", opener)
    try:
        emp.charts["emp_nationality"].clicked.emit(2)                        # مصر
        assert [r["employee_name"] for r in emp.drawer.rows] == ["أحمد عبد السلام"]
        emp.drawer.open_button.click()
        key, report = opener.opened[-1]
        assert key == "rep_employee_data" and report.combos["nationality"].currentData() == 2
        assert [r["employee_name"] for r in report.rows] == ["أحمد عبد السلام"]
    finally:
        opener.close()
        emp.close()


def test_print_is_navy_landscape_with_one_image_per_row(env, monkeypatch):
    screen = board("dash_overview")
    calls: list[tuple] = []
    monkeypatch.setattr(html_print, "preview_pdf", lambda title, page, landscape=False: calls.append((title, page, landscape)))
    try:
        page = screen.print_html()
        assert "size: A4 landscape" in page and "لوحة المؤشّرات العامّة" in page
        assert page.count("<img class=row") == len(screen.row_widgets) == 2
        assert "الشهر الحالي — 01/12/2026 – 31/12/2026" in page and "النشطون فقط" in page
        screen.output("preview")
        assert calls and calls[0][0] == "لوحة المؤشّرات العامّة" and calls[0][2] is True
    finally:
        screen.close()


def test_charts_have_hover_tips_and_click_keys(qapp):
    bars = HBarChart([{"label": "الهند", "value": 3, "key": 7}, {"label": "مصر", "value": 1, "key": 9}], "#137A38",
                     total=4, tip_unit=" موظف")
    bars.resize(300, bars.height())
    bars.grab()
    assert [tip for _r, tip, _k in bars.regions] == ["الهند: 3 (75%) موظف", "مصر: 1 (25%) موظف"]
    got: list = []
    bars.clicked.connect(got.append)
    bars.click_region(1)
    assert got == [9]
    seg = SegmentBar([{"key": "expired", "label": "منتهية", "value": 2, "color": "#dc3c3d", "symbol": "✖"},
                      {"key": "ok", "label": "سارية", "value": 0, "color": "#0aac23", "symbol": "✔"}])
    seg.resize(200, seg.height())
    seg.grab()
    assert [tip for _r, tip, _k in seg.regions] == ["✖ منتهية: 2 (100%)"]   # الحالة برمز ونصّ لا باللون وحده
