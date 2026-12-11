"""خدمة شاشات «الإعدادات» الستّ (المرحلة 5، النموذج 1 الذي اختاره المستخدم) — خدمة واحدة لكلّ الجداول.

الأقسام · المهن · أنواع التعيين · الجنسيات · حالات الموظف · أنواع الأجازات (شاشات الأكسس FDepart · Fjop ·
FTYP3in · Fginsia · FStatues · FTYPAG).

* **الاسم إجباري ولا يتكرّر** (بصرف النظر عن حالة الأحرف والمسافات في الطرفين) — في الأكسس: «هذا القسم موجود
  بالفعل». ويُقفل الجدول أثناء الحفظ حتى لا يُسجَّل الاسم نفسه من جهازين في اللحظة نفسها.
* **القيمة المستعملة لا تُحذف**، وتظهر رسالة بعدد ما يستعملها (الموظفون، أو الأجازات لنوع الأجازة) — تطوير:
  في الأكسس كان الحذف يفشل برسالة «تأكد من البيانات». ويمكن تعديل اسمها.
* **أنواع الأجازات:** زيادةً «تخصم من الراتب / لا تخصم من الراتب» (``is_deducted`` / ``is_not_deducted``) —
  خياران متعاكسان كزرّي الأكسس z1 و z2 (اختيار أحدهما يُلغي الآخر)، ويُشترط اختيار أحدهما عند الحفظ.
* **البحث بأيّ جزء من الاسم** في القاعدة كلّها، والقائمة صفحات (أوّل 300 + «عرض المزيد»).
* كلّ عملية بصلاحيتها ``set.<الشاشة>.*``، وكلّ إضافة وتعديل وحذف في سجلّ التعديلات، وحماية التعديل المتزامن
  (``row_version``)، والمرفقات تُحذف مع السجلّ في المعاملة نفسها — كأحمد نور.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.settings_repository import SettingsRepository, SettingsTable
from app.services.attachment_service import TARGETS, delete_record_attachments
from app.services.audit_service import AuditService
from app.services.concurrency import ConcurrencyGuard
from app.services.errors import BusinessError
from app.services.lookup_source import PAGE_SIZE, LookupSource, SearchField
from app.services.permission_service import PermissionService

MODULE = "set"
DEDUCTED_TEXT = "تخصم"
NOT_DEDUCTED_TEXT = "لا تخصم"


@dataclass(frozen=True)
class SettingsScreenDef:
    """شاشة من شاشات الإعدادات: جدولها، وصلاحياتها، ونصوصها."""

    target: str                  # مفتاح الشاشة في permission_registry (القسم set)
    title: str                   # عنوان الشاشة
    icon: str
    noun: str                    # «القسم» — في الرسائل ورأس النموذج
    name_label: str              # تسمية حقل الاسم
    usage_title: str             # «الموظفين» / «الأجازات» — «عدد …»
    usage_column: str            # عنوان عمود العدد في القائمة
    table: SettingsTable
    access_form: str             # شاشة الأكسس الأصلية (للعلم)

    @property
    def entity(self) -> str:
        return self.table.table

    @property
    def perm(self) -> str:
        return f"{MODULE}.{self.target}"

    @property
    def entity_label(self) -> str:
        target = TARGETS.get(self.entity)
        return target.label if target else self.noun

    @property
    def has_deduction(self) -> bool:
        return "is_deducted" in self.table.extra_columns


def _employees(column: str) -> tuple[str, str]:
    return "hr.employees", column


SCREENS: dict[str, SettingsScreenDef] = {d.target: d for d in (
    SettingsScreenDef("departments", "الأقسام", "🏬", "القسم", "اسم القسم", "الموظفين", "الموظفون",
                      SettingsTable("hr.departments", *_employees("department_id")), "FDepart"),
    SettingsScreenDef("professions", "المهن", "🛠", "المهنة", "اسم المهنة", "الموظفين", "الموظفون",
                      SettingsTable("hr.professions", *_employees("profession_id")), "Fjop"),
    SettingsScreenDef("employment_types", "أنواع التعيين", "📋", "نوع التعيين", "نوع التعيين", "الموظفين",
                      "الموظفون", SettingsTable("hr.employment_types", *_employees("employment_type_id")), "FTYP3in"),
    SettingsScreenDef("nationalities", "الجنسيات", "🌍", "الجنسية", "الجنسية", "الموظفين", "الموظفون",
                      SettingsTable("hr.nationalities", *_employees("nationality_id")), "Fginsia"),
    SettingsScreenDef("employee_statuses", "حالات الموظف", "🔖", "حالة الموظف", "حالة الموظف", "الموظفين",
                      "الموظفون", SettingsTable("hr.employee_statuses", *_employees("status_id")), "FStatues"),
    SettingsScreenDef("leave_types", "أنواع الأجازات", "🗓", "نوع الأجازة", "نوع الأجازة", "الأجازات", "الأجازات",
                      SettingsTable("hr.leave_types", "hr.leaves", "leave_type_id",
                                    extra_columns=("is_deducted", "is_not_deducted")), "FTYPAG"),
)}


def deduction_text(row: dict[str, Any]) -> str:
    """«تخصم» / «لا تخصم» / فارغ (إن لم يُختر أيّهما — ممكن في بيانات الأكسس)."""
    if row.get("is_deducted"):
        return DEDUCTED_TEXT
    if row.get("is_not_deducted"):
        return NOT_DEDUCTED_TEXT
    return ""


class SettingsService:
    def __init__(self, target: str | SettingsScreenDef, db: Database | None = None,
                 repository: SettingsRepository | None = None, audit: AuditService | None = None) -> None:
        self.screen = target if isinstance(target, SettingsScreenDef) else SCREENS[target]
        self.db = db or get_db()
        self.repository = repository or SettingsRepository(self.screen.table, self.db)
        self.audit = audit or AuditService(self.db)
        self.guard = ConcurrencyGuard(self.db)

    def _require(self, action: str) -> None:
        PermissionService.require(f"{self.screen.perm}.{action}")

    def _public(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        out = dict(row)
        out["usage_count"] = int(row.get("usage_count") or 0)
        if self.screen.has_deduction:
            out["deduction_text"] = deduction_text(row)
        return out

    # ---- القراءة -------------------------------------------------------------
    def list_page(self, text: str = "", offset: int = 0, limit: int = PAGE_SIZE) -> list[dict[str, Any]]:
        """صفحة من القائمة (أوّل 300، ثم «عرض المزيد») — والبحث بأيّ جزء من الاسم في القاعدة كلّها."""
        self._require("view")
        return [self._public(r) for r in self.repository.list_page(text, offset, limit)]

    def count(self, text: str = "") -> int:
        self._require("view")
        return self.repository.count(text)

    def get(self, record_id: int) -> dict[str, Any] | None:
        self._require("view")
        return self._public(self.repository.get(int(record_id)))

    def export_rows(self) -> list[dict[str, Any]]:
        """كلّ السجلّات (لا الصفحة المعروضة فقط) لتصدير Excel."""
        self._require("export")
        return [self._public(r) for r in self.repository.list_page("", limit=None)]

    def name_taken(self, name: str, exclude_id: int | None = None) -> bool:
        """للتحقّق الفوري بجانب حقل الاسم."""
        if not (name or "").strip():
            return False
        found = self.repository.find_by_name(name.strip())
        return found is not None and found["id"] != exclude_id

    def in_use_message(self, name: str, used: int) -> str:
        """رسالة منع حذف القيمة المستعملة (بالعدد)."""
        return (f"لا يمكن حذف {self.screen.noun} «{name}» لأنّه مستعمل — عدد {self.screen.usage_title}: {used}."
                "\nيمكن تعديل اسمه بدل حذفه.")

    def source(self) -> "SettingsLookupSource":
        """مصدر نافذة البحث (F1): أوّل 300 + «عرض المزيد»، والبحث بأيّ جزء من الاسم."""
        return SettingsLookupSource(self)

    # ---- تجهيز البيانات ----------------------------------------------------
    def _clean(self, data: dict[str, Any]) -> dict[str, Any]:
        name = " ".join(str(data.get("name") or "").split())          # المسافات الزائدة لا تُحفظ
        limit = self.screen.table.name_max
        if not name:
            raise BusinessError(f"{self.screen.name_label} مطلوب.")
        if len(name) > limit:
            raise BusinessError(f"{self.screen.name_label} أطول من المسموح ({limit} حرفًا).")
        clean: dict[str, Any] = {"name": name}
        if self.screen.has_deduction:
            deduct = data.get("is_deducted")
            if deduct is None:
                raise BusinessError("اختر: «تخصم من الراتب» أو «لا تخصم من الراتب».")
            clean["is_deducted"] = bool(deduct)
            clean["is_not_deducted"] = not bool(deduct)               # متعاكسان كزرّي الأكسس z1 و z2
        return clean

    def _check_name(self, tx, name: str, exclude_id: int | None) -> None:  # noqa: ANN001 - Tx
        found = self.repository.find_by_name(name, ex=tx)
        if found is not None and found["id"] != exclude_id:
            raise BusinessError(f"{self.screen.name_label} «{name}» موجود من قبل.")

    def _lock(self, tx) -> None:  # noqa: ANN001 - Tx
        tx.execute(f"LOCK TABLE {self.screen.entity} IN SHARE ROW EXCLUSIVE MODE")   # الاسم الفريد بين الأجهزة

    # ---- إضافة / تعديل / حذف ---------------------------------------------------
    def create(self, data: dict[str, Any]) -> int:
        self._require("create")
        self._require("save")
        clean = self._clean(data)
        with self.db.atomic() as tx:
            self._lock(tx)
            self._check_name(tx, clean["name"], None)
            record_id = self.repository.create(clean, ex=tx)
            self.audit.record(tx, action="create", entity=self.screen.entity, entity_id=record_id,
                              entity_label=self.screen.entity_label, record_label=clean["name"],
                              after=self._snapshot(tx, record_id))
        return record_id

    def update(self, record_id: int, data: dict[str, Any], expected_version: int | None = None) -> None:
        self._require("edit")
        self._require("save")
        clean = self._clean(data)
        record_id = int(record_id)
        with self.db.atomic() as tx:
            self._lock(tx)
            current = self._snapshot(tx, record_id, for_update=True)
            self.guard.check(tx, current, expected_version, entity=self.screen.entity, entity_id=record_id)
            if current is None:
                raise BusinessError(f"{self.screen.noun} غير موجود.")
            self._check_name(tx, clean["name"], record_id)
            changed = self.repository.update(record_id, clean, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, changed, expected_version, entity=self.screen.entity, entity_id=record_id)
            self.audit.record(tx, action="update", entity=self.screen.entity, entity_id=record_id,
                              entity_label=self.screen.entity_label, record_label=clean["name"], before=current,
                              after=self._snapshot(tx, record_id))

    def delete(self, record_id: int, expected_version: int | None = None) -> None:
        self._require("delete")
        record_id = int(record_id)
        with self.db.atomic() as tx:
            current = self._snapshot(tx, record_id, for_update=True)
            self.guard.check(tx, current, expected_version, entity=self.screen.entity, entity_id=record_id)
            if current is None:
                raise BusinessError(f"{self.screen.noun} غير موجود.")
            used = self.repository.usage_count(record_id, ex=tx)
            if used:
                raise BusinessError(self.in_use_message(current["name"], used))
            deleted = self.repository.delete(record_id, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, deleted, expected_version, entity=self.screen.entity, entity_id=record_id)
            delete_record_attachments(tx, self.screen.entity, record_id)    # المرفقات تُحذف مع السجلّ
            self.audit.record(tx, action="delete", entity=self.screen.entity, entity_id=record_id,
                              entity_label=self.screen.entity_label, record_label=current["name"], before=current)

    def _snapshot(self, tx, record_id: int, for_update: bool = False) -> dict[str, Any] | None:  # noqa: ANN001
        """السجلّ بأعمدة الجدول فقط (دون عدد الاستعمال) — لسجلّ التعديلات وحماية التعديل المتزامن."""
        row = self.repository.get(record_id, ex=tx, for_update=for_update)
        if row is None:
            return None
        return {c: row[c] for c in self.screen.table.columns}


class SettingsLookupSource(LookupSource):
    """مصدر نافذة البحث (F1) على خدمة الشاشة (بصلاحية «عرض»): البحث بأيّ جزء من الاسم."""

    def __init__(self, service: SettingsService) -> None:
        self.service = service
        self.search_fields = (SearchField("name", service.screen.name_label),)

    def fetch(self, text: str = "", field: str | None = None, offset: int = 0,
              limit: int | None = None) -> list[dict[str, Any]]:
        return self.service.list_page(text, offset, limit or self.page_size)

    def count(self, text: str = "", field: str | None = None) -> int:
        return self.service.count(text)

    def get(self, record_id: Any) -> dict[str, Any] | None:
        return None if record_id is None else self.service.get(int(record_id))

    def find_exact(self, field: str, value: Any) -> list[dict[str, Any]]:
        found = self.service.repository.find_by_name(str(value))
        return [self.service.get(found["id"])] if found else []


__all__ = ["SCREENS", "SettingsScreenDef", "SettingsService", "SettingsLookupSource", "deduction_text",
           "DEDUCTED_TEXT", "NOT_DEDUCTED_TEXT"]
