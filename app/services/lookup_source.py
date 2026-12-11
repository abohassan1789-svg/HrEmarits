"""مصادر بيانات القوائم ونوافذ البحث — قاعدة «أوّل 300 + عرض المزيد» (قرار المستخدم 2026-12-11، الخطة 1-8).

* تُجلب الصفوف **صفحةً صفحة** (``PAGE_SIZE`` = 300): الصفحة الأولى عند الفتح، وزرّ «عرض المزيد» يجلب التالية.
* **البحث بالكتابة يجري في القاعدة كلّها** (``ILIKE '%نص%'`` مع ``LIMIT/OFFSET``)، لا في الصفوف المعروضة فقط؛
  و**أيّ جزء من النصّ** يُظهر كلّ ما يحتويه (لا ما يبدأ به فقط).
* **مجال البحث** (البديل 2 الذي اختاره المستخدم لنافذة البحث): «الكلّ» أو حقل واحد (الكود / الرقم الوظيفي /
  الاسم…) — كلّ حقل بحث له تعبير SQL ثابت يكتبه المبرمج (لا يأتي من المستخدم).
* مصدران: ``SqlLookupSource`` لجدول أو عرض في القاعدة، و``ListLookupSource`` لقائمة في الذاكرة (القوائم الصغيرة
  الجاهزة ونوافذ F1 القديمة) — بالواجهة نفسها، فتعمل النافذة والقائمة المنسدلة مع أيٍّ منهما.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

from app.database.db import Database, get_db

PAGE_SIZE = 300


@dataclass(frozen=True)
class SearchField:
    """حقل يُبحث فيه: مفتاحه، واسمه في زرّ مجال البحث، وتعبيره في SQL (يُحوَّل إلى نصّ)."""

    key: str
    label: str
    sql: str = ""                 # فارغ = اسم العمود نفسه (``key``)

    @property
    def expression(self) -> str:
        return self.sql or self.key


def like_pattern(text: str) -> str:
    """«يحتوي»: ``%نص%`` بعد تهريب محارف LIKE الخاصّة (``%`` و``_`` و``\\``) حتى تُبحث حرفيًّا."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class LookupSource:
    """الواجهة المشتركة: ``fetch`` صفحة، و``count`` عدد المطابق كلّه، و``get`` سجلّ برقمه،
    و``find_exact`` سجلّ بقيمة حقل (مثل الرقم الوظيفي المكتوب يدويًّا)."""

    id_key = "id"
    search_fields: Sequence[SearchField] = ()
    page_size = PAGE_SIZE

    def fetch(self, text: str = "", field: str | None = None, offset: int = 0,
              limit: int | None = None) -> list[dict[str, Any]]:
        raise NotImplementedError

    def count(self, text: str = "", field: str | None = None) -> int:
        raise NotImplementedError

    def get(self, record_id: Any) -> dict[str, Any] | None:
        raise NotImplementedError

    def find_exact(self, field: str, value: Any) -> list[dict[str, Any]]:
        raise NotImplementedError

    def field(self, key: str | None) -> SearchField | None:
        return next((f for f in self.search_fields if f.key == key), None)


class SqlLookupSource(LookupSource):
    """جدول أو عرض في القاعدة. ``table`` و``columns`` و``order_by`` و``where`` نصوص ثابتة يكتبها المبرمج؛
    وقيم المستخدم (نصّ البحث والرقم) تُمرَّر بارامترات دائمًا.

    ``columns``: أعمدة الـ SELECT (مثل ``"e.id, e.employee_no, d.name AS department"``)، و``table`` قد يكون
    ربطًا (``"hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id"``)."""

    def __init__(self, table: str, columns: str, search_fields: Sequence[SearchField], order_by: str,
                 id_column: str = "id", id_key: str = "id", where: str = "", where_params: Sequence[Any] = (),
                 db: Database | None = None, page_size: int = PAGE_SIZE) -> None:
        if not search_fields:
            raise ValueError("مصدر البحث يحتاج حقل بحث واحدًا على الأقلّ")
        self.table = table
        self.columns = columns
        self.search_fields = tuple(search_fields)
        self.order_by = order_by
        self.id_column = id_column
        self.id_key = id_key
        self.where = where
        self.where_params = list(where_params)
        self._db = db
        self.page_size = page_size

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _filter(self, text: str, field: str | None) -> tuple[str, list[Any]]:
        parts: list[str] = [f"({self.where})"] if self.where else []
        params: list[Any] = list(self.where_params)
        text = (text or "").strip()
        if text:
            chosen = self.field(field)
            fields = [chosen] if chosen is not None else list(self.search_fields)
            parts.append("(" + " OR ".join(f"({f.expression})::text ILIKE %s" for f in fields) + ")")
            params += [like_pattern(text)] * len(fields)
        return (" WHERE " + " AND ".join(parts)) if parts else "", params

    def fetch(self, text: str = "", field: str | None = None, offset: int = 0,
              limit: int | None = None) -> list[dict[str, Any]]:
        where, params = self._filter(text, field)
        sql = (f"SELECT {self.columns} FROM {self.table}{where} ORDER BY {self.order_by} "
               "LIMIT %s OFFSET %s")
        return self.db.fetch_all(sql, params + [limit or self.page_size, max(0, int(offset))])

    def count(self, text: str = "", field: str | None = None) -> int:
        where, params = self._filter(text, field)
        return int(self.db.fetch_value(f"SELECT count(*) FROM {self.table}{where}", params))

    def get(self, record_id: Any) -> dict[str, Any] | None:
        if record_id is None:
            return None
        return self.db.fetch_one(f"SELECT {self.columns} FROM {self.table} WHERE {self.id_column} = %s",
                                 [record_id])

    def find_exact(self, field: str, value: Any) -> list[dict[str, Any]]:
        chosen = self.field(field)
        if chosen is None:
            raise ValueError(f"حقل بحث غير معروف: {field}")
        where = f" AND ({self.where})" if self.where else ""
        return self.db.fetch_all(
            f"SELECT {self.columns} FROM {self.table} WHERE ({chosen.expression})::text = %s{where} "
            f"ORDER BY {self.order_by} LIMIT 2", [str(value).strip()] + self.where_params)


class ListLookupSource(LookupSource):
    """قائمة في الذاكرة بالواجهة نفسها. ``formatter`` (اختياري) يحوّل القيمة إلى النصّ الذي يُبحث فيه
    (كما تظهر في الجدول)؛ وحقول البحث الافتراضية = كلّ مفاتيح ``keys``."""

    def __init__(self, rows: Sequence[dict[str, Any]], keys: Sequence[str] | None = None,
                 search_fields: Sequence[SearchField] | None = None, id_key: str = "id",
                 formatter: Callable[[str, Any, dict], str] | None = None, page_size: int = PAGE_SIZE) -> None:
        self.rows = list(rows)
        self.id_key = id_key
        if search_fields is None:
            keys = list(keys) if keys is not None else (list(self.rows[0]) if self.rows else [])
            search_fields = [SearchField(k, k) for k in keys]
        self.search_fields = tuple(search_fields)
        self.formatter = formatter or (lambda _k, v, _r: "" if v is None else str(v))
        self.page_size = page_size

    def _matches(self, text: str, field: str | None) -> list[dict[str, Any]]:
        needle = (text or "").strip().casefold()
        if not needle:
            return self.rows
        chosen = self.field(field)
        keys = [chosen.key] if chosen is not None else [f.key for f in self.search_fields]
        return [r for r in self.rows
                if any(needle in str(self.formatter(k, r.get(k), r)).casefold() for k in keys)]

    def fetch(self, text: str = "", field: str | None = None, offset: int = 0,
              limit: int | None = None) -> list[dict[str, Any]]:
        offset = max(0, int(offset))
        return self._matches(text, field)[offset: offset + (limit or self.page_size)]

    def count(self, text: str = "", field: str | None = None) -> int:
        return len(self._matches(text, field))

    def get(self, record_id: Any) -> dict[str, Any] | None:
        return next((r for r in self.rows if r.get(self.id_key) == record_id), None)

    def find_exact(self, field: str, value: Any) -> list[dict[str, Any]]:
        wanted = str(value).strip()
        return [r for r in self.rows if str(r.get(field) if r.get(field) is not None else "") == wanted][:2]


__all__ = ["PAGE_SIZE", "SearchField", "LookupSource", "SqlLookupSource", "ListLookupSource", "like_pattern"]
