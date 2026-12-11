"""خدمة شاشة «المكافآت» (المرحلة 5) — نفس تصميم «الغيابات» + «صرف مكافأة جماعي» (البديل أ)، قرار المستخدم 2026-12-11.

شاشة الأكسس ``Fmokfaat`` على الجدول ``Tbmokafaat`` ← ``hr.bonuses`` (القاموس 3-2).

* **رقم القيد** يقترحه البرنامج (أكبر رقم + 1 كـ ``DMax(...) + 1`` في الأكسس) ويمكن كتابته، ولا يتكرّر.
* **قيمة المكافأة** تُكتب كما في الأكسس (لا حساب)؛ والشهر والسنة و«شهر-سنة» محسوبة في القاعدة من التاريخ.
* **البطاقات الأربع**: الموظفون الذين صُرفت لهم مكافآت · عدد مكافآت الموظف المختار · إجمالي المكافآت لكلّ الموظفين ·
  إجمالي مكافآت الموظف المختار (``totals``).
* **القائمة: آخر 100 حركة** (الأحدث أوّلًا) و«عرض المزيد» يزيد 20 (``recent``) — بفلتر الموظف و/أو التاريخ.
* **الصرف الجماعي** (``create_bulk``): قيد مستقلّ لكلّ موظف محدَّد بأرقام متتالية وبمبلغه، في معاملة واحدة.
* كلّ عملية بصلاحيتها ``trx.bonuses.*`` (والصرف الجماعي بصلاحية «تسجيل جماعي» ``bulk`` المستقلّة)، وكلّ إضافة وتعديل وحذف في سجلّ التعديلات، وحماية التعديل المتزامن
  (``row_version``)، والمرفقات تُحذف مع القيد.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Iterable

from app.database.db import Database, get_db
from app.repositories.bonus_repository import PLAIN_COLUMNS, BonusRepository
from app.services.attachment_service import TARGETS, delete_record_attachments
from app.services.audit_service import AuditService
from app.services.concurrency import ConcurrencyGuard
from app.services.errors import BusinessError
from app.services.lookup_source import PAGE_SIZE, SearchField, SqlLookupSource
from app.services.permission_service import PermissionService

PERM = "trx.bonuses"
ENTITY = "hr.bonuses"
FIRST_PAGE = 100                 # القائمة تعرض آخر 100 حركة (كالغيابات)
MORE_STEP = 20                   # «عرض المزيد» يزيد 20 حركة
NOTES_MAX = 150
MAX_AMOUNT = 10_000_000
LABELS = {"entry_no": "رقم القيد", "entry_date": "التاريخ", "employee_id": "الموظف",
          "amount": "قيمة المكافأة", "notes": "ملاحظات"}


@dataclass(frozen=True)
class Totals:
    """أرقام البطاقات الأربع."""

    employees: int = 0           # ① الموظفون الذين صُرفت لهم مكافآت (بلا تكرار)
    entries: int = 0
    amount: float = 0.0          # ③ إجمالي المكافآت — كلّ الموظفين
    employee_id: int | None = None
    emp_entries: int = 0         # ② عدد مكافآت الموظف المختار
    emp_amount: float = 0.0      # ④ إجمالي مكافآت الموظف المختار


def count_text(value: Any) -> str:
    """«لا مكافآت» · «مكافأة واحدة» · «مكافأتان» · «3 مكافآت» · «11 مكافأة»."""
    n = int(value or 0)
    if n == 0:
        return "لا مكافآت"
    if n == 1:
        return "مكافأة واحدة"
    if n == 2:
        return "مكافأتان"
    if 3 <= n <= 10:
        return f"{n} مكافآت"
    return f"{n} مكافأة"


def parse_amount(value: Any) -> float:
    """قيمة المكافأة: مطلوبة، رقم موجب، حتى 10 ملايين (الفاصلة «,» مسموحة)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise BusinessError("قيمة المكافأة مطلوبة.")
    try:
        number = float(str(value).replace(",", "").strip()) if not isinstance(value, (int, float)) else float(value)
    except ValueError:
        raise BusinessError("قيمة المكافأة يجب أن تكون رقمًا.") from None
    if number != number or number <= 0:
        raise BusinessError("قيمة المكافأة يجب أن تكون أكبر من صفر.")
    if number > MAX_AMOUNT:
        raise BusinessError(f"قيمة المكافأة أكبر من المسموح ({MAX_AMOUNT:,}).")
    return round(number, 2)


class BonusService:
    def __init__(self, db: Database | None = None, repository: BonusRepository | None = None,
                 audit: AuditService | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or BonusRepository(self.db)
        self.audit = audit or AuditService(self.db)
        self.guard = ConcurrencyGuard(self.db)

    @staticmethod
    def _require(action: str) -> None:
        PermissionService.require(f"{PERM}.{action}")

    @staticmethod
    def entity_label() -> str:
        return TARGETS[ENTITY].label

    # ---- القراءة -------------------------------------------------------------
    def get(self, bonus_id: int) -> dict[str, Any] | None:
        self._require("view")
        return self.repository.get(int(bonus_id))

    def recent(self, employee_id: int | None = None, on_date: dt.date | None = None, offset: int = 0,
               limit: int | None = FIRST_PAGE) -> list[dict[str, Any]]:
        """الأحدث أوّلًا — ``limit`` = 100 أوّل مرّة، ثم يزيد 20 مع كلّ «عرض المزيد»."""
        self._require("view")
        return self.repository.recent(employee_id, on_date, offset, limit)

    def count(self, employee_id: int | None = None, on_date: dt.date | None = None) -> int:
        self._require("view")
        return self.repository.count(employee_id, on_date)

    def totals(self, employee_id: int | None = None) -> Totals:
        self._require("view")
        row = self.repository.totals(employee_id)
        return Totals(int(row["employees"]), int(row["entries"]), float(row["amount"]),
                      employee_id, int(row["emp_entries"]), float(row["emp_amount"]))

    def next_entry_no(self) -> int:
        return self.repository.next_entry_no()

    def employee(self, employee_id: int) -> dict[str, Any] | None:
        """الموظف المختار: الاسم والقسم والمهنة."""
        self._require("view")
        return self.repository.employee(int(employee_id))

    def bonuses_on(self, on_date: dt.date | None, employee_ids: Iterable[int] | None = None) -> dict[int, float]:
        """من له مكافأة مسجَّلة في التاريخ نفسه ← مبلغها (تحذير التكرار)."""
        self._require("view")
        if on_date is None:
            return {}
        return self.repository.on_date(employee_ids, on_date)

    def export_rows(self, employee_id: int | None = None, on_date: dt.date | None = None) -> list[dict[str, Any]]:
        self._require("export")
        return self.repository.recent(employee_id, on_date)

    def lookup_source(self) -> SqlLookupSource:
        """نافذة البحث (F1): رقم القيد · التاريخ · الكود · اسم الموظف — أوّل 300 + «عرض المزيد»."""
        return SqlLookupSource(
            "hr.bonuses b JOIN hr.employees e ON e.id = b.employee_id",
            "b.id, b.entry_no, b.entry_date, b.employee_id, e.full_name AS employee_name, b.amount, b.notes",
            (SearchField("entry_no", "رقم القيد", "b.entry_no"),
             SearchField("employee_name", "اسم الموظف", "e.full_name"),
             SearchField("employee_id", "الكود", "b.employee_id"),
             SearchField("entry_date", "التاريخ", "to_char(b.entry_date, 'DD/MM/YYYY')")),
            order_by="b.entry_date DESC, b.entry_no DESC, b.id DESC", id_column="b.id", db=self.db)

    # ---- الصرف الجماعي: النافذة -------------------------------------------------
    def candidates(self, filters: dict[str, Any] | None = None, offset: int = 0,
                   limit: int | None = PAGE_SIZE) -> list[dict[str, Any]]:
        """موظفو نافذة «صرف مكافأة جماعي»: فلاتر القسم والمهنة والبحث (الكود أو الرقم الوظيفي أو جزء من الاسم)."""
        self._require("view")
        return self.repository.candidates(filters, offset, limit)

    def candidates_count(self, filters: dict[str, Any] | None = None) -> int:
        self._require("view")
        return self.repository.candidates_count(filters)

    def reference_source(self, table: str, label: str) -> SqlLookupSource:
        if table not in ("hr.departments", "hr.professions"):
            raise ValueError(table)
        return SqlLookupSource(table, "id, name", (SearchField("name", label),), order_by="name, id", db=self.db)

    # ---- التحقّق --------------------------------------------------------------
    @staticmethod
    def _date(value: Any) -> dt.date:
        if isinstance(value, dt.datetime):
            value = value.date()
        if not isinstance(value, dt.date):
            raise BusinessError("التاريخ مطلوب.")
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
    def _notes(value: Any) -> str | None:
        text = " ".join(str(value or "").split())
        if len(text) > NOTES_MAX:
            raise BusinessError(f"الملاحظات أطول من المسموح ({NOTES_MAX} حرفًا).")
        return text or None

    def _clean(self, data: dict[str, Any]) -> dict[str, Any]:
        employee = data.get("employee_id")
        if employee in (None, ""):
            raise BusinessError("اختر الموظف (🔍).")
        return {"entry_no": self._entry_no(data.get("entry_no")), "entry_date": self._date(data.get("entry_date")),
                "employee_id": int(employee), "amount": parse_amount(data.get("amount")),
                "notes": self._notes(data.get("notes"))}

    def _check_employee(self, tx, employee_id: int) -> None:  # noqa: ANN001 - Tx
        if self.repository.employee(employee_id, ex=tx) is None:
            raise BusinessError("الموظف المختار غير موجود — اضغط «تحديث» واختر من جديد.")

    def _check_entry_no(self, tx, entry_no: int, exclude_id: int | None) -> None:  # noqa: ANN001
        found = self.repository.find_by_entry_no(entry_no, ex=tx)
        if found is not None and found["id"] != exclude_id:
            raise BusinessError(f"رقم القيد {entry_no} مسجَّل من قبل — اترك الرقم المقترح أو اكتب رقمًا آخر.")

    @staticmethod
    def _lock(tx) -> None:  # noqa: ANN001 - Tx
        tx.execute("LOCK TABLE hr.bonuses IN SHARE ROW EXCLUSIVE MODE")       # رقم القيد بين الأجهزة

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
            self._check_employee(tx, clean["employee_id"])
            if clean["entry_no"] is None:
                clean["entry_no"] = self.repository.next_entry_no(ex=tx)
            else:
                self._check_entry_no(tx, clean["entry_no"], None)
            bonus_id = self.repository.create(clean, ex=tx)
            after = self.repository.snapshot(bonus_id, ex=tx)
            self.audit.record(tx, action="create", entity=ENTITY, entity_id=bonus_id,
                              entity_label=self.entity_label(), record_label=self._label(tx, after), after=after)
        return bonus_id

    def update(self, bonus_id: int, data: dict[str, Any], expected_version: int | None = None) -> None:
        self._require("edit")
        self._require("save")
        clean = self._clean(data)
        bonus_id = int(bonus_id)
        with self.db.atomic() as tx:
            self._lock(tx)
            self.repository.get(bonus_id, ex=tx, for_update=True)
            current = self.repository.snapshot(bonus_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=bonus_id)
            if current is None:
                raise BusinessError("قيد المكافأة غير موجود.")
            if clean["entry_no"] is None:
                clean["entry_no"] = current["entry_no"]
            else:
                self._check_entry_no(tx, clean["entry_no"], bonus_id)
            if clean["employee_id"] != current["employee_id"]:
                self._check_employee(tx, clean["employee_id"])
            changed = self.repository.update(bonus_id, clean, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, changed, expected_version, entity=ENTITY, entity_id=bonus_id)
            after = self.repository.snapshot(bonus_id, ex=tx)
            self.audit.record(tx, action="update", entity=ENTITY, entity_id=bonus_id,
                              entity_label=self.entity_label(), record_label=self._label(tx, after), before=current,
                              after=after)

    def delete(self, bonus_id: int, expected_version: int | None = None) -> None:
        self._require("delete")
        bonus_id = int(bonus_id)
        with self.db.atomic() as tx:
            self.repository.get(bonus_id, ex=tx, for_update=True)
            current = self.repository.snapshot(bonus_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=bonus_id)
            if current is None:
                raise BusinessError("قيد المكافأة غير موجود.")
            label = self._label(tx, current)
            deleted = self.repository.delete(bonus_id, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, deleted, expected_version, entity=ENTITY, entity_id=bonus_id)
            delete_record_attachments(tx, ENTITY, bonus_id)        # المرفقات تُحذف مع القيد
            self.audit.record(tx, action="delete", entity=ENTITY, entity_id=bonus_id,
                              entity_label=self.entity_label(), record_label=label, before=current)

    def create_bulk(self, entry_date: Any, lines: Iterable[tuple[int, Any]], notes: Any = None) -> list[int]:
        """الصرف الجماعي: ``lines`` = (رقم الموظف، المبلغ) لكلّ موظف محدَّد ← قيد لكلّ موظف بأرقام متتالية
        (أكبر رقم + 1 فما بعده)، والكلّ في معاملة واحدة (كلّه أو لا شيء)."""
        self._require("bulk")
        on_date = self._date(entry_date)
        note = self._notes(notes)
        clean_lines: list[tuple[int, float]] = []
        seen: set[int] = set()
        for employee_id, amount in lines:
            employee_id = int(employee_id)
            if employee_id in seen:
                raise BusinessError("الموظف نفسه مكرَّر في الاختيار.")
            seen.add(employee_id)
            try:
                clean_lines.append((employee_id, parse_amount(amount)))
            except BusinessError as exc:
                raise BusinessError(f"الموظف كود {employee_id}: {exc}") from None
        if not clean_lines:
            raise BusinessError("حدِّد موظفًا واحدًا على الأقلّ.")
        ids: list[int] = []
        with self.db.atomic() as tx:
            self._lock(tx)
            employees = self.repository.employees([e for e, _a in clean_lines], ex=tx)
            missing = [e for e, _a in clean_lines if e not in employees]
            if missing:
                raise BusinessError(f"موظفون غير موجودين (الكود {', '.join(map(str, missing))}) — اضغط «تحديث».")
            number = self.repository.next_entry_no(ex=tx)
            for employee_id, amount in clean_lines:
                row = {"entry_no": number, "entry_date": on_date, "employee_id": employee_id, "amount": amount,
                       "notes": note}
                bonus_id = self.repository.create(row, ex=tx)
                after = self.repository.snapshot(bonus_id, ex=tx)
                self.audit.record(tx, action="create", entity=ENTITY, entity_id=bonus_id,
                                  entity_label=self.entity_label(),
                                  record_label=f"قيد {number} · {employees[employee_id]['full_name']} · "
                                               f"{on_date:%d/%m/%Y}",
                                  after=after, extra={"source": "صرف مكافأة جماعي"})
                ids.append(bonus_id)
                number += 1
        return ids


class BulkCandidateSource:
    """مصدر موظفي نافذة «صرف مكافأة جماعي» — صفحات من 300 + «عرض المزيد» (بصلاحية «عرض»)."""

    page_size = PAGE_SIZE

    def __init__(self, service: BonusService) -> None:
        self.service = service

    def fetch(self, filters: dict[str, Any] | None = None, offset: int = 0,
              limit: int | None = None) -> list[dict[str, Any]]:
        return self.service.candidates(filters, offset, limit or self.page_size)

    def count(self, filters: dict[str, Any] | None = None) -> int:
        return self.service.candidates_count(filters)


__all__ = ["BonusService", "BulkCandidateSource", "Totals", "count_text", "parse_amount", "PERM", "ENTITY",
           "FIRST_PAGE", "MORE_STEP", "PLAIN_COLUMNS"]
