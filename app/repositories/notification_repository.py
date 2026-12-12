"""أوامر SQL لتقارير الإشعارات الأربعة عشر (المرحلة 6، القرار 32) — قراءة فقط.

كلّ تقرير يُبنى من جدول واحد ويُرجِع الأعمدة نفسها: ``id · owner · sub · number · start_date · end_date`` (+ للموظفين:
الرقم الوظيفي والجنسية والمهنة والقسم)، والأيام المتبقّية والحالة تُحسبان في الخدمة (النهاية − اليوم كتقارير الأكسس).

* الموظفون: ``hr.employees``؛ «النشطون فقط» = حالته ليست «غير نشط» (أو بلا حالة) — الأكسس يعرض الكلّ.
* الترتيب: الأقرب انتهاءً (المنتهية أوّلًا) ثم بلا تاريخ في الآخر، ثمّ الاسم.
* البحث «يحتوي» (ILIKE بـ ``like_pattern``): صاحب الوثيقة · رقمها · القسم/السائق. وفلتر الحالة بتاريخ اليوم وحدّ التنبيه.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, Executor, get_db
from app.services.lookup_source import like_pattern

INACTIVE_STATUS = "غير نشط"

STATE_ALL, STATE_EXPIRED, STATE_SOON, STATE_OK, STATE_NONE = "all", "expired", "soon", "ok", "none"


@dataclass(frozen=True)
class Source:
    """مصدر تقرير: ``sql`` استعلام داخلي يُرجِع الأعمدة الموحَّدة، و``employees`` هل فيه فلتر «النشطون»."""

    sql: str
    employees: bool = False


_EMP = ("SELECT e.id, e.full_name AS owner, d.name AS sub, {number} AS number, {start} AS start_date, {end} AS end_date, "
        "e.employee_no AS employee_no, n.name AS nationality, p.name AS profession, "
        "(COALESCE(s.name, '') <> '{inactive}') AS active "
        "FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id "
        "LEFT JOIN hr.nationalities n ON n.id = e.nationality_id LEFT JOIN hr.professions p ON p.id = e.profession_id "
        "LEFT JOIN hr.employee_statuses s ON s.id = e.status_id")


def _emp(number: str | None, start: str, end: str) -> Source:
    return Source(_EMP.format(number=f"e.{number}" if number else "NULL::text", start=f"e.{start}", end=f"e.{end}",
                              inactive=INACTIVE_STATUS), employees=True)


def _car(start: str | None, end: str, driver_first: bool = False) -> Source:
    owner = "v.driver_name" if driver_first else "trim(concat_ws(' — ', v.vehicle_name, v.vehicle_type))"
    sub = "trim(concat_ws(' — ', v.vehicle_name, v.vehicle_type))" if driver_first else "v.driver_name"
    return Source(f"SELECT v.id, {owner} AS owner, {sub} AS sub, v.plate_no AS number, "
                  f"{'v.' + start if start else 'NULL::date'} AS start_date, v.{end} AS end_date, v.entry_no AS entry_no "
                  "FROM hr.vehicles v")


def _band(table: str) -> Source:
    return Source(f"SELECT b.id, b.name AS owner, NULL::text AS sub, NULL::text AS number, b.start_date, b.end_date "
                  f"FROM {table} b")


# مفتاح التقرير = ``target_code`` في ``permission_registry`` (قسم ``rep``).
SOURCES: dict[str, Source] = {
    "ntf_identity": _emp("id_number", "id_issue_date", "id_expiry_date"),
    "ntf_residence": _emp("residence_no", "residence_issue_date", "residence_expiry_date"),
    "ntf_passport": _emp("passport_no", "passport_issue_date", "passport_expiry_date"),
    "ntf_work_card": _emp("work_card_no", "work_card_start_date", "work_card_expiry_date"),
    "ntf_health_insurance": _emp("health_insurance_no", "health_insurance_start_date", "health_insurance_expiry_date"),
    "ntf_health_card": _emp("health_card_no", "health_card_start_date", "health_card_expiry_date"),
    "ntf_employee_contracts": _emp(None, "contract_start_date", "contract_end_date"),
    "ntf_vehicle_license": _car("license_start_date", "license_end_date"),
    "ntf_vehicle_insurance": _car("insurance_start_date", "insurance_end_date"),
    "ntf_vehicle_ad_permit": _car("ad_permit_start_date", "ad_permit_end_date"),
    "ntf_food_transport": _car("food_permit_start_date", "food_permit_end_date"),
    "ntf_driving_license": _car(None, "driving_license_end_date", driver_first=True),
    "ntf_establishment": _band("hr.establishment_records"),
    "ntf_company_contracts": _band("hr.company_contracts"),
}

ORDER = " ORDER BY x.end_date NULLS LAST, x.owner, x.id"


def _where(source: Source, search: str, state: str, active_only: bool, today: dt.date,
           warn_days: int) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    text = " ".join((search or "").split())
    if text:
        pattern = like_pattern(text)
        parts.append("(x.owner ILIKE %s OR x.number ILIKE %s OR x.sub ILIKE %s)")
        params += [pattern, pattern, pattern]
    if source.employees and active_only:
        parts.append("x.active")
    if state == STATE_EXPIRED:
        parts.append("x.end_date < %s")
        params.append(today)
    elif state == STATE_SOON:
        parts.append("x.end_date >= %s AND x.end_date <= %s")
        params += [today, today + dt.timedelta(days=int(warn_days))]
    elif state == STATE_OK:
        parts.append("x.end_date > %s")
        params.append(today + dt.timedelta(days=int(warn_days)))
    elif state == STATE_NONE:
        parts.append("x.end_date IS NULL")
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


class NotificationRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    def listing(self, key: str, search: str = "", state: str = STATE_ALL, active_only: bool = True,
                today: dt.date | None = None, warn_days: int = 60, offset: int = 0, limit: int | None = None,
                ex: Executor | None = None) -> list[dict[str, Any]]:
        source = SOURCES[key]
        where, params = _where(source, search, state, active_only, today or dt.date.today(), warn_days)
        sql = f"SELECT x.* FROM ({source.sql}) x{where}{ORDER}"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def count(self, key: str, search: str = "", state: str = STATE_ALL, active_only: bool = True,
              today: dt.date | None = None, warn_days: int = 60, ex: Executor | None = None) -> int:
        source = SOURCES[key]
        where, params = _where(source, search, state, active_only, today or dt.date.today(), warn_days)
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM ({source.sql}) x{where}", params))

    def state_counts(self, key: str, search: str = "", active_only: bool = True, today: dt.date | None = None,
                     warn_days: int = 60, ex: Executor | None = None) -> dict[str, int]:
        """أعداد الحالات (للكروت والفلاتر): الكلّ · منتهية · قريبة · سارية · بلا تاريخ — دون فلتر الحالة نفسه."""
        source = SOURCES[key]
        today = today or dt.date.today()
        where, params = _where(source, search, STATE_ALL, active_only, today, warn_days)
        row = self._x(ex).fetch_one(
            "SELECT count(*) AS total, "
            "count(*) FILTER (WHERE x.end_date < %s) AS expired, "
            "count(*) FILTER (WHERE x.end_date >= %s AND x.end_date <= %s) AS soon, "
            "count(*) FILTER (WHERE x.end_date > %s) AS ok, "
            "count(*) FILTER (WHERE x.end_date IS NULL) AS none "
            f"FROM ({source.sql}) x{where}",
            [today, today, today + dt.timedelta(days=int(warn_days)), today + dt.timedelta(days=int(warn_days)), *params])
        return {k: int(row[k] or 0) for k in ("total", "expired", "soon", "ok", "none")}


__all__ = ["NotificationRepository", "SOURCES", "Source", "INACTIVE_STATUS", "STATE_ALL", "STATE_EXPIRED", "STATE_SOON",
           "STATE_OK", "STATE_NONE"]
