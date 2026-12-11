"""المرفقات لكلّ الشاشات (المرحلة 8-ب) — طريقة واحدة، والملف نفسه داخل قاعدة البيانات.

* **قرار المستخدم (2026-12-02، القرار 11):** يُرفع الملف نفسه إلى PostgreSQL (``core.attachments``)، و**لا يُحفظ
  مسار ولا مجلّد أبدًا** — فيُفتح ويُنزَّل من أيّ جهاز متّصل بالقاعدة (الشبكة أو Tailscale).
* **الأنواع:** صور (JPG · JPEG · PNG · BMP · GIF) و PDF — كأزرار الأكسس «ATTACHE PDF OR PIC». ويُتحقَّق من
  بداية المحتوى (لا من الامتداد وحده)، والحدّ ``MAX_FILE_MB`` للملف.
* **أكثر من ملف في المرّة الواحدة** — في معاملة واحدة: إمّا تُحفظ كلّها أو لا شيء. والاسم المكرَّر في السجلّ
  نفسه يُحفظ «نسخة_1_<الاسم>»… كما في الأكسس.
* **الصلاحيات:** بلا صلاحية «المرفقات» (``attach``) لا تُفتح المرفقات أصلًا (قرار المستخدم 2026-12-11)؛ ومعها و«عرض»
  الشاشة: العرض والفتح والتنزيل والإضافة والملاحظة؛ والحذف = «حذف» الشاشة أيضًا (والشاشة التي لا حذف فيها
  بـ«المرفقات»).
* **سجلّ التعديلات:** كلّ إضافة وحذف وملاحظة سطر «تعديل» على السجلّ نفسه (الكيان ورقمه)، فيظهر في تاريخه.
* حذف السجلّ يحذف مرفقاته في معاملة الحذف نفسها (``AttachmentRepository.delete_for_record`` من خدمة الشاشة).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.database.db import Database, get_db
from app.repositories.attachment_repository import AttachmentRepository
from app.security.session import SESSION
from app.services.audit_service import AuditService
from app.services.errors import BusinessError
from app.services.permission_service import PermissionService

MAX_FILE_MB = 25
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
NOTE_MAX = 300

# الامتداد ← (النوع، نوع المحتوى)
FILE_TYPES: dict[str, tuple[str, str]] = {
    ".pdf": ("pdf", "application/pdf"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
    ".bmp": ("image", "image/bmp"),
    ".gif": ("image", "image/gif"),
}
# بداية المحتوى لكلّ نوع (حتى لا يُرفع ملف آخر بامتداد مغيَّر).
_MAGIC: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/bmp": (b"BM",),
    "image/gif": (b"GIF87a", b"GIF89a"),
}
FILE_FILTER = "صور و PDF (*.pdf *.jpg *.jpeg *.png *.bmp *.gif);;PDF (*.pdf);;صور (*.jpg *.jpeg *.png *.bmp *.gif)"
KIND_NAMES = {"pdf": "PDF", "image": "صورة"}


@dataclass(frozen=True)
class AttachTarget:
    """شاشة لها مرفقات: جدول سجلّها، وبادئة صلاحياتها، واسم السجلّ (لسجلّ التعديلات)."""

    entity: str
    perm: str
    label: str
    has_delete: bool = True


# شاشات الموارد البشرية (قرار المستخدم 2026-12-11: المرفقات في كلّ شاشة) — الجدول = اسم الكيان في سجلّ التعديلات.
# الجداول نفسها تُنشأ في المرحلة 4، والشاشات في المرحلة 5؛ وهذه القائمة هي ربط كلّ شاشة بجدولها وصلاحياتها.
TARGETS: dict[str, AttachTarget] = {t.entity: t for t in (
    AttachTarget("hr.employees", "emp.employees", "موظف"),
    AttachTarget("hr.absences", "trx.absences", "غياب"),
    AttachTarget("hr.overtime", "trx.overtime", "إضافي"),
    AttachTarget("hr.bonuses", "trx.bonuses", "مكافأة"),
    AttachTarget("hr.deductions", "trx.deductions", "خصم"),
    AttachTarget("hr.advances", "trx.advances", "سلفة"),
    AttachTarget("hr.leaves", "trx.leaves", "أجازة"),
    AttachTarget("hr.vehicles", "org.vehicles", "سيارة"),
    AttachTarget("hr.establishment_records", "org.establishment_records", "سجلّ منشأة"),
    AttachTarget("hr.company_contracts", "org.company_contracts", "عقد شركة"),
    AttachTarget("hr.departments", "set.departments", "قسم"),
    AttachTarget("hr.professions", "set.professions", "مهنة"),
    AttachTarget("hr.employment_types", "set.employment_types", "نوع تعيين"),
    AttachTarget("hr.nationalities", "set.nationalities", "جنسية"),
    AttachTarget("hr.employee_statuses", "set.employee_statuses", "حالة موظف"),
    AttachTarget("hr.leave_types", "set.leave_types", "نوع أجازة"),
)}


def size_text(size: int | float | None) -> str:
    """الحجم كما يظهر: «384 ك.ب» أو «1.2 م.ب»."""
    size = float(size or 0)
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} م.ب"
    return f"{max(1, round(size / 1024))} ك.ب"


def file_type(name: str) -> tuple[str, str]:
    kind = FILE_TYPES.get(Path(name).suffix.lower())
    if kind is None:
        raise BusinessError(f"نوع الملف «{Path(name).name}» غير مسموح.\nالمسموح: صور (JPG · PNG · BMP · GIF) أو PDF.")
    return kind


def unique_name(name: str, taken: set[str]) -> str:
    """كالأكسس: إن وُجد الاسم ← «نسخة_1_<الاسم>»، «نسخة_2_<الاسم>»…"""
    if name not in taken:
        return name
    counter = 1
    while f"نسخة_{counter}_{name}" in taken:
        counter += 1
    return f"نسخة_{counter}_{name}"


def clean_name(name: str) -> str:
    """اسم الملف فقط (دون مجلّد) وبلا محارف ممنوعة في أسماء ملفات ويندوز."""
    base = Path(str(name).replace("\\", "/")).name.strip()
    for ch in '<>:"/\\|?*':
        base = base.replace(ch, "_")
    base = base.strip(" .") or "ملف"
    if len(base) > 200:                                   # يبقى الامتداد
        stem, suffix = Path(base).stem, Path(base).suffix
        base = stem[: 200 - len(suffix)] + suffix
    return base


class AttachmentService:
    def __init__(self, entity: str, db: Database | None = None,
                 repository: AttachmentRepository | None = None) -> None:
        if entity not in TARGETS:
            raise ValueError(f"لا مرفقات لهذا الكيان: {entity}")
        self.target = TARGETS[entity]
        self.db = db or get_db()
        self.repository = repository or AttachmentRepository(self.db)
        self.audit = AuditService(self.db)

    @property
    def entity(self) -> str:
        return self.target.entity

    # ---- الصلاحيات -------------------------------------------------------------
    def code(self, action: str) -> str:
        return f"{self.target.perm}.{action}"

    def delete_code(self) -> str:
        return self.code("delete" if self.target.has_delete else "attach")

    def can_view(self) -> bool:
        """عرض المرفقات = «عرض» الشاشة **و**«المرفقات» (بلا صلاحية المرفقات لا تُفتح أصلًا — قرار 2026-12-11)."""
        return SESSION.can(self.code("view")) and SESSION.can(self.code("attach"))

    def _require_view(self) -> None:
        PermissionService.require(self.code("view"))
        PermissionService.require(self.code("attach"))

    def can_attach(self) -> bool:
        return SESSION.can(self.code("attach"))

    def can_delete(self) -> bool:
        return SESSION.can(self.delete_code())

    # ---- القراءة -------------------------------------------------------------
    def list(self, record_id: int) -> list[dict[str, Any]]:
        self._require_view()
        rows = self.repository.list_for(self.entity, int(record_id))
        for row in rows:
            row["kind_text"] = KIND_NAMES.get(row["file_kind"], row["file_kind"])
            row["size_text"] = size_text(row["size_bytes"])
        return rows

    def count(self, record_id: int) -> int:
        self._require_view()
        return self.repository.count_for(self.entity, int(record_id))

    def counts(self) -> dict[int, int]:
        """عدد المرفقات لكلّ سجلّ في الشاشة (استعلام واحد)."""
        self._require_view()
        return self.repository.counts_by_record(self.entity)

    def content(self, attachment_id: int) -> dict[str, Any]:
        """الملف بمحتواه (يُجلب عند الفتح أو المعاينة أو التنزيل فقط)."""
        self._require_view()
        row = self.repository.get(int(attachment_id), with_content=True)
        if row is None or row["entity"] != self.entity:
            raise BusinessError("المرفق غير موجود (ربّما حذفه مستخدم آخر).")
        data = bytes(row["content"])
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise BusinessError(f"محتوى الملف «{row['file_name']}» لا يطابق بصمته المحفوظة.")
        row["content"] = data
        return row

    def save_copies(self, attachment_ids: list[int], folder: str | Path) -> list[Path]:
        """تنزيل: نسخة من كلّ ملف في المجلّد المختار (دون الكتابة فوق ملف موجود)."""
        folder = Path(folder)
        if not folder.is_dir():
            raise BusinessError(f"المجلّد غير موجود:\n{folder}")
        saved: list[Path] = []
        for attachment_id in attachment_ids:
            row = self.content(attachment_id)
            taken = {p.name for p in folder.iterdir()}
            target = folder / unique_name(row["file_name"], taken)
            try:
                target.write_bytes(row["content"])
            except OSError as exc:
                raise BusinessError(f"تعذّر حفظ الملف:\n{target}\n{exc}") from exc
            saved.append(target)
        return saved

    # ---- الإضافة -------------------------------------------------------------
    def _prepare(self, name: str, data: bytes) -> dict[str, Any]:
        name = clean_name(name)
        kind, mime = file_type(name)
        if not data:
            raise BusinessError(f"الملف «{name}» فارغ.")
        if len(data) > MAX_FILE_BYTES:
            raise BusinessError(f"الملف «{name}» أكبر من {MAX_FILE_MB} م.ب ({size_text(len(data))}).")
        if not data.startswith(_MAGIC[mime]):
            raise BusinessError(f"محتوى الملف «{name}» ليس {KIND_NAMES[kind]} صحيحة.")
        return {"file_name": name, "file_kind": kind, "mime_type": mime, "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(), "content": data}

    def add_files(self, record_id: int, paths: list[str | Path], record_label: str = "") -> list[str]:
        """إرفاق ملف أو أكثر من الجهاز (في معاملة واحدة) — يُعيد الأسماء كما حُفظت."""
        items: list[tuple[str, bytes]] = []
        for path in paths:
            path = Path(path)
            if not path.is_file():
                raise BusinessError(f"الملف غير موجود:\n{path}")
            file_type(path.name)                         # النوع قبل القراءة
            if path.stat().st_size > MAX_FILE_BYTES:
                raise BusinessError(f"الملف «{path.name}» أكبر من {MAX_FILE_MB} م.ب "
                                    f"({size_text(path.stat().st_size)}).")
            try:
                items.append((path.name, path.read_bytes()))
            except OSError as exc:
                raise BusinessError(f"تعذّر قراءة الملف:\n{path}\n{exc}") from exc
        return self.add_data(record_id, items, record_label)

    def add_data(self, record_id: int, items: list[tuple[str, bytes]], record_label: str = "") -> list[str]:
        """إرفاق محتوى جاهز (مثل صورة ملصوقة من الحافظة)."""
        PermissionService.require(self.code("attach"))
        if not items:
            return []
        prepared = [self._prepare(name, data) for name, data in items]
        record_id = int(record_id)
        with self.db.atomic() as tx:
            if not self.repository.record_exists(self.entity, record_id, ex=tx):
                raise BusinessError(f"السجلّ غير موجود ({self.target.label} رقم {record_id}) — ربّما حُذف.")
            self.repository.lock_record(tx, self.entity, record_id)
            taken = self.repository.names_for(self.entity, record_id, ex=tx)
            names: list[str] = []
            for row in prepared:
                row["file_name"] = unique_name(row["file_name"], taken)
                taken.add(row["file_name"])
                self.repository.insert(tx, {**row, "entity": self.entity, "record_id": record_id,
                                            "created_by_id": SESSION.user_id,
                                            "created_by_name": SESSION.username or None})
                names.append(row["file_name"])
            self.audit.record(tx, action="update", entity=self.entity, entity_id=record_id,
                              entity_label=self.target.label, record_label=record_label,
                              extra={"attached_files": [f"{n} ({size_text(r['size_bytes'])})"
                                                        for n, r in zip(names, prepared)]})
        return names

    # ---- الملاحظة والحذف -------------------------------------------------------
    def set_note(self, attachment_id: int, note: str, record_label: str = "") -> None:
        PermissionService.require(self.code("attach"))
        note = (note or "").strip()
        if len(note) > NOTE_MAX:
            raise BusinessError(f"الملاحظة أطول من {NOTE_MAX} حرف.")
        with self.db.atomic() as tx:
            row = self.repository.get(int(attachment_id), ex=tx, for_update=True)
            if row is None or row["entity"] != self.entity:
                raise BusinessError("المرفق غير موجود (ربّما حذفه مستخدم آخر).")
            if (row["note"] or "") == note:
                return
            self.repository.set_note(tx, row["id"], note or None)
            self.audit.record(tx, action="update", entity=self.entity, entity_id=row["record_id"],
                              entity_label=self.target.label, record_label=record_label,
                              extra={"attachment_note": f"{row['file_name']}: {row['note'] or '—'} ← {note or '—'}"})

    def delete(self, attachment_ids: list[int], record_label: str = "") -> int:
        PermissionService.require(self.delete_code())
        removed: dict[int, list[str]] = {}
        with self.db.atomic() as tx:
            for attachment_id in attachment_ids:
                row = self.repository.get(int(attachment_id), ex=tx, for_update=True)
                if row is None or row["entity"] != self.entity:
                    continue                               # حذفه جهاز آخر
                self.repository.delete(tx, row["id"])
                removed.setdefault(int(row["record_id"]), []).append(row["file_name"])
            for record_id, names in removed.items():
                self.audit.record(tx, action="update", entity=self.entity, entity_id=record_id,
                                  entity_label=self.target.label, record_label=record_label,
                                  extra={"removed_files": names})
        return sum(len(v) for v in removed.values())


def delete_record_attachments(ex, entity: str, record_id: int) -> list[str]:  # noqa: ANN001 - Tx
    """تستدعيها خدمة الشاشة داخل معاملة حذف السجلّ (``ex`` = Tx): تُحذف مرفقاته معه، ويُعاد أسماء ما حُذف."""
    return AttachmentRepository.delete_for_record(ex, entity, int(record_id))


__all__ = ["AttachmentService", "TARGETS", "MAX_FILE_MB", "FILE_FILTER", "size_text", "unique_name", "clean_name",
           "delete_record_attachments"]
