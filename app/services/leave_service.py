"""خدمة شاشة «الأجازات» (المرحلة 5) — نفس تصميم «الغيابات» (النموذج 1 من معرض الأجازات، القرار 25).

شاشة الأكسس ``FAGAZANOTPaid`` «طلب أجازة» على الجدول ``TBAgazaNOTPaid`` ← ``hr.leaves`` (القاموس 3-5).

* **رقم القيد** يقترحه البرنامج (أكبر رقم + 1) ويمكن كتابته، ولا يتكرّر.
* **نوع الأجازة** يملأ «راتب مقدم / بدون راتب مقدم» كالأكسس (``t7_AfterUpdate``): النوع «تخصم» وحدها ← «راتب مقدم»،
  وإلا «بدون راتب مقدم»؛ ويُحفظ معه «تخصم / لا تخصم» من النوع (``h1`` / ``h2``).
* **عدد الأيام** = (النهاية − البداية) + 1، و**قيمة الأجازة** = الأيام × الأجر اليومي — عمودان محسوبان في القاعدة.
  والأجر اليومي وتاريخ التعيين يُنسخان من ملف الموظف (``aggrY`` · ``datetaa3in``) ويبقيان ثابتين للقيد.
* **رصيد الأجازات السابق** (``leaveBa``) — كالأكسس (``t3_AfterUpdate``) وطوبق على حركاته:
  ``DateDiff('m', تاريخ التعيين، التاريخ) × 2.5 + أيام الإضافي «إضافة للرصيد» − أيام أجازاته «راتب مقدم»``؛
  والأشهر حتى **تاريخ القيد** لا تاريخ اليوم (قرار المستخدم 2026-12-11؛ والنتيجة نفسها حين يُسجَّل في يومه).
* **الرصيد حتى تاريخه** (``leaveNew1``) كالأكسس (``t9_Exit``): النوع «لا تخصم» وحدها ← الرصيد السابق كما هو،
  وإلا السابق − أيام الأجازة.
* الرصيدان يُحسبان ويُحفظان عند الإضافة، وفي التعديل حين يتغيّر الموظف أو التاريخ أو النوع أو الفترة.
* **البطاقات الأربع**: الموظفون الذين لهم أجازات · أيام أجازات الموظف المختار · إجمالي أيام الأجازات ·
  **رصيد الموظف المختار حتى اليوم** (كملف الموظفين).
* **القائمة: آخر 100 حركة** و«عرض المزيد» يزيد 20 — بفلتر الموظف و/أو التاريخ. ولا «أجازة جماعية» (قرار المستخدم).
* كلّ عملية بصلاحيتها ``trx.leaves.*``، وفي سجلّ التعديلات، وحماية التعديل المتزامن، والمرفقات تُحذف مع القيد.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.database.db import Database, get_db
from app.repositories.leave_repository import PLAIN_COLUMNS, LeaveRepository
from app.services.absence_service import same_month
from app.services.attachment_service import TARGETS, delete_record_attachments
from app.services.audit_service import AuditService
from app.services.concurrency import ConcurrencyGuard
from app.services.employee_service import MONTHLY_LEAVE_DAYS, leave_balance, months_diff
from app.services.errors import BusinessError
from app.services.lookup_source import SearchField, SqlLookupSource
from app.services.permission_service import PermissionService

PERM = "trx.leaves"
ENTITY = "hr.leaves"
FIRST_PAGE = 100                 # القائمة تعرض آخر 100 حركة (كالغيابات)
MORE_STEP = 20                   # «عرض المزيد» يزيد 20 حركة
NOTES_MAX = 100
PHONE_MAX = 25
MAX_DAYS = 366
TICKET_YES = "تم الحصول على تذكرة"
TICKET_NO = "لم يتم الحصول على تذكرة"          # القيمة الافتراضية في الأكسس
LABELS = {"entry_no": "رقم القيد", "entry_date": "التاريخ", "employee_id": "الموظف", "leave_type_id": "نوع الأجازة",
          "start_date": "بداية الأجازة", "end_date": "نهاية الأجازة", "return_date": "تاريخ مباشرة العمل",
          "phone_during_leave": "تليفون أثناء الأجازة", "notes": "ملاحظات", "ticket_obtained": "الحصول على تذكرة"}
BALANCE_KEYS = ("employee_id", "entry_date", "leave_type_id", "start_date", "end_date")


@dataclass(frozen=True)
class Totals:
    """أرقام البطاقات الأربع."""

    employees: int = 0           # ① الموظفون الذين لهم أجازات (بلا تكرار)
    entries: int = 0
    days: float = 0.0            # ③ إجمالي أيام الأجازات — كلّ الموظفين
    paid_days: float = 0.0
    employee_id: int | None = None
    emp_entries: int = 0
    emp_days: float = 0.0        # ② أيام أجازات الموظف المختار
    emp_paid_days: float = 0.0
    emp_balance: float | None = None   # ④ رصيد الموظف المختار حتى اليوم
    emp_months: int | None = None
    emp_overtime: float = 0.0


@dataclass(frozen=True)
class Balance:
    """معادلة الرصيد كما تُعرض وتُحفظ."""

    months: int | None           # DateDiff('m', تاريخ التعيين، تاريخ القيد)
    earned: float                # الأشهر × 2.5
    overtime: float              # أيام الإضافي «إضافة للرصيد» (countAdd)
    used: float                  # أيام أجازاته «راتب مقدم» قبلها (عدا هذا القيد)
    before: float                # رصيد الأجازات السابق (leaveBa)
    days: float | None           # أيام هذه الأجازة
    deducted: bool               # تُخصم أيامها من الرصيد؟
    after: float                 # الرصيد حتى تاريخه (leaveNew1)


def leave_days(start: dt.date | None, end: dt.date | None) -> float | None:
    """عدد أيام الأجازة كالأكسس: ``(dateFinish - dateFirest) + 1``."""
    if start is None or end is None:
        return None
    return float((end - start).days + 1)


def salary_flags(leave_type: dict[str, Any] | None) -> tuple[bool, bool]:
    """(راتب مقدم، بدون راتب مقدم) من نوع الأجازة كالأكسس: «تخصم» وحدها ← راتب مقدم، وإلا بدون راتب مقدم."""
    if leave_type is None:
        return False, False
    paid = bool(leave_type.get("is_deducted")) and not bool(leave_type.get("is_not_deducted"))
    return paid, not paid


def deducts_balance(leave_type: dict[str, Any] | None) -> bool:
    """تُخصم أيام الأجازة من الرصيد؟ كالأكسس (``t9_Exit``): لا تُخصم فقط إن كان النوع «لا تخصم» وحدها."""
    if leave_type is None:
        return True
    return not (bool(leave_type.get("is_not_deducted")) and not bool(leave_type.get("is_deducted")))


def compute_balance(hire_date: dt.date | None, on_date: dt.date | None, overtime_days: float, used_days: float,
                    days: float | None, deducted: bool) -> Balance:
    """رصيد الأجازات كالأكسس — الأشهر حتى تاريخ القيد (قرار المستخدم)؛ ودون تاريخ تعيين أو تاريخ: 0."""
    months = months_diff(hire_date, on_date) if on_date is not None else None
    earned = (months or 0) * MONTHLY_LEAVE_DAYS
    before = earned + float(overtime_days or 0) - float(used_days or 0) if months is not None else 0.0
    after = before - float(days or 0) if deducted else before
    return Balance(months, earned, float(overtime_days or 0), float(used_days or 0), before, days, deducted, after)


def days_text(value: Any) -> str:
    """«يوم واحد» · «يومان» · «3 أيام» · «11 يومًا» · «1.5 يوم»."""
    number = float(value or 0)
    if number != int(number):
        return f"{number:g} يوم"
    n = int(number)
    if n == 1:
        return "يوم واحد"
    if n == 2:
        return "يومان"
    if 3 <= n <= 10:
        return f"{n} أيام"
    return f"{n} يومًا"


class LeaveService:
    def __init__(self, db: Database | None = None, repository: LeaveRepository | None = None,
                 audit: AuditService | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or LeaveRepository(self.db)
        self.audit = audit or AuditService(self.db)
        self.guard = ConcurrencyGuard(self.db)

    @staticmethod
    def _require(action: str) -> None:
        PermissionService.require(f"{PERM}.{action}")

    @staticmethod
    def entity_label() -> str:
        return TARGETS[ENTITY].label

    # ---- القراءة -------------------------------------------------------------
    def get(self, leave_id: int) -> dict[str, Any] | None:
        self._require("view")
        return self.repository.get(int(leave_id))

    def recent(self, employee_id: int | None = None, on_date: dt.date | None = None, offset: int = 0,
               limit: int | None = FIRST_PAGE) -> list[dict[str, Any]]:
        """الأحدث أوّلًا — ``limit`` = 100 أوّل مرّة، ثم يزيد 20 مع كلّ «عرض المزيد»."""
        self._require("view")
        return self.repository.recent(employee_id, on_date, offset, limit)

    def count(self, employee_id: int | None = None, on_date: dt.date | None = None) -> int:
        self._require("view")
        return self.repository.count(employee_id, on_date)

    def totals(self, employee_id: int | None = None, today: dt.date | None = None) -> Totals:
        """البطاقات الأربع؛ و④ رصيد الموظف حتى اليوم كملف الموظفين (الأشهر × 2.5 − المستهلك + الإضافي)."""
        self._require("view")
        row = self.repository.totals(employee_id)
        balance = months = None
        overtime = 0.0
        if employee_id is not None:
            emp = self.repository.employee(int(employee_id)) or {}
            overtime = self.repository.overtime_balance_days(int(employee_id))
            today = today or dt.date.today()
            months = months_diff(emp.get("hire_date"), today)
            balance = leave_balance(emp.get("hire_date"), today, float(row["emp_paid_days"]), overtime)
        return Totals(int(row["employees"]), int(row["entries"]), float(row["days"]), float(row["paid_days"]),
                      employee_id, int(row["emp_entries"]), float(row["emp_days"]), float(row["emp_paid_days"]),
                      balance, months, overtime)

    def next_entry_no(self) -> int:
        return self.repository.next_entry_no()

    def employee(self, employee_id: int, on_date: dt.date | None = None) -> dict[str, Any] | None:
        """الموظف المختار: الاسم والقسم والمهنة و**الأجر اليومي وتاريخ التعيين الحاليّان** (يُنسخان إلى القيد)."""
        self._require("view")
        return self.repository.employee(int(employee_id), on_date=on_date)

    def leave_types(self) -> list[dict[str, Any]]:
        self._require("view")
        return self.repository.leave_types()

    def overlapping(self, employee_id: int | None, start: dt.date | None, end: dt.date | None,
                    exclude_id: int | None = None) -> list[dict[str, Any]]:
        """أجازات الموظف المتداخلة مع الفترة (تنبيه لا يمنع الحفظ)."""
        self._require("view")
        if employee_id is None or start is None or end is None or end < start:
            return []
        return self.repository.overlapping(int(employee_id), start, end, exclude_id)

    def previous_leave(self, record: dict[str, Any]) -> dict[str, Any] | None:
        """الأجازة السابقة لهذه — «تاريخ آخر أجازة» في الطلب المطبوع (قرار المستخدم: لا آخر أجازة كالأكسس)."""
        self._require("view")
        return self.repository.previous_leave(int(record["employee_id"]), record.get("start_date"), record.get("id"))

    def preview_balance(self, employee_id: int | None, entry_date: dt.date | None, leave_type_id: int | None,
                        start: dt.date | None, end: dt.date | None, exclude_id: int | None = None,
                        hire_date: dt.date | None = None) -> Balance | None:
        """الرصيد كما سيُحفظ (للعرض أثناء الكتابة)."""
        self._require("view")
        if employee_id is None:
            return None
        return self._balance(None, int(employee_id), entry_date, leave_type_id, start, end, exclude_id, hire_date)

    def _balance(self, tx, employee_id: int, entry_date: dt.date | None, leave_type_id: int | None,  # noqa: ANN001
                 start: dt.date | None, end: dt.date | None, exclude_id: int | None,
                 hire_date: dt.date | None = None) -> Balance:
        if hire_date is None:
            hire_date = (self.repository.employee(employee_id, ex=tx) or {}).get("hire_date")
        kind = self.repository.leave_type(int(leave_type_id), ex=tx) if leave_type_id is not None else None
        return compute_balance(hire_date, entry_date,
                               self.repository.overtime_balance_days(employee_id, ex=tx),
                               self.repository.paid_days(employee_id, exclude_id, ex=tx),
                               leave_days(start, end), deducts_balance(kind))

    def export_rows(self, employee_id: int | None = None, on_date: dt.date | None = None) -> list[dict[str, Any]]:
        self._require("export")
        return self.repository.recent(employee_id, on_date)

    def lookup_source(self) -> SqlLookupSource:
        """نافذة البحث (F1): رقم القيد · التاريخ · الكود · اسم الموظف · النوع — أوّل 300 + «عرض المزيد»."""
        return SqlLookupSource(
            "hr.leaves a JOIN hr.employees e ON e.id = a.employee_id LEFT JOIN hr.leave_types t ON t.id = a.leave_type_id",
            "a.id, a.entry_no, a.entry_date, a.employee_id, e.full_name AS employee_name, t.name AS leave_type_name, "
            "a.start_date, a.end_date, a.days",
            (SearchField("entry_no", "رقم القيد", "a.entry_no"),
             SearchField("employee_name", "اسم الموظف", "e.full_name"),
             SearchField("employee_id", "الكود", "a.employee_id"),
             SearchField("leave_type_name", "نوع الأجازة", "t.name"),
             SearchField("entry_date", "التاريخ", "to_char(a.entry_date, 'DD/MM/YYYY')")),
            order_by="a.entry_date DESC, a.entry_no DESC, a.id DESC", id_column="a.id", db=self.db)

    # ---- التحقّق --------------------------------------------------------------
    @staticmethod
    def _date(value: Any, label: str, required: bool = True) -> dt.date | None:
        if isinstance(value, dt.datetime):
            value = value.date()
        if value is None or (isinstance(value, str) and not value.strip()):
            if required:
                raise BusinessError(f"{label} مطلوب.")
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
            raise BusinessError("رقم القيد يجب أن يكون رقمًا صحيحًا.") from None
        if number <= 0 or number > 2_147_483_647:
            raise BusinessError("رقم القيد يجب أن يكون رقمًا موجبًا.")
        return number

    @staticmethod
    def _text(value: Any, label: str, limit: int) -> str | None:
        text = " ".join(str(value or "").split())
        if len(text) > limit:
            raise BusinessError(f"{label} أطول من المسموح ({limit} حرفًا).")
        return text or None

    def _clean(self, data: dict[str, Any]) -> dict[str, Any]:
        employee = data.get("employee_id")
        if employee in (None, ""):
            raise BusinessError("اختر الموظف (🔍).")
        leave_type = data.get("leave_type_id")
        if leave_type in (None, ""):
            raise BusinessError("اختر نوع الأجازة.")
        start = self._date(data.get("start_date"), "تاريخ بداية الأجازة")
        end = self._date(data.get("end_date"), "تاريخ نهاية الأجازة")
        if end < start:
            raise BusinessError("نهاية الأجازة قبل بدايتها — صحّح التاريخين.")
        if leave_days(start, end) > MAX_DAYS:
            raise BusinessError(f"مدّة الأجازة أكبر من المسموح ({MAX_DAYS} يومًا).")
        ticket = bool(data.get("ticket_obtained"))
        return {"entry_no": self._entry_no(data.get("entry_no")),
                "entry_date": self._date(data.get("entry_date"), "التاريخ"),
                "employee_id": int(employee), "leave_type_id": int(leave_type), "start_date": start, "end_date": end,
                "return_date": self._date(data.get("return_date"), "تاريخ مباشرة العمل", required=False),
                "phone_during_leave": self._text(data.get("phone_during_leave"), "تليفون أثناء الأجازة", PHONE_MAX),
                "notes": self._text(data.get("notes"), "الملاحظات", NOTES_MAX),
                "ticket_obtained": ticket, "ticket_status": TICKET_YES if ticket else TICKET_NO}

    def _apply_type(self, tx, clean: dict[str, Any]) -> dict[str, Any]:  # noqa: ANN001 - Tx
        kind = self.repository.leave_type(clean["leave_type_id"], ex=tx)
        if kind is None:
            raise BusinessError("نوع الأجازة المختار غير موجود — اضغط «تحديث» واختر من جديد.")
        paid, unpaid = salary_flags(kind)
        clean.update(salary_advance=paid, no_salary_advance=unpaid, type_is_deducted=bool(kind["is_deducted"]),
                     type_is_not_deducted=bool(kind["is_not_deducted"]))
        return kind

    def _apply_employee(self, tx, clean: dict[str, Any], wage_only: bool = False) -> None:  # noqa: ANN001 - Tx
        """الأجر اليومي من راتب تاريخ القيد (سجلّ الراتب — قرار المستخدم 27)، وتاريخ التعيين من ملف الموظف."""
        row = self.repository.employee(clean["employee_id"], ex=tx, on_date=clean["entry_date"])
        if row is None:
            raise BusinessError("الموظف المختار غير موجود — اضغط «تحديث» واختر من جديد.")
        clean["daily_wage"] = float(row["daily_wage"] or 0)
        if not wage_only:
            clean["hire_date"] = row["hire_date"]

    def _apply_balance(self, tx, clean: dict[str, Any], exclude_id: int | None) -> None:  # noqa: ANN001 - Tx
        b = self._balance(tx, clean["employee_id"], clean["entry_date"], clean["leave_type_id"], clean["start_date"],
                          clean["end_date"], exclude_id, clean.get("hire_date"))
        clean.update(balance_before=b.before, balance_after=b.after, overtime_balance_days=b.overtime)

    def _check_entry_no(self, tx, entry_no: int, exclude_id: int | None) -> None:  # noqa: ANN001
        found = self.repository.find_by_entry_no(entry_no, ex=tx)
        if found is not None and found["id"] != exclude_id:
            raise BusinessError(f"رقم القيد {entry_no} مسجَّل من قبل — اترك الرقم المقترح أو اكتب رقمًا آخر.")

    @staticmethod
    def _lock(tx) -> None:  # noqa: ANN001 - Tx
        tx.execute("LOCK TABLE hr.leaves IN SHARE ROW EXCLUSIVE MODE")       # رقم القيد والرصيد بين الأجهزة

    def _label(self, tx, snap: dict[str, Any]) -> str:  # noqa: ANN001
        emp = self.repository.employee(snap["employee_id"], ex=tx) or {}
        return f"قيد {snap['entry_no']} · {emp.get('full_name') or snap['employee_id']} · {snap['entry_date']:%d/%m/%Y}"

    # ---- إضافة / تعديل / حذف ---------------------------------------------------
    def create(self, data: dict[str, Any]) -> int:
        self._require("create")
        self._require("save")
        clean = self._clean(data)
        with self.db.atomic() as tx:
            self._lock(tx)
            self._apply_type(tx, clean)
            self._apply_employee(tx, clean)
            self._apply_balance(tx, clean, None)
            if clean["entry_no"] is None:
                clean["entry_no"] = self.repository.next_entry_no(ex=tx)
            else:
                self._check_entry_no(tx, clean["entry_no"], None)
            leave_id = self.repository.create(clean, ex=tx)
            after = self.repository.snapshot(leave_id, ex=tx)
            self.audit.record(tx, action="create", entity=ENTITY, entity_id=leave_id,
                              entity_label=self.entity_label(), record_label=self._label(tx, after), after=after)
        return leave_id

    def update(self, leave_id: int, data: dict[str, Any], expected_version: int | None = None) -> None:
        self._require("edit")
        self._require("save")
        clean = self._clean(data)
        leave_id = int(leave_id)
        with self.db.atomic() as tx:
            self._lock(tx)
            self.repository.get(leave_id, ex=tx, for_update=True)
            current = self.repository.snapshot(leave_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=leave_id)
            if current is None:
                raise BusinessError("قيد الأجازة غير موجود.")
            if clean["entry_no"] is None:
                clean["entry_no"] = current["entry_no"]
            else:
                self._check_entry_no(tx, clean["entry_no"], leave_id)
            self._apply_type(tx, clean)
            # الأجر اليومي وتاريخ التعيين يبقيان كما سُجِّلا، إلا إذا تغيّر الموظف (كالأكسس عند اختياره).
            if clean["employee_id"] != current["employee_id"]:
                self._apply_employee(tx, clean)
            else:
                clean["daily_wage"], clean["hire_date"] = current["daily_wage"], current["hire_date"]
                if not same_month(clean["entry_date"], current["entry_date"]):     # شهر آخر ← أجر راتب شهره
                    self._apply_employee(tx, clean, wage_only=True)
            # الرصيدان يُعاد حسابهما إن تغيّر ما يُبنى عليه؛ وإلا يبقيان كما حُفظا.
            if any(clean[k] != current[k] for k in BALANCE_KEYS):
                self._apply_balance(tx, clean, leave_id)
            changed = self.repository.update(leave_id, clean, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, changed, expected_version, entity=ENTITY, entity_id=leave_id)
            after = self.repository.snapshot(leave_id, ex=tx)
            self.audit.record(tx, action="update", entity=ENTITY, entity_id=leave_id,
                              entity_label=self.entity_label(), record_label=self._label(tx, after), before=current,
                              after=after)

    def delete(self, leave_id: int, expected_version: int | None = None) -> None:
        self._require("delete")
        leave_id = int(leave_id)
        with self.db.atomic() as tx:
            self.repository.get(leave_id, ex=tx, for_update=True)
            current = self.repository.snapshot(leave_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=leave_id)
            if current is None:
                raise BusinessError("قيد الأجازة غير موجود.")
            label = self._label(tx, current)
            deleted = self.repository.delete(leave_id, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, deleted, expected_version, entity=ENTITY, entity_id=leave_id)
            delete_record_attachments(tx, ENTITY, leave_id)        # المرفقات تُحذف مع القيد
            self.audit.record(tx, action="delete", entity=ENTITY, entity_id=leave_id,
                              entity_label=self.entity_label(), record_label=label, before=current)


__all__ = ["LeaveService", "Totals", "Balance", "compute_balance", "leave_days", "salary_flags", "deducts_balance",
           "days_text", "PERM", "ENTITY", "FIRST_PAGE", "MORE_STEP", "TICKET_YES", "TICKET_NO", "PLAIN_COLUMNS"]
