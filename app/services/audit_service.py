"""سجلّ التعديلات (منقول من Itec): من فعل ماذا ومتى، والقيم **قبل التعديل وبعده**، داخل **المعاملة نفسها**
(فإن أُلغي الحفظ أُلغي سطر السجلّ معه).

شكل ``details``::

    {"v": 1, "before": {...}|null, "after": {...}|null, "changed": [...],
     "lines": {"<جدول السطور>": {"before": [...], "after": [...]}}, "extra": {...}}

لا تُسجَّل الأعمدة السرّية ولا الكبيرة (كلمات المرور والصور) أبدًا.

وأُضيف هنا ما تحتاجه شاشة «سجلّ التعديلات» الجديدة: ``list_entries`` (بصلاحية العرض)،
وأسماء العمليات بالعربية، ووصف التغييرات سطرًا سطرًا.
"""

from __future__ import annotations

import datetime as dt
import decimal
import socket
from typing import Any

from app.database.db import Database, Executor
from app.repositories.audit_repository import AuditRepository
from app.security.session import SESSION

SKIP_COLUMNS = frozenset({"password_hash", "action_password_hash", "photo", "logo", "updated_at",
                          "row_version", "permissions_version"})   # الإصدار يزيد وحده
_MAX_TEXT = 500

# أسماء العمليات بالعربية (لشاشة «سجلّ التعديلات») — بترتيب قائمة التصفية.
ACTION_NAMES: dict[str, str] = {
    "create": "إضافة",
    "update": "تعديل",
    "delete": "حذف",
    "activate": "تفعيل",
    "deactivate": "إيقاف",
    "password": "كلمة مرور إجراء",
    "permissions": "تعديل الصلاحيات",
}

# أسماء الأعمدة بالعربية في وصف التغييرات (وما لم يُذكر هنا يظهر باسمه كما هو).
FIELD_NAMES: dict[str, str] = {
    "username": "اسم المستخدم",
    "full_name": "الاسم الكامل",
    "job_title": "الوظيفة",
    "email": "البريد الإلكتروني",
    "phone": "الهاتف",
    "role_id": "مجموعة الصلاحيات",
    "language": "اللغة",
    "is_active": "فعّال",
    "is_admin": "مدير",
    "full_access": "صلاحية كاملة",
    "notes": "ملاحظات",
    "photo_mime": "الصورة",
    "role_code": "كود المجموعة",
    "role_name_ar": "اسم المجموعة بالعربية",
    "role_name_en": "اسم المجموعة بالإنجليزية",
    "description": "الوصف",
    # الموردون (وما يشبههم من البيانات الأساسية)
    "company_name": "اسم المورد",
    "id_number": "رقم الهوية",
    "license_no": "الرخصة",
    "address": "العنوان",
    "image_path": "مجلّد المرفقات",
    # العملاء
    "customer_name": "اسم العميل",
    # المقاولون
    "contractor_name": "اسم المقاول",
    # العمّال
    "worker_name": "اسم العامل",
    # أصناف المشتريات
    "serial_no": "رقم الصنف",
    "item_name": "اسم الصنف",
    "wholesale_price": "سعر الشراء",
    "item_code": "كود الصنف",
    # المشاريع ووحداتها
    "project_no": "رقم المشروع",
    "project_name": "اسم المشروع",
    "project_full_name": "الاسم الكامل للمشروع",
    "customer_id": "العميل",
    "start_date": "تاريخ البداية",
    "end_date": "تاريخ النهاية",
    "duration_months": "المدّة (بالأشهر)",
    "total_amount": "القيمة الإجمالية",
    "extra_cost_rate": "نسبة التكلفة الإضافية",
    "unit_name": "اسم الوحدة",
    # فاتورة الشراء وبنودها
    "invoice_no": "رقم الفاتورة",
    "invoice_date": "تاريخ الفاتورة",
    "supplier_id": "المورد",
    "invoice_type": "نوع الفاتورة",
    "payment_type": "نوع الدفع",
    "cheque_no": "رقم الشيك",
    "amount_paid": "قيمة الدفعة",
    "net_total": "إجمالي الفاتورة",
    "project_id": "المشروع",
    "unit_id": "الوحدة",
    "item_id": "الصنف",
    "quantity": "الكمية",
    "price": "سعر الشراء",
    # عقود مقاولي الباطن (والبنود: اسم البند نصّ حرّ في item_name)
    "contractor_id": "المقاول",
    "is_saved": "حفظ الفاتورة",
    "invoice_ref": "رقم الفاتورة النصّي",
    # حساب العمال (الرأس بلا مشروع، والبنود: البيان نصّ حرّ في item_name)
    "worker_id": "العامل",
    # الأعمال الإضافية
    "entry_date": "التاريخ",
    "amount": "القيمة",
    # البنك
    "transaction_date": "التاريخ",
    "is_expense": "مصروف",
    "company_employee_id": "عامل الشركة",
    # رصيد أوّل المدّة للبنك
    "opening_balance": "المبلغ",
    "balance_date": "التاريخ",
    # الإيصال (سند صرف)
    "voucher_no": "رقم السند",
    "voucher_date": "التاريخ",
    "paid_to": "دفعنا إلى",
    "payment_method": "نوع الدفع",
    "drawn_on": "مسحوب على",
    # إعدادات العقارات (المرحلة 11) — وكلمة مرور التطبيقات لا تدخل سجلّ التعديلات أبدًا
    "whatsapp_country_code": "كود الدولة",
    "whatsapp_number": "رقم الواتساب المرسَل إليه",
    "email_sender": "المرسِل",
    "email_receiver": "المرسَل إليه",
    # تكويد العقارات وإشعاراته (المرحلة 11)
    "property_code": "كود العقار",
    "property_name": "اسم العقار",
    "property_type": "نوع العقار",
    "due_date": "تاريخ الاستحقاق",
    "alert_days": "التنبيه قبلها (يوم)",
    "type_name": "اسم النوع",
    # عقود إيجار العقارات وشيكاتها (المرحلة 11، الخطوة 11-3) — والمبالغ للعرض فقط
    "lease_code": "رقم العقد",
    "tenant_name": "اسم المستأجر",
    "duration_years": "مدّة العقد (سنة)",
    "collection_method": "طريقة التحصيل",
    "cheque_amount": "مبلغ الشيك",
    "first_cheque_date": "تاريخ أوّل شيك",
    "first_cheque_no": "رقم أوّل شيك",
    "bank_name": "اسم البنك",
    "cheque_date": "تاريخ الشيك",
    "cheque_status": "حالة الشيك",
    # التذكيرات والإشعارات (المرحلة 11، الخطوة 11-4)
    "reminder_code": "رقم التذكير",
    "reminder_type": "نوع التذكير",
    "done_at": "تمّ في",
    "done_by": "تمّ بواسطة",
}


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value[:_MAX_TEXT] if isinstance(value, str) else value
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None
    if isinstance(value, (list, tuple)):
        return [_json_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_value(v) for k, v in value.items()}
    return str(value)[:_MAX_TEXT]


def snapshot(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """صورة السجلّ التي تُحفظ (دون الأعمدة السرّية)."""
    if row is None:
        return None
    return {k: _json_value(v) for k, v in row.items() if k not in SKIP_COLUMNS}


def changed_fields(before: dict | None, after: dict | None) -> list[str]:
    before, after = before or {}, after or {}
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


def device_name() -> str:
    try:
        return socket.gethostname()[:120]
    except OSError:
        return ""


def _show(value: Any) -> str:
    if value is None or value == "":
        return "(فارغ)"
    if isinstance(value, bool):
        return "نعم" if value else "لا"
    return str(value)


def describe_details(details: dict[str, Any] | None) -> list[str]:
    """وصف التغييرات سطرًا سطرًا لشاشة «سجلّ التعديلات» (دون الأعمدة السرّية أصلًا)."""
    details = details or {}
    before, after = details.get("before"), details.get("after")
    lines: list[str] = []
    if before is not None and after is not None:
        for key in details.get("changed") or changed_fields(before, after):
            if key in ("created_at", "last_login_at", "has_photo", "role_name_ar"):
                continue
            name = FIELD_NAMES.get(key, key)
            lines.append(f"{name}: {_show(before.get(key))} ← {_show(after.get(key))}")
    elif after is not None:
        lines += [f"{FIELD_NAMES.get(k, k)}: {_show(v)}" for k, v in after.items()
                  if k in FIELD_NAMES and v not in (None, "")]
    elif before is not None:
        lines += [f"{FIELD_NAMES.get(k, k)}: {_show(v)}" for k, v in before.items()
                  if k in FIELD_NAMES and v not in (None, "")]
    extra = details.get("extra") or {}
    if extra.get("password_changed"):
        lines.append("تغيّرت كلمة المرور")
    if extra.get("attached_file"):
        lines.append(f"إرفاق ملف: {extra['attached_file']}")
    # المرفقات داخل القاعدة (المرحلة 8-ب)
    if extra.get("attached_files"):
        lines.append("إرفاق: " + "، ".join(extra["attached_files"]))
    if extra.get("removed_files"):
        lines.append("حذف مرفق: " + "، ".join(extra["removed_files"]))
    if extra.get("attachment_note"):
        lines.append(f"ملاحظة مرفق: {extra['attachment_note']}")
    if extra.get("first_admin"):
        lines.append("إنشاء المدير الأوّل عند أوّل تشغيل")
    for key, title in (("added", "صلاحيات أُضيفت"), ("removed", "صلاحيات أُزيلت"),
                       ("granted", "الصلاحيات التي كانت ممنوحة")):
        if extra.get(key):
            lines.append(f"{title}: " + "، ".join(extra[key]))
    if "overrides_before" in extra or "overrides_after" in extra:
        old, new = extra.get("overrides_before") or {}, extra.get("overrides_after") or {}
        names = {"allow": "سماح", "deny": "منع"}
        for code in sorted(set(old) | set(new)):
            if old.get(code) != new.get(code):
                lines.append(f"{code}: {names.get(old.get(code), 'وراثة')} ← {names.get(new.get(code), 'وراثة')}")
    if extra.get("action_password_for"):
        target = extra["action_password_for"]
        target = "، ".join(target) if isinstance(target, list) else str(target)
        lines.append(f"كلمة مرور إجراء لـ: {target}")
    return lines


class AuditService:
    def __init__(self, db: Database | None = None, repository: AuditRepository | None = None) -> None:
        self.repository = repository or AuditRepository(db)

    def record(self, ex: Executor, *, action: str, entity: str, entity_id: Any,
               entity_label: str = "", record_label: str = "",
               before: dict | None = None, after: dict | None = None,
               lines: dict[str, dict[str, list[dict]]] | None = None,
               extra: dict[str, Any] | None = None) -> int:
        """يسجّل سطرًا في ``sec.audit_log`` داخل المعاملة نفسها (``ex`` = Tx)."""
        b, a = snapshot(before), snapshot(after)
        details: dict[str, Any] = {"v": 1, "before": b, "after": a}
        if b is not None and a is not None:
            details["changed"] = changed_fields(b, a)
        if lines:
            details["lines"] = {
                table: {"before": [snapshot(r) for r in (pair.get("before") or [])],
                        "after": [snapshot(r) for r in (pair.get("after") or [])]}
                for table, pair in lines.items()
            }
        if extra:
            details["extra"] = _json_value(extra)
        return self.repository.insert(ex, {
            "user_id": SESSION.user_id,
            "username": SESSION.username or None,
            "action": action,
            "entity": entity,
            "entity_label": entity_label or None,
            "entity_id": entity_id,
            "record_label": (record_label or "")[:200] or None,
            "details": details,
            "device_name": device_name(),
        })

    def history(self, entity: str, entity_id: Any) -> list[dict]:
        return self.repository.list_for(entity, entity_id)

    # ---- شاشة «سجلّ التعديلات» -------------------------------------------------
    def list_entries(self, user_id: int | None = None, action: str | None = None, entity: str | None = None,
                     date_from=None, date_to=None, keyword: str = "",  # noqa: ANN001 - date
                     limit: int = 1000) -> list[dict[str, Any]]:
        """السطور + اسم العملية بالعربية + وصف التغييرات (بصلاحية «عرض» سجلّ التعديلات)."""
        from app.services.permission_service import PermissionService

        PermissionService.require("sys.audit_log.view")
        rows = self.repository.list_entries(user_id=user_id, action=action, entity=entity,
                                            date_from=date_from, date_to=date_to, keyword=keyword, limit=limit)
        for row in rows:
            row["action_ar"] = ACTION_NAMES.get(row["action"], row["action"])
            row["user_display"] = (row.get("full_name") or "").strip() or row.get("username") or ""
            row["change_lines"] = describe_details(row.get("details"))
            row["summary"] = " · ".join(row["change_lines"][:3])
        return rows

    def list_entity_kinds(self) -> list[dict[str, Any]]:
        return self.repository.list_entity_kinds()
