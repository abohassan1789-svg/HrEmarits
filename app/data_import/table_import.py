"""نقل جداول من الأكسس إلى ``hr`` جدولًا جدولًا (شاشة بعد شاشة) مع المطابقة والتقرير.

* ``TableMap``: جدول الأكسس ← جدول ``hr``، وحقوله بالقاموس المعتمد (``DATA_DICTIONARY.md``) ونوع كلّ حقل.
* التنظيف كما تفعل الشاشة عند الحفظ: النصّ تُحذف مسافاته الزائدة، و«نعم/لا» الفارغ = لا.
* **السجلّات الشاذّة** (اسم فارغ أو مكرَّر) تُنقل بعلامة واضحة، ويُكتب بها تقرير — ولا يُسقط سجلّ أبدًا
  (حتى لا تنقطع إشارة إليه من جدول آخر).
* كلّ سجلّ أُضيف أو تغيّر يُكتب في سجلّ التعديلات («نقل من الأكسس»)، والعدّاد التلقائي يُضبط بعد أكبر رقم.
* المطابقة بعد النقل (في المعاملة نفسها): العدد، ثم كلّ سجلّ حقلًا حقلًا؛ وأيّ فرق = تراجع عن النقل كلّه.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from app.data_import.access_source import Source, SourceCopy
from app.database.db import Database
from app.services.audit_service import AuditService

TEXT, BOOL, INT = "text", "bool", "int"


class DataImportError(RuntimeError):
    """فشل النقل (الرسالة بالعربية) — ولم يتغيّر شيء في القاعدة."""


@dataclass(frozen=True)
class FieldMap:
    access: str
    column: str
    kind: str = TEXT


@dataclass(frozen=True)
class TableMap:
    access_table: str
    table: str                       # مثل "hr.departments"
    title: str                       # «الأقسام» — للتقرير
    entity_label: str                # «قسم» — لسجلّ التعديلات
    fields: tuple[FieldMap, ...]
    key: str = "id"                  # المفتاح (نفسه في الطرفين)
    unique_text: str | None = "name"  # عمود فريد بصرف النظر عن حالة الأحرف (أو None)

    @property
    def columns(self) -> list[str]:
        return [self.key] + [f.column for f in self.fields]


def _settings_map(access_table: str, table: str, title: str, label: str, name_field: str,
                  *extra: FieldMap) -> TableMap:
    return TableMap(access_table, table, title, label, (FieldMap(name_field, "name"), *extra))


# جداول الإعدادات الستّ (المرحلة 5، أوّل ما يُنقل).
SETTINGS_MAPS: tuple[TableMap, ...] = (
    _settings_map("TBDepart", "hr.departments", "الأقسام", "قسم", "departMent"),
    _settings_map("TBJop", "hr.professions", "المهن", "مهنة", "JoNA"),
    _settings_map("TBTypEMP", "hr.employment_types", "أنواع التعيين", "نوع تعيين", "Tuemp"),
    _settings_map("TBginsia", "hr.nationalities", "الجنسيات", "جنسية", "GinsiaT"),
    _settings_map("TBSTATus", "hr.employee_statuses", "حالات الموظف", "حالة موظف", "STU"),
    _settings_map("TbTYagaza", "hr.leave_types", "أنواع الأجازات", "نوع أجازة", "AgazaTy",
                  FieldMap("t6", "is_deducted", BOOL), FieldMap("t7", "is_not_deducted", BOOL)),
)

GROUPS: dict[str, tuple[TableMap, ...]] = {"settings": SETTINGS_MAPS}


def clean_value(value: Any, kind: str) -> Any:
    if kind == BOOL:
        return bool(value)
    if kind == INT:
        return None if value is None else int(value)
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


@dataclass
class TableResult:
    mapping: TableMap
    access_count: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    extra_in_pg: list[Any] = field(default_factory=list)      # أرقام في PostgreSQL ليست في الأكسس (تُترك)
    anomalies: list[str] = field(default_factory=list)
    diffs: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.diffs


@dataclass
class ImportResult:
    tables: list[TableResult]
    committed: bool
    report_path: Path | None = None

    @property
    def rows(self) -> int:
        return sum(t.access_count for t in self.tables)


def _read(source: Source, m: TableMap, result: TableResult) -> list[dict[str, Any]]:
    """صفوف الأكسس منظَّفة، بالسجلّات الشاذّة معلَّمة (لا يُسقط سجلّ)."""
    raw = source.rows(m.access_table, [m.key] + [f.access for f in m.fields], m.key)
    rows: list[dict[str, Any]] = []
    seen: dict[str, Any] = {}
    for values in raw:
        row = {m.key: int(values[0])}
        for f, value in zip(m.fields, values[1:]):
            row[f.column] = clean_value(value, f.kind)
        if m.unique_text:
            text = row.get(m.unique_text)
            if not text:
                row[m.unique_text] = f"بدون اسم {row[m.key]}"
                result.anomalies.append(f"السجلّ {row[m.key]}: الاسم فارغ في الأكسس ← «{row[m.unique_text]}»")
            folded = row[m.unique_text].casefold()
            if folded in seen:
                old = row[m.unique_text]
                row[m.unique_text] = f"{old} ({row[m.key]})"
                result.anomalies.append(f"السجلّ {row[m.key]}: الاسم «{old}» مكرَّر (مع السجلّ {seen[folded]}) "
                                        f"← «{row[m.unique_text]}»")
            seen[row[m.unique_text].casefold()] = row[m.key]
        rows.append(row)
    result.access_count = len(rows)
    return rows


def _import_table(tx, audit: AuditService, m: TableMap, rows: list[dict[str, Any]],  # noqa: ANN001 - Tx
                  result: TableResult) -> None:
    cols = m.columns
    select = ", ".join(cols)
    current = {r[m.key]: r for r in tx.fetch_all(f"SELECT {select} FROM {m.table}")}
    source_ids = {r[m.key] for r in rows}
    result.extra_in_pg = sorted(k for k in current if k not in source_ids)
    if m.unique_text:                    # اسم أُدخل من البرنامج برقم آخر يتعارض مع اسم من الأكسس
        by_name = {str(r[m.unique_text]).casefold(): k for k, r in current.items() if r.get(m.unique_text)}
        for row in rows:
            other = by_name.get(row[m.unique_text].casefold())
            if other is not None and other != row[m.key] and other not in source_ids:
                raise DataImportError(
                    f"{m.title}: الاسم «{row[m.unique_text]}» (رقم {row[m.key]} في الأكسس) مسجَّل في البرنامج "
                    f"برقم {other} — عدِّل أحدهما ثم أعد النقل.")
    updates = [c for c in cols if c != m.key]
    sql = (f"INSERT INTO {m.table} ({select}) VALUES ({', '.join(['%s'] * len(cols))}) "
           f"ON CONFLICT ({m.key}) DO UPDATE SET {', '.join(f'{c} = EXCLUDED.{c}' for c in updates)}")
    pending = []
    for row in rows:
        before = current.get(row[m.key])
        if before is not None and all(before[c] == row[c] for c in cols):
            result.unchanged += 1
            continue
        if before is not None and m.unique_text:     # يُفرَّغ الاسم مؤقّتًا حتى لا يصطدم بتبديل بين سجلّين
            tx.execute(f"UPDATE {m.table} SET {m.unique_text} = %s WHERE {m.key} = %s",
                       [f"__import_{row[m.key]}", row[m.key]])
        pending.append((row, before))
    for row, before in pending:
        tx.execute(sql, [row[c] for c in cols])
        after = tx.fetch_one(f"SELECT {select}, row_version FROM {m.table} WHERE {m.key} = %s", [row[m.key]])
        if before is None:
            result.inserted += 1
        else:
            result.updated += 1
        audit.record(tx, action="create" if before is None else "update", entity=m.table, entity_id=row[m.key],
                     entity_label=m.entity_label, record_label=str(row.get(m.unique_text or m.key)),
                     before=before, after=after, extra={"source": f"نقل من الأكسس [{m.access_table}]"})
    tx.execute(f"SELECT setval(pg_get_serial_sequence('{m.table}', '{m.key}'), "
               f"GREATEST((SELECT COALESCE(max({m.key}), 0) FROM {m.table}), 1))")


def _reconcile(tx, m: TableMap, rows: list[dict[str, Any]], result: TableResult) -> None:  # noqa: ANN001
    """بعد النقل: كلّ سجلّ من الأكسس موجود برقمه وحقوله كما هي."""
    cols = m.columns
    stored = {r[m.key]: r for r in tx.fetch_all(f"SELECT {', '.join(cols)} FROM {m.table}")}
    present = [r for r in rows if r[m.key] in stored]
    if len(present) != len(rows):
        missing = sorted({r[m.key] for r in rows} - set(stored))
        result.diffs.append(f"العدد: في الأكسس {len(rows)} وفي PostgreSQL {len(present)} — الناقص: {missing}")
    for row in present:
        for c in cols:
            if stored[row[m.key]][c] != row[c]:
                result.diffs.append(f"السجلّ {row[m.key]}، الحقل {c}: الأكسس «{row[c]}» ≠ PostgreSQL "
                                    f"«{stored[row[m.key]][c]}»")


def run_import(db: Database, source: Source, maps: Sequence[TableMap], copy: SourceCopy | None = None,
               report_dir: Path | None = None, target_label: str = "") -> ImportResult:
    """ينقل الجداول في معاملة واحدة ثم يطابق؛ وإن لم يطابق شيء يتراجع ويُطلق ``DataImportError``."""
    missing = [m.access_table for m in maps if m.access_table not in source.table_names()]
    if missing:
        raise DataImportError(f"جداول غير موجودة في ملف الأكسس: {', '.join(missing)}")
    results = [TableResult(m) for m in maps]
    data = [_read(source, m, r) for m, r in zip(maps, results)]
    audit = AuditService(db)
    committed = False
    try:
        with db.atomic() as tx:
            for m, rows, r in zip(maps, data, results):
                _import_table(tx, audit, m, rows, r)
            for m, rows, r in zip(maps, data, results):
                _reconcile(tx, m, rows, r)
            if not all(r.ok for r in results):
                raise DataImportError("المطابقة لم تنجح — تُرُوجِع عن النقل كلّه.")
        committed = True
    finally:
        result = ImportResult(results, committed)
        if report_dir is not None:
            result.report_path = write_report(result, Path(report_dir), copy, target_label)
    return result


def write_report(result: ImportResult, folder: Path, copy: SourceCopy | None, target_label: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = folder / f"نقل_الأكسس_{stamp}.md"
    lines = ["# تقرير نقل البيانات من الأكسس", "",
             f"- الوقت: {dt.datetime.now():%d/%m/%Y %H:%M}",
             f"- القاعدة: {target_label or '—'}",
             f"- النتيجة: {'✓ نُقل واعتُمد' if result.committed else '✗ تُرُوجِع عن النقل؛ لم يتغيّر شيء'}"]
    if copy is not None:
        lines += [f"- الملف الأصلي (لم يُفتح): `{copy.original}`", f"- النسخة المقروءة: `{copy.copy}`",
                  f"- البصمة SHA-256: `{copy.sha256}`"]
    lines += ["", "| الجدول | الأكسس | في الأكسس | أُضيف | حُدِّث | كما هو | المطابقة |", "|---|---|---|---|---|---|---|"]
    for t in result.tables:
        lines.append(f"| {t.mapping.title} (`{t.mapping.table}`) | `{t.mapping.access_table}` | {t.access_count} | "
                     f"{t.inserted} | {t.updated} | {t.unchanged} | {'✓' if t.ok else '✗'} |")
    for t in result.tables:
        notes = ([f"- شاذّ: {a}" for a in t.anomalies] + [f"- فرق: {d}" for d in t.diffs]
                 + ([f"- أرقام في البرنامج ليست في الأكسس (تُركت): {t.extra_in_pg}"] if t.extra_in_pg else []))
        if notes:
            lines += ["", f"## {t.mapping.title}", *notes]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


__all__ = ["FieldMap", "TableMap", "SETTINGS_MAPS", "GROUPS", "DataImportError", "ImportResult", "TableResult",
           "run_import", "clean_value", "write_report"]
