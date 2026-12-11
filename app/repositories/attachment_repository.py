"""أوامر SQL للمرفقات (المرحلة 8-ب) — الجدول الفنّي ``core.attachments`` (السكريبت 0005).

* **الملف نفسه داخل القاعدة** (``content`` من نوع bytea)، ولا مسار ولا مجلّد (قرار المستخدم 2026-12-02).
* المرفق مربوط بالسجلّ باسم جدوله (``entity``، مثل ``hr.employees``) ورقمه (``record_id``).
* **القائمة والعدد دون المحتوى** (استعلام صغير واحد على الفهرس)، والمحتوى يُجلب عند الفتح أو التنزيل فقط —
  فلا يثقل فتح السجلّ عبر الشبكة.
كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة (``db.atomic()``).
"""

from __future__ import annotations

from typing import Any

from app.database.db import Database, Executor, get_db

_LIST_COLUMNS = ("id, entity, record_id, file_name, file_kind, mime_type, size_bytes, note, created_at, "
                 "created_by_name, row_version")


class AttachmentRepository:
    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def list_for(self, entity: str, record_id: int, ex: Executor | None = None) -> list[dict[str, Any]]:
        """مرفقات السجلّ دون محتواها — الأحدث أوّلًا."""
        return self._x(ex).fetch_all(
            f"SELECT {_LIST_COLUMNS} FROM core.attachments WHERE entity = %s AND record_id = %s "
            "ORDER BY created_at DESC, id DESC", [entity, record_id])

    def count_for(self, entity: str, record_id: int, ex: Executor | None = None) -> int:
        return int(self._x(ex).fetch_value(
            "SELECT count(*) FROM core.attachments WHERE entity = %s AND record_id = %s", [entity, record_id]))

    def counts_by_record(self, entity: str, ex: Executor | None = None) -> dict[int, int]:
        """عدد المرفقات لكلّ سجلّ في الجدول — استعلام واحد عند تحميل قائمة الشاشة (فلا استعلام عند التنقّل)."""
        rows = self._x(ex).fetch_all(
            "SELECT record_id, count(*) AS n FROM core.attachments WHERE entity = %s GROUP BY record_id", [entity])
        return {int(r["record_id"]): int(r["n"]) for r in rows}

    def names_for(self, entity: str, record_id: int, ex: Executor | None = None) -> set[str]:
        rows = self._x(ex).fetch_all(
            "SELECT file_name FROM core.attachments WHERE entity = %s AND record_id = %s", [entity, record_id])
        return {r["file_name"] for r in rows}

    def get(self, attachment_id: int, ex: Executor | None = None, with_content: bool = False,
            for_update: bool = False) -> dict[str, Any] | None:
        columns = _LIST_COLUMNS + (", sha256, content" if with_content else "")
        sql = f"SELECT {columns} FROM core.attachments WHERE id = %s"
        return self._x(ex).fetch_one(sql + (" FOR UPDATE" if for_update else ""), [attachment_id])

    def record_exists(self, entity: str, record_id: int, ex: Executor | None = None) -> bool:
        """``entity`` من قائمة الخدمة الثابتة فقط (لا يأتي من المستخدم)."""
        return bool(self._x(ex).fetch_value(f"SELECT EXISTS (SELECT 1 FROM {entity} WHERE id = %s)", [record_id]))

    # ---- الكتابة -------------------------------------------------------------
    def lock_record(self, ex: Executor, entity: str, record_id: int) -> None:
        """قفل استشاري لمرفقات السجلّ (أسماء الملفات دون تكرار إذا أرفق جهازان معًا)."""
        ex.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"core.attachments:{entity}:{record_id}"])

    def insert(self, ex: Executor, row: dict[str, Any]) -> int:
        keys = ("entity", "record_id", "file_name", "file_kind", "mime_type", "size_bytes", "sha256", "content",
                "note", "created_by_id", "created_by_name")
        return int(ex.fetch_value(
            f"INSERT INTO core.attachments ({', '.join(keys)}) VALUES ({', '.join(['%s'] * len(keys))}) RETURNING id",
            [row.get(k) for k in keys]))

    def set_note(self, ex: Executor, attachment_id: int, note: str | None) -> int:
        return ex.execute("UPDATE core.attachments SET note = %s, row_version = row_version + 1 WHERE id = %s",
                          [note, attachment_id])

    def delete(self, ex: Executor, attachment_id: int) -> int:
        return ex.execute("DELETE FROM core.attachments WHERE id = %s", [attachment_id])

    @staticmethod
    def delete_for_record(ex: Executor, entity: str, record_id: int) -> list[str]:
        """عند حذف السجلّ: تُحذف مرفقاته معه في المعاملة نفسها، ويُعاد أسماء ما حُذف."""
        rows = ex.fetch_all("DELETE FROM core.attachments WHERE entity = %s AND record_id = %s RETURNING file_name",
                            [entity, record_id])
        return [r["file_name"] for r in rows]


__all__ = ["AttachmentRepository"]
