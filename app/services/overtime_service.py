"""خدمة شاشة «الإضافي» (المرحلة 5) — نفس تصميم «الغيابات» بالظبط + «إضافي جماعي» (البديل أ)، القرار 24.

شاشة الأكسس ``FOverTime`` على الجدول ``TBOverTime`` ← ``hr.overtime`` (القاموس 3-4).

* **رقم القيد** يقترحه البرنامج (أكبر رقم + 1 كـ ``DMax(...) + 1`` في الأكسس) ويمكن كتابته، ولا يتكرّر.
* **النوع** (كالأكسس): «إضافة للرصيد» ← **أجر اليوم 0** (الأيام تُضاف لرصيد الأجازات)، و«إضافة للراتب» ←
  **أجر اليوم يُنسخ من ملف الموظف** (``hr.employees.daily_wage`` = إجمالي الراتب ÷ 30، كـ ``aggrY``) ويبقى ثابتًا للقيد
  ولو تغيّر الراتب بعده؛ وتغيير الموظف أو النوع في التعديل يعيد حساب أجر اليوم.
* **القيمة = عدد الأيام × أجر اليوم** — عمود محسوب في القاعدة كالأكسس (``amount``). (الحقل في الأكسس اسمه
  ``countHour`` لكنّ الشاشة «عدد الأيام» والأجر «أجر اليوم» — قرار المستخدم 2026-12-11: كالأكسس.)
* **البطاقات الأربع**: الموظفون الذين لهم إضافي · أيام إضافي الموظف المختار · إجمالي قيمة الإضافي ·
  قيمة إضافي الموظف المختار (``totals``).
* **القائمة: آخر 100 حركة** (الأحدث أوّلًا) و«عرض المزيد» يزيد 20 (``recent``) — بفلتر الموظف و/أو التاريخ.
* **الإضافي الجماعي** (``create_bulk``): قيد مستقلّ لكلّ موظف محدَّد بأرقام متتالية، بالنوع المختار والأجر حسبه، في
  معاملة واحدة.
* كلّ عملية بصلاحيتها ``trx.overtime.*`` (والإضافي الجماعي بصلاحية «تسجيل جماعي» ``bulk`` المستقلّة)، وكلّ إضافة وتعديل وحذف في سجلّ التعديلات، وحماية التعديل المتزامن
  (``row_version``)، والمرفقات تُحذف مع القيد.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Iterable

from app.database.db import Database, get_db
from app.repositories.overtime_repository import PLAIN_COLUMNS, OvertimeRepository
from app.services.attachment_service import TARGETS, delete_record_attachments
from app.services.audit_service import AuditService
from app.services.concurrency import ConcurrencyGuard
from app.services.errors import BusinessError
from app.services.lookup_source import PAGE_SIZE, SearchField, SqlLookupSource
from app.services.permission_service import PermissionService

PERM = "trx.overtime"
ENTITY = "hr.overtime"
TYPE_BALANCE = "إضافة للرصيد"     # أجر اليوم 0 — الأيام لرصيد الأجازات
TYPE_SALARY = "إضافة للراتب"      # أجر اليوم من ملف الموظف
TYPES = (TYPE_BALANCE, TYPE_SALARY)   # بترتيب قائمة الأكسس
FIRST_PAGE = 100                 # القائمة تعرض آخر 100 حركة (قرار المستخدم 2026-12-11)
MORE_STEP = 20                   # «عرض المزيد» يزيد 20 حركة
NOTES_MAX = 150
MAX_DAYS = 366
LABELS = {"entry_no": "رقم القيد", "entry_date": "التاريخ", "employee_id": "الموظف",
          "overtime_type": "النوع", "days": "عدد الأيام", "notes": "ملاحظات"}


@dataclass(frozen=True)
class Totals:
    """أرقام البطاقات الأربع."""

    employees: int = 0           # ① الموظفون الذين لهم إضافي (بلا تكرار)
    entries: int = 0
    days: float = 0.0
    amount: float = 0.0          # ③ إجمالي قيمة الإضافي — كلّ الموظفين
    employee_id: int | None = None
    emp_entries: int = 0
    emp_days: float = 0.0        # ② أيام إضافي الموظف المختار
    emp_amount: float = 0.0      # ④ قيمة إضافي الموظف المختار


def same_month(a: dt.date | None, b: dt.date | None) -> bool:
    """نفس الشهر والسنة — الأجر اليومي للقيد من راتب شهره (سجلّ الراتب، قرار المستخدم 27)."""
    return a is not None and b is not None and (a.year, a.month) == (b.year, b.month)


def overtime_amount(day_wage: Any, days: Any) -> float:
    """القيمة كالأكسس: ``countHour * AggerHour`` (عدد الأيام × أجر اليوم)."""
    return float(day_wage or 0) * float(days or 0)


def type_wage(overtime_type: Any, employee_daily_wage: Any) -> float:
    """أجر اليوم حسب النوع كالأكسس (``Ty_AfterUpdate``): «إضافة للرصيد» ← 0، وإلا الأجر اليومي للموظف."""
    return 0.0 if overtime_type == TYPE_BALANCE else float(employee_daily_wage or 0)


def days_text(value: Any) -> str:
    """«يوم» · «يومان» · «3 أيام» · «11 يومًا» · «1.5 يوم»."""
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


class OvertimeService:
    def __init__(self, db: Database | None = None, repository: OvertimeRepository | None = None,
                 audit: AuditService | None = None) -> None:
        self.db = db or get_db()
        self.repository = repository or OvertimeRepository(self.db)
        self.audit = audit or AuditService(self.db)
        self.guard = ConcurrencyGuard(self.db)

    @staticmethod
    def _require(action: str) -> None:
        PermissionService.require(f"{PERM}.{action}")

    @staticmethod
    def entity_label() -> str:
        return TARGETS[ENTITY].label

    # ---- القراءة -------------------------------------------------------------
    def get(self, overtime_id: int) -> dict[str, Any] | None:
        self._require("view")
        return self.repository.get(int(overtime_id))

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
        return Totals(int(row["employees"]), int(row["entries"]), float(row["days"]), float(row["amount"]),
                      employee_id, int(row["emp_entries"]), float(row["emp_days"]), float(row["emp_amount"]))

    def next_entry_no(self) -> int:
        return self.repository.next_entry_no()

    def employee(self, employee_id: int, on_date: dt.date | None = None) -> dict[str, Any] | None:
        """الموظف المختار: الاسم والقسم والمهنة و**الأجر اليومي الحالي** (يُنسخ إلى القيد)."""
        self._require("view")
        return self.repository.employee(int(employee_id), on_date=on_date)

    def overtime_on(self, on_date: dt.date | None, employee_ids: Iterable[int] | None = None) -> dict[int, float]:
        """من له إضافي مسجَّل في التاريخ نفسه ← أيامه (تحذير التكرار)."""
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
            "hr.overtime a JOIN hr.employees e ON e.id = a.employee_id",
            "a.id, a.entry_no, a.entry_date, a.employee_id, e.full_name AS employee_name, a.overtime_type, a.days, "
            "a.amount, a.notes",
            (SearchField("entry_no", "رقم القيد", "a.entry_no"),
             SearchField("employee_name", "اسم الموظف", "e.full_name"),
             SearchField("employee_id", "الكود", "a.employee_id"),
             SearchField("entry_date", "التاريخ", "to_char(a.entry_date, 'DD/MM/YYYY')")),
            order_by="a.entry_date DESC, a.entry_no DESC, a.id DESC", id_column="a.id", db=self.db)

    # ---- الإضافي الجماعي: النافذة -------------------------------------------------
    def candidates(self, filters: dict[str, Any] | None = None, offset: int = 0,
                   limit: int | None = PAGE_SIZE, on_date: dt.date | None = None) -> list[dict[str, Any]]:
        """موظفو نافذة «إضافي جماعي»: فلاتر القسم والمهنة والبحث (الكود أو الرقم الوظيفي أو أيّ جزء من الاسم)."""
        self._require("view")
        return self.repository.candidates(filters, offset, limit, on_date=on_date)

    def candidates_count(self, filters: dict[str, Any] | None = None) -> int:
        self._require("view")
        return self.repository.candidates_count(filters)

    def reference_source(self, table: str, label: str) -> SqlLookupSource:
        if table not in ("hr.departments", "hr.professions"):
            raise ValueError(table)
        return SqlLookupSource(table, "id, name", (SearchField("name", label),), order_by="name, id", db=self.db)

    # ---- التحقّق --------------------------------------------------------------
    @staticmethod
    def _days(value: Any) -> float:
        if value is None or (isinstance(value, str) and not value.strip()):
            raise BusinessError("عدد الأيام مطلوب.")
        try:
            number = float(str(value).replace(",", "").strip()) if not isinstance(value, (int, float)) else float(value)
        except ValueError:
            raise BusinessError("عدد الأيام يجب أن يكون رقمًا.") from None
        if number <= 0:
            raise BusinessError("عدد الأيام يجب أن يكون أكبر من صفر.")
        if number > MAX_DAYS:
            raise BusinessError(f"عدد الأيام أكبر من المسموح ({MAX_DAYS}).")
        return number

    @staticmethod
    def _type(value: Any) -> str:
        text = " ".join(str(value or "").split())
        if not text:
            raise BusinessError("اختر النوع («إضافة للرصيد» أو «إضافة للراتب»).")
        if text not in TYPES:
            raise BusinessError("النوع يجب أن يكون «إضافة للرصيد» أو «إضافة للراتب».")
        return text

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
                "employee_id": int(employee), "overtime_type": self._type(data.get("overtime_type")),
                "days": self._days(data.get("days")),
                "notes": self._notes(data.get("notes"))}

    def _wage(self, tx, employee_id: int, overtime_type: str, on_date: dt.date) -> float:  # noqa: ANN001 - Tx
        """أجر اليوم: 0 «للرصيد»، وإلا الأجر اليومي من راتب تاريخ القيد (سجلّ الراتب)."""
        row = self.repository.employee(employee_id, ex=tx, on_date=on_date)
        if row is None:
            raise BusinessError("الموظف المختار غير موجود — اضغط «تحديث» واختر من جديد.")
        return type_wage(overtime_type, row["daily_wage"])

    def _check_entry_no(self, tx, entry_no: int, exclude_id: int | None) -> None:  # noqa: ANN001
        found = self.repository.find_by_entry_no(entry_no, ex=tx)
        if found is not None and found["id"] != exclude_id:
            raise BusinessError(f"رقم القيد {entry_no} مسجَّل من قبل — اترك الرقم المقترح أو اكتب رقمًا آخر.")

    @staticmethod
    def _lock(tx) -> None:  # noqa: ANN001 - Tx
        tx.execute("LOCK TABLE hr.overtime IN SHARE ROW EXCLUSIVE MODE")       # رقم القيد بين الأجهزة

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
            clean["day_wage"] = self._wage(tx, clean["employee_id"], clean["overtime_type"], clean["entry_date"])
            if clean["entry_no"] is None:
                clean["entry_no"] = self.repository.next_entry_no(ex=tx)
            else:
                self._check_entry_no(tx, clean["entry_no"], None)
            overtime_id = self.repository.create(clean, ex=tx)
            after = self.repository.snapshot(overtime_id, ex=tx)
            self.audit.record(tx, action="create", entity=ENTITY, entity_id=overtime_id,
                              entity_label=self.entity_label(), record_label=self._label(tx, after), after=after)
        return overtime_id

    def update(self, overtime_id: int, data: dict[str, Any], expected_version: int | None = None) -> None:
        self._require("edit")
        self._require("save")
        clean = self._clean(data)
        overtime_id = int(overtime_id)
        with self.db.atomic() as tx:
            self._lock(tx)
            self.repository.get(overtime_id, ex=tx, for_update=True)
            current = self.repository.snapshot(overtime_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=overtime_id)
            if current is None:
                raise BusinessError("قيد الإضافي غير موجود.")
            if clean["entry_no"] is None:
                clean["entry_no"] = current["entry_no"]
            else:
                self._check_entry_no(tx, clean["entry_no"], overtime_id)
            # أجر اليوم يبقى كما سُجِّل، إلا إذا تغيّر الموظف أو النوع (كالأكسس عند اختيارهما) أو شهر القيد.
            if (clean["employee_id"] != current["employee_id"] or clean["overtime_type"] != current["overtime_type"]
                    or not same_month(clean["entry_date"], current["entry_date"])):
                clean["day_wage"] = self._wage(tx, clean["employee_id"], clean["overtime_type"], clean["entry_date"])
            changed = self.repository.update(overtime_id, clean, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, changed, expected_version, entity=ENTITY, entity_id=overtime_id)
            after = self.repository.snapshot(overtime_id, ex=tx)
            self.audit.record(tx, action="update", entity=ENTITY, entity_id=overtime_id,
                              entity_label=self.entity_label(), record_label=self._label(tx, after), before=current,
                              after=after)

    def delete(self, overtime_id: int, expected_version: int | None = None) -> None:
        self._require("delete")
        overtime_id = int(overtime_id)
        with self.db.atomic() as tx:
            self.repository.get(overtime_id, ex=tx, for_update=True)
            current = self.repository.snapshot(overtime_id, ex=tx)
            self.guard.check(tx, current, expected_version, entity=ENTITY, entity_id=overtime_id)
            if current is None:
                raise BusinessError("قيد الإضافي غير موجود.")
            label = self._label(tx, current)
            deleted = self.repository.delete(overtime_id, ex=tx, expected_version=expected_version)
            self.guard.ensure(tx, deleted, expected_version, entity=ENTITY, entity_id=overtime_id)
            delete_record_attachments(tx, ENTITY, overtime_id)        # المرفقات تُحذف مع القيد
            self.audit.record(tx, action="delete", entity=ENTITY, entity_id=overtime_id,
                              entity_label=self.entity_label(), record_label=label, before=current)

    def create_bulk(self, entry_date: Any, lines: Iterable[tuple[int, Any]], notes: Any = None,
                    overtime_type: Any = TYPE_BALANCE) -> list[int]:
        """الإضافي الجماعي: ``lines`` = (رقم الموظف، عدد الأيام) لكلّ موظف محدَّد ← قيد لكلّ موظف بأرقام متتالية
        (أكبر رقم + 1 فما بعده)، بالنوع المختار وأجر اليوم حسبه، والكلّ في معاملة واحدة (كلّه أو لا شيء)."""
        self._require("bulk")
        on_date = self._date(entry_date)
        kind = self._type(overtime_type)
        note = self._notes(notes)
        clean_lines: list[tuple[int, float]] = []
        seen: set[int] = set()
        for employee_id, days in lines:
            employee_id = int(employee_id)
            if employee_id in seen:
                raise BusinessError("الموظف نفسه مكرَّر في الاختيار.")
            seen.add(employee_id)
            try:
                clean_lines.append((employee_id, self._days(days)))
            except BusinessError as exc:
                raise BusinessError(f"الموظف كود {employee_id}: {exc}") from None
        if not clean_lines:
            raise BusinessError("حدِّد موظفًا واحدًا على الأقلّ.")
        ids: list[int] = []
        with self.db.atomic() as tx:
            self._lock(tx)
            employees = self.repository.employees([e for e, _d in clean_lines], ex=tx, on_date=on_date)
            missing = [e for e, _d in clean_lines if e not in employees]
            if missing:
                raise BusinessError(f"موظفون غير موجودين (الكود {', '.join(map(str, missing))}) — اضغط «تحديث».")
            number = self.repository.next_entry_no(ex=tx)
            for employee_id, days in clean_lines:
                row = {"entry_no": number, "entry_date": on_date, "employee_id": employee_id, "overtime_type": kind,
                       "days": days, "day_wage": type_wage(kind, employees[employee_id]["daily_wage"]), "notes": note}
                overtime_id = self.repository.create(row, ex=tx)
                after = self.repository.snapshot(overtime_id, ex=tx)
                self.audit.record(tx, action="create", entity=ENTITY, entity_id=overtime_id,
                                  entity_label=self.entity_label(),
                                  record_label=f"قيد {number} · {employees[employee_id]['full_name']} · "
                                               f"{on_date:%d/%m/%Y}",
                                  after=after, extra={"source": "إضافي جماعي"})
                ids.append(overtime_id)
                number += 1
        return ids


class BulkCandidateSource:
    """مصدر موظفي نافذة «إضافي جماعي» — صفحات من 300 + «عرض المزيد» (بصلاحية «عرض»)."""

    page_size = PAGE_SIZE

    def __init__(self, service: OvertimeService) -> None:
        self.service = service
        self.on_date: dt.date | None = None          # تاريخ الإضافي: الأجر اليومي من راتب شهره

    def fetch(self, filters: dict[str, Any] | None = None, offset: int = 0,
              limit: int | None = None) -> list[dict[str, Any]]:
        return self.service.candidates(filters, offset, limit or self.page_size, on_date=self.on_date)

    def count(self, filters: dict[str, Any] | None = None) -> int:
        return self.service.candidates_count(filters)


__all__ = ["OvertimeService", "BulkCandidateSource", "Totals", "overtime_amount", "type_wage", "same_month", "days_text", "PERM",
           "ENTITY", "TYPES", "TYPE_BALANCE", "TYPE_SALARY", "FIRST_PAGE", "MORE_STEP", "PLAIN_COLUMNS"]
