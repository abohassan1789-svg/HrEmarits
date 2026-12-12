"""خدمة شاشة «السيارات» (المرحلة 5) — النموذج 1 من معرض السيارات (القرار 29).

شاشة الأكسس ``FCar`` «المركبات» على الجدول ``TbCAR`` ← ``hr.vehicles`` (القاموس 3-6). لا حسابات في شاشة الأكسس؛
والحساب الوحيد في تقارير الإشعارات الخمسة (``Report3``): **الأيام المتبقّية = تاريخ النهاية − تاريخ اليوم**
(للترخيص والتأمين وتصريح إعلان المركبة وتصريح نقل المواد الغذائية ورخصة القيادة) — وتُحسب هنا لكلّ وثيقة.

* **الرقم** يقترحه البرنامج (أكبر رقم + 1) ويمكن كتابته، ولا يتكرّر. **رقم اللوحة** مطلوب ولا يتكرّر (قرار المستخدم؛
  الأكسس لا يمنع التكرار)، **واسم السيارة** مطلوب. **اسم السائق** نصّ حرّ كالأكسس.
* **حالة الوثيقة** كملف الموظفين: «سارية» · «باقٍ N يومًا» (≤ 60 يومًا، برتقالي) · «منتهية منذ N يومًا» (أحمر).
* **البطاقات الأربع**: عدد السيارات · وثائق منتهية · وثائق تنتهي خلال 60 يومًا · أقرب انتهاء للسيارة المختارة.
* **القائمة**: أوّل 300 + «عرض المزيد»؛ بحث «يحتوي» (الاسم · النوع · اللوحة · السائق · شركة التأمين) وفلتر نوع المركبة
  (قائمة الأكسس ``sr2``) وفلتر الحالة (الكلّ · تنتهي قريبًا · منتهية).
* كلّ عملية بصلاحيتها ``org.vehicles.*``، وفي سجلّ التعديلات، وحماية التعديل المتزامن، والمرفقات تُحذف مع السجلّ.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.vehicle_repository import (END_COLUMNS, PLAIN_COLUMNS, STATUS_EXPIRED, STATUS_SOON,
                                                  VehicleRepository)
from app.services.attachment_service import TARGETS, delete_record_attachments
from app.services.audit_service import AuditService
from app.services.concurrency import ConcurrencyGuard
from app.services.employee_service import EXPIRED, EXPIRY_WARNING_DAYS, NONE, OK, SOON, document_status
from app.services.errors import BusinessError
from app.services.lookup_source import PAGE_SIZE, SearchField, SqlLookupSource
from app.services.permission_service import PermissionService

PERM = "org.vehicles"
ENTITY = "hr.vehicles"
FIRST_PAGE = PAGE_SIZE           # أوّل 300 (قاعدة القوائم)
MORE_STEP = PAGE_SIZE            # «عرض المزيد» يزيد 300
WARN_DAYS = EXPIRY_WARNING_DAYS  # 60 يومًا
LIMITS = {"vehicle_name": 50, "vehicle_type": 40, "plate_no": 20, "category": 30, "emirate": 30, "model_year": 12,
          "driver_name": 100, "insurance_company": 60}
LABELS = {"entry_no": "الرقم", "vehicle_name": "اسم السيارة", "vehicle_type": "نوع المركبة", "plate_no": "رقم اللوحة",
          "category": "الفئة", "emirate": "الإمارة", "model_year": "سنة الصنع", "driver_name": "اسم السائق",
          "insurance_company": "شركة التأمين"}


@dataclass(frozen=True)
class DocDef:
    """وثيقة السيارة: مفتاحها وتسميتها وأيقونتها وعمودا بدايتها ونهايتها (رخصة القيادة: نهاية فقط كالأكسس)."""

    key: str
    label: str
    icon: str
    start: str | None
    end: str
    short: str


DOCS: tuple[DocDef, ...] = (
    DocDef("license", "الترخيص", "🪪", "license_start_date", "license_end_date", "الترخيص"),
    DocDef("insurance", "التأمين", "🛡", "insurance_start_date", "insurance_end_date", "التأمين"),
    DocDef("ad", "تصريح إعلان المركبة", "📣", "ad_permit_start_date", "ad_permit_end_date", "إعلان المركبة"),
    DocDef("food", "تصريح نقل المواد الغذائية", "🍽", "food_permit_start_date", "food_permit_end_date",
           "نقل المواد الغذائية"),
    DocDef("driving", "رخصة القيادة", "🚘", None, "driving_license_end_date", "رخصة القيادة"),
)
DOC_BY_KEY = {d.key: d for d in DOCS}
assert tuple(k for k, _c in END_COLUMNS) == tuple(d.key for d in DOCS)
DATE_FIELDS = tuple(c for d in DOCS for c in (d.start, d.end) if c)
TEXT_FIELDS = ("vehicle_name", "vehicle_type", "plate_no", "category", "emirate", "model_year", "driver_name",
               "insurance_company")


@dataclass(frozen=True)
class Totals:
    """أرقام البطاقات الأربع وأعداد فلاتر القائمة."""

    vehicles: int = 0                 # ① عدد السيارات
    expired_docs: int = 0             # ② وثائق منتهية
    soon_docs: int = 0                # ③ وثائق تنتهي خلال 60 يومًا
    expired_text: str = ""
    soon_text: str = ""
    expired_cars: int = 0
    soon_cars: int = 0
    nearest_label: str | None = None  # ④ أقرب انتهاء للسيارة المختارة
    nearest_date: dt.date | None = None
    nearest_left: int | None = None


def days_left(end: dt.date | None, today: dt.date) -> int | None:
    """الأيام المتبقّية = تاريخ النهاية − تاريخ اليوم (بالسالب إن انتهت) — كتقارير الأكسس."""
    return None if end is None else (end - today).days


def vehicle_documents(record: dict[str, Any] | None, today: dt.date) -> list[dict[str, Any]]:
    """صفوف «الوثائق والتصاريح» للسيارة: البداية والنهاية والمتبقّي والحالة."""
    record = record or {}
    rows = []
    for d in DOCS:
        end = record.get(d.end)
        kind, text = document_status(end, today)
        rows.append({"key": d.key, "label": d.label, "icon": d.icon, "start": record.get(d.start) if d.start else None,
                     "end": end, "left": days_left(end, today), "kind": kind, "text": text})
    return rows


def vehicle_state(record: dict[str, Any] | None, today: dt.date) -> str:
    """حالة السيارة = أسوأ حالة بين وثائقها: منتهية ← قريبة ← سارية (أو بلا تواريخ)."""
    kinds = {row["kind"] for row in vehicle_documents(record, today)}
    for kind in (EXPIRED, SOON, OK):
        if kind in kinds:
            return kind
    return NONE


def nearest_document(record: dict[str, Any] | None, today: dt.date) -> dict[str, Any] | None:
    """أقرب انتهاء (أصغر تاريخ نهاية) بين وثائق السيارة."""
    rows = [r for r in vehicle_documents(record, today) if r["end"] is not None]
    return min(rows, key=lambda r: r["end"]) if rows else None


def day_phrase(left: int) -> str:
    return f"{left} يومًا" if left >= 0 else f"منتهية منذ {-left} يومًا"


def vehicle_title(record: dict[str, Any]) -> str:
    return " ".join(str(p) for p in (record.get("vehicle_name"), record.get("vehicle_type")) if p).strip()


class VehicleService:
    def __init__(self, db: Database | None = None, repository: VehicleRepository | None = None,
                 audit: AuditService | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or VehicleRepository(self.db)
        self.audit = audit or AuditService(self.db)
        self.guard = ConcurrencyGuard(self.db)

    @staticmethod
    def _require(action: str) -> None:
        PermissionService.require(f"{PERM}.{action}")

    @staticmethod
    def entity_label() -> str:
        return TARGETS[ENTITY].label

    # ---- القراءة -------------------------------------------------------------
    def get(self, vehicle_id: int) -> dict[str, Any] | None:
        self._require("view")
        return self.repository.get(int(vehicle_id))

    def listing(self, search: str = "", vehicle_type: str | None = None, status: str | None = None,
                today: dt.date | None = None, offset: int = 0, limit: int | None = FIRST_PAGE) -> list[dict[str, Any]]:
        self._require("view")
        return self.repository.listing(search, vehicle_type, status, today or dt.date.today(), WARN_DAYS, offset, limit)

    def count(self, search: str = "", vehicle_type: str | None = None, status: str | None = None,
              today: dt.date | None = None) -> int:
        self._require("view")
        return self.repository.count(search, vehicle_type, status, today or dt.date.today(), WARN_DAYS)

    def types(self) -> list[str]:
        self._require("view")
        return self.repository.types()

    def next_entry_no(self) -> int:
        return self.repository.next_entry_no()

    def totals(self, vehicle: dict[str, Any] | None = None, today: dt.date | None = None) -> Totals:
        """البطاقات الأربع (④ للسيارة المعروضة)."""
        self._require("view")
        today = today or dt.date.today()
        counts = self.repository.status_counts(today, WARN_DAYS)
        rows = self.repository.attention(today, WARN_DAYS)

        def phrase(items: list[dict[str, Any]]) -> str:
            shown = [f"{DOC_BY_KEY[r['doc_key']].short} {r['vehicle_name'] or ''} {r['plate_no'] or ''}".strip()
                     for r in items[:2]]
            return "، ".join(shown) + (" …" if len(items) > 2 else "")

        expired = [r for r in rows if r["end_date"] < today]
        soon = [r for r in rows if r["end_date"] >= today]
        near = nearest_document(vehicle, today) if vehicle else None
        return Totals(int(counts["total"]), int(counts["expired_docs"]), int(counts["soon_docs"]), phrase(expired),
                      phrase(soon), int(counts["expired_cars"]), int(counts["soon_cars"]),
                      near["label"] if near else None, near["end"] if near else None, near["left"] if near else None)

    def export_rows(self, search: str = "", vehicle_type: str | None = None, status: str | None = None,
                    today: dt.date | None = None) -> list[dict[str, Any]]:
        self._require("export")
        return self.repository.listing(search, vehicle_type, status, today or dt.date.today(), WARN_DAYS)

    def print_rows(self, search: str = "", vehicle_type: str | None = None, status: str | None = None,
                   today: dt.date | None = None) -> list[dict[str, Any]]:
        """سيارات «كشف السيارات والوثائق» بفلتر القائمة الحالي (كلّها، لا المعروض فقط)."""
        self._require("print")
        return self.repository.listing(search, vehicle_type, status, today or dt.date.today(), WARN_DAYS)

    def lookup_source(self) -> SqlLookupSource:
        """نافذة البحث (F1): الرقم · اسم السيارة · نوع المركبة · رقم اللوحة · اسم السائق — أوّل 300 + «عرض المزيد»."""
        return SqlLookupSource(
            "hr.vehicles v",
            "v.id, v.entry_no, v.vehicle_name, v.vehicle_type, v.plate_no, v.driver_name, v.emirate",
            (SearchField("entry_no", "الرقم", "v.entry_no"),
             SearchField("vehicle_name", "اسم السيارة", "v.vehicle_name"),
             SearchField("vehicle_type", "نوع المركبة", "v.vehicle_type"),
             SearchField("plate_no", "رقم اللوحة", "v.plate_no"),
             SearchField("driver_name", "اسم السائق", "v.driver_name")),
            order_by="v.entry_no, v.id", id_column="v.id", db=self.db)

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

    @staticmethod
    def _entry_no(value: Any) -> int | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        try:
            number = int(str(value).strip()) if not isinstance(value, int) else value
        except ValueError:
            raise BusinessError("الرقم يجب أن يكون رقمًا صحيحًا.") from None
        if number <= 0 or number > 2_147_483_647:
            raise BusinessError("الرقم يجب أن يكون رقمًا موجبًا.")
        return number

    def _clean(self, data: dict[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {"entry_no": self._entry_no(data.get("entry_no"))}
        for key in TEXT_FIELDS:
            text = " ".join(str(data.get(key) or "").split())
            if len(text) > LIMITS[key]:
                raise BusinessError(f"{LABELS[key]} أطول من المسموح ({LIMITS[key]} حرفًا).")
            clean[key] = text or None
        if not clean["vehicle_name"]:
            raise BusinessError("اسم السيارة مطلوب.")
        if not clean["plate_no"]:
            raise BusinessError("رقم اللوحة مطلوب.")
        for d in DOCS:
            clean[d.end] = self._date(data.get(d.end), f"تاريخ نهاية {d.label}")
            if d.start:
                clean[d.start] = self._date(data.get(d.start), f"تاريخ بداية {d.label}")
                if clean[d.start] and clean[d.end] and clean[d.end] < clean[d.start]:
                    raise BusinessError(f"نهاية {d.label} قبل بدايتها — صحّح التاريخين.")
        return clean

    def _check_unique(self, tx, clean: dict[str, Any], exclude_id: int | None) -> None:  # noqa: ANN001 - Tx
        if clean["entry_no"] is not None:
            found = self.repository.find_by_entry_no(clean["entry_no"], ex=tx)
            if found is not None and found["id"] != exclude_id:
                raise BusinessError(f"الرقم {clean['entry_no']} مسجَّل من قبل — اترك الرقم المقترح أو اكتب رقمًا آخر.")
        other = self.repository.find_by_plate(clean["plate_no"], ex=tx)
        if other is not None and other["id"] != exclude_id:
            raise BusinessError(f"رقم اللوحة «{clean['plate_no']}» مسجَّل من قبل لسيارة "
                                f"«{vehicle_title(other)}» — رقم اللوحة لا يتكرّر.")

    @staticmethod
    def _lock(tx) -> None:  # noqa: ANN001 - Tx
        tx.execute("LOCK TABLE hr.vehicles IN SHARE ROW EXCLUSIVE MODE")       # الرقم واللوحة بين الأجهزة

    @staticmethod
    def _label(snap: dict[str, Any]) -> str:
        return f"{snap['entry_no']} · {vehicle_title(snap)} · {snap['plate_no'] or ''}".strip(" ·")

    # ---- إضافة / تعديل / حذف ---------------------------------------------------
    def create(self, data: dict[str, Any]) -> int:
        self._require("create")
        self._require("save")
        clean = self._clean(data)
        with self.db.atomic() as tx:
            self._lock(tx)
            self._check_unique(tx, clean, None)
            if clean["entry_no"] is None:
                clean["entry_no"] = self.repository.next_entry_no(ex=tx)
            vehicle_id = self.repository.create(clean, ex=tx)
            after = self.repository.snapshot(vehicle_id, ex=tx)
            self.audit.record(tx, action="create", entity=ENTITY, entity_id=vehicle_id,
                              entity_label=self.entity_label(), record_label=self._label(after), after=after)
        return vehicle_id

    def update(self, vehicle_id: int, data: dict[str, Any], expected_version: int | None = None) -> None:
        self._require("edit")
        self._require("save")
        clean = self._clean(data)
        vehicle_id = int(vehicle_id)
        with self.db.atomic() as tx:
            self._lock(tx)
            self.repository.get(vehicle_id, ex=tx, for_update=True)
            current = self.repository.snapshot(vehicle_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=vehicle_id)
            if current is None:
                raise BusinessError("السيارة غير موجودة.")
            if clean["entry_no"] is None:
                clean["entry_no"] = current["entry_no"]
            self._check_unique(tx, clean, vehicle_id)
            changed = self.repository.update(vehicle_id, clean, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, changed, expected_version, entity=ENTITY, entity_id=vehicle_id)
            after = self.repository.snapshot(vehicle_id, ex=tx)
            self.audit.record(tx, action="update", entity=ENTITY, entity_id=vehicle_id,
                              entity_label=self.entity_label(), record_label=self._label(after), before=current,
                              after=after)

    def delete(self, vehicle_id: int, expected_version: int | None = None) -> None:
        self._require("delete")
        vehicle_id = int(vehicle_id)
        with self.db.atomic() as tx:
            self.repository.get(vehicle_id, ex=tx, for_update=True)
            current = self.repository.snapshot(vehicle_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=vehicle_id)
            if current is None:
                raise BusinessError("السيارة غير موجودة.")
            label = self._label(current)
            deleted = self.repository.delete(vehicle_id, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, deleted, expected_version, entity=ENTITY, entity_id=vehicle_id)
            delete_record_attachments(tx, ENTITY, vehicle_id)        # المرفقات تُحذف مع السجلّ
            self.audit.record(tx, action="delete", entity=ENTITY, entity_id=vehicle_id,
                              entity_label=self.entity_label(), record_label=label, before=current)


__all__ = ["VehicleService", "Totals", "DocDef", "DOCS", "DOC_BY_KEY", "DATE_FIELDS", "PERM", "ENTITY", "FIRST_PAGE",
           "MORE_STEP", "WARN_DAYS", "STATUS_SOON", "STATUS_EXPIRED", "PLAIN_COLUMNS", "days_left",
           "vehicle_documents", "vehicle_state", "nearest_document", "day_phrase", "vehicle_title"]
