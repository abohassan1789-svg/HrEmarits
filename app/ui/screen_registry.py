"""ربط مفتاح الشاشة (``target_code`` في ``permission_registry``) بالدالة التي تبنيها — كما في Itec.

كلّ شاشة تُفتح في نافذة مستقلّة مكبَّرة. والشاشة التي ليست لها دالة هنا بعدُ تظهر في القائمة
(إن كانت لك صلاحية عليها) وتعرض رسالة «هذه الشاشة قيد الإنشاء».
حاليًّا: شاشات النظام والصلاحيات والنسخ الاحتياطي وشاشات الإعدادات الستّ و«ملف الموظفين» و«الغيابات»؛ وتُضاف شاشات الموارد البشرية هنا واحدةً بعد أخرى.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QWidget

ScreenFactory = Callable[[], QWidget]


def _users() -> QWidget:
    from app.ui.screens.users_screen import UsersScreen

    return UsersScreen()


def _roles() -> QWidget:
    from app.ui.screens.roles_screen import RolesScreen

    return RolesScreen()


def _user_permissions() -> QWidget:
    from app.ui.screens.user_permissions_screen import UserPermissionsScreen

    return UserPermissionsScreen()


def _login_logs() -> QWidget:
    from app.ui.screens.login_logs_screen import LoginLogsScreen

    return LoginLogsScreen()


def _audit_log() -> QWidget:
    from app.ui.screens.audit_log_screen import AuditLogScreen

    return AuditLogScreen()


def _backup() -> QWidget:
    from app.ui.screens.backup_screen import BackupManagementScreen

    return BackupManagementScreen()


def _employees() -> QWidget:
    from app.ui.screens.employees_screen import EmployeesScreen

    return EmployeesScreen()


def _absences() -> QWidget:
    from app.ui.screens.absences_screen import AbsencesScreen

    return AbsencesScreen()


def _bonuses() -> QWidget:
    from app.ui.screens.bonuses_screen import BonusesScreen

    return BonusesScreen()


def _deductions() -> QWidget:
    from app.ui.screens.deductions_screen import DeductionsScreen

    return DeductionsScreen()


def _advances() -> QWidget:
    from app.ui.screens.advances_screen import AdvancesScreen

    return AdvancesScreen()


def _overtime() -> QWidget:
    from app.ui.screens.overtime_screen import OvertimeScreen

    return OvertimeScreen()


def _leaves() -> QWidget:
    from app.ui.screens.leaves_screen import LeavesScreen

    return LeavesScreen()


def _payslip() -> QWidget:
    from app.ui.screens.payslip_screen import PayslipScreen

    return PayslipScreen()


def _vehicles() -> QWidget:
    from app.ui.screens.vehicles_screen import VehiclesScreen

    return VehiclesScreen()


def _establishment_records() -> QWidget:
    from app.ui.screens.establishment_records_screen import EstablishmentRecordsScreen

    return EstablishmentRecordsScreen()


def _company_contracts() -> QWidget:
    from app.ui.screens.company_contracts_screen import CompanyContractsScreen

    return CompanyContractsScreen()


def _notifications() -> QWidget:
    from app.ui.screens.notifications_screen import NotificationsScreen

    return NotificationsScreen()


def _rep_overtime() -> QWidget:
    from app.ui.screens.overtime_report_screen import OvertimeReportScreen

    return OvertimeReportScreen()


def _rep_salaries() -> QWidget:
    from app.ui.screens.salary_report_screen import SalaryReportScreen

    return SalaryReportScreen()


def _rep_leave_calc_month() -> QWidget:
    from app.ui.screens.leave_calc_screen import LeaveCalcMonthScreen

    return LeaveCalcMonthScreen()


def _rep_leave_calc_days() -> QWidget:
    from app.ui.screens.leave_calc_screen import LeaveCalcDaysScreen

    return LeaveCalcDaysScreen()


def _rep_employee_data() -> QWidget:
    from app.ui.screens.employee_data_screen import EmployeeDataScreen

    return EmployeeDataScreen()


def _movement_report(target: str) -> ScreenFactory:
    """تقارير الحركات الخمسة (المرحلة 6، القرار 34): شاشة عامّة بتصميم «تقرير الوقت الإضافي»، ولكلّ تقرير صنفه وصلاحياته."""

    def factory() -> QWidget:
        from app.ui.screens.movement_report_screen import SCREENS

        return SCREENS[target]()

    return factory


def _dashboard(target: str) -> ScreenFactory:
    """لوحة المؤشرات (القرار 38): خمس لوحات بشاشة أساس واحدة، ولكلّ لوحة صنفها وصلاحياتها ``dash.<اللوحة>.*``."""

    def factory() -> QWidget:
        from app.ui.screens.dashboard_screen import BOARDS

        return BOARDS[target]()

    return factory


def _settings(target: str) -> ScreenFactory:
    """شاشات «الإعدادات» الستّ (المرحلة 5): صنف واحد عامّ، ولكلّ جدول صنف صغير."""

    def factory() -> QWidget:
        from app.ui.screens.settings_screens import SCREEN_CLASSES

        return SCREEN_CLASSES[target]()

    return factory


SCREEN_FACTORIES: dict[str, ScreenFactory] = {
    # النظام والصلاحيات (منقول من أحمد نور / Itec)
    "users": _users,
    "roles": _roles,
    "user_permissions": _user_permissions,
    "login_logs": _login_logs,
    "audit_log": _audit_log,
    # النسخ الاحتياطي (منقول من أحمد نور)
    "backup": _backup,
    # ملف الموظفين (المرحلة 5، النموذج 1 دون قائمة «البحث والتسجيل» + نافذة البحث بالفلاتر)
    "employees": _employees,
    # الغيابات (المرحلة 5، النموذج 1 بعد التعديل: آخر 100 + «عرض المزيد» 20، والبطاقات الأربع، والغياب الجماعي «أ»)
    "absences": _absences,
    # المكافآت (المرحلة 5، نفس تصميم الغيابات + «صرف مكافأة جماعي» «أ»)
    "bonuses": _bonuses,
    # الخصومات (المرحلة 5، نفس تصميم المكافآت + «خصم جماعي» «أ»)
    "deductions": _deductions,
    # السلف (المرحلة 5، نفس تصميم الخصومات بخانة «مبلغ السلفة» وحدها + «سلفة جماعية» «أ»)
    "advances": _advances,
    # الإضافي (المرحلة 5، نفس تصميم الغيابات: عدد الأيام × أجر اليوم + النوع كالأكسس + «إضافي جماعي» «أ»)
    "overtime": _overtime,
    # الأجازات (المرحلة 5، النموذج 1 = تصميم الغيابات + معادلة الرصيد + طباعة «طلب أجازة»؛ لا أجازة جماعية)
    "leaves": _leaves,
    # إيصال الراتب + كشف حساب موظف (المرحلة 5، النموذج 1: التفاصيل يمينًا وكشف الحساب يسارًا؛ راتب لكلّ شهر في الفترة)
    "payslip": _payslip,
    # السيارات (المرحلة 5، النموذج 1 = تصميم الغيابات والأجازات: بيانات + وثائق بالأيام المتبقّية + قائمة بفلاتر + طباعة وكشف)
    "vehicles": _vehicles,
    # سجلات المنشأة (المرحلة 5، النموذج 1 = تصميم الغيابات والسيارات: بيانات + المتبقّي والحالة + قائمة بفلاتر + كشف مطبوع)
    "establishment_records": _establishment_records,
    # عقود الشركة (المرحلة 5، بتصميم «سجلات المنشأة» نفسه بقرار المستخدم: اسم العقد + بداية + نهاية، والمتبقّي والحالة، وكشف مطبوع)
    "company_contracts": _company_contracts,
    # تقارير الإشعارات (المرحلة 6، النموذج 2: لوحة بأزرار الـ14 إشعارًا وجدول المختار؛ الطباعة بالقالب «ب»)
    "notifications": _notifications,
    # تقرير الوقت الإضافي (المرحلة 6، الحركات: النموذج 1 — كروت ملوّنة وفلاتر وتجميع بالموظف/القسم/الجنسية/الشهر، والطباعة بالقالب «ب»)
    "rep_overtime": _rep_overtime,
    # تقارير الغيابات والخصومات والمكافآت والسلف والأجازات (المرحلة 6، القرار 34): نفس تصميم «تقرير الوقت الإضافي» وسلوكه
    **{target: _movement_report(target) for target in ("rep_absences", "rep_deductions", "rep_bonuses", "rep_advances",
                                                       "rep_leaves")},
    # تقرير الرواتب (المرحلة 6، القرار 35): النموذج 2 «مسيّر الرواتب» — رأس الاستحقاقات | الاستقطاعات، الطباعة A4 بالعرض
    "rep_salaries": _rep_salaries,
    # حاسبتا الأجازات (المرحلة 6، القرار 36): النموذج 1 — شاشتان مستقلّتان (بالشهر · بالأيام) بصلاحيات كلٍّ منهما
    "rep_leave_calc_month": _rep_leave_calc_month,
    "rep_leave_calc_days": _rep_leave_calc_days,
    # تقرير بيانات الموظفين (المرحلة 6، القرار 37): النموذج 1 — فلاتر الأكسس + القسم، الحالة «نشط» افتراضيًّا، بلا راتب
    "rep_employee_data": _rep_employee_data,
    # لوحة المؤشرات (القرار 38، اختيار «الخمسة» من المعرض): النظرة العامة (النموذج 1) · الموظفون (2) · الإشعارات (3) ·
    # الحركات (4) · الرواتب (5) — كلّ كرت لمن له «عرض» تقريره، والضغط يفتح لوحة جانبية + «فتح التقرير» بنفس الفلاتر
    **{target: _dashboard(target) for target in ("dash_overview", "dash_employees", "dash_notifications",
                                                  "dash_movements", "dash_salaries")},
    # الإعدادات (المرحلة 5، النموذج 1): الأقسام · المهن · أنواع التعيين · الجنسيات · حالات الموظف · أنواع الأجازات
    **{target: _settings(target) for target in ("departments", "professions", "employment_types", "nationalities",
                                                 "employee_statuses", "leave_types")},
    # شاشات الموارد البشرية الأخرى تُضاف هنا واحدةً بعد أخرى (المرحلة 5) — وما لم يُبنَ بعدُ يظهر «قيد الإنشاء».
}
