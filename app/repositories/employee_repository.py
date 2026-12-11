"""أوامر SQL لشاشة «ملف الموظفين» (المرحلة 5) — الجدول ``hr.employees`` (الأكسس: ``tbInformation``).

* القراءة مع أسماء القسم والمهنة والجنسية ونوع التعيين والحالة (ربط بجداول الإعدادات)، ومع **مكوّنات رصيد
  الأجازات** كما في شاشة الأكسس FEMP1: مجموع أيام الأجازات المدفوعة (استعلام الأكسس ``Agaza1``: ``t6`` = نعم
  ← ``salary_advance``) ومجموع أيام الإضافي «إضافة للرصيد» (``TBOverTime.countHour`` ← ``days``).
* الصورة (``photo`` bytea) لا تُقرأ في القوائم ونافذة البحث — في السجلّ الواحد فقط.
* نافذة البحث: فلاتر تجتمع معًا (AND) — الكود · أيّ جزء من الاسم · القسم · المهنة · الجنسية — في القاعدة كلّها،
  صفحةً صفحة (أوّل 300 + «عرض المزيد»).
* كلّ دالة تأخذ ``ex`` اختياريًّا لتُنفَّذ داخل معاملة الخدمة (``db.atomic()``)؛ وقيم المستخدم بارامترات دائمًا.
"""

from __future__ import annotations

from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.versioning import version_clause
from app.services.lookup_source import like_pattern

OVERTIME_TO_BALANCE = "إضافة للرصيد"

# أعمدة الجدول التي تكتبها الشاشة (بترتيب القاموس 3-1). والحقول القديمة غير المستعملة في شاشة الأكسس
# (id_number_2 · employment_type_text · status_text · leave_balance) لا تمسّها الشاشة.
TEXT_COLUMNS: dict[str, int] = {          # العمود ← أقصى طول (varchar في السكريبت 0006)
    "full_name": 120, "id_number": 50, "residence_no": 35, "passport_no": 40, "work_card_no": 35,
    "health_insurance_no": 35, "health_card_no": 35, "phone": 30, "notes": 120,
}
DATE_COLUMNS = (
    "id_issue_date", "id_expiry_date", "residence_issue_date", "residence_expiry_date", "passport_issue_date",
    "passport_expiry_date", "work_card_start_date", "work_card_expiry_date", "health_insurance_start_date",
    "health_insurance_expiry_date", "health_card_start_date", "health_card_expiry_date", "contract_start_date",
    "contract_end_date", "hire_date",
)
INT_COLUMNS = ("serial_no", "employee_no")
REF_COLUMNS: dict[str, str] = {           # العمود ← جدول الإعدادات
    "department_id": "hr.departments", "profession_id": "hr.professions", "nationality_id": "hr.nationalities",
    "employment_type_id": "hr.employment_types", "status_id": "hr.employee_statuses",
}
MONEY_COLUMNS = ("basic_salary", "housing_allowance", "transport_allowance", "other_allowance", "work_hours")
PHOTO_COLUMNS = ("photo", "photo_mime")
WRITABLE: tuple[str, ...] = (*INT_COLUMNS, *TEXT_COLUMNS, *DATE_COLUMNS, *REF_COLUMNS, *MONEY_COLUMNS,
                             *PHOTO_COLUMNS)
COMPUTED = ("total_salary", "total_allowances", "daily_wage", "hourly_wage")
# كلّ أعمدة الجدول عدا الصورة نفسها (للقوائم وسجلّ التعديلات)
PLAIN_COLUMNS: tuple[str, ...] = ("id", *[c for c in WRITABLE if c != "photo"], *COMPUTED, "row_version")

# الجداول التي تشير إلى الموظف (الموظف المستعمل فيها لا يُحذف) — بأسمائها في رسالة المنع.
USAGE_TABLES: tuple[tuple[str, str], ...] = (
    ("hr.absences", "الغيابات"), ("hr.overtime", "الإضافي"), ("hr.bonuses", "المكافآت"),
    ("hr.deductions", "الخصومات"), ("hr.advances", "السلف"), ("hr.leaves", "الأجازات"),
)

_JOINS = (" FROM hr.employees e"
          " LEFT JOIN hr.departments d ON d.id = e.department_id"
          " LEFT JOIN hr.professions p ON p.id = e.profession_id"
          " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id"
          " LEFT JOIN hr.employment_types t ON t.id = e.employment_type_id"
          " LEFT JOIN hr.employee_statuses s ON s.id = e.status_id")
_NAMES = ("d.name AS department_name, p.name AS profession_name, n.name AS nationality_name, "
          "t.name AS employment_type_name, s.name AS status_name")
_BALANCE = ("(SELECT COALESCE(sum(l.days), 0) FROM hr.leaves l WHERE l.employee_id = e.id AND l.salary_advance)"
            " AS paid_leave_days, "
            "(SELECT COALESCE(sum(o.days), 0) FROM hr.overtime o WHERE o.employee_id = e.id"
            f" AND o.overtime_type = '{OVERTIME_TO_BALANCE}') AS overtime_balance_days")
LOOKUP_SELECT = ("SELECT e.id, e.employee_no, e.serial_no, e.full_name, d.name AS department_name, "
                 "p.name AS profession_name, n.name AS nationality_name")
LOOKUP_JOINS = (" FROM hr.employees e"
                " LEFT JOIN hr.departments d ON d.id = e.department_id"
                " LEFT JOIN hr.professions p ON p.id = e.profession_id"
                " LEFT JOIN hr.nationalities n ON n.id = e.nationality_id")
FILTER_KEYS = ("code", "name", "department_id", "profession_id", "nationality_id")


def search_filter(filters: dict[str, Any] | None) -> tuple[str, list[Any]]:
    """شروط نافذة البحث مجتمعةً (AND): ``code`` الكود · ``name`` أيّ جزء من الاسم · ``department_id`` ·
    ``profession_id`` · ``nationality_id``. القيمة ``None`` أو النصّ الفارغ = دون شرط."""
    filters = filters or {}
    parts: list[str] = []
    params: list[Any] = []
    if filters.get("code") not in (None, ""):
        parts.append("e.id = %s")
        params.append(int(filters["code"]))
    name = " ".join(str(filters.get("name") or "").split())
    if name:
        parts.append("e.full_name ILIKE %s")
        params.append(like_pattern(name))
    for key in ("department_id", "profession_id", "nationality_id"):
        if filters.get(key) not in (None, ""):
            parts.append(f"e.{key} = %s")
            params.append(int(filters[key]))
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


class EmployeeRepository:
    def __init__(self, db: Database | None = None) -> None:
        self._db = db

    @property
    def db(self) -> Database:
        return self._db or get_db()

    def _x(self, ex: Executor | None) -> Executor:
        return ex if ex is not None else self.db

    # ---- القراءة -------------------------------------------------------------
    def get(self, employee_id: int, ex: Executor | None = None, for_update: bool = False,
            with_photo: bool = True) -> dict[str, Any] | None:
        if for_update:
            self._x(ex).fetch_one("SELECT id FROM hr.employees WHERE id = %s FOR UPDATE", [employee_id])
        cols = ", ".join(f"e.{c}" for c in PLAIN_COLUMNS)
        photo = ", e.photo" if with_photo else ""
        return self._x(ex).fetch_one(f"SELECT {cols}{photo}, octet_length(e.photo) AS photo_size, {_NAMES}, "
                                     f"{_BALANCE}{_JOINS} WHERE e.id = %s",
                                     [employee_id])

    def ordered_ids(self, ex: Executor | None = None) -> list[int]:
        """أرقام الموظفين بترتيب الكود (للتنقّل: الأول · السابق · التالي · الأخير) — كترتيب شاشة الأكسس."""
        return [int(r["id"]) for r in self._x(ex).fetch_all("SELECT id FROM hr.employees ORDER BY id")]

    def search(self, filters: dict[str, Any] | None = None, offset: int = 0, limit: int | None = None,
               ex: Executor | None = None) -> list[dict[str, Any]]:
        where, params = search_filter(filters)
        sql = f"{LOOKUP_SELECT}{LOOKUP_JOINS}{where} ORDER BY e.id"
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            params += [int(limit), max(0, int(offset))]
        return self._x(ex).fetch_all(sql, params)

    def search_count(self, filters: dict[str, Any] | None = None, ex: Executor | None = None) -> int:
        where, params = search_filter(filters)
        return int(self._x(ex).fetch_value(f"SELECT count(*) FROM hr.employees e{where}", params))

    def export_rows(self, ex: Executor | None = None) -> list[dict[str, Any]]:
        cols = ", ".join(f"e.{c}" for c in PLAIN_COLUMNS)
        return self._x(ex).fetch_all(f"SELECT {cols}, {_NAMES}, {_BALANCE}{_JOINS} ORDER BY e.id")

    def find_by_name(self, name: str, ex: Executor | None = None) -> dict[str, Any] | None:
        """بصرف النظر عن حالة الأحرف والمسافات في الطرفين (كالفهرس الفريد ``lower(full_name)``)."""
        return self._x(ex).fetch_one(
            "SELECT id, full_name FROM hr.employees WHERE lower(btrim(full_name)) = lower(btrim(%s))", [name])

    def find_by_id_number(self, id_number: str, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one(
            "SELECT id, full_name FROM hr.employees WHERE btrim(id_number) = btrim(%s)", [id_number])

    def find_by_employee_no(self, number: int, ex: Executor | None = None) -> dict[str, Any] | None:
        return self._x(ex).fetch_one("SELECT id, full_name FROM hr.employees WHERE employee_no = %s", [number])

    def next_number(self, column: str, ex: Executor | None = None) -> int:
        """أكبر رقم + 1 (أو 1) — كقيمة الأكسس الافتراضية ``DMax(...) + 1``."""
        if column not in INT_COLUMNS:
            raise ValueError(column)
        return int(self._x(ex).fetch_value(f"SELECT COALESCE(max({column}), 0) + 1 FROM hr.employees"))

    def usage(self, employee_id: int, ex: Executor | None = None) -> dict[str, int]:
        """عدد حركات الموظف في كلّ جدول (الجداول التي فيها حركات فقط)."""
        parts = " UNION ALL ".join(f"SELECT '{t}' AS t, count(*) AS n FROM {t} WHERE employee_id = %s"
                                   for t, _label in USAGE_TABLES)
        rows = self._x(ex).fetch_all(parts, [employee_id] * len(USAGE_TABLES))
        return {r["t"]: int(r["n"]) for r in rows if r["n"]}

    def reference_names(self, table: str, ex: Executor | None = None) -> list[dict[str, Any]]:
        if table not in REF_COLUMNS.values():
            raise ValueError(table)
        return self._x(ex).fetch_all(f"SELECT id, name FROM {table} ORDER BY name")

    def reference_exists(self, table: str, ref_id: int, ex: Executor | None = None) -> bool:
        if table not in REF_COLUMNS.values():
            raise ValueError(table)
        return bool(self._x(ex).fetch_value(f"SELECT EXISTS (SELECT 1 FROM {table} WHERE id = %s)", [ref_id]))

    # ---- الكتابة -------------------------------------------------------------
    def create(self, data: dict[str, Any], ex: Executor | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        sql = (f"INSERT INTO hr.employees ({', '.join(columns)}) "
               f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id")
        return int(self._x(ex).fetch_value(sql, [data[c] for c in columns]))

    def update(self, employee_id: int, data: dict[str, Any], ex: Executor | None = None,
               expected_version: int | None = None) -> int:
        columns = [c for c in WRITABLE if c in data]
        clause, extra = version_clause(expected_version)
        sql = (f"UPDATE hr.employees SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s{clause}")
        return self._x(ex).execute(sql, [data[c] for c in columns] + [employee_id] + extra)

    def delete(self, employee_id: int, ex: Executor | None = None, expected_version: int | None = None) -> int:
        clause, extra = version_clause(expected_version)
        return self._x(ex).execute(f"DELETE FROM hr.employees WHERE id = %s{clause}", [employee_id] + extra)


__all__ = ["EmployeeRepository", "WRITABLE", "PLAIN_COLUMNS", "TEXT_COLUMNS", "DATE_COLUMNS", "INT_COLUMNS",
           "REF_COLUMNS", "MONEY_COLUMNS", "USAGE_TABLES", "OVERTIME_TO_BALANCE", "FILTER_KEYS", "search_filter"]
