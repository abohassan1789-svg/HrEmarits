"""أوامر SQL لشاشات «الإعدادات» الستّ (المرحلة 5) — مستودع واحد لكلّ الجداول الصغيرة.

الأقسام · المهن · أنواع التعيين · الجنسيات · حالات الموظف · أنواع الأجازات: كلّها جدول فيه ``id`` و``name``
(فريد بصرف النظر عن حالة الأحرف) و``row_version``، و«أنواع الأجازات» فيها زيادةً «تخصم / لا تخصم من الراتب».

* وصف كلّ جدول في ``SettingsTable`` (اسمه، وأعمدته الإضافية، والجدول الذي يستعمله وعموده) — نصوص ثابتة يكتبها
  المبرمج؛ وقيم المستخدم بارامترات دائمًا.
* «الاستعمال» = عدد السجلّات التي تشير إلى القيمة (الموظفون، أو الأجازات لنوع الأجازة)، ويُعرض في القائمة
  وفي الشاشة، ويمنع الحذف.
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة (``db.atomic()``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.versioning import version_clause
from app.services.lookup_source import like_pattern


@dataclass(frozen=True)
class SettingsTable:
    """جدول من جداول الإعدادات وما يستعمله."""

    table: str                       # مثل "hr.departments"
    usage_table: str                 # الجدول الذي يشير إليه (مثل "hr.employees")
    usage_column: str                # عمود الإشارة فيه (مثل "department_id")
    extra_columns: tuple[str, ...] = ()   # أعمدة منطقية إضافية (أنواع الأجازات)
    name_max: int = 90               # varchar(90) في السكريبت 0006

    @property
    def columns(self) -> tuple[str, ...]:
        return ("id", "name", *self.extra_columns, "row_version")

    @property
    def writable(self) -> tuple[str, ...]:
        return ("name", *self.extra_columns)


class SettingsRepository:
    def __init__(self, spec: SettingsTable, db: Database | None = None) -> None:
        self.spec = spec
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def _select(self) -> str:
        s = self.spec
        cols = ", ".join(f"t.{c}" for c in s.columns)
        usage = f"(SELECT count(*) FROM {s.usage_table} u WHERE u.{s.usage_column} = t.id)"
        return f"SELECT {cols}, {usage} AS usage_count FROM {s.table} t"

    @staticmethod
    def _filter(text: str) -> tuple[str, list[Any]]:
        text = (text or "").strip()
        if not text:
            return "", []
        return " WHERE t.name ILIKE %s", [like_pattern(text)]       # أيّ جزء من الاسم

    def list_page(self, text: str = "", offset: int = 0, limit: int | None = None,
                  ex: Executor | None = None) -> list[dict[str, Any]]:
        """صفحة من القائمة بترتيب الرقم (``limit=None`` = الكلّ، للتصدير)."""
        where, params = self._filter(text)
        sql = f"{self._select()}{where} ORDER BY t.id"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def count(self, text: str = "", ex: Executor | None = None) -> int:
        where, params = self._filter(text)
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM {self.spec.table} t{where}", params))

    def get(self, record_id: int, ex: Executor | None = None, for_update: bool = False) -> dict[str, Any] | None:
        if for_update:      # FOR UPDATE لا يُستعمل مع الاستعلام الفرعي للعدد: يُقفل الصفّ أوّلًا ثم يُقرأ
            self._x(ex).fetch_one(f"SELECT id FROM {self.spec.table} WHERE id = %s FOR UPDATE", [record_id])
        return self._x(ex).fetch_one(f"{self._select()} WHERE t.id = %s", [record_id])

    def find_by_name(self, name: str, ex: Executor | None = None) -> dict[str, Any] | None:
        """بصرف النظر عن حالة الأحرف والمسافات في الطرفين (كالفهرس الفريد ``lower(name)``)."""
        return self._x(ex).fetch_one(
            f"SELECT id, name FROM {self.spec.table} WHERE lower(btrim(name)) = lower(btrim(%s))", [name])

    def usage_count(self, record_id: int, ex: Executor | None = None) -> int:
        s = self.spec
        return int(self._x(ex).fetch_value(
            f"SELECT count(*) FROM {s.usage_table} WHERE {s.usage_column} = %s", [record_id]))

    # ---- الكتابة -------------------------------------------------------------
    def create(self, data: dict[str, Any], ex: Executor | None = None) -> int:
        columns = [c for c in self.spec.writable if c in data]
        sql = (f"INSERT INTO {self.spec.table} ({', '.join(columns)}) "
               f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id")
        return int(self._x(ex).fetch_value(sql, [data[c] for c in columns]))

    def update(self, record_id: int, data: dict[str, Any], ex: Executor | None = None,
               expected_version: int | None = None) -> int:
        columns = [c for c in self.spec.writable if c in data]
        clause, extra = version_clause(expected_version)
        sql = (f"UPDATE {self.spec.table} SET {', '.join(f'{c} = %s' for c in columns)} "
               f"WHERE id = %s{clause}")
        return self._x(ex).execute(sql, [data[c] for c in columns] + [record_id] + extra)

    def delete(self, record_id: int, ex: Executor | None = None, expected_version: int | None = None) -> int:
        clause, extra = version_clause(expected_version)
        return self._x(ex).execute(f"DELETE FROM {self.spec.table} WHERE id = %s{clause}", [record_id] + extra)


__all__ = ["SettingsTable", "SettingsRepository"]
