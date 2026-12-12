"""خدمة شاشة «عقود الشركة» (المرحلة 5) — بتصميم «سجلات المنشأة» نفسه بقرار المستخدم (القرار 31).

شاشة الأكسس ``F3aqqod`` على الجدول ``Tb3aqood`` ← ``hr.company_contracts`` (القاموس 3-7): اسم العقد + تاريخ
البداية + تاريخ النهاية (إشعار). لا حسابات في الشاشة؛ والحساب الوحيد في تقرير ``REPALLNAF3KK``:
**الأيام المتبقّية = تاريخ النهاية − تاريخ اليوم**، وتُحسب هنا.

* **اسم العقد** مطلوب ولا يتكرّر، **وتاريخ النهاية** مطلوب ولا يسبق البداية (قرار المستخدم؛ الأكسس لا يشترط شيئًا).
* **حالة العقد** كوثائق الموظف والسيارات: «سارية» · «باقٍ N يومًا» (≤ 60 يومًا) · «منتهية منذ N يومًا».
* **البطاقات الأربع**: عدد العقود · منتهية · تنتهي خلال 60 يومًا · المتبقّي للعقد المختار.
* **القائمة**: أوّل 300 + «عرض المزيد»؛ بحث «يحتوي» في الاسم وفلتر الحالة (الكلّ · تنتهي قريبًا · منتهية).
* كلّ عملية بصلاحيتها ``org.company_contracts.*``، وفي عقد التعديلات، وحماية التعديل المتزامن، والمرفقات تُحذف مع العقد.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.company_contract_repository import (PLAIN_COLUMNS, STATUS_EXPIRED, STATUS_SOON,
                                                              CompanyContractRepository)
from app.services.attachment_service import TARGETS, delete_record_attachments
from app.services.audit_service import AuditService
from app.services.concurrency import ConcurrencyGuard
from app.services.employee_service import EXPIRY_WARNING_DAYS, document_status
from app.services.errors import BusinessError
from app.services.lookup_source import PAGE_SIZE, SearchField, SqlLookupSource
from app.services.permission_service import PermissionService

PERM = "org.company_contracts"
ENTITY = "hr.company_contracts"
FIRST_PAGE = PAGE_SIZE           # أوّل 300 (قاعدة القوائم)
MORE_STEP = PAGE_SIZE            # «عرض المزيد» يزيد 300
WARN_DAYS = EXPIRY_WARNING_DAYS  # 60 يومًا
NAME_LIMIT = 100


@dataclass(frozen=True)
class Totals:
    """أرقام البطاقات الأربع وأعداد فلاتر القائمة."""

    records: int = 0                  # ① عدد العقود
    expired: int = 0                  # ② منتهية
    soon: int = 0                     # ③ تنتهي خلال 60 يومًا
    expired_text: str = ""
    soon_text: str = ""
    selected_left: int | None = None  # ④ المتبقّي للعقد المختار
    selected_name: str | None = None
    selected_end: dt.date | None = None


def days_left(end: dt.date | None, today: dt.date) -> int | None:
    """الأيام المتبقّية = تاريخ النهاية − تاريخ اليوم (بالسالب إن انتهى) — كتقرير ``REPALLNAF3KK`` في الأكسس."""
    return None if end is None else (end - today).days


def record_status(record: dict[str, Any] | None, today: dt.date) -> tuple[str, str, int | None]:
    """(النوع، النصّ، الأيام المتبقّية) لالعقد."""
    end = (record or {}).get("end_date")
    kind, text = document_status(end, today)
    return kind, text, days_left(end, today)


def day_phrase(left: int) -> str:
    return f"{left} يومًا" if left >= 0 else f"منتهٍ منذ {-left} يومًا"


class CompanyContractService:
    def __init__(self, db: Database | None = None, repository: CompanyContractRepository | None = None,
                 audit: AuditService | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or CompanyContractRepository(self.db)
        self.audit = audit or AuditService(self.db)
        self.guard = ConcurrencyGuard(self.db)

    @staticmethod
    def _require(action: str) -> None:
        PermissionService.require(f"{PERM}.{action}")

    @staticmethod
    def entity_label() -> str:
        return TARGETS[ENTITY].label

    # ---- القراءة -------------------------------------------------------------
    def get(self, record_id: int) -> dict[str, Any] | None:
        self._require("view")
        return self.repository.get(int(record_id))

    def listing(self, search: str = "", status: str | None = None, today: dt.date | None = None, offset: int = 0,
                limit: int | None = FIRST_PAGE) -> list[dict[str, Any]]:
        self._require("view")
        return self.repository.listing(search, status, today or dt.date.today(), WARN_DAYS, offset, limit)

    def count(self, search: str = "", status: str | None = None, today: dt.date | None = None) -> int:
        self._require("view")
        return self.repository.count(search, status, today or dt.date.today(), WARN_DAYS)

    def totals(self, record: dict[str, Any] | None = None, today: dt.date | None = None) -> Totals:
        """البطاقات الأربع (④ للعقد المعروض)."""
        self._require("view")
        today = today or dt.date.today()
        counts = self.repository.status_counts(today, WARN_DAYS)
        rows = self.repository.attention(today, WARN_DAYS)

        def phrase(items: list[dict[str, Any]]) -> str:
            return "، ".join(r["name"] or "" for r in items[:2]) + (" …" if len(items) > 2 else "")

        expired = [r for r in rows if r["end_date"] < today]
        soon = [r for r in rows if r["end_date"] >= today]
        left = days_left((record or {}).get("end_date"), today)
        return Totals(int(counts["total"]), int(counts["expired"]), int(counts["soon"]), phrase(expired), phrase(soon),
                      left, (record or {}).get("name") if left is not None else None,
                      (record or {}).get("end_date") if left is not None else None)

    def export_rows(self, search: str = "", status: str | None = None,
                    today: dt.date | None = None) -> list[dict[str, Any]]:
        self._require("export")
        return self.repository.listing(search, status, today or dt.date.today(), WARN_DAYS)

    def print_rows(self, search: str = "", status: str | None = None,
                   today: dt.date | None = None) -> list[dict[str, Any]]:
        """عقود «كشف عقود الشركة» بفلتر القائمة الحالي، مرتّبة بالأقرب انتهاءً (كلّها لا المعروض فقط)."""
        self._require("print")
        return self.repository.listing(search, status, today or dt.date.today(), WARN_DAYS,
                                       order=" ORDER BY r.end_date NULLS LAST, r.id")

    def lookup_source(self) -> SqlLookupSource:
        """نافذة البحث (F1): الرقم · اسم العقد · البداية · النهاية — أوّل 300 + «عرض المزيد»."""
        return SqlLookupSource(
            "hr.company_contracts r", "r.id, r.name, r.start_date, r.end_date",
            (SearchField("id", "الرقم", "r.id"), SearchField("name", "اسم العقد", "r.name")),
            order_by="r.id", id_column="r.id", db=self.db)

    # ---- التحقّق --------------------------------------------------------------
    @staticmethod
    def _date(value: Any, label: str) -> dt.date | None:
        if isinstance(value, dt.datetime):
            value = value.date()
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if not isinstance(value, dt.date):
            raise BusinessError(f"{label} غير صحيح.")
        return value

    def _clean(self, data: dict[str, Any]) -> dict[str, Any]:
        name = " ".join(str(data.get("name") or "").split())
        if not name:
            raise BusinessError("اسم العقد مطلوب.")
        if len(name) > NAME_LIMIT:
            raise BusinessError(f"اسم العقد أطول من المسموح ({NAME_LIMIT} حرفًا).")
        start = self._date(data.get("start_date"), "تاريخ البداية")
        end = self._date(data.get("end_date"), "تاريخ النهاية")
        if end is None:
            raise BusinessError("تاريخ النهاية مطلوب (هو تاريخ الإشعار).")
        if start and end < start:
            raise BusinessError("تاريخ النهاية قبل تاريخ البداية — صحّح التاريخين.")
        return {"name": name, "start_date": start, "end_date": end}

    def _check_unique(self, tx, name: str, exclude_id: int | None) -> None:  # noqa: ANN001 - Tx
        other = self.repository.find_by_name(name, ex=tx)
        if other is not None and other["id"] != exclude_id:
            raise BusinessError(f"اسم العقد «{other['name']}» مسجَّل من قبل — اسم العقد لا يتكرّر.")

    @staticmethod
    def _lock(tx) -> None:  # noqa: ANN001 - Tx
        tx.execute("LOCK TABLE hr.company_contracts IN SHARE ROW EXCLUSIVE MODE")     # الاسم بين الأجهزة

    @staticmethod
    def _label(snap: dict[str, Any]) -> str:
        return f"{snap['id']} · {snap['name'] or ''}".strip(" ·")

    # ---- إضافة / تعديل / حذف ---------------------------------------------------
    def create(self, data: dict[str, Any]) -> int:
        self._require("create")
        self._require("save")
        clean = self._clean(data)
        with self.db.atomic() as tx:
            self._lock(tx)
            self._check_unique(tx, clean["name"], None)
            record_id = self.repository.create(clean, ex=tx)
            after = self.repository.snapshot(record_id, ex=tx)
            self.audit.record(tx, action="create", entity=ENTITY, entity_id=record_id,
                              entity_label=self.entity_label(), record_label=self._label(after), after=after)
        return record_id

    def update(self, record_id: int, data: dict[str, Any], expected_version: int | None = None) -> None:
        self._require("edit")
        self._require("save")
        clean = self._clean(data)
        record_id = int(record_id)
        with self.db.atomic() as tx:
            self._lock(tx)
            self.repository.get(record_id, ex=tx, for_update=True)
            current = self.repository.snapshot(record_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=record_id)
            if current is None:
                raise BusinessError("العقد غير موجود.")
            self._check_unique(tx, clean["name"], record_id)
            changed = self.repository.update(record_id, clean, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, changed, expected_version, entity=ENTITY, entity_id=record_id)
            after = self.repository.snapshot(record_id, ex=tx)
            self.audit.record(tx, action="update", entity=ENTITY, entity_id=record_id,
                              entity_label=self.entity_label(), record_label=self._label(after), before=current,
                              after=after)

    def delete(self, record_id: int, expected_version: int | None = None) -> None:
        self._require("delete")
        record_id = int(record_id)
        with self.db.atomic() as tx:
            self.repository.get(record_id, ex=tx, for_update=True)
            current = self.repository.snapshot(record_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=record_id)
            if current is None:
                raise BusinessError("العقد غير موجود.")
            label = self._label(current)
            deleted = self.repository.delete(record_id, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, deleted, expected_version, entity=ENTITY, entity_id=record_id)
            delete_record_attachments(tx, ENTITY, record_id)        # المرفقات تُحذف مع العقد
            self.audit.record(tx, action="delete", entity=ENTITY, entity_id=record_id,
                              entity_label=self.entity_label(), record_label=label, before=current)


__all__ = ["CompanyContractService", "Totals", "PERM", "ENTITY", "FIRST_PAGE", "MORE_STEP", "WARN_DAYS",
           "NAME_LIMIT", "STATUS_SOON", "STATUS_EXPIRED", "PLAIN_COLUMNS", "days_left", "record_status", "day_phrase"]
