"""خدمة «تقارير الإشعارات» الأربعة عشر (المرحلة 6 — القرار 32): النموذج 2 من معرض الإشعارات.

شاشة الأكسس ``Report3`` فيها 14 زرًّا، كلّ زرّ يفتح تقريرًا ويطبعه بلا فلاتر: **الأيام المتبقّية = تاريخ الانتهاء − تاريخ اليوم**.
هنا زرّ واحد في القائمة يفتح لوحة الإشعارات، ولكلّ تقرير من الأربعة عشر **صلاحياته المستقلّة**
(``rep.<ntf_…>.view / preview / print / export``): ما ليس لك عرضه يظهر **مقفولًا** في اللوحة.

* الحالة كشاشات الموظفين والسيارات والمنشأة: ✖ منتهية · ⏳ باقٍ ≤ **60 يومًا** · ✔ سارية · — بلا تاريخ.
* الافتراضي: **الموظفون النشطون** (الأكسس يعرض الكلّ حتى «غير نشط») و**الأقرب انتهاءً** (المنتهية أوّلًا، وبلا تاريخ في الآخر).
* «انتهاء الهوية» يعرض **رقم الهوية** و«انتهاء الإقامة» يعرض **رقم الإقامة** (الأكسس كان يطبع حقلًا فارغًا ثمّ رقم الهوية).
* قراءة فقط، ولا يُسجَّل شيء في سجلّ التعديلات.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.notification_repository import (SOURCES, STATE_ALL, STATE_EXPIRED, STATE_NONE, STATE_OK,
                                                       STATE_SOON, NotificationRepository)
from app.services import permission_registry as reg
from app.services.employee_service import EXPIRY_WARNING_DAYS, document_status
from app.services.permission_service import PermissionService

MODULE = "rep"
WARN_DAYS = EXPIRY_WARNING_DAYS            # 60 يومًا
FIRST_PAGE = 300                           # أوّل 300 + «عرض المزيد»
MORE_STEP = 300
GROUP_EMPLOYEES, GROUP_VEHICLES, GROUP_ORG = "emp", "car", "org"
GROUP_TITLES = {GROUP_EMPLOYEES: ("وثائق الموظفين", "👥"), GROUP_VEHICLES: ("السيارات", "🚗"),
                GROUP_ORG: ("المنشأة والشركة", "🏢")}
PRINT_TITLE = "تقرير الإشعارات"


@dataclass(frozen=True)
class NotifyDef:
    """تقرير إشعار: مفتاحه (= هدف الصلاحيات) ومجموعته وأيقونته واسمه المختصر وتسمية رقم الوثيقة."""

    key: str
    group: str
    icon: str
    short: str
    number_label: str = ""           # فارغ = بلا عمود رقم (عقود الموظفين والمنشأة وعقود الشركة)
    owner_label: str = "اسم الموظف"
    sub_label: str = ""
    code_label: str = ""
    start_label: str = "تاريخ البداية"
    end_label: str = "تاريخ الانتهاء"
    start_default: bool = False      # عمود البداية ظاهر افتراضيًّا (كالأكسس: السيارات والمنشأة والعقود)

    @property
    def title(self) -> str:
        return reg.find_target(MODULE, self.key).name_ar

    @property
    def is_employees(self) -> bool:
        return self.group == GROUP_EMPLOYEES


_EMP = dict(group=GROUP_EMPLOYEES, owner_label="اسم الموظف", sub_label="القسم", code_label="الكود")
_CAR = dict(group=GROUP_VEHICLES, owner_label="السيارة", sub_label="السائق", code_label="الرقم",
            number_label="رقم اللوحة", start_default=True)

DEFS: tuple[NotifyDef, ...] = (
    NotifyDef("ntf_identity", icon="🪪", short="الهوية", number_label="رقم الهوية", **_EMP),
    NotifyDef("ntf_residence", icon="🛂", short="الإقامة", number_label="رقم الإقامة", **_EMP),
    NotifyDef("ntf_passport", icon="📘", short="جواز السفر", number_label="رقم الجواز", **_EMP),
    NotifyDef("ntf_work_card", icon="💼", short="بطاقة العمل", number_label="رقم بطاقة العمل", **_EMP),
    NotifyDef("ntf_health_insurance", icon="🛡", short="التأمين الصحي", number_label="رقم التأمين الصحي", **_EMP),
    NotifyDef("ntf_health_card", icon="⚕", short="البطاقة الصحية", number_label="رقم البطاقة الصحية", **_EMP),
    NotifyDef("ntf_employee_contracts", icon="✍", short="عقود الموظفين", start_default=True,
              start_label="تاريخ بداية العقد", end_label="تاريخ انتهاء العقد", **_EMP),
    NotifyDef("ntf_vehicle_license", icon="🚗", short="ترخيص السيارات", **_CAR),
    NotifyDef("ntf_vehicle_insurance", icon="🛡", short="تأمين السيارات", **_CAR),
    NotifyDef("ntf_vehicle_ad_permit", icon="📣", short="تصريح إعلان المركبة", **_CAR),
    NotifyDef("ntf_food_transport", icon="🍽", short="تصريح نقل مواد غذائية", **_CAR),
    NotifyDef("ntf_driving_license", icon="🚘", short="رخصة القيادة", group=GROUP_VEHICLES, owner_label="اسم السائق",
              sub_label="السيارة", code_label="الرقم", number_label="رقم اللوحة", end_label="تاريخ نهاية الرخصة"),
    NotifyDef("ntf_establishment", icon="🏢", short="المنشأة", group=GROUP_ORG, owner_label="اسم السجلّ",
              code_label="الرقم", start_default=True),
    NotifyDef("ntf_company_contracts", icon="🤝", short="عقود الشركة", group=GROUP_ORG, owner_label="اسم العقد",
              code_label="الرقم", start_default=True),
)
DEF_BY_KEY = {d.key: d for d in DEFS}
assert set(DEF_BY_KEY) == set(SOURCES), "تقارير الإشعارات والاستعلامات يجب أن تتطابق"
assert all(reg.find_target(MODULE, d.key).kind == "report" for d in DEFS)

STATE_TEXT = {STATE_ALL: "الكلّ", STATE_EXPIRED: "منتهية", STATE_SOON: f"خلال {WARN_DAYS} يومًا", STATE_OK: "سارية",
              STATE_NONE: "بلا تاريخ"}
STATE_KEYS = (STATE_ALL, STATE_EXPIRED, STATE_SOON, STATE_OK, STATE_NONE)


def days_left(end: dt.date | None, today: dt.date) -> int | None:
    """الأيام المتبقّية = تاريخ الانتهاء − اليوم (بالسالب إن انتهت) — كتقارير الأكسس."""
    return None if end is None else (end - today).days


def decorate(row: dict[str, Any], today: dt.date) -> dict[str, Any]:
    """يضيف للسطر المتبقّي (``left``) ونوع الحالة ونصّها (``kind`` · ``state``)."""
    kind, text = document_status(row.get("end_date"), today)
    row["left"] = days_left(row.get("end_date"), today)
    row["code"] = row.get("entry_no") or row["id"]           # السيارات: رقمها المسجَّل، وغيرها: كودها
    row["kind"], row["state"] = kind, text
    return row


class NotificationService:
    def __init__(self, db: Database | None = None, repository: NotificationRepository | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or NotificationRepository(self.db)

    # ---- الصلاحيات ------------------------------------------------------------
    @staticmethod
    def code(key: str, action: str) -> str:
        return reg.permission_code(MODULE, key, action)

    @classmethod
    def can(cls, key: str, action: str) -> bool:
        from app.security.session import SESSION

        return SESSION.can(cls.code(key, action))

    @classmethod
    def _require(cls, key: str, action: str) -> None:
        if key not in DEF_BY_KEY:
            raise KeyError(key)
        PermissionService.require(cls.code(key, action))

    @classmethod
    def viewable(cls) -> list[NotifyDef]:
        """تقارير الإشعارات التي للمستخدم «عرضها» (بترتيب اللوحة)."""
        return [d for d in DEFS if cls.can(d.key, "view")]

    # ---- القراءة -------------------------------------------------------------
    def tile_counts(self, today: dt.date | None = None, active_only: bool = True) -> dict[str, dict[str, int]]:
        """أعداد كلّ تقرير يمكن عرضه (للأزرار في اللوحة): الكلّ · منتهية · قريبة · سارية · بلا تاريخ."""
        today = today or dt.date.today()
        return {d.key: self.repository.state_counts(d.key, "", active_only, today, WARN_DAYS) for d in self.viewable()}

    def counts(self, key: str, search: str = "", active_only: bool = True,
               today: dt.date | None = None) -> dict[str, int]:
        self._require(key, "view")
        return self.repository.state_counts(key, search, active_only, today or dt.date.today(), WARN_DAYS)

    def listing(self, key: str, search: str = "", state: str = STATE_ALL, active_only: bool = True,
                today: dt.date | None = None, offset: int = 0, limit: int | None = FIRST_PAGE) -> list[dict[str, Any]]:
        self._require(key, "view")
        today = today or dt.date.today()
        rows = self.repository.listing(key, search, state, active_only, today, WARN_DAYS, offset, limit)
        return [decorate(r, today) for r in rows]

    def count(self, key: str, search: str = "", state: str = STATE_ALL, active_only: bool = True,
              today: dt.date | None = None) -> int:
        self._require(key, "view")
        return self.repository.count(key, search, state, active_only, today or dt.date.today(), WARN_DAYS)

    def full_rows(self, key: str, action: str, search: str = "", state: str = STATE_ALL, active_only: bool = True,
                  today: dt.date | None = None) -> list[dict[str, Any]]:
        """كلّ سطور التقرير بفلتر الشاشة (لا المعروض فقط) للمعاينة/الطباعة/PDF/Excel — بصلاحية ``action``."""
        if action not in ("preview", "print", "export"):
            raise ValueError(action)
        self._require(key, "view")
        self._require(key, action)
        today = today or dt.date.today()
        rows = self.repository.listing(key, search, state, active_only, today, WARN_DAYS)
        return [decorate(r, today) for r in rows]


__all__ = ["NotificationService", "NotifyDef", "DEFS", "DEF_BY_KEY", "GROUP_TITLES", "GROUP_EMPLOYEES", "GROUP_VEHICLES",
           "GROUP_ORG", "WARN_DAYS", "FIRST_PAGE", "MORE_STEP", "STATE_TEXT", "STATE_KEYS", "STATE_ALL",
           "STATE_EXPIRED", "STATE_SOON", "STATE_OK", "STATE_NONE", "PRINT_TITLE", "days_left", "decorate"]
