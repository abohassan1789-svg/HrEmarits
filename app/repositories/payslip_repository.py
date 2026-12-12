"""أوامر SQL لشاشة «إيصال الراتب + كشف حساب موظف» (المرحلة 5) — شاشة الأكسس ``FMO3amil`` وتقريراها ``EisalRAT``
و``HISSAPEMP``. **قراءة فقط** (الشاشة حسابات، لا جدول لها).

* بيانات الموظف: الاسم · الرقم الوظيفي · القسم · المهنة · نوع التعيين · تاريخ التعيين · البدلات و«أخرى».
* الراتب الأساسي لشهر = ``hr.basic_salary_on(الموظف، أوّل الشهر)`` (سجلّ الراتب، القرار 27).
* مجاميع الفترة **بتاريخ القيد** كالأكسس (``date123 >= من And <= إلى``): المكافآت · الإضافي «إضافة للراتب» وحده
  (قرار المستخدم 2026-12-12) · الغيابات · السلف (الإجمالي ``TTsolfa``) · الخصومات · الأجازات «راتب مقدم» (``AgazaEisal``:
  ``t6`` ← ``salary_advance``، والقيمة ``safTo`` ← ``deduction_amount``).
* حركات كشف الحساب = استعلام الأكسس ``HissapEmp`` (كلّ حركة: التاريخ · استحقاق ``dr`` · استقطاع ``cr`` · البيان)،
  والخصومات الموجبة فقط كالأكسس.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.database.db import Database, get_db

OVERTIME_SALARY_TYPE = "إضافة للراتب"

_EMPLOYEE = ("SELECT e.id, e.employee_no, e.serial_no, e.full_name, e.hire_date, d.name AS department_name, "
             "p.name AS profession_name, COALESCE(t.name, e.employment_type_text) AS employment_type_name, "
             "COALESCE(e.housing_allowance, 0) AS housing_allowance, "
             "COALESCE(e.transport_allowance, 0) AS transport_allowance, "
             "COALESCE(e.other_allowance, 0) AS other_allowance "
             "FROM hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id "
             "LEFT JOIN hr.professions p ON p.id = e.profession_id "
             "LEFT JOIN hr.employment_types t ON t.id = e.employment_type_id WHERE e.id = %(e)s")

# (المفتاح، الجدول، عمود القيمة، شرط إضافي، نوع الحركة) — ترتيب الأكسس: d4 · d5 · s1 · s2 · s3 · s4.
SUMS = (
    ("bonuses", "hr.bonuses", "amount", ""),
    ("overtime", "hr.overtime", "amount", " AND overtime_type = %(ot)s"),
    ("absences", "hr.absences", "amount", ""),
    ("advances", "hr.advances", "total_amount", ""),
    ("deductions", "hr.deductions", "amount", ""),
    ("leaves", "hr.leaves", "deduction_amount", " AND salary_advance"),
)
_PERIOD = " WHERE employee_id = %(e)s AND entry_date BETWEEN %(a)s AND %(b)s"

# كشف الحساب: (النوع، الاستحقاق، الاستقطاع، البيان) — نصوص استعلام الأكسس HissapEmp.
_MOVES = f"""
SELECT * FROM (
 SELECT 'bonuses' AS kind, entry_date, entry_no, amount AS dr, 0::float8 AS cr,
        'مكافأة' || COALESCE(' عن : ' || NULLIF(notes, ''), '') AS statement FROM hr.bonuses{_PERIOD}
 UNION ALL
 SELECT 'advances', entry_date, entry_no, 0, total_amount,
        'سلفة' || COALESCE(' عن : ' || NULLIF(notes, ''), '') FROM hr.advances{_PERIOD}
 UNION ALL
 SELECT 'deductions', entry_date, entry_no, 0, amount,
        'خصومات نقدية' || COALESCE(' عن : ' || NULLIF(notes, ''), '') FROM hr.deductions{_PERIOD} AND amount > 0
 UNION ALL
 SELECT 'overtime', entry_date, entry_no, amount, 0,
        'إضافي عن عدد أيام : ' || trim(to_char(days, 'FM999990.##')) || COALESCE(' — ' || NULLIF(notes, ''), '')
   FROM hr.overtime{_PERIOD} AND overtime_type = %(ot)s
 UNION ALL
 SELECT 'absences', entry_date, entry_no, 0, amount,
        'غياب عن عدد أيام : ' || trim(to_char(absence_days, 'FM999990.##')) || COALESCE(' — ' || NULLIF(notes, ''), '')
   FROM hr.absences{_PERIOD}
 UNION ALL
 SELECT 'leaves', entry_date, entry_no, 0, deduction_amount,
        'أجازة تخصم من الراتب عن عدد أيام : ' || trim(to_char(days, 'FM999990.##'))
   FROM hr.leaves{_PERIOD} AND salary_advance
) m ORDER BY entry_date, array_position(ARRAY['bonuses','overtime','absences','advances','deductions','leaves'], kind), entry_no
"""


class PayslipRepository:
    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    @staticmethod
    def _params(employee_id: int, start: dt.date, end: dt.date) -> dict[str, Any]:
        return {"e": int(employee_id), "a": start, "b": end, "ot": OVERTIME_SALARY_TYPE}

    def employee(self, employee_id: int) -> dict[str, Any] | None:
        return self.db.fetch_one(_EMPLOYEE, {"e": int(employee_id)})

    def basic_salaries(self, employee_id: int, months: list[dt.date]) -> list[float]:
        """الراتب الأساسي الساري في أوّل كلّ شهر (سجلّ الراتب)."""
        if not months:
            return []
        rows = self.db.fetch_all(
            "SELECT m.d, hr.basic_salary_on(%(e)s, m.d) AS basic FROM unnest(%(m)s::date[]) AS m(d) ORDER BY m.d",
            {"e": int(employee_id), "m": months})
        return [float(r["basic"] or 0) for r in rows]

    def sums(self, employee_id: int, start: dt.date, end: dt.date) -> dict[str, dict[str, float]]:
        """لكلّ بند: المجموع وعدد الحركات في الفترة."""
        parts = [f"SELECT '{key}' AS k, COALESCE(SUM({col}), 0) AS s, COUNT(*) AS n FROM {table}{_PERIOD}{extra}"
                 for key, table, col, extra in SUMS]
        rows = self.db.fetch_all(" UNION ALL ".join(parts), self._params(employee_id, start, end))
        return {r["k"]: {"amount": float(r["s"] or 0), "count": int(r["n"] or 0)} for r in rows}

    def movements(self, employee_id: int, start: dt.date, end: dt.date) -> list[dict[str, Any]]:
        return self.db.fetch_all(_MOVES, self._params(employee_id, start, end))


__all__ = ["OVERTIME_SALARY_TYPE", "PayslipRepository", "SUMS"]
