"""أوامر SQL للنسخ الاحتياطي — الجدول ``core.backup_logs`` (السكريبت 0006). منقول من HrGAD.

هذه الطبقة تقرأ وتكتب **معلومات** النسخ فقط، ولا تنشئ ملفّ نسخة ولا تقرؤه ولا تحذفه — فالملفّات من شأن الخدمة.
"""

from __future__ import annotations

from typing import Any

from app.database.db import Database, get_db

_LIST_SQL = (
    "SELECT b.id, b.backup_type, b.file_name, b.file_path, b.status, b.error_message, b.created_at, "
    "b.created_by, u.username AS created_by_name "
    "FROM core.backup_logs b LEFT JOIN sec.app_users u ON u.id = b.created_by"
)


class BackupRepository:
    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    # ---- الكتابة -------------------------------------------------------------
    def insert_log(self, backup_type: str, file_name: str | None, file_path: str | None, status: str,
                   error_message: str | None = None, created_by: int | None = None) -> dict[str, Any] | None:
        """يضيف صفّ محاولة نسخ واحدة ويُعيد رقمه ووقته."""
        return self.db.fetch_one(
            "INSERT INTO core.backup_logs (backup_type, file_name, file_path, status, error_message, created_by) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, created_at",
            [backup_type, file_name, file_path, status, error_message, created_by])

    def delete_log(self, log_id: int) -> None:
        self.db.execute("DELETE FROM core.backup_logs WHERE id = %s", [log_id])

    # ---- القراءة -------------------------------------------------------------
    def list_logs(self, limit: int = 500) -> list[dict[str, Any]]:
        """صفوف السجلّ — الأحدث أوّلًا."""
        return self.db.fetch_all(f"{_LIST_SQL} ORDER BY b.id DESC LIMIT %s", [int(limit)])

    def get_log(self, log_id: int) -> dict[str, Any] | None:
        return self.db.fetch_one(f"{_LIST_SQL} WHERE b.id = %s", [log_id])

    def has_successful_backup_today(self, backup_type: str) -> bool:
        """هل تمّت نسخة **ناجحة** من هذا النوع اليوم؟ (المحاولة الفاشلة لا تمنع إعادة المحاولة.)"""
        return self.db.fetch_one(
            "SELECT 1 FROM core.backup_logs WHERE backup_type = %s AND status = 'success' "
            "AND created_at >= date_trunc('day', now()) LIMIT 1", [backup_type]) is not None

    def oldest_success_logs(self, keep: int) -> list[dict[str, Any]]:
        """النسخ الناجحة الزائدة عن أحدث ``keep`` نسخة (هي التي تُحذف عند تطبيق الحدّ الأقصى).
        المحاولة الفاشلة لا تُحسب ولا تتسبّب في حذف نسخة حقيقية."""
        if keep is None or keep <= 0:
            return []
        return self.db.fetch_all(
            "SELECT id, file_path, file_name FROM core.backup_logs "
            "WHERE status = 'success' AND file_path IS NOT NULL ORDER BY id DESC OFFSET %s", [int(keep)])
