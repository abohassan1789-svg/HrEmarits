"""الواجهة الرئيسية: تُبنى النافذة، وكلّ بند في القائمة موجود، والقائمة حسب الصلاحيات، وتُفتح الشاشات
المسجَّلة فعلًا، والباقي «قيد الإنشاء»، والإغلاق من «تسجيل الخروج» فقط (مع تسجيل وقت الخروج)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

from PySide6.QtWidgets import QWidget

from app import APP_NAME
from app.security.session import SESSION
from app.services import permission_registry as reg
from app.services.navigation_service import menu_tree
from app.ui import main_window as mw

# توزيع الأقسام (الخطة، القسم 5) — أسماء أزرار Main في الأكسس HR03.
EXPECTED_MENU = {
    "الموظفون": ["ملف الموظفين"],
    "الحركات": ["الغيابات", "الإضافي", "المكافآت", "الخصومات", "السلف", "الأجازات"],
    "الرواتب": ["إيصال الراتب + كشف حساب موظف"],
    "المنشأة": ["السيارات", "سجلات المنشأة", "عقود الشركة"],
    "التقارير": ["تقرير الغيابات", "تقرير الوقت الإضافي", "تقرير الخصومات", "تقرير المكافآت", "تقرير السلف",
                 "تقرير الأجازات", "تقرير الرواتب", "حاسبة الأجازات بالشهر", "حاسبة الأجازات بالأيام",
                 "تقرير بيانات الموظف",
                 "انتهاء الهوية", "انتهاء الإقامة", "انتهاء جواز السفر", "انتهاء بطاقة العمل",
                 "انتهاء التأمين الصحي", "انتهاء البطاقة الصحية", "انتهاء عقود الموظفين",
                 "انتهاء ترخيص السيارات", "انتهاء تأمين السيارات", "انتهاء تصريح إعلان المركبة",
                 "انتهاء تصريح نقل مواد غذائية", "انتهاء رخصة القيادة", "إشعارات المنشأة",
                 "إشعارات عقود الشركة"],
    "لوحة المؤشرات": ["النظرة العامة", "الموظفون", "الإشعارات", "الحركات", "الرواتب"],
    "الإعدادات": ["الأقسام", "المهن", "أنواع التعيين", "الجنسيات", "حالات الموظف", "أنواع الأجازات"],
    "النظام والصلاحيات": ["المستخدمون", "مجموعات الصلاحيات", "صلاحيات المستخدم", "سجلّ الدخول",
                          "سجلّ التعديلات", "النسخ الاحتياطي"],
}


# ما يظهر فعلًا في القائمة المنبثقة: «تقارير الإشعارات» زرّ واحد بدل الأربعة عشر (المرحلة 6)
POPUP_MENU = {**EXPECTED_MENU, "التقارير": [*EXPECTED_MENU["التقارير"][:10], "تقارير الإشعارات"]}


def menu_keys(section) -> list[str]:  # noqa: ANN001
    """مفاتيح أزرار القسم في القائمة: أهدافه الظاهرة ثم زرّ المجموعة الواحد (``entry``) بترتيب المجموعات."""
    keys: list[str] = []
    for group in section.groups:
        keys += [t.code for t in group.targets if t.menu]
        if group.entry is not None:
            keys.append(group.entry[0])
    return keys


USER = {"id": 7, "username": "manager", "full_name": "مدير النظام", "job_title": "المدير",
        "is_admin": True, "full_access": True}


class FakeAuth:
    """بديل AuthService: لا قاعدة بيانات."""

    def __init__(self):
        self.logged_out = 0

    def current_user_photo(self):
        return None

    def logout(self):
        self.logged_out += 1
        SESSION.clear()


@pytest.fixture
def window(qapp, monkeypatch):
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(mw, "_info", lambda _parent, title, text, *_a: messages.append((title, text)))
    SESSION.start(USER, set())
    win = mw.MainWindow(auth_service=FakeAuth(), factories={})
    win.resize(1366, 768)
    win.show()
    qapp.processEvents()
    win.messages = messages
    yield win
    win._quitting = True
    win.close()
    SESSION.clear()


def test_registry_matches_the_approved_distribution():
    actual = {s.title: [t.name_ar for t in s.targets()] for s in reg.SECTIONS}
    assert actual == EXPECTED_MENU
    assert list(actual) == list(EXPECTED_MENU)                       # بترتيب الشريط نفسه
    assert [s.title for s in reg.SECTIONS if s.bottom] == ["النظام والصلاحيات"]
    codes = [t.code for s in reg.SECTIONS for t in s.targets()]
    assert len(codes) == len(set(codes))                             # مفاتيح الشاشات دون تكرار


def test_menu_tree_hides_what_the_user_cannot_view():
    tree = menu_tree(lambda code: not code.startswith("pay.") and code != "org.company_contracts.view")
    by_title = {sec["title"]: sec for sec in tree}
    assert "الرواتب" not in by_title                                  # قسم ممنوع كلّه ← لا يظهر
    org_items = [i["title"] for g in by_title["المنشأة"]["groups"] for i in g["items"]]
    assert org_items == ["السيارات", "سجلات المنشأة"]


def test_window_builds_with_itec_layout(window):
    assert window.layoutDirection() == Qt.RightToLeft
    assert window._rail.width() == mw.RAIL_WIDTH == 220
    assert window.top_bar.height() == mw.TOP_BAR_HEIGHT == 66
    assert window._rail.geometry().right() == window.centralWidget().width() - 1   # الشريط على اليمين
    assert not window.windowFlags() & Qt.WindowCloseButtonHint       # لا يوجد ✕
    assert window.active_rail() == mw.HOME
    assert window.page_title.text() == mw.HOME_TITLE
    assert window.user_header.name.text() == USER["full_name"]          # المستخدم الفعلي
    assert window.user_header.job.text() == USER["job_title"]
    assert window.user_header.time.text() and window.user_header.date.text()
    assert window.home_page.logo_view.isVisible()
    # الشعار المختار (النموذج 9، 2026-12-02): ملف حقيقيّ بكثافة ×3 — للواجهة الرئيسية فقط، لا أيقونة نافذة.
    from app.ui.common import home_page as hp

    assert hp.COMPANY_LOGO.exists() and not window.home_page.logo_view.is_placeholder
    assert window.home_page.logo_view._natural_size().width() == 500
    assert window.findChild(type(window.page_title), "railBrand").text() == APP_NAME
    # شعار المنشأة أعلى الشريط الأخضر فوق اسم البرنامج (اختيار المستخدم 2026-12-11: المكان 2)
    assert mw.COMPANY_LOGO.exists() and window.company_logo is not None
    logo = window.company_logo.findChild(type(window.page_title), "railLogo")
    assert not logo.pixmap().isNull() and logo.pixmap().deviceIndependentSize().height() == mw.COMPANY_LOGO_HEIGHT
    brand = window.findChild(type(window.page_title), "railBrand")
    assert window.company_logo.geometry().bottom() < brand.geometry().top()


def test_rail_has_home_every_section_and_logout(window):
    rail = [window._rail_buttons[rid].accessibleName() for rid in window._rail_buttons]
    assert rail == ["الرئيسية", *EXPECTED_MENU]
    assert window.logout_button.accessibleName() == mw.LOGOUT_TEXT
    # «النظام والصلاحيات» تحت باقي الأقسام، و«تسجيل الخروج» آخر ما في الشريط.
    def top(widget):
        return widget.mapTo(window, widget.rect().topLeft()).y()

    tops = [top(window._rail_buttons[s.id]) for s in reg.SECTIONS]
    assert tops == sorted(tops)
    assert top(window.logout_button) > tops[-1]


def test_every_menu_item_is_in_its_popup(window, qapp):
    for section in reg.SECTIONS:
        window.show_popup(section.id)
        qapp.processEvents()
        assert window.popup_open()
        assert window._popup.width() == mw.POPUP_WIDTH == 340
        assert window._popup.geometry().right() < window._rail.geometry().left()   # بجانب الشريط من اليسار
        assert section.title in window._popup_title.text()
        shown = [b.text().split(maxsplit=1)[1] for b in window._popup_buttons.values()]
        assert shown == POPUP_MENU[section.title]
        assert list(window._popup_buttons) == menu_keys(section)
    window.close_popup()
    assert not window.popup_open()


def test_screen_without_factory_says_under_construction(window, qapp):
    built = {"notifications"}                    # «تقارير الإشعارات» مبنيّة (المرحلة 6) فتفتح شاشتها لا «قيد الإنشاء»
    total = 0
    for section in reg.SECTIONS:
        names = dict(zip(menu_keys(section), POPUP_MENU[section.title]))
        for key, name in names.items():
            if key in built:
                continue
            window.show_popup(section.id)
            window._popup_buttons[key].click()
            qapp.processEvents()
            assert window.messages[-1] == (name, mw.UNDER_CONSTRUCTION)
            assert not window.popup_open()
            total += 1
    assert len(window.messages) == total == sum(len(v) for v in POPUP_MENU.values()) - 1
    assert window.active_rail() == mw.HOME                           # لم تُفتح أيّ شاشة


def test_report_buttons_are_separate_report_targets(window, qapp):
    """قسم التقارير: كلّ تقرير زرّ مستقلّ بصلاحيات التقارير (عرض · معاينة · طباعة · تصدير) — 10 تقارير + 14 إشعارًا؛
    وما بُني منها (المرحلة 6: تقارير الحركات الستّ) له شاشته، والباقي «قيد الإنشاء»."""
    from app.ui.screen_registry import SCREEN_FACTORIES

    reports = reg.section("rep").targets()
    assert len(reports) == 24 and all(t.kind == "report" for t in reports)
    assert all(t.action_codes() == ("view", "preview", "print", "export") for t in reports)
    built = {t.code for t in reports} & set(SCREEN_FACTORIES)
    assert built == {"rep_overtime", "rep_absences", "rep_deductions", "rep_bonuses", "rep_advances", "rep_leaves",
                     "rep_salaries", "rep_leave_calc_month", "rep_leave_calc_days",
                     "rep_employee_data"}   # الحركات الستّ + الرواتب + حاسبتا الأجازات + بيانات الموظفين
    window._rail_buttons["rep"].click()
    qapp.processEvents()
    assert list(window._popup_buttons) == [t.code for t in reports[:10]] + ["notifications"]   # الإشعارات زرّ واحد


def test_clicking_a_section_toggles_its_popup(window, qapp):
    button = window._rail_buttons["trx"]
    button.click()
    assert window.popup_open() and window._popup_section == "trx"
    assert button.property("open") is True
    button.click()
    assert not window.popup_open()


def test_window_closes_only_through_logout(window, qapp, monkeypatch):
    window.close()
    qapp.processEvents()
    assert window.isVisible()                                         # الإغلاق العادي ممنوع
    assert window.messages[-1][0] == mw.LOGOUT_TEXT

    monkeypatch.setattr(window, "confirm_logout", lambda: False)
    assert window.request_logout() is False and window.isVisible()
    assert window.auth_service.logged_out == 0
    monkeypatch.setattr(window, "confirm_logout", lambda: True)
    assert window.request_logout() is True
    assert not window.isVisible()
    assert window.auth_service.logged_out == 1                        # سُجِّل وقت الخروج
    assert window.messages[-1] == (mw.LOGOUT_TEXT, mw.LOGOUT_DONE)
    assert not SESSION.is_authenticated


class FakeScreen(QWidget):
    def __init__(self, title="شاشة", mode="view"):
        super().__init__()
        self.setWindowTitle(title)
        self.mode = mode


def test_registered_screen_opens_once_and_is_reused(qapp, monkeypatch):
    monkeypatch.setattr(mw, "_info", lambda *_a: None)
    SESSION.start(USER, set())
    built: list[FakeScreen] = []

    def factory():
        built.append(FakeScreen("المستخدمون"))
        return built[-1]

    win = mw.MainWindow(auth_service=FakeAuth(), factories={"users": factory})
    try:
        first = win.open_screen("users")
        assert first is built[0] and first.isVisible()
        assert win.active_rail() == "sys"
        assert win.open_screen("users") is first and len(built) == 1   # مفتوحة ← يعود إليها
        first.mode = "edit"
        monkeypatch.setattr(win, "confirm_logout", lambda: True)
        messages: list[str] = []
        monkeypatch.setattr(mw, "_info", lambda _p, _t, text, *_a: messages.append(text))
        assert win.request_logout() is False                          # شاشة قيد التعديل ← لا خروج
        assert "المستخدمون" in messages[-1] and win.auth_service.logged_out == 0
        first.mode = "view"
    finally:
        win._quitting = True
        for w in list(win.open_windows.values()):
            w.close()
        win.close()
        SESSION.clear()


def test_menu_follows_session_permissions(qapp, monkeypatch):
    monkeypatch.setattr(mw, "_info", lambda *_a: None)
    SESSION.start({"id": 9, "username": "clerk", "is_admin": False, "full_access": False},
                  {"sys.users.view", "emp.employees.view"})
    win = mw.MainWindow(auth_service=FakeAuth(), factories={})
    try:
        titles = [sec["title"] for sec in win.tree]
        assert titles == ["الموظفون", "النظام والصلاحيات"]            # الأقسام الممنوعة كلّها لا تظهر
        items = [i["title"] for sec in win.tree for g in sec["groups"] for i in g["items"]]
        assert items == ["ملف الموظفين", "المستخدمون"]
        assert win.open_screen("roles") is None                       # لا «عرض» ← لا فتح
    finally:
        win._quitting = True
        win.close()
        SESSION.clear()
