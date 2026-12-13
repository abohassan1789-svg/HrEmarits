"""قراءة بيانات الأكسس من **نسخة** من الملف عبر مشغّل Microsoft Access ODBC (للقراءة فقط).

الملف الأصلي (في ``Rev1`` أو حيث يعمل المستخدمون) لا يُفتح أبدًا: تُنسخ منه نسخة إلى مجلّد عمل، ويُتحقّق
من أنّ بصمة النسخة (SHA-256) هي بصمة الأصل نفسها، ثم تُقرأ النسخة وحدها.
"""

from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Protocol, Sequence

ACCESS_DRIVER = "Microsoft Access Driver (*.mdb, *.accdb)"


class AccessSourceError(RuntimeError):
    """خطأ في قراءة ملف الأكسس (الرسالة بالعربية)."""


def driver_available() -> bool:
    try:
        import pyodbc
    except ImportError:
        return False
    return ACCESS_DRIVER in pyodbc.drivers()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class SourceCopy:
    original: Path      # الملف الأصلي (لا يُفتح)
    copy: Path          # النسخة التي تُقرأ
    sha256: str
    modified: datetime  # وقت آخر تعديل للأصل


def make_working_copy(original: Path, work_root: Path) -> SourceCopy:
    """ينسخ ملف الأكسس إلى مجلّد عمل جديد ويتحقّق من تطابق البصمة."""
    original = Path(original)
    if not original.is_file():
        raise AccessSourceError(f"ملف الأكسس غير موجود: {original}")
    lock = original.with_suffix(".laccdb")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = Path(work_root) / stamp
    n = 1
    while folder.exists():               # تشغيلان في الثانية نفسها (نقل المجموعات واحدةً بعد واحدة)
        n += 1
        folder = Path(work_root) / f"{stamp}_{n}"
    folder.mkdir(parents=True, exist_ok=False)
    target = folder / original.name
    before = file_sha256(original)
    shutil.copy2(original, target)
    after_copy = file_sha256(target)
    if before != after_copy or file_sha256(original) != before:
        raise AccessSourceError("تغيّر ملف الأكسس أثناء النسخ (هل يعمل عليه أحد الآن؟) — أعد المحاولة بعد إغلاقه.")
    modified = datetime.fromtimestamp(original.stat().st_mtime, tz=timezone.utc)
    if lock.exists():
        # ملف القفل يعني أنّ الملف مفتوح الآن؛ النسخة سليمة البصمة، لكن قد لا تضمّ آخر ما لم يُحفظ.
        (folder / "تنبيه_الملف_كان_مفتوحا.txt").write_text(
            "كان ملف الأكسس مفتوحًا لحظة النسخ (يوجد ملف .laccdb).\n", encoding="utf-8")
    return SourceCopy(original=original, copy=target, sha256=before, modified=modified)


class Source(Protocol):
    """مصدر البيانات (ملف أكسس حقيقي أو مصدر تجريبي في الاختبارات)."""

    def table_names(self) -> set[str]: ...
    def column_names(self, table: str) -> list[str]: ...
    def count(self, table: str) -> int: ...
    def rows(self, table: str, columns: Sequence[str], order_by: str | None) -> list[tuple]: ...
    def sums(self, table: str, columns: Sequence[tuple[str, str]]) -> dict[str, Any]: ...


def _b(name: str) -> str:
    """اسم بين قوسين مربّعين (أسماء الأكسس فيها شرطة ومسافة وأرقام في أوّلها)."""
    if "]" in name:
        raise AccessSourceError(f"اسم غير مدعوم في الأكسس: {name!r}")
    return f"[{name}]"


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    return value


class AccessSource:
    """قراءة ملف أكسس (نسخة) للقراءة فقط."""

    def __init__(self, path: Path) -> None:
        import pyodbc

        if not driver_available():
            raise AccessSourceError(f"مشغّل «{ACCESS_DRIVER}» غير مثبَّت على الجهاز.")
        self.path = Path(path)
        self._conn = pyodbc.connect(f"DRIVER={{{ACCESS_DRIVER}}};DBQ={self.path};ReadOnly=1", autocommit=True)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "AccessSource":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def table_names(self) -> set[str]:
        cur = self._conn.cursor()
        return {r.table_name for r in cur.tables(tableType="TABLE") if not r.table_name.startswith("MSys")}

    def column_names(self, table: str) -> list[str]:
        cur = self._conn.cursor()
        cols = sorted(cur.columns(table=table), key=lambda c: c.ordinal_position)
        return [c.column_name for c in cols]

    def count(self, table: str) -> int:
        return int(self._conn.cursor().execute(f"SELECT COUNT(*) FROM {_b(table)}").fetchone()[0])

    def rows(self, table: str, columns: Sequence[str], order_by: str | None) -> list[tuple]:
        sql = f"SELECT {', '.join(_b(c) for c in columns)} FROM {_b(table)}"
        if order_by:
            sql += f" ORDER BY {_b(order_by)}"
        return [tuple(_plain(v) for v in r) for r in self._conn.cursor().execute(sql).fetchall()]

    def sums(self, table: str, columns: Sequence[tuple[str, str]]) -> dict[str, Any]:
        """إجماليات يحسبها الأكسس نفسه: SUM للحقل الرقمي، وعدد «نعم» لحقل نعم/لا."""
        if not columns:
            return {}
        parts = []
        for name, kind in columns:
            parts.append(f"SUM(IIF({_b(name)}, 1, 0))" if kind == "bool" else f"SUM({_b(name)})")
        row = self._conn.cursor().execute(f"SELECT {', '.join(parts)} FROM {_b(table)}").fetchone()
        return {name: _plain(v) for (name, _), v in zip(columns, row)}


class MemorySource:
    """مصدر في الذاكرة بالشكل نفسه (للاختبارات): {جدول: (أسماء الحقول، الصفوف)}."""

    def __init__(self, tables: dict[str, tuple[Sequence[str], Iterable[Sequence[Any]]]]) -> None:
        self._t = {name: (list(cols), [tuple(r) for r in rows]) for name, (cols, rows) in tables.items()}

    def table_names(self) -> set[str]:
        return set(self._t)

    def column_names(self, table: str) -> list[str]:
        return list(self._t[table][0])

    def count(self, table: str) -> int:
        return len(self._t[table][1])

    def rows(self, table: str, columns: Sequence[str], order_by: str | None) -> list[tuple]:
        cols, data = self._t[table]
        idx = [cols.index(c) for c in columns]
        out = [tuple(r[i] for i in idx) for r in data]
        if order_by:
            k = cols.index(order_by)
            order = sorted(range(len(data)), key=lambda i: data[i][k])
            out = [out[i] for i in order]
        return out

    def sums(self, table: str, columns: Sequence[tuple[str, str]]) -> dict[str, Any]:
        cols, data = self._t[table]
        result: dict[str, Any] = {}
        for name, kind in columns:
            vals = [r[cols.index(name)] for r in data]
            if kind == "bool":
                result[name] = sum(1 for v in vals if v) if data else None
            else:
                nums = [v for v in vals if v is not None]
                result[name] = sum(nums) if nums else None
        return result
