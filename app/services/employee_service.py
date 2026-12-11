"""خدمة شاشة «ملف الموظفين» (المرحلة 5 — النموذج 1 الذي اختاره المستخدم، دون قائمة «البحث والتسجيل»).

شاشة الأكسس ``FEMP1`` على الجدول ``tbInformation`` ← ``hr.employees`` (القاموس 3-1).

* **الاسم مطلوب ولا يتكرّر** (بصرف النظر عن حالة الأحرف والمسافات)، و**رقم الهوية لا يتكرّر**، و**الرقم الوظيفي لا
  يتكرّر** — في الأكسس: «هذا الموظف موجود بالفعل». ويُقفل الجدول أثناء الحفظ حتى لا يُسجَّل المكرَّر من جهازين معًا.
* **المسلسل والرقم الوظيفي** يقترحهما البرنامج (أكبر رقم + 1، كقيمة الأكسس الافتراضية ``DMax(...) + 1``)، ويمكن
  كتابتهما يدويًّا. والمسلسل الفارغ عند الإضافة = التالي.
* **الحسابات كالأكسس:** إجمالي الراتب والأجر اليومي وأجر الساعة أعمدة محسوبة في القاعدة؛ و**رصيد الأجازات** كما في
  FEMP1: ``DateDiff('m', تاريخ التعيين، اليوم) × 2.5 − مجموع أيام الأجازات المدفوعة (t6) + مجموع أيام الإضافي
  «إضافة للرصيد»`` (``leave_balance``).
* **صورة الموظف داخل القاعدة** (``photo`` + ``photo_mime``) — صور JPG / PNG / BMP / GIF، وتُفحص بدايتها.
* **الموظف المستعمل في الحركات لا يُحذف** (رسالة بعدد حركاته في كلّ جدول).
* **سجلّ الراتب الأساسي بتاريخ سريان** (قرار المستخدم 27، ``hr.salary_history``): المستخدم يكتب أيّ تاريخ في «تاريخ
  سريان الراتب»، وإذا تغيّر الراتب الأساسي يُسأل «الشهر الحالي أم الشهر القادم؟» ← يسري من أوّل ذلك الشهر (سجلّ جديد،
  أو تصحيح سجلّ الشهر نفسه). و``basic_salary`` في الملف = **الساري اليوم** (والإجمالي والأجر اليومي منه)، والزيادة
  القادمة تظهر «قادم» حتى يأتي شهرها. والبدلات بلا تاريخ سريان (الأساسي وحده — قرار المستخدم).
* كلّ عملية بصلاحيتها ``emp.employees.*``، وكلّ إضافة وتعديل وحذف في سجلّ التعديلات، وحماية التعديل المتزامن
  (``row_version``)، والمرفقات تُحذف مع السجلّ في المعاملة نفسها — كأحمد نور.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.employee_repository import (DATE_COLUMNS, INT_COLUMNS, MONEY_COLUMNS, PLAIN_COLUMNS,
                                                  REF_COLUMNS, TEXT_COLUMNS, USAGE_TABLES, EmployeeRepository)
from app.repositories.salary_history_repository import SalaryHistoryRepository
from app.security.session import SESSION
from app.services.attachment_service import TARGETS, delete_record_attachments
from app.services.audit_service import AuditService
from app.services.concurrency import ConcurrencyGuard
from app.services.errors import BusinessError
from app.services.lookup_source import PAGE_SIZE, SearchField, SqlLookupSource
from app.services.permission_service import PermissionService

PERM = "emp.employees"
ENTITY = "hr.employees"
MONTHLY_LEAVE_DAYS = 2.5                  # الأكسس: ([res] * 2.5)
DEFAULT_WORK_HOURS = 8.0                  # القيمة الافتراضية لـ Hour1
EXPIRY_WARNING_DAYS = 60                  # «باقٍ N يومًا» قبل الانتهاء (كالنماذج المعروضة)
MAX_PHOTO_MB = 5
PHOTO_TYPES: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/bmp": (b"BM",),
    "image/gif": (b"GIF87a", b"GIF89a"),
}
LABELS: dict[str, str] = {
    "serial_no": "المسلسل", "employee_no": "الرقم الوظيفي", "full_name": "اسم الموظف", "id_number": "رقم الهوية",
    "residence_no": "رقم الإقامة", "passport_no": "رقم الجواز", "work_card_no": "رقم بطاقة العمل",
    "health_insurance_no": "رقم التأمين الصحي", "health_card_no": "رقم البطاقة الصحية", "phone": "الجوال",
    "notes": "ملاحظات", "department_id": "القسم", "profession_id": "المهنة", "nationality_id": "الجنسية",
    "employment_type_id": "نوع التعيين", "status_id": "حالة الموظف", "basic_salary": "الراتب الأساسي",
    "housing_allowance": "بدل السكن", "transport_allowance": "بدل المواصلات", "other_allowance": "أخرى",
    "work_hours": "ساعات العمل",
}
USAGE_LABELS = dict(USAGE_TABLES)


@dataclass(frozen=True)
class DocumentDef:
    """وثيقة في جدول «الوثائق والعقد»: أعمدتها في ``hr.employees``."""

    key: str
    title: str
    icon: str
    number: str | None
    start: str
    end: str


DOCUMENTS: tuple[DocumentDef, ...] = (
    DocumentDef("id", "الهوية", "🪪", "id_number", "id_issue_date", "id_expiry_date"),
    DocumentDef("residence", "الإقامة", "🛂", "residence_no", "residence_issue_date", "residence_expiry_date"),
    DocumentDef("passport", "الجواز", "📘", "passport_no", "passport_issue_date", "passport_expiry_date"),
    DocumentDef("work_card", "بطاقة العمل", "💼", "work_card_no", "work_card_start_date", "work_card_expiry_date"),
    DocumentDef("health_insurance", "التأمين الصحي", "🛡", "health_insurance_no", "health_insurance_start_date",
                "health_insurance_expiry_date"),
    DocumentDef("health_card", "البطاقة الصحية", "➕", "health_card_no", "health_card_start_date",
                "health_card_expiry_date"),
    DocumentDef("contract", "عقد العمل", "📝", None, "contract_start_date", "contract_end_date"),
)

OK, SOON, EXPIRED, NONE = "ok", "soon", "expired", "none"

# ---- سجلّ الراتب الأساسي (قرار المستخدم 27) ----------------------------------------------------------
APPLY_CURRENT, APPLY_NEXT = "current", "next"      # «الشهر الحالي» / «الشهر القادم»
SALARY_OLD, SALARY_CURRENT, SALARY_UPCOMING = "old", "current", "upcoming"
SALARY_STATUS_TEXT = {SALARY_OLD: "سابق", SALARY_CURRENT: "ساري", SALARY_UPCOMING: "قادم"}
APPLY_TEXT = {APPLY_CURRENT: "الشهر الحالي", APPLY_NEXT: "الشهر القادم"}
MONEY_TOLERANCE = 0.005


def month_start(day: dt.date) -> dt.date:
    return day.replace(day=1)


def next_month_start(day: dt.date) -> dt.date:
    return dt.date(day.year + day.month // 12, day.month % 12 + 1, 1)


def effective_month(typed: dt.date, apply: str) -> dt.date:
    """التاريخ المكتوب + اختيار الرسالة ← «يسري من»: أوّل شهره (الحالي) أو أوّل الشهر الذي بعده (القادم)."""
    if apply == APPLY_CURRENT:
        return month_start(typed)
    if apply == APPLY_NEXT:
        return next_month_start(typed)
    raise BusinessError("اختر تطبيق الراتب الأساسي الجديد في الشهر الحالي أو الشهر القادم.")


def salary_rows(history: list[dict[str, Any]], today: dt.date) -> list[dict[str, Any]]:
    """سجلّ الراتب للعرض (الأحدث أوّلًا): الفرق عن السجلّ السابق، والحالة سابق / ساري / قادم."""
    ordered = sorted(history, key=lambda r: r["effective_from"])
    current_index = None
    for index, row in enumerate(ordered):
        if row["effective_from"] <= today:
            current_index = index
    if current_index is None and ordered:            # كلّها بعد اليوم ← أوّلها هو الساري (كـ hr.basic_salary_on)
        current_index = 0
    out = []
    for index, row in enumerate(ordered):
        previous = ordered[index - 1]["basic_salary"] if index else None
        status = (SALARY_CURRENT if index == current_index else
                  SALARY_UPCOMING if current_index is not None and index > current_index else SALARY_OLD)
        out.append({**row, "basic_salary": float(row["basic_salary"] or 0),
                    "difference": None if previous is None else float(row["basic_salary"] or 0) - float(previous or 0),
                    "status": status, "status_text": SALARY_STATUS_TEXT[status]})
    return list(reversed(out))


# ---- الحسابات (كالأكسس) -----------------------------------------------------------------------------
def months_diff(start: dt.date | None, end: dt.date) -> int | None:
    """``DateDiff('m', start, end)`` في الأكسس: عدد حدود الأشهر بين التاريخين (لا الأشهر الكاملة)."""
    if start is None:
        return None
    return (end.year - start.year) * 12 + (end.month - start.month)


def leave_balance(hire_date: dt.date | None, today: dt.date, paid_leave_days: float = 0,
                  overtime_balance_days: float = 0) -> float | None:
    """رصيد الأجازات حتى اليوم — شاشة الأكسس FEMP1: ``([res] * 2.5) - [leave] + [d25]`` حيث
    ``res = DateDiff('m', [datetaa3in], Date())``؛ ودون تاريخ تعيين لا رصيد (فارغ كالأكسس)."""
    months = months_diff(hire_date, today)
    if months is None:
        return None
    return months * MONTHLY_LEAVE_DAYS - float(paid_leave_days or 0) + float(overtime_balance_days or 0)


def days_text(value: float | None) -> str:
    """«17 يومًا» / «17.5 يومًا» / «—»."""
    if value is None:
        return "—"
    number = round(float(value), 2)
    text = f"{number:g}" if number != int(number) else str(int(number))
    return f"{text} يومًا"


def document_status(end: dt.date | None, today: dt.date) -> tuple[str, str]:
    """حالة الوثيقة حسب تاريخ نهايتها: (النوع، النصّ) — ساريّة · باقٍ N يومًا · منتهية · —."""
    if end is None:
        return NONE, "—"
    left = (end - today).days
    if left < 0:
        return EXPIRED, f"منتهية منذ {-left} يومًا"
    if left <= EXPIRY_WARNING_DAYS:
        return SOON, f"باقٍ {left} يومًا"
    return OK, "سارية"


def documents(record: dict[str, Any] | None, today: dt.date) -> list[dict[str, Any]]:
    """صفوف جدول «الوثائق والعقد» للموظف."""
    record = record or {}
    rows = []
    for d in DOCUMENTS:
        end = record.get(d.end)
        kind, text = document_status(end, today)
        rows.append({"id": d.key, "title": d.title, "icon": d.icon,
                     "number": record.get(d.number) if d.number else None,
                     "start": record.get(d.start), "end": end, "status": text, "status_kind": kind})
    return rows


def photo_mime(data: bytes) -> str:
    """نوع الصورة من بداية محتواها (لا من الامتداد) — وإلا خطأ."""
    for mime, magics in PHOTO_TYPES.items():
        if any(data.startswith(m) for m in magics):
            return mime
    raise BusinessError("ملف الصورة غير صالح — المسموح: JPG أو PNG أو BMP أو GIF.")


class EmployeeService:
    def __init__(self, db: Database | None = None, repository: EmployeeRepository | None = None,
                 audit: AuditService | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or EmployeeRepository(self.db)
        self.audit = audit or AuditService(self.db)
        self.guard = ConcurrencyGuard(self.db)
        self.salaries = SalaryHistoryRepository(self.db)

    @staticmethod
    def _require(action: str) -> None:
        PermissionService.require(f"{PERM}.{action}")

    @staticmethod
    def entity_label() -> str:
        return TARGETS[ENTITY].label

    # ---- القراءة -------------------------------------------------------------
    def get(self, employee_id: int, today: dt.date | None = None) -> dict[str, Any] | None:
        """السجلّ بأسماء الإعدادات، والحسابات، ورصيد الأجازات، والصورة."""
        self._require("view")
        row = self.repository.get(int(employee_id))
        out = self._public(row, today)
        if out is not None:
            out.update(self._salary_info(int(employee_id), today or dt.date.today()))
        return out

    def _salary_info(self, employee_id: int, today: dt.date, ex=None) -> dict[str, Any]:  # noqa: ANN001
        """سجلّ الراتب (الأحدث أوّلًا) + السجلّ الساري والقادم (أقرب سجلّ بعد اليوم)."""
        rows = salary_rows(self.salaries.history(employee_id, ex=ex), today)
        current = next((r for r in rows if r["status"] == SALARY_CURRENT), None)
        upcoming = [r for r in rows if r["status"] == SALARY_UPCOMING]
        return {"salary_history": rows, "current_salary": current, "upcoming_salary": upcoming[-1] if upcoming else None}

    def salary_history(self, employee_id: int, today: dt.date | None = None) -> list[dict[str, Any]]:
        self._require("view")
        return salary_rows(self.salaries.history(int(employee_id)), today or dt.date.today())

    def basic_salary_on(self, employee_id: int, on_date: dt.date) -> float:
        """الراتب الأساسي الساري في تاريخ (لإيصال الراتب والتقارير)."""
        self._require("view")
        return self.salaries.basic_on(int(employee_id), on_date)

    def salary_changed(self, employee_id: int, basic_salary: Any) -> bool:
        """هل يختلف الراتب الأساسي المكتوب عن الساري اليوم؟ (لسؤال «الشهر الحالي أم القادم؟» قبل الحفظ)"""
        row = self.repository.get(int(employee_id), with_photo=False)
        new = self._float(basic_salary, "basic_salary", 0.0)
        return row is not None and abs(new - float(row["basic_salary"] or 0)) > MONEY_TOLERANCE

    @staticmethod
    def _public(row: dict[str, Any] | None, today: dt.date | None = None) -> dict[str, Any] | None:
        if row is None:
            return None
        today = today or dt.date.today()
        out = dict(row)
        if out.get("photo") is not None:
            out["photo"] = bytes(out["photo"])
        out["service_months"] = months_diff(row.get("hire_date"), today)
        out["leave_balance_days"] = leave_balance(row.get("hire_date"), today, row.get("paid_leave_days"),
                                                  row.get("overtime_balance_days"))
        return out

    def ordered_ids(self) -> list[int]:
        self._require("view")
        return self.repository.ordered_ids()

    def search(self, filters: dict[str, Any] | None = None, offset: int = 0,
               limit: int | None = PAGE_SIZE) -> list[dict[str, Any]]:
        """نافذة البحث: الفلاتر مجتمعة (الكود · أيّ جزء من الاسم · القسم · المهنة · الجنسية) في القاعدة كلّها."""
        self._require("view")
        return self.repository.search(filters, offset, limit)

    def search_count(self, filters: dict[str, Any] | None = None) -> int:
        self._require("view")
        return self.repository.search_count(filters)

    def export_rows(self, today: dt.date | None = None) -> list[dict[str, Any]]:
        """كلّ الموظفين (لتصدير إكسل) بالحسابات ورصيد الأجازات."""
        self._require("export")
        return [self._public(r, today) for r in self.repository.export_rows()]

    def next_numbers(self) -> dict[str, int]:
        """المسلسل والرقم الوظيفي المقترحان للموظف الجديد (أكبر رقم + 1)."""
        return {c: self.repository.next_number(c) for c in INT_COLUMNS}

    def reference_source(self, column: str) -> SqlLookupSource:
        """مصدر قائمة القسم / المهنة / الجنسية / نوع التعيين / الحالة (أوّل 300 + «عرض المزيد»)."""
        table = REF_COLUMNS[column]
        return SqlLookupSource(table, "id, name", (SearchField("name", LABELS[column]),), order_by="name, id",
                               db=self.db)

    def code_source(self) -> SqlLookupSource:
        """مصدر قائمة «الكود» في نافذة البحث (أوّل 300 + «عرض المزيد»)."""
        return SqlLookupSource("hr.employees", "id, full_name", (SearchField("id", "الكود", "id"),),
                               order_by="id", db=self.db)

    # ---- التحقّق الفوري -------------------------------------------------------
    def name_taken(self, name: str, exclude_id: int | None = None) -> bool:
        name = " ".join(str(name or "").split())
        found = self.repository.find_by_name(name) if name else None
        return found is not None and found["id"] != exclude_id

    def id_number_taken(self, id_number: str, exclude_id: int | None = None) -> bool:
        text = str(id_number or "").strip()
        found = self.repository.find_by_id_number(text) if text else None
        return found is not None and found["id"] != exclude_id

    def employee_no_taken(self, number: Any, exclude_id: int | None = None) -> bool:
        try:
            value = self._int(number, "employee_no")
        except BusinessError:
            return False
        found = self.repository.find_by_employee_no(value) if value is not None else None
        return found is not None and found["id"] != exclude_id

    def usage_message(self, name: str, usage: dict[str, int]) -> str:
        parts = " · ".join(f"{USAGE_LABELS[t]}: {n}" for t, n in usage.items())
        return (f"لا يمكن حذف الموظف «{name}» لأنّ له حركات ({sum(usage.values())}) — {parts}."
                "\nيمكن تغيير حالته (مثل «غير نشط») بدل حذفه.")

    # ---- تجهيز البيانات ----------------------------------------------------
    @staticmethod
    def _int(value: Any, column: str) -> int | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        try:
            number = int(str(value).strip()) if not isinstance(value, int) else value
        except ValueError:
            raise BusinessError(f"{LABELS[column]} يجب أن يكون رقمًا صحيحًا.") from None
        if number <= 0 or number > 2_147_483_647:
            raise BusinessError(f"{LABELS[column]} يجب أن يكون رقمًا موجبًا.")
        return number

    @staticmethod
    def _float(value: Any, column: str, default: float) -> float:
        if value is None or (isinstance(value, str) and not value.strip()):
            return default
        try:
            number = float(str(value).replace(",", "").strip()) if not isinstance(value, (int, float)) else float(value)
        except ValueError:
            raise BusinessError(f"{LABELS[column]} يجب أن يكون رقمًا.") from None
        if number < 0:
            raise BusinessError(f"{LABELS[column]} لا يكون سالبًا.")
        return number

    def _clean(self, data: dict[str, Any], creating: bool) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        for column, limit in TEXT_COLUMNS.items():
            if column not in data and not creating:
                continue
            text = " ".join(str(data.get(column) or "").split())
            if len(text) > limit:
                raise BusinessError(f"{LABELS[column]} أطول من المسموح ({limit} حرفًا).")
            clean[column] = text or None
        if not clean.get("full_name") and ("full_name" in data or creating):
            raise BusinessError("اسم الموظف مطلوب.")
        for column in INT_COLUMNS:
            if column in data or creating:
                clean[column] = self._int(data.get(column), column)
        for column in DATE_COLUMNS:
            if column in data or creating:
                value = data.get(column)
                if isinstance(value, dt.datetime):
                    value = value.date()
                if value is not None and not isinstance(value, dt.date):
                    raise BusinessError("تاريخ غير صالح.")
                clean[column] = value
        for column in REF_COLUMNS:
            if column in data or creating:
                clean[column] = self._int(data.get(column), column)
        for column in MONEY_COLUMNS:
            if column in data or creating:
                default = DEFAULT_WORK_HOURS if column == "work_hours" else 0.0
                clean[column] = self._float(data.get(column), column, default)
        if "photo" in data:                         # وجود المفتاح = تغيّرت الصورة (None = حُذفت)
            photo = data.get("photo")
            if photo:
                photo = bytes(photo)
                if len(photo) > MAX_PHOTO_MB * 1024 * 1024:
                    raise BusinessError(f"حجم الصورة أكبر من المسموح ({MAX_PHOTO_MB} ميجابايت).")
                clean["photo"], clean["photo_mime"] = photo, photo_mime(photo)
            else:
                clean["photo"], clean["photo_mime"] = None, None
        return clean

    def _check(self, tx, clean: dict[str, Any], exclude_id: int | None) -> None:  # noqa: ANN001 - Tx
        """التكرار والقيم المرجعية — داخل المعاملة بعد قفل الجدول."""
        name = clean.get("full_name")
        if name:
            found = self.repository.find_by_name(name, ex=tx)
            if found is not None and found["id"] != exclude_id:
                raise BusinessError(f"اسم الموظف «{name}» موجود من قبل (الكود {found['id']}).")
        if clean.get("id_number"):
            found = self.repository.find_by_id_number(clean["id_number"], ex=tx)
            if found is not None and found["id"] != exclude_id:
                raise BusinessError(f"رقم الهوية «{clean['id_number']}» مسجَّل للموظف «{found['full_name']}».")
        if clean.get("employee_no") is not None:
            found = self.repository.find_by_employee_no(clean["employee_no"], ex=tx)
            if found is not None and found["id"] != exclude_id:
                raise BusinessError(f"الرقم الوظيفي {clean['employee_no']} مسجَّل للموظف «{found['full_name']}».")
        for column, table in REF_COLUMNS.items():
            value = clean.get(column)
            if value is not None and not self.repository.reference_exists(table, value, ex=tx):
                raise BusinessError(f"{LABELS[column]} المختار غير موجود — اضغط «تحديث» واختر من القائمة.")

    @staticmethod
    def _lock(tx) -> None:  # noqa: ANN001 - Tx
        tx.execute("LOCK TABLE hr.employees IN SHARE ROW EXCLUSIVE MODE")   # الاسم ورقم الهوية بين الأجهزة

    # ---- إضافة / تعديل / حذف ---------------------------------------------------
    @staticmethod
    def _salary_date(data: dict[str, Any], today: dt.date) -> dt.date:
        value = data.get("salary_effective_date")
        if isinstance(value, dt.datetime):
            value = value.date()
        if value is None:
            return today
        if not isinstance(value, dt.date):
            raise BusinessError("تاريخ سريان الراتب غير صالح.")
        return value

    @staticmethod
    def _salary_note(apply: str | None, today: dt.date) -> str:
        user = SESSION.username or None
        head = APPLY_TEXT.get(apply or "", "تسجيل الموظف")
        return f"{head} — {user + ' ' if user else ''}{today:%d/%m/%Y}"

    def create(self, data: dict[str, Any], today: dt.date | None = None) -> int:
        """والراتب الأساسي يُسجَّل أوّلَ سجلّ في «سجلّ الراتب» من أوّل شهر «تاريخ سريان الراتب» (أو الشهر الحالي)."""
        self._require("create")
        self._require("save")
        today = today or dt.date.today()
        clean = self._clean(data, creating=True)
        start = month_start(self._salary_date(data, today))
        with self.db.atomic() as tx:
            self._lock(tx)
            if clean.get("serial_no") is None:
                clean["serial_no"] = self.repository.next_number("serial_no", ex=tx)
            self._check(tx, clean, None)
            employee_id = self.repository.create(clean, ex=tx)
            self.salaries.upsert(employee_id, start, clean["basic_salary"], self._salary_note(None, today), ex=tx)
            self.audit.record(tx, action="create", entity=ENTITY, entity_id=employee_id,
                              entity_label=self.entity_label(), record_label=clean["full_name"],
                              after=self._snapshot(tx, employee_id),
                              extra={"salary_history": f"{clean['basic_salary']:,.2f} يسري من {start:%d/%m/%Y}"})
        return employee_id

    def update(self, employee_id: int, data: dict[str, Any], expected_version: int | None = None,
               salary_apply: str | None = None, today: dt.date | None = None) -> dt.date | None:
        """إذا تغيّر الراتب الأساسي عن الساري اليوم: ``salary_apply`` = «الشهر الحالي» أو «الشهر القادم» (من رسالة
        الشاشة) ← سجلّ في «سجلّ الراتب» يسري من أوّل ذلك الشهر، و``basic_salary`` في الملف يبقى الساري اليوم.
        يعيد «يسري من» إن سُجِّل راتب جديد."""
        self._require("edit")
        self._require("save")
        today = today or dt.date.today()
        clean = self._clean(data, creating=False)
        typed = self._salary_date(data, today)
        employee_id = int(employee_id)
        start = None
        with self.db.atomic() as tx:
            self._lock(tx)
            current = self._snapshot(tx, employee_id, for_update=True)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=employee_id)
            if current is None:
                raise BusinessError("الموظف غير موجود.")
            self._check(tx, clean, employee_id)
            new_basic = clean.get("basic_salary")
            if new_basic is not None and abs(new_basic - float(current["basic_salary"] or 0)) > MONEY_TOLERANCE:
                start = effective_month(typed, salary_apply or "")
            extra = None
            if start is not None:
                if not self.salaries.count(employee_id, ex=tx):      # احتياط: موظف بلا سجلّ ← راتبه القديم أوّلًا
                    self.salaries.seed_missing(ex=tx)
                self.salaries.upsert(employee_id, start, new_basic, self._salary_note(salary_apply, today), ex=tx)
                extra = {"salary_history": f"{new_basic:,.2f} يسري من {start:%d/%m/%Y} "
                                           f"({APPLY_TEXT[salary_apply]})"}
            if "basic_salary" in clean:                  # الأساسي في الملف = الساري اليوم حسب سجلّ الراتب
                clean["basic_salary"] = (self.salaries.basic_on(employee_id, today, ex=tx) if start is not None
                                         else current["basic_salary"])
            changed = self.repository.update(employee_id, clean, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, changed, expected_version, entity=ENTITY, entity_id=employee_id)
            after = self._snapshot(tx, employee_id)
            self.audit.record(tx, action="update", entity=ENTITY, entity_id=employee_id,
                              entity_label=self.entity_label(), record_label=after["full_name"], before=current,
                              after=after, extra=extra)
        return start

    def delete_salary_entry(self, employee_id: int, entry_id: int, today: dt.date | None = None) -> None:
        """حذف سجلّ من «سجلّ الراتب» (لا يُحذف آخر سجلّ متبقٍّ)، ثم الراتب الساري في الملف يُحدَّث."""
        self._require("edit")
        self._require("save")
        today = today or dt.date.today()
        employee_id, entry_id = int(employee_id), int(entry_id)
        with self.db.atomic() as tx:
            self._lock(tx)
            before = self._snapshot(tx, employee_id, for_update=True)
            entry = self.salaries.get(entry_id, ex=tx, for_update=True)
            if before is None or entry is None or entry["employee_id"] != employee_id:
                raise BusinessError("سجلّ الراتب غير موجود — اضغط «تحديث».")
            if self.salaries.count(employee_id, ex=tx) <= 1:
                raise BusinessError("لا يُحذف آخر سجلّ في «سجلّ الراتب» — عدِّل الراتب الأساسي بدلًا من ذلك.")
            self.salaries.delete(entry_id, ex=tx)
            self.salaries.sync_employee(employee_id, today, ex=tx)
            after = self._snapshot(tx, employee_id)
            self.audit.record(tx, action="update", entity=ENTITY, entity_id=employee_id,
                              entity_label=self.entity_label(), record_label=before["full_name"], before=before,
                              after=after,
                              extra={"salary_history_deleted": f"{float(entry['basic_salary']):,.2f} يسري من "
                                                               f"{entry['effective_from']:%d/%m/%Y}"})

    def delete(self, employee_id: int, expected_version: int | None = None) -> None:
        self._require("delete")
        employee_id = int(employee_id)
        with self.db.atomic() as tx:
            current = self._snapshot(tx, employee_id, for_update=True)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=employee_id)
            if current is None:
                raise BusinessError("الموظف غير موجود.")
            usage = self.repository.usage(employee_id, ex=tx)
            if usage:
                raise BusinessError(self.usage_message(current["full_name"], usage))
            deleted = self.repository.delete(employee_id, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, deleted, expected_version, entity=ENTITY, entity_id=employee_id)
            delete_record_attachments(tx, ENTITY, employee_id)       # المرفقات تُحذف مع السجلّ
            self.audit.record(tx, action="delete", entity=ENTITY, entity_id=employee_id,
                              entity_label=self.entity_label(), record_label=current["full_name"], before=current)

    def usage(self, employee_id: int) -> dict[str, int]:
        self._require("view")
        return self.repository.usage(int(employee_id))

    def _snapshot(self, tx, employee_id: int, for_update: bool = False) -> dict[str, Any] | None:  # noqa: ANN001
        """أعمدة الجدول (دون الصورة نفسها: حجمها فقط) — لسجلّ التعديلات وحماية التعديل المتزامن."""
        row = self.repository.get(employee_id, ex=tx, for_update=for_update, with_photo=False)
        if row is None:
            return None
        snap = {c: row[c] for c in PLAIN_COLUMNS}
        size = row.get("photo_size")
        snap["photo_info"] = f"صورة ({int(size):,} بايت)" if size else None   # «photo» نفسها لا تُسجَّل
        return snap


class EmployeeSearchSource:
    """مصدر نافذة البحث (F1) بالفلاتر — صفحات من 300 على خدمة الشاشة (بصلاحية «عرض»)."""

    page_size = PAGE_SIZE
    id_key = "id"

    def __init__(self, service: EmployeeService) -> None:
        self.service = service

    def fetch(self, filters: dict[str, Any] | None = None, offset: int = 0,
              limit: int | None = None) -> list[dict[str, Any]]:
        return self.service.search(filters, offset, limit or self.page_size)

    def count(self, filters: dict[str, Any] | None = None) -> int:
        return self.service.search_count(filters)

    def reference_source(self, column: str) -> SqlLookupSource:
        return self.service.reference_source(column)

    def code_source(self) -> SqlLookupSource:
        return self.service.code_source()


__all__ = ["EmployeeService", "EmployeeSearchSource", "salary_rows", "effective_month", "month_start",
           "next_month_start", "APPLY_CURRENT", "APPLY_NEXT", "APPLY_TEXT", "SALARY_CURRENT", "SALARY_UPCOMING",
           "SALARY_OLD", "DOCUMENTS", "DocumentDef", "documents", "document_status",
           "leave_balance", "months_diff", "days_text", "photo_mime", "LABELS", "PERM", "ENTITY",
           "OK", "SOON", "EXPIRED", "NONE", "EXPIRY_WARNING_DAYS", "MAX_PHOTO_MB"]
