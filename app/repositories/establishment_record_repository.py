"""أوامر SQL لشاشة «سجلات المنشأة» (المرحلة 5) — الجدول ``hr.establishment_records`` (الأكسس: ``TbSeglat2``، الشاشة ``Fseglat2``).

* الجدول بلا أعمدة محسوبة: الأيام المتبقّية = تاريخ النهاية − اليوم (تقرير ``REPALLNAF``)، وتُحسب في الخدمة.
* القائمة: بحث «يحتوي» في اسم السجلّ، وفلتر الحالة (تنتهي قريبًا / منتهية) — ``LIMIT/OFFSET`` لقاعدة «أوّل 300 + عرض المزيد».
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة؛ وقيم المستخدم بارامترات دائمًا.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.versioning import version_clause
from app.services.lookup_source import like_pattern

WRITABLE = ("name", "start_date", "end_date")
PLAIN_COLUMNS: tuple[str, ...] = ("id", *WRITABLE, "row_version")
STATUS_SOON, STATUS_EXPIRED = "soon", "expired"
_SELECT = "SELECT r.id, r.name, r.start_date, r.end_date, r.row_version FROM hr.establishment_records r"
ORDER = " ORDER BY r.id"


def list_filter(search: str = "", status: str | None = None, today: dt.date | None = None,
                warn_days: int = 60) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    text = " ".join((search or "").split())
    if text:
        parts.append("r.name ILIKE %s")
        params.append(like_pattern(text))
    today = today or dt.date.today()
    if status == STATUS_EXPIRED:
        parts.append("r.end_date < %s")
        params.append(today)
    elif status == STATUS_SOON:
        parts.append("r.end_date >= %s AND r.end_date <= %s")
        params += [today, today + dt.timedelta(days=int(warn_days))]
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


class EstablishmentRecordRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def get(self, record_id: int, ex: Executor | None = None, for_update: bool = False) -> dict[str, Any] | None:
        if for_update:
            self._x(ex).fetch_one("SELECT id FROM hr.establishment_records WHERE id = %s FOR UPDATE", [record_id])
        return self._x(ex).fetch_one(f"{_SELECT} WHERE r.id = %s", [record_id])

    def snapshot(self, record_id: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(
            f"SELECT {', '.join(PLAIN_COLUMNS)} FROM hr.establishment_records WHERE id = %s", [record_id])

    def listing(self, search: str = "", status: str | None = None, today: dt.date | None = None, warn_days: int = 60,
                offset: int = 0, limit: int | None = None, order: str = ORDER,
                ex: Executor | None = None) -> list[dict[str, Any]]:
        where, params = list_filter(search, status, today, warn_days)
        sql = f"{_SELECT}{where}{order}"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def count(self, search: str = "", status: str | None = None, today: dt.date | None = None, warn_days: int = 60,
              ex: Executor | None = None) -> int:
        where, params = list_filter(search, status, today, warn_days)
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM hr.establishment_records r{where}", params))

    def status_counts(self, today: dt.date, warn_days: int = 60, ex: Executor | None = None) -> dict[str, Any]:
        """عدد السجلات (للبطاقات ①②③ وللفلاتر): الكلّ · المنتهية · التي تنتهي خلال ``warn_days``."""
        return self._x(ex).fetch_one(
            "SELECT count(*) AS total, count(*) FILTER (WHERE r.end_date < %s) AS expired, "
            "count(*) FILTER (WHERE r.end_date >= %s AND r.end_date <= %s) AS soon FROM hr.establishment_records r",
            [today, today, today + dt.timedelta(days=int(warn_days))])

    def attention(self, today: dt.date, warn_days: int = 60, ex: Executor | None = None) -> list[dict[str, Any]]:
        """السجلات المنتهية أو التي تنتهي خلال ``warn_days`` (الأقدم أوّلًا) — لسطر البطاقتين ②③."""
        return self._x(ex).fetch_all(
            f"{_SELECT} WHERE r.end_date IS NOT NULL AND r.end_date <= %s ORDER BY r.end_date, r.id",
            [today + dt.timedelta(days=int(warn_days))])

    def find_by_name(self, name: str, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(
            "SELECT id, name FROM hr.establishment_records WHERE lower(btrim(name)) = lower(btrim(%s)) LIMIT 1", [name])

    # ---- الكتابة -------------------------------------------------------------
    def create(self, data: dict[str, Any], ex: Executor | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        sql = (f"INSERT INTO hr.establishment_records ({', '.join(columns)}) "
               f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id")
        return int(self._x(ex).fetch_value(sql, [data[c] for c in columns]))

    def update(self, record_id: int, data: dict[str, Any], ex: Executor | None = None,
               expected_version: int | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        clause, extra = version_clause(expected_version)
        sql = f"UPDATE hr.establishment_records SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s{clause}"
        return self._x(ex).execute(sql, [data[c] for c in columns] + [record_id] + extra)

    def delete(self, record_id: int, ex: Executor | None = None, expected_version: int | None = None) -> int:
        clause, extra = version_clause(expected_version)
        return self._x(ex).execute(f"DELETE FROM hr.establishment_records WHERE id = %s{clause}", [record_id] + extra)


__all__ = ["EstablishmentRecordRepository", "WRITABLE", "PLAIN_COLUMNS", "STATUS_SOON", "STATUS_EXPIRED", "list_filter"]
