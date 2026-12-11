"""مصدر بيانات اختيار الموظف (المرحلة 4) — يربط حقل 🔍 ونافذة البحث (المرحلة 3-ب) بجدول ``hr.employees``.

* أعمدة النافذة (البديل 2 الذي اختاره المستخدم): الكود · الرقم الوظيفي · الاسم · القسم.
* مجال البحث: الكود (``id``) · الرقم الوظيفي (``employee_no``) · الاسم (``full_name``) — أيّ جزء من النصّ.
* الحقل في الشاشات: يُكتب **الرقم الوظيفي** ويظهر **الاسم** (``employee_field``).
"""

from __future__ import annotations

from app.database.db import Database
from app.services.lookup_source import SearchField, SqlLookupSource

EMPLOYEE_COLUMNS = [("id", "الكود"), ("employee_no", "الرقم الوظيفي"), ("full_name", "الاسم"),
                    ("department_name", "القسم")]
EMPLOYEE_FIELDS = [SearchField("id", "الكود", "e.id"), SearchField("employee_no", "الرقم الوظيفي", "e.employee_no"),
                   SearchField("full_name", "الاسم", "e.full_name")]


def employee_source(db: Database | None = None, where: str = "", where_params=()) -> SqlLookupSource:  # noqa: ANN001
    """``where`` شرط ثابت إضافيّ على ``e`` (مثل الموظفين النشطين فقط) — يكتبه المبرمج، والقيم بارامترات."""
    return SqlLookupSource(
        "hr.employees e LEFT JOIN hr.departments d ON d.id = e.department_id",
        "e.id, e.employee_no, e.full_name, d.name AS department_name, e.daily_wage, e.hire_date",
        EMPLOYEE_FIELDS, order_by="e.employee_no NULLS LAST, e.id", id_column="e.id",
        where=where, where_params=where_params, db=db)


def employee_field(db: Database | None = None, parent=None):  # noqa: ANN001, ANN201 - LookupField
    """حقل اختيار الموظف الموحَّد لكلّ الشاشات: [الرقم الوظيفي] [الاسم] [🔍] [✖]."""
    from app.ui.common.lookup_field import LookupField

    return LookupField(employee_source(db), "الموظفون", EMPLOYEE_COLUMNS, key_field="employee_no",
                       display_field="full_name", parent=parent, key_placeholder="الرقم الوظيفي")


__all__ = ["EMPLOYEE_COLUMNS", "EMPLOYEE_FIELDS", "employee_source", "employee_field"]
