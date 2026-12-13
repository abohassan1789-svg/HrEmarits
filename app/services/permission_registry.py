"""سجلّ الأقسام والشاشات والصلاحيات — المصدر الوحيد للشريط الأخضر والقائمة المنبثقة ومصفوفة الصلاحيات
(الفكرة نفسها في Itec).

* رمز الصلاحية دائمًا ``module.target.action`` (مثل ``pur.suppliers.view``)، و``module`` هو معرّف القسم.
* تُضاف أيّ شاشة هنا **مرّة واحدة** فتظهر في القائمة، وتتولّد صلاحياتها في ``sec.permissions``
  عند فتح البرنامج (المزامنة).
* توزيع الشاشات على الأقسام: الخطة، القسم 5 (برنامج الموارد البشرية).
* **إجراءات كلّ شاشة من شاشات الأكسس مأخوذة من أزرارها الظاهرة في الأكسس** (دراسة الأزرار
  في 2026-12-01): «جديد» = إضافة، «تعديل» = تعديل، «حفظ» = حفظ، «حذف» = حذف، «طباعة/معاينة» = طباعة،
  وحفظ PDF أو التصدير = تصدير. والعرض موجود دائمًا.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# (الرمز، العربي، الإنجليزي) — الترتيب = ترتيب أعمدة المصفوفة.
SCREEN_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("view", "عرض", "View"),
    ("create", "إضافة", "Create"),
    ("edit", "تعديل", "Edit"),
    ("save", "حفظ", "Save"),
    ("delete", "حذف", "Delete"),
    ("delete_all", "حذف الكلّ", "Delete All"),
    ("print", "طباعة", "Print"),
    ("export", "تصدير", "Export"),
    # المرفقات (صور و PDF): **بلا هذه الصلاحية لا تُفتح المرفقات أصلًا** (قرار المستخدم 2026-12-11)؛ ومعها العرض
    # والتنزيل والإضافة، والحذف يحتاج «حذف» أيضًا.
    ("attach", "المرفقات", "Attachments"),
    # التسجيل الجماعي (الغياب الجماعي، صرف مكافأة جماعي، …) صلاحية مستقلّة عن «إضافة» (قرار المستخدم 2026-12-11).
    ("bulk", "تسجيل جماعي", "Bulk Entry"),
)

REPORT_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("view", "عرض", "View"),
    ("preview", "معاينة", "Preview"),
    ("filter", "تصفية", "Filter"),
    ("print", "طباعة", "Print"),
    ("export", "تصدير", "Export"),
)

# إجراءات حسّاسة تُوضع لها كلمة مرور عند منحها، ويسأل البرنامج عنها قبل التنفيذ.
PASSWORD_ACTIONS: tuple[str, ...] = ("delete_all",)

ACTION_NAMES_AR = {code: ar for code, ar, _en in (*SCREEN_ACTIONS, *REPORT_ACTIONS)}
ACTION_NAMES_EN = {code: en for code, _ar, en in (*SCREEN_ACTIONS, *REPORT_ACTIONS)}

CATEGORY = {"screen": ("الشاشات", "Screens"), "report": ("التقارير", "Reports")}

# مجموعات إجراءات متكرّرة.
_MASTER = ("view", "create", "edit", "save", "delete")      # شاشات البيانات الأساسية والفواتير


@dataclass(frozen=True)
class Target:
    """شاشة أو تقرير في القائمة."""

    code: str                      # مفتاح الشاشة
    name_ar: str
    name_en: str
    kind: str = "screen"           # screen / report
    actions: tuple[str, ...] = ()  # فارغة = كلّ إجراءات النوع
    icon: str = ""
    menu: bool = True              # False = لا زرّ له في القائمة (صلاحياته فقط، وتفتحه شاشة تجمعه مع غيره: «الإشعارات»)

    def action_codes(self) -> tuple[str, ...]:
        all_codes = tuple(c for c, _a, _e in (REPORT_ACTIONS if self.kind == "report" else SCREEN_ACTIONS))
        if not self.actions:
            return all_codes
        unknown = set(self.actions) - set(all_codes)
        if unknown:
            raise ValueError(f"إجراءات غير معروفة للشاشة {self.code}: {sorted(unknown)}")
        return tuple(c for c in all_codes if c in self.actions)   # بترتيب الأعمدة نفسه


@dataclass(frozen=True)
class Group:
    title: str | None              # None = دون عنوان فرعي
    targets: tuple[Target, ...]
    icon: str = ""
    # زرّ واحد في القائمة بدل أزرار أهدافها (التي ``menu=False``): (مفتاح الشاشة، عنوانها، أيقونتها) — يظهر ما دام للمستخدم
    # «عرض» على أيّ هدف من أهداف المجموعة، وتحجب الشاشة نفسها ما ليس له (المرحلة 6: «تقارير الإشعارات»).
    entry: tuple[str, str, str] | None = None


@dataclass(frozen=True)
class Section:
    id: str                        # = module_code
    title: str
    title_en: str
    icon: str
    groups: tuple[Group, ...] = field(default_factory=tuple)
    bottom: bool = False           # «النظام والصلاحيات» منفردًا في أسفل الشريط
    separated: bool = False        # خطّ فاصل قبل القسم في الشريط (قسم «العقارات» المستقلّ)

    def targets(self) -> list[Target]:
        return [t for g in self.groups for t in g.targets]


# ---------------------------------------------------------------------------
# الأقسام بترتيب الشريط الأخضر. أسماء شاشات الأكسس = أسماء أزرار Main حرفيًّا (القاعدة 1).
# ---------------------------------------------------------------------------
SECTIONS: tuple[Section, ...] = (
    # أقسام برنامج الموارد البشرية (الخطة، القسم 5): أسماء الشاشات = أزرار Main في الأكسس (HR03).
    Section("emp", "الموظفون", "Employees", "👥", groups=(
        Group(None, (
            Target("employees", "ملف الموظفين", "Employees File", icon="🪪",
                   actions=(*_MASTER, "print", "export", "attach")),
        )),
    )),
    Section("trx", "الحركات", "Transactions", "🔁", groups=(
        Group(None, (
            Target("absences", "الغيابات", "Absences", icon="🚫",
                   actions=(*_MASTER, "print", "export", "attach", "bulk")),
            Target("overtime", "الإضافي", "Overtime", icon="⏱",
                   actions=(*_MASTER, "print", "export", "attach", "bulk")),
            Target("bonuses", "المكافآت", "Bonuses", icon="🎁",
                   actions=(*_MASTER, "print", "export", "attach", "bulk")),
            Target("deductions", "الخصومات", "Deductions", icon="➖",
                   actions=(*_MASTER, "print", "export", "attach", "bulk")),
            Target("advances", "السلف", "Advances", icon="💵",
                   actions=(*_MASTER, "print", "export", "attach", "bulk")),
            Target("leaves", "الأجازات", "Leaves", icon="🏖", actions=(*_MASTER, "print", "export", "attach")),
        )),
    )),
    Section("pay", "الرواتب", "Payroll", "💰", groups=(
        Group(None, (
            Target("payslip", "إيصال الراتب + كشف حساب موظف", "Payslip & Employee Statement", icon="🧾",
                   actions=("view", "print", "export")),
        )),
    )),
    Section("org", "المنشأة", "Establishment", "🏢", groups=(
        Group(None, (
            Target("vehicles", "السيارات", "Vehicles", icon="🚗", actions=(*_MASTER, "print", "export", "attach")),
            Target("establishment_records", "سجلات المنشأة", "Establishment Records", icon="📁",
                   actions=(*_MASTER, "print", "export", "attach")),
            Target("company_contracts", "عقود الشركة", "Company Contracts", icon="📝",
                   actions=(*_MASTER, "print", "export", "attach")),
        )),
    )),
    # كلّ تقرير زرّ مستقلّ (على نمط أحمد نور): عرض · معاينة · طباعة · تصدير.
    Section("rep", "التقارير", "Reports", "📊", groups=(
        Group("تقارير الحركات", (
            Target("rep_absences", "تقرير الغيابات", "Absences Report", kind="report", icon="🚫",
                   actions=("view", "preview", "print", "export")),
            Target("rep_overtime", "تقرير الوقت الإضافي", "Overtime Report", kind="report", icon="⏱",
                   actions=("view", "preview", "print", "export")),
            Target("rep_deductions", "تقرير الخصومات", "Deductions Report", kind="report", icon="➖",
                   actions=("view", "preview", "print", "export")),
            Target("rep_bonuses", "تقرير المكافآت", "Bonuses Report", kind="report", icon="🎁",
                   actions=("view", "preview", "print", "export")),
            Target("rep_advances", "تقرير السلف", "Advances Report", kind="report", icon="💵",
                   actions=("view", "preview", "print", "export")),
            Target("rep_leaves", "تقرير الأجازات", "Leaves Report", kind="report", icon="🏖",
                   actions=("view", "preview", "print", "export")),
            Target("rep_salaries", "تقرير الرواتب", "Salaries Report", kind="report", icon="💰",
                   actions=("view", "preview", "print", "export")),
            Target("rep_leave_calc_month", "حاسبة الأجازات بالشهر", "Leave Calculator (Monthly)", kind="report",
                   icon="🧮", actions=("view", "preview", "print", "export")),
            Target("rep_leave_calc_days", "حاسبة الأجازات بالأيام", "Leave Calculator (Daily)", kind="report",
                   icon="🧮", actions=("view", "preview", "print", "export")),
            Target("rep_employee_data", "تقرير بيانات الموظف", "Employee Data Report", kind="report", icon="🪪",
                   actions=("view", "preview", "print", "export")),
        ), icon="📊"),
        Group("تقارير الإشعارات", (
            Target("ntf_identity", "انتهاء الهوية", "Identity Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_residence", "انتهاء الإقامة", "Residence Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_passport", "انتهاء جواز السفر", "Passport Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_work_card", "انتهاء بطاقة العمل", "Work Card Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_health_insurance", "انتهاء التأمين الصحي", "Health Insurance Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_health_card", "انتهاء البطاقة الصحية", "Health Card Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_employee_contracts", "انتهاء عقود الموظفين", "Employee Contracts Expiry", kind="report", menu=False,
                   icon="🔔", actions=("view", "preview", "print", "export")),
            Target("ntf_vehicle_license", "انتهاء ترخيص السيارات", "Vehicle License Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_vehicle_insurance", "انتهاء تأمين السيارات", "Vehicle Insurance Expiry", kind="report", menu=False,
                   icon="🔔", actions=("view", "preview", "print", "export")),
            Target("ntf_vehicle_ad_permit", "انتهاء تصريح إعلان المركبة", "Vehicle Ad Permit Expiry", kind="report", menu=False,
                   icon="🔔", actions=("view", "preview", "print", "export")),
            Target("ntf_food_transport", "انتهاء تصريح نقل مواد غذائية", "Food Transport Permit Expiry",
                   kind="report", menu=False, icon="🔔", actions=("view", "preview", "print", "export")),
            Target("ntf_driving_license", "انتهاء رخصة القيادة", "Driving License Expiry", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_establishment", "إشعارات المنشأة", "Establishment Notices", kind="report", menu=False, icon="🔔",
                   actions=("view", "preview", "print", "export")),
            Target("ntf_company_contracts", "إشعارات عقود الشركة", "Company Contracts Notices", kind="report", menu=False,
                   icon="🔔", actions=("view", "preview", "print", "export")),
        ), icon="🔔", entry=("notifications", "تقارير الإشعارات", "🔔")),
    )),
    # لوحة المؤشرات (طلب المستخدم 2026-12-13، القرار 38؛ الاسم «لوحة المؤشرات» بطلبه): خمس لوحات، لكلّ لوحة زرّها وصلاحياتها (عرض · طباعة)؛ وداخل
    # اللوحة كلّ كرت/رسم يظهر فقط لمن له «عرض» التقرير الذي يأخذ منه أرقامه (rep.rep_salaries.view للرواتب، rep.ntf_*.view …).
    Section("dash", "لوحة المؤشرات", "Dashboards", "📈", groups=(
        Group(None, (
            Target("dash_overview", "النظرة العامة", "Overview", kind="report", icon="🧭", actions=("view", "print")),
            Target("dash_employees", "الموظفون", "Employees", kind="report", icon="👥", actions=("view", "print")),
            Target("dash_notifications", "الإشعارات", "Notifications", kind="report", icon="🔔",
                   actions=("view", "print")),
            Target("dash_movements", "الحركات", "Movements", kind="report", icon="🔁", actions=("view", "print")),
            Target("dash_salaries", "الرواتب", "Salaries", kind="report", icon="💰", actions=("view", "print")),
        ), icon="📈"),
    )),
    Section("set", "الإعدادات", "Settings", "⚙", groups=(
        Group(None, (
            Target("departments", "الأقسام", "Departments", icon="🏬", actions=(*_MASTER, "export", "attach")),
            Target("professions", "المهن", "Professions", icon="🛠", actions=(*_MASTER, "export", "attach")),
            Target("employment_types", "أنواع التعيين", "Employment Types", icon="📋",
                   actions=(*_MASTER, "export", "attach")),
            Target("nationalities", "الجنسيات", "Nationalities", icon="🌍", actions=(*_MASTER, "export", "attach")),
            Target("employee_statuses", "حالات الموظف", "Employee Statuses", icon="🔖",
                   actions=(*_MASTER, "export", "attach")),
            Target("leave_types", "أنواع الأجازات", "Leave Types", icon="🗓", actions=(*_MASTER, "export", "attach")),
        )),
    )),
    # منقول من Itec (إضافة طلبها المستخدم فوق ما في الأكسس).
    Section("sys", "النظام والصلاحيات", "System & Security", "🔐", bottom=True, groups=(
        Group("المستخدمون والصلاحيات", (
            Target("users", "المستخدمون", "Users", icon="👥",
                   actions=("view", "create", "edit", "save", "export")),
            Target("roles", "مجموعات الصلاحيات", "Permission Groups", icon="🛡",
                   actions=("view", "create", "edit", "save", "delete", "export")),
            Target("user_permissions", "صلاحيات المستخدم", "User Permissions", icon="🔑",
                   actions=("view", "edit", "save", "export")),
        ), icon="👥"),
        Group("السجلّات", (
            Target("login_logs", "سجلّ الدخول", "Login Log", icon="🕘", actions=("view", "export")),
            Target("audit_log", "سجلّ التعديلات", "Audit Log", icon="📜", actions=("view", "export")),
        ), icon="🕘"),
        # منقولة من برنامج HrGAD (طلب المستخدم 2026-12-03): عرض = فتح الشاشة · إضافة = نسخة يدوية ·
        # حفظ = حفظ الإعدادات · حذف = حذف نسخة.
        Group("قاعدة البيانات", (
            Target("backup", "النسخ الاحتياطي", "Backup", icon="🗄", actions=("view", "create", "save", "delete")),
        ), icon="🗄"),
    )),
)


def section(section_id: str) -> Section:
    for s in SECTIONS:
        if s.id == section_id:
            return s
    raise KeyError(section_id)


def find_target(module_code: str, target_code: str) -> Target:
    for t in section(module_code).targets():
        if t.code == target_code:
            return t
    raise KeyError(f"{module_code}.{target_code}")


def permission_code(module_code: str, target_code: str, action: str) -> str:
    return f"{module_code}.{target_code}.{action}"


def build_permission_rows() -> list[dict[str, Any]]:
    """كلّ صفوف الجدول ``sec.permissions`` المتوقَّعة، بترتيب القائمة."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    order = 0
    for s in SECTIONS:
        for t in s.targets():
            cat_ar, cat_en = CATEGORY[t.kind]
            for action in t.action_codes():
                code = permission_code(s.id, t.code, action)
                if code in seen:
                    raise ValueError(f"رمز صلاحية مكرَّر في السجلّ: {code}")
                seen.add(code)
                order += 1
                rows.append({
                    "permission_code": code,
                    "permission_type": t.kind,
                    "module_code": s.id,
                    "module_name_ar": s.title,
                    "module_name_en": s.title_en,
                    "category_ar": cat_ar,
                    "category_en": cat_en,
                    "target_code": t.code,
                    "target_name_ar": t.name_ar,
                    "target_name_en": t.name_en,
                    "action_code": action,
                    "action_name_ar": ACTION_NAMES_AR[action],
                    "action_name_en": ACTION_NAMES_EN[action],
                    "sort_order": order,
                })
    return rows
