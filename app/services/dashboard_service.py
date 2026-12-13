"""خدمة «لوحات تأشيرية» (القرار 38 — اختيار المستخدم من معرض ``design_review/dashboards``: «الخمسة»).

خمس لوحات، لكلّ لوحة شاشتها وزرّها وصلاحياتها ``dash.<اللوحة>.view / print``:

=======================  ==========  =================================================================================
اللوحة                   النموذج     المحتوى
=======================  ==========  =================================================================================
النظرة العامة            1           الموظفون · صافي الرواتب · الحركات الستّ · إشعارات الـ14 · الجنسيات · الصافي والحركات شهريًّا
الموظفون                 2           كروت + حسب الجنسية/القسم/نوع التعيين + التعيينات بالسنة + أكثر المهن
الإشعارات                3           5 بلاطات حالة + مصفوفة الوثيقة × الشريحة + «أقرب الانتهاءات»
الحركات                  4           6 كروت بخطّ صغير + رسم شهري لكلّ حركة + أيام الأجازات بالنوع + أكثر 5 موظفين أجازات
الرواتب                  5           الاستحقاقات/الاستقطاعات/الصافي + الصافي شهريًّا + الاستقطاعات شهريًّا + تركيبها + الصافي بالقسم
=======================  ==========  =================================================================================

قرارات المستخدم (اقتراحات المعرض، 2026-12-13):

* **كلّ كرت يظهر فقط لمن له «عرض» تقريره** (``rep.rep_salaries.view`` للرواتب، ``rep.ntf_*.view`` لكلّ إشعار، ``rep.rep_<حركة>``
  للحركات، ``rep.rep_employee_data.view`` للموظفين) — والضغط عليه يفتح لوحة جانبية بالتفاصيل + «فتح التقرير» بنفس الفلاتر.
* الفلاتر سطر واحد: من/إلى + **الشهر الحالي (افتراضي)** · الشهر السابق · هذه السنة · كل الفترة + القسم + الجنسية +
  **«النشطون فقط»** (معلَّمة) — «النشطون» = حالته ليست «غير نشط» كباقي التقارير، وللرواتب: النشطون + غير النشط عليه حركة.
* **الإشعارات بحالتها اليوم** (الفترة لا تؤثّر)، والقسم/الجنسية/«النشطون» على وثائق الموظفين فقط. الشرائح: منتهية · خلال 15 ·
  16–30 · 31–60 · سارية · بلا تاريخ، للإشعارات الـ14 كلّها، وكلّ شريحة **بلون + رمز + نصّ** دائمًا.
* **الرواتب على فترة = مجموع مسيّر كلّ شهر** فيها بمعادلة «تقرير الرواتب» بالظبط (الأساسي من سجلّ الراتب)، حتى الشهر الحالي.
* الإضافي والأجازات **بالأيام**، والباقي بالدرهم.
* الرسوم الشهرية = شهور الفترة؛ وإن كانت الفترة شهرًا واحدًا يعرض الرسم **آخر 12 شهرًا حتى نهايتها** (للاتجاه) ويقول ذلك.
* التحديث عند الفتح + زرّ «تحديث» (بلا مؤقّت) · «طباعة» بالقالب «ب» الكحلي A4 بالعرض · لا Excel للوحات. قراءة فقط.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, replace
from typing import Any, Callable

from app.database.db import Database, get_db
from app.repositories.dashboard_repository import (BAND_KEYS, UNDEFINED, UNDEFINED_TEXT, DashboardRepository, DashFilters,
                                                   movement_specs)
from app.repositories.movement_report_repository import MovementReportRepository
from app.repositories.overtime_report_repository import MONTHS, OvertimeFilters, OvertimeReportRepository
from app.repositories.salary_report_repository import SalaryFilters, SalaryReportRepository
from app.services import permission_registry as reg
from app.services.notification_service import DEF_BY_KEY, DEFS, GROUP_EMPLOYEES, GROUP_ORG, GROUP_VEHICLES
from app.services.overtime_report_service import month_bounds
from app.services.permission_service import PermissionService
from app.services.salary_report_service import compute, totals_of

MODULE = "dash"
REPORTS = "rep"
LIST_LIMIT = 1000                         # أقصى سطور لوحة التفاصيل (والتقرير نفسه يعرض الكلّ)
TREND_MONTHS = 12

# ---- اللوحات -----------------------------------------------------------------------------------
OVERVIEW, EMPLOYEES, NOTIFICATIONS, MOVEMENTS, SALARIES = ("dash_overview", "dash_employees", "dash_notifications",
                                                           "dash_movements", "dash_salaries")
BOARD_TITLES = {OVERVIEW: "لوحة المؤشّرات العامّة", EMPLOYEES: "لوحة الموظفين", NOTIFICATIONS: "لوحة الإشعارات",
                MOVEMENTS: "لوحة الحركات", SALARIES: "لوحة الرواتب"}
BOARD_SUBTITLES = {
    OVERVIEW: "كلّ المؤشّرات في صفحة واحدة — اضغط أيّ كرت أو رسم يفتح تفاصيله",
    EMPLOYEES: "الموظفون حسب الجنسية والقسم ونوع التعيين والمهنة والتعيينات",
    NOTIFICATIONS: "كلّ وثيقة × حالتها اليوم: منتهية · 15 · 30 · 60 يومًا · سارية — الضغط على رقم يفتح أسماءه",
    MOVEMENTS: "الغيابات · الإضافي · المكافآت · الخصومات · السلف · الأجازات — بالفترة والقسم والجنسية",
    SALARIES: "مسيّر الرواتب لكلّ شهر في الفترة — نفس معادلة «تقرير الرواتب» والأساسي من سجلّ الراتب",
}

# ---- الفترة --------------------------------------------------------------------------------------
PERIOD_CURRENT, PERIOD_PREVIOUS, PERIOD_YEAR, PERIOD_ALL = "current", "previous", "year", "all"
PERIOD_KEYS = (PERIOD_CURRENT, PERIOD_PREVIOUS, PERIOD_YEAR, PERIOD_ALL)
PERIOD_TEXT = {PERIOD_CURRENT: "الشهر الحالي", PERIOD_PREVIOUS: "الشهر السابق", PERIOD_YEAR: "هذه السنة",
               PERIOD_ALL: "كل الفترة"}

# ---- الألوان (اللوحة المرجعية المتحقَّق منها — اللون يتبع الحركة دائمًا، ومعه تسمية ظاهرة) ---------------------
GREEN, NAVY, RED = "#137A38", "#1E3A8A", "#DC3C3D"


@dataclass(frozen=True)
class MoveDef:
    key: str
    name: str
    color: str
    icon: str
    report: str                  # هدف تقريره (= صلاحية الكرت + «فتح التقرير»)
    by_days: bool = False        # الكرت بالأيام (الإضافي والأجازات)


MOVES: tuple[MoveDef, ...] = (
    MoveDef("absences", "الغيابات", "#257de0", "🚫", "rep_absences"),
    MoveDef("overtime", "الإضافي", "#f47230", "⏱", "rep_overtime", by_days=True),
    MoveDef("bonuses", "المكافآت", "#00b894", "🎁", "rep_bonuses"),
    MoveDef("deductions", "الخصومات", "#f2a600", "✂", "rep_deductions"),
    MoveDef("advances", "السلف", "#ee7fac", "💵", "rep_advances"),
    MoveDef("leaves", "الأجازات", "#008a17", "🏖", "rep_leaves", by_days=True),
)
MOVE_BY_KEY = {m.key: m for m in MOVES}


@dataclass(frozen=True)
class BandDef:
    key: str
    text: str
    color: str
    symbol: str


BANDS: tuple[BandDef, ...] = (
    BandDef("expired", "منتهية", "#dc3c3d", "✖"),
    BandDef("d15", "خلال 15 يومًا", "#f18a59", "⚠"),
    BandDef("d30", "16–30 يومًا", "#fbb315", "⏳"),
    BandDef("d60", "31–60 يومًا", "#fcd979", "◔"),
    BandDef("ok", "سارية", "#0aac23", "✔"),
    BandDef("none", "بلا تاريخ", "#cbd5e1", "—"),
)
BAND_BY_KEY = {b.key: b for b in BANDS}
ALERT_BANDS = ("expired", "d15", "d30", "d60")
assert tuple(b.key for b in BANDS) == BAND_KEYS
NOTIFY_GROUPS = ((GROUP_EMPLOYEES, "وثائق الموظفين"), (GROUP_VEHICLES, "السيارات"), (GROUP_ORG, "المنشأة والعقود"))

EMPLOYEE_REPORT, SALARY_REPORT = "rep_employee_data", "rep_salaries"
# تركيب الاستقطاعات (مفاتيح مسيّر الرواتب → الاسم ولون الحركة)
DEDUCTION_PARTS = (("leaves", "الأجازات «راتب مقدم»", "#008a17"), ("deductions", "الخصومات", "#f2a600"),
                   ("advances", "السلف", "#ee7fac"), ("absences", "الغيابات", "#257de0"))


def money(value: float | None, unit: str = " د") -> str:
    if value is None:
        return "—"
    return f"{value:,.0f}{unit}"


def qty(value: float | None, unit: str = " يوم") -> str:
    if value is None:
        return "—"
    text = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"
    return f"{text}{unit}"


def month_first(day: dt.date) -> dt.date:
    return day.replace(day=1)


def add_months(first: dt.date, n: int) -> dt.date:
    index = first.year * 12 + first.month - 1 + n
    return dt.date(index // 12, index % 12 + 1, 1)


def month_short(first: dt.date, with_year: bool = False) -> str:
    name = MONTHS[first.month - 1]
    return f"{name} {first.year}" if with_year else name


def period_range(kind: str, today: dt.date) -> tuple[dt.date | None, dt.date | None]:
    """الشهر الحالي · الشهر السابق · هذه السنة (يناير–ديسمبر) · كل الفترة (بلا تاريخ)."""
    if kind == PERIOD_CURRENT:
        return month_bounds(today.year, today.month)
    if kind == PERIOD_PREVIOUS:
        prev = add_months(month_first(today), -1)
        return month_bounds(prev.year, prev.month)
    if kind == PERIOD_YEAR:
        return dt.date(today.year, 1, 1), dt.date(today.year, 12, 31)
    return None, None


def default_filters(today: dt.date) -> DashFilters:
    first, last = period_range(PERIOD_CURRENT, today)
    return DashFilters(date_from=first, date_to=last)


def period_text(f: DashFilters) -> str:
    if f.date_from is None and f.date_to is None:
        return "كل الفترة"
    a = f"{f.date_from:%d/%m/%Y}" if f.date_from else "البداية"
    b = f"{f.date_to:%d/%m/%Y}" if f.date_to else "اليوم"
    return f"{a} – {b}"


def band_of(left: int | None) -> str:
    if left is None:
        return "none"
    if left < 0:
        return "expired"
    if left <= 15:
        return "d15"
    if left <= 30:
        return "d30"
    if left <= 60:
        return "d60"
    return "ok"


def left_text(left: int | None) -> str:
    if left is None:
        return "بلا تاريخ"
    if left < 0:
        return f"منتهية من {-left} يوم"
    if left == 0:
        return "تنتهي اليوم"
    return f"باقي {left} يوم"


@dataclass
class Chart:
    """شهور الرسم: ``months`` (أوّل يوم كلّ شهر) و``trend`` = الفترة شهر واحد فيعرض آخر 12 شهرًا حتى نهايتها."""

    months: list[dt.date]
    trend: bool = False

    @property
    def caption(self) -> str:
        if not self.months:
            return ""
        a, b = self.months[0], self.months[-1]
        span = f"{month_short(a, True)} – {month_short(b, True)}" if a != b else month_short(a, True)
        return f"آخر {len(self.months)} شهرًا حتى {month_short(b, True)}" if self.trend else span

    def labels(self) -> list[str]:
        multi_year = len({m.year for m in self.months}) > 1
        out = []
        for m in self.months:
            if multi_year and (m.month == 1 or m is self.months[0]):
                out.append(f"{MONTHS[m.month - 1][:3]} {m.year % 100:02d}")
            else:
                out.append(MONTHS[m.month - 1][:3])
        return out

    def tips(self) -> list[str]:
        return [month_short(m, True) for m in self.months]


class DashboardService:
    def __init__(self, db: Database | None = None, repository: DashboardRepository | None = None,
                 today: dt.date | None = None, can: Callable[[str], bool] | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or DashboardRepository(self.db)
        self.today = today or dt.date.today()
        self._can = can

    # ---- الصلاحيات ---------------------------------------------------------------------------
    def can_code(self, code: str) -> bool:
        if self._can is not None:
            return self._can(code)
        from app.security.session import SESSION

        return SESSION.can(code)

    @staticmethod
    def board_code(board: str, action: str) -> str:
        return reg.permission_code(MODULE, board, action)

    @staticmethod
    def report_code(target: str, action: str = "view") -> str:
        return reg.permission_code(REPORTS, target, action)

    def can_board(self, board: str, action: str) -> bool:
        return self.can_code(self.board_code(board, action))

    def can_report(self, target: str) -> bool:
        return self.can_code(self.report_code(target))

    def _require_report(self, target: str) -> None:
        PermissionService.require(self.report_code(target))

    def moves(self) -> list[MoveDef]:
        return [m for m in MOVES if self.can_report(m.report)]

    def notify_keys(self) -> list[str]:
        return [d.key for d in DEFS if self.can_report(d.key)]

    # ---- الفترة والرسوم ------------------------------------------------------------------------
    def current_month(self) -> dt.date:
        return month_first(self.today)

    def period_months(self, f: DashFilters) -> list[dt.date]:
        """شهور الفترة حتى الشهر الحالي (الرواتب لا تُحسب لشهور لم تأتِ)؛ «كل الفترة» من أوّل شهر فيه حركة."""
        last = min(month_first(f.date_to) if f.date_to else self.current_month(), self.current_month())
        if f.date_from is not None:
            first = month_first(f.date_from)
        else:
            first = self.repository.data_months()[0] or last
        if first > last:
            return [] if f.date_from is not None and month_first(f.date_from) > self.current_month() else [last]
        months, m = [], first
        while m <= last:
            months.append(m)
            m = add_months(m, 1)
        return months

    def chart(self, f: DashFilters) -> Chart:
        months = self.period_months(f)
        if len(months) >= 2:
            return Chart(months)
        end = months[-1] if months else month_first(f.date_to or self.today)
        return Chart([add_months(end, -i) for i in range(TREND_MONTHS - 1, -1, -1)], trend=True)

    @staticmethod
    def chart_filters(f: DashFilters, chart: Chart) -> DashFilters:
        last = chart.months[-1]
        return replace(f, date_from=chart.months[0], date_to=month_bounds(last.year, last.month)[1])

    # ---- الموظفون ------------------------------------------------------------------------------
    def employees(self, f: DashFilters, full: bool = True) -> dict[str, Any] | None:
        if not self.can_report(EMPLOYEE_REPORT):
            return None
        out: dict[str, Any] = {"counts": self.repository.employee_counts(f, self.today),
                               "nationality": self.repository.employee_groups(f, "nationality")}
        if full:
            for dim in ("department", "employment_type", "profession"):
                out[dim] = self.repository.employee_groups(f, dim)
            out["hires"] = self.repository.hires_by_year(f)
        return out

    def employee_list(self, f: DashFilters, **kw: Any) -> list[dict[str, Any]]:
        self._require_report(EMPLOYEE_REPORT)
        return self.repository.employees(f, limit=LIST_LIMIT, **kw)

    # ---- الإشعارات -----------------------------------------------------------------------------
    def notifications(self, f: DashFilters, soon_limit: int = 20) -> dict[str, Any] | None:
        keys = self.notify_keys()
        if not keys:
            return None
        per = {key: self.repository.notification_bands(key, f, self.today) for key in keys}
        totals = {band: sum(c[band] for c in per.values()) for band in (*BAND_KEYS, "total")}
        soon = []
        for row in self.repository.soonest(keys, f, self.today, soon_limit):
            left = (row["end_date"] - self.today).days
            soon.append({**row, "left": left, "band": band_of(left), "short": DEF_BY_KEY[row["key"]].short})
        return {"keys": keys, "per": per, "totals": totals, "soon": soon}

    def notification_list(self, key: str, band: str | None, f: DashFilters) -> list[dict[str, Any]]:
        self._require_report(key)
        rows = self.repository.notification_rows(key, band, f, self.today, LIST_LIMIT)
        for row in rows:
            row["left"] = None if row["end_date"] is None else (row["end_date"] - self.today).days
            row["band"] = band_of(row["left"])
        return rows

    # ---- الحركات -------------------------------------------------------------------------------
    def movements(self, f: DashFilters, details: bool = False) -> dict[str, Any] | None:
        moves = self.moves()
        if not moves:
            return None
        chart = self.chart(f)
        cf = self.chart_filters(f, chart)
        out: dict[str, Any] = {"moves": moves, "chart": chart, "totals": {}, "series": {}}
        for move in moves:
            out["totals"][move.key] = self.repository.movement_totals(move.key, f)
            monthly = self.repository.movement_monthly(move.key, cf)
            out["series"][move.key] = [monthly.get(m, {"entries": 0, "days": 0.0, "amount": 0.0}) for m in chart.months]
        if details and "leaves" in out["totals"]:
            out["leave_types"] = self.repository.leave_days_by_type(f)
            out["top_leaves"] = self.repository.top_leave_employees(f, 5)
        return out

    def movement_list(self, key: str, f: DashFilters, month: dt.date | None = None,
                      employee_id: int | None = None, kind_id: int | None = None) -> list[dict[str, Any]]:
        """حركات الكرت/العمود بنفس مستودع التقرير (التاريخ ثمّ رقم القيد)."""
        move = MOVE_BY_KEY[key]
        self._require_report(move.report)
        if month is not None:
            f = replace(f, date_from=month, date_to=month_bounds(month.year, month.month)[1])
        if key == "overtime":
            of = OvertimeFilters(date_from=f.date_from, date_to=f.date_to, department_id=f.department_id,
                                 nationality_id=f.nationality_id, employee_id=employee_id, active_only=f.active_only)
            return OvertimeReportRepository(self.db).listing(of, limit=LIST_LIMIT)
        repo = MovementReportRepository(movement_specs()[key], self.db)
        return repo.listing(f.movement(employee_id=employee_id, kind_id=kind_id), limit=LIST_LIMIT)

    # ---- الرواتب -------------------------------------------------------------------------------
    def payroll(self, month: dt.date, f: DashFilters, cache: dict | None = None) -> list[dict[str, Any]]:
        """مسيّر شهر (سطر لكلّ موظف) بمعادلة «تقرير الرواتب» بالظبط."""
        if cache is not None and month in cache:
            return cache[month]
        sf = SalaryFilters(month=month, department_id=f.department_id, nationality_id=f.nationality_id,
                           active_only=f.active_only)
        rows = [compute(r) for r in SalaryReportRepository(self.db).rows(sf)]
        if cache is not None:
            cache[month] = rows
        return rows

    def salaries(self, f: DashFilters, details: bool = True) -> dict[str, Any] | None:
        if not self.can_report(SALARY_REPORT):
            return None
        cache: dict[dt.date, list[dict[str, Any]]] = {}
        months = self.period_months(f)
        monthly = [{"month": m, **totals_of(self.payroll(m, f, cache))} for m in months]
        keys = ("earnings_total", "deductions_total", "net_salary", *(k for k, *_ in DEDUCTION_PARTS))
        total = {k: sum(t[k] for t in monthly) for k in keys}
        chart = self.chart(f)
        series = [totals_of(self.payroll(m, f, cache)) for m in chart.months]
        out: dict[str, Any] = {"months": months, "monthly": monthly, "total": total, "chart": chart, "series": series,
                               "last": monthly[-1] if monthly else None}
        if details:
            by_dept: dict[str, float] = {}
            for m in months:
                for row in self.payroll(m, f, cache):
                    by_dept[row["department_name"]] = by_dept.get(row["department_name"], 0.0) + row["net_salary"]
            out["by_department"] = [{"key": k, "label": k, "value": v}
                                    for k, v in sorted(by_dept.items(), key=lambda kv: (-kv[1], kv[0]))]
            out["parts"] = [{"key": k, "label": name, "color": color, "value": total[k]}
                            for k, name, color in DEDUCTION_PARTS]
        return out

    def salary_rows(self, month: dt.date, f: DashFilters, department: str | None = None) -> list[dict[str, Any]]:
        self._require_report(SALARY_REPORT)
        rows = self.payroll(month, f)
        if department is not None:
            rows = [r for r in rows if r["department_name"] == department]
        return rows

    def salary_department_rows(self, f: DashFilters, department: str) -> list[dict[str, Any]]:
        """صافي كلّ موظف في القسم مجموعًا على شهور الفترة."""
        self._require_report(SALARY_REPORT)
        cache: dict = {}
        out: dict[int, dict[str, Any]] = {}
        for m in self.period_months(f):
            for row in self.payroll(m, f, cache):
                if row["department_name"] != department:
                    continue
                item = out.setdefault(row["employee_id"], {**row, "months": 0, "earnings_total": 0.0,
                                                           "deductions_total": 0.0, "net_salary": 0.0})
                item["months"] += 1
                for k in ("earnings_total", "deductions_total", "net_salary"):
                    item[k] += row[k]
        return sorted(out.values(), key=lambda r: r["employee_id"])

    # ---- القوائم ---------------------------------------------------------------------------------
    def departments(self) -> list[dict[str, Any]]:
        return self.repository.departments()

    def nationalities(self) -> list[dict[str, Any]]:
        return self.repository.nationalities()


__all__ = ["DashboardService", "DashFilters", "MoveDef", "MOVES", "MOVE_BY_KEY", "BandDef", "BANDS", "BAND_BY_KEY",
           "ALERT_BANDS", "NOTIFY_GROUPS", "DEDUCTION_PARTS", "Chart", "MODULE", "OVERVIEW", "EMPLOYEES", "NOTIFICATIONS",
           "MOVEMENTS", "SALARIES", "BOARD_TITLES", "BOARD_SUBTITLES", "PERIOD_KEYS", "PERIOD_TEXT", "PERIOD_CURRENT",
           "PERIOD_PREVIOUS", "PERIOD_YEAR", "PERIOD_ALL", "EMPLOYEE_REPORT", "SALARY_REPORT", "GREEN", "NAVY", "RED",
           "UNDEFINED", "UNDEFINED_TEXT", "money", "qty", "period_range", "default_filters", "period_text", "band_of",
           "left_text", "month_short", "add_months", "month_first"]
