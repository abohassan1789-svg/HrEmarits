"""أوامر SQL لشاشة «السيارات» (المرحلة 5) — الجدول ``hr.vehicles`` (الأكسس: ``TbCAR``، الشاشة ``FCar``).

* الجدول بلا أعمدة محسوبة: الأيام المتبقّية = تاريخ النهاية − اليوم، وتُحسب في الخدمة (والتقارير بنفس القاعدة).
* «أقرب انتهاء» لكلّ سيارة: أصغر تاريخ نهاية بين الوثائق الخمس (``LATERAL`` على ``VALUES``).
* القائمة: بحث «يحتوي» في الاسم والنوع واللوحة والسائق، وفلتر نوع المركبة (قائمة الأكسس ``sr2``)، وفلتر الحالة
  (تنتهي قريبًا / منتهية) — ``LIMIT/OFFSET`` لقاعدة «أوّل 300 + عرض المزيد».
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة؛ وقيم المستخدم بارامترات دائمًا.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.versioning import version_clause
from app.services.lookup_source import like_pattern

WRITABLE = ("entry_no", "vehicle_name", "vehicle_type", "plate_no", "category", "emirate", "model_year", "driver_name",
            "insurance_company", "license_start_date", "license_end_date", "insurance_start_date",
            "insurance_end_date", "ad_permit_start_date", "ad_permit_end_date", "food_permit_start_date",
            "food_permit_end_date", "driving_license_end_date")
PLAIN_COLUMNS: tuple[str, ...] = ("id", *WRITABLE, "row_version")
# (مفتاح الوثيقة، عمود تاريخ النهاية) — بترتيب التقارير
END_COLUMNS = (("license", "license_end_date"), ("insurance", "insurance_end_date"),
               ("ad", "ad_permit_end_date"), ("food", "food_permit_end_date"),
               ("driving", "driving_license_end_date"))
STATUS_SOON, STATUS_EXPIRED = "soon", "expired"

_ENDS_VALUES = ", ".join(f"('{key}', v.{column})" for key, column in END_COLUMNS)
_SELECT = (f"SELECT v.id, v.entry_no, v.vehicle_name, v.vehicle_type, v.plate_no, v.category, v.emirate, v.model_year, "
           "v.driver_name, v.insurance_company, v.license_start_date, v.license_end_date, v.insurance_start_date, "
           "v.insurance_end_date, v.ad_permit_start_date, v.ad_permit_end_date, v.food_permit_start_date, "
           "v.food_permit_end_date, v.driving_license_end_date, v.row_version, n.doc_key AS near_key, "
           "n.end_date AS near_date")
_FROM = (" FROM hr.vehicles v LEFT JOIN LATERAL (SELECT t.k AS doc_key, t.d AS end_date FROM "
         f"(VALUES {_ENDS_VALUES}) AS t(k, d) WHERE t.d IS NOT NULL ORDER BY t.d, t.k LIMIT 1) n ON true")
ORDER = " ORDER BY v.entry_no, v.id"


def list_filter(search: str = "", vehicle_type: str | None = None, status: str | None = None,
                today: dt.date | None = None, warn_days: int = 60) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    text = " ".join((search or "").split())
    if text:
        pattern = like_pattern(text)
        parts.append("(v.vehicle_name ILIKE %s OR v.vehicle_type ILIKE %s OR v.plate_no ILIKE %s "
                     "OR v.driver_name ILIKE %s OR v.insurance_company ILIKE %s)")
        params += [pattern] * 5
    if vehicle_type:
        parts.append("v.vehicle_type = %s")
        params.append(vehicle_type)
    today = today or dt.date.today()
    if status == STATUS_EXPIRED:
        parts.append("n.end_date < %s")
        params.append(today)
    elif status == STATUS_SOON:
        parts.append("n.end_date >= %s AND n.end_date <= %s")
        params += [today, today + dt.timedelta(days=int(warn_days))]
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


class VehicleRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def get(self, vehicle_id: int, ex: Executor | None = None, for_update: bool = False) -> dict[str, Any] | None:
        if for_update:
            self._x(ex).fetch_one("SELECT id FROM hr.vehicles WHERE id = %s FOR UPDATE", [vehicle_id])
        return self._x(ex).fetch_one(f"{_SELECT}{_FROM} WHERE v.id = %s", [vehicle_id])

    def snapshot(self, vehicle_id: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(f"SELECT {', '.join(PLAIN_COLUMNS)} FROM hr.vehicles WHERE id = %s", [vehicle_id])

    def listing(self, search: str = "", vehicle_type: str | None = None, status: str | None = None,
                today: dt.date | None = None, warn_days: int = 60, offset: int = 0, limit: int | None = None,
                ex: Executor | None = None) -> list[dict[str, Any]]:
        where, params = list_filter(search, vehicle_type, status, today, warn_days)
        sql = f"{_SELECT}{_FROM}{where}{ORDER}"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def count(self, search: str = "", vehicle_type: str | None = None, status: str | None = None,
              today: dt.date | None = None, warn_days: int = 60, ex: Executor | None = None) -> int:
        where, params = list_filter(search, vehicle_type, status, today, warn_days)
        return int(self._x(ex).fetch_value(f"SELECT count(*){_FROM}{where}", params))

    def status_counts(self, today: dt.date, warn_days: int = 60, ex: Executor | None = None) -> dict[str, Any]:
        """عدد السيارات (للفلاتر: الكلّ · تنتهي قريبًا · منتهية) وعدد الوثائق المنتهية والقريبة (للبطاقتين ②③)."""
        soon_to = today + dt.timedelta(days=int(warn_days))
        cars = self._x(ex).fetch_one(
            f"SELECT count(*) AS total, count(*) FILTER (WHERE n.end_date < %s) AS expired_cars, "
            f"count(*) FILTER (WHERE n.end_date >= %s AND n.end_date <= %s) AS soon_cars{_FROM}",
            [today, today, soon_to])
        docs = self._x(ex).fetch_one(
            "SELECT count(*) FILTER (WHERE t.d < %s) AS expired_docs, "
            "count(*) FILTER (WHERE t.d >= %s AND t.d <= %s) AS soon_docs FROM hr.vehicles v "
            f"CROSS JOIN LATERAL (VALUES {_ENDS_VALUES}) AS t(k, d) WHERE t.d IS NOT NULL",
            [today, today, soon_to])
        return {**cars, **docs}

    def attention(self, today: dt.date, warn_days: int = 60, ex: Executor | None = None) -> list[dict[str, Any]]:
        """الوثائق المنتهية أو التي تنتهي خلال ``warn_days`` (الأقدم أوّلًا) — لسطر البطاقتين ②③."""
        return self._x(ex).fetch_all(
            "SELECT v.id, v.vehicle_name, v.vehicle_type, v.plate_no, v.driver_name, t.k AS doc_key, t.d AS end_date "
            f"FROM hr.vehicles v CROSS JOIN LATERAL (VALUES {_ENDS_VALUES}) AS t(k, d) "
            "WHERE t.d IS NOT NULL AND t.d <= %s ORDER BY t.d, v.entry_no, v.id",
            [today + dt.timedelta(days=int(warn_days))])

    def types(self, ex: Executor | None = None) -> list[str]:
        """أنواع المركبات الموجودة (قائمة «نوع المركبة» في بحث الأكسس ``sr2``)."""
        rows = self._x(ex).fetch_all("SELECT DISTINCT vehicle_type FROM hr.vehicles WHERE vehicle_type IS NOT NULL "
                                     "AND btrim(vehicle_type) <> '' ORDER BY vehicle_type")
        return [r["vehicle_type"] for r in rows]

    def next_entry_no(self, ex: Executor | None = None) -> int:
        """أكبر رقم + 1 (أو 1) — كقيمة الأكسس الافتراضية ``DMax("[number]","TbCAR") + 1``."""
        return int(self._x(ex).fetch_value("SELECT COALESCE(max(entry_no), 0) + 1 FROM hr.vehicles"))

    def find_by_entry_no(self, entry_no: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one("SELECT id FROM hr.vehicles WHERE entry_no = %s LIMIT 1", [entry_no])

    def find_by_plate(self, plate_no: str, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(
            "SELECT id, vehicle_name, vehicle_type FROM hr.vehicles WHERE lower(btrim(plate_no)) = lower(btrim(%s)) "
            "LIMIT 1", [plate_no])

    # ---- الكتابة -------------------------------------------------------------
    def create(self, data: dict[str, Any], ex: Executor | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        sql = (f"INSERT INTO hr.vehicles ({', '.join(columns)}) "
               f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id")
        return int(self._x(ex).fetch_value(sql, [data[c] for c in columns]))

    def update(self, vehicle_id: int, data: dict[str, Any], ex: Executor | None = None,
               expected_version: int | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        clause, extra = version_clause(expected_version)
        sql = f"UPDATE hr.vehicles SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s{clause}"
        return self._x(ex).execute(sql, [data[c] for c in columns] + [vehicle_id] + extra)

    def delete(self, vehicle_id: int, ex: Executor | None = None, expected_version: int | None = None) -> int:
        clause, extra = version_clause(expected_version)
        return self._x(ex).execute(f"DELETE FROM hr.vehicles WHERE id = %s{clause}", [vehicle_id] + extra)


__all__ = ["VehicleRepository", "WRITABLE", "PLAIN_COLUMNS", "END_COLUMNS", "STATUS_SOON", "STATUS_EXPIRED",
           "list_filter"]
