"""أوامر SQL لسجلّ التعديلات ``sec.audit_log`` (إضافة وقراءة فقط؛ والقاعدة تمنع التعديل والحذف).

منقول من Itec، وأُضيف إليه الاستعلام ``list_entries`` لشاشة «سجلّ التعديلات» الجديدة
(تصفية بالتاريخ والمستخدم ونوع العملية ونوع السجلّ وكلمة بحث).
"""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from app.database.db import Database, Executor, get_db


class AuditRepository:
    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    def insert(self, ex: Executor, row: dict[str, Any]) -> int:
        """يجب أن يُمرَّر ``Tx`` العملية نفسها (المعاملة نفسها)."""
        result = ex.fetch_one(
            "INSERT INTO sec.audit_log (user_id, username, action, entity, entity_label, entity_id, "
            "record_label, details, device_name) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            [row.get("user_id"), row.get("username"), row["action"], row["entity"], row.get("entity_label"),
             None if row.get("entity_id") is None else str(row["entity_id"]), row.get("record_label"),
             Jsonb(row.get("details") or {}), row.get("device_name")],
        )
        return int(result["id"])

    def list_for(self, entity: str, entity_id: Any, ex: Executor | None = None) -> list[dict]:
        return (ex or self.db).fetch_all(
            "SELECT * FROM sec.audit_log WHERE entity=%s AND entity_id=%s ORDER BY occurred_at DESC, id DESC",
            [entity, str(entity_id)])

    def last_change(self, entity: str, entity_id: Any, actions: tuple[str, ...] | None = None,
                    ex: Executor | None = None) -> dict | None:
        """آخر تعديل على السجلّ (من، ومتى، ومن أيّ جهاز) — لرسالة «عُدِّل من جهاز آخر»."""
        sql = ("SELECT action, username, occurred_at, device_name FROM sec.audit_log "
               "WHERE entity = %s AND entity_id = %s")
        params: list[Any] = [entity, str(entity_id)]
        if actions:
            sql += " AND action = ANY(%s)"
            params.append(list(actions))
        return (ex or self.db).fetch_one(sql + " ORDER BY occurred_at DESC, id DESC LIMIT 1", params)

    # ---- شاشة «سجلّ التعديلات» -------------------------------------------------
    def list_entries(self, user_id: int | None = None, action: str | None = None, entity: str | None = None,
                     date_from=None, date_to=None, keyword: str = "", limit: int = 1000,  # noqa: ANN001 - date
                     ex: Executor | None = None) -> list[dict]:
        """السطور الأحدث أوّلًا، مع الاسم الكامل للمستخدم."""
        sql = ("SELECT a.id, a.occurred_at, a.user_id, a.username, a.action, a.entity, a.entity_label, "
               "a.entity_id, a.record_label, a.details, a.device_name, u.full_name "
               "FROM sec.audit_log a LEFT JOIN sec.app_users u ON u.id = a.user_id")
        clauses: list[str] = []
        params: list[Any] = []
        if user_id is not None:
            clauses.append("a.user_id = %s")
            params.append(user_id)
        if action:
            clauses.append("a.action = %s")
            params.append(action)
        if entity:
            clauses.append("a.entity = %s")
            params.append(entity)
        if date_from is not None:
            clauses.append("a.occurred_at >= %s")
            params.append(date_from)
        if date_to is not None:
            clauses.append("a.occurred_at < %s::date + 1")
            params.append(date_to)
        if keyword.strip():
            clauses.append("(a.username ILIKE %s OR u.full_name ILIKE %s OR a.record_label ILIKE %s "
                           "OR a.entity_label ILIKE %s OR a.device_name ILIKE %s)")
            like = f"%{keyword.strip()}%"
            params += [like] * 5
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY a.occurred_at DESC, a.id DESC LIMIT %s"
        params.append(limit)
        return (ex or self.db).fetch_all(sql, params)

    def list_entity_kinds(self, ex: Executor | None = None) -> list[dict]:
        """أنواع السجلّات الموجودة في السجلّ (لقائمة التصفية): الجدول واسمه بالعربية."""
        return (ex or self.db).fetch_all(
            "SELECT entity, MAX(entity_label) AS entity_label FROM sec.audit_log "
            "GROUP BY entity ORDER BY MAX(entity_label), entity")
