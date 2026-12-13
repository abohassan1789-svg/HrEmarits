"""نقل جداول من الأكسس إلى ``hr`` جدولًا جدولًا (شاشة بعد شاشة) مع المطابقة والتقرير.

* ``TableMap``: جدول الأكسس ← جدول ``hr``، وحقوله بالقاموس المعتمد (``DATA_DICTIONARY.md``) ونوع كلّ حقل.
* التنظيف كما تفعل الشاشة عند الحفظ: النصّ تُحذف مسافاته الزائدة، و«نعم/لا» الفارغ = لا.
* **السجلّات الشاذّة** (اسم فارغ أو مكرَّر) تُنقل بعلامة واضحة، ويُكتب بها تقرير — ولا يُسقط سجلّ أبدًا
  (حتى لا تنقطع إشارة إليه من جدول آخر). الاستثناء الوحيد: حركة لموظف محذوف من الأكسس (``skip_orphans``) لا تُنقل
  وتُذكر في التقرير سطرًا سطرًا (قرار المستخدم 2026-12-11 في المكافآت).
* كلّ سجلّ أُضيف أو تغيّر يُكتب في سجلّ التعديلات («نقل من الأكسس»)، والعدّاد التلقائي يُضبط بعد أكبر رقم.
* المطابقة بعد النقل (في المعاملة نفسها): العدد، ثم كلّ سجلّ حقلًا حقلًا؛ وأيّ فرق = تراجع عن النقل كلّه.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from app.data_import.access_source import Source, SourceCopy
from app.database.db import Database
from app.services.audit_service import AuditService

TEXT, BOOL, INT = "text", "bool", "int"
FLOAT, DATE = "float", "date"
POSITIVE = "positive"            # رقم صحيح، والصفر أو الفارغ = فارغ (ScanCode = 0 في كلّ سجلّات الأكسس)
PHOTO = "photo"                  # مسار صورة في الأكسس ← الصورة نفسها في القاعدة (إن وُجد الملف فعلًا)


class DataImportError(RuntimeError):
    """فشل النقل (الرسالة بالعربية) — ولم يتغيّر شيء في القاعدة."""


@dataclass(frozen=True)
class FieldMap:
    access: str
    column: str
    kind: str = TEXT
    ref: str | None = None           # جدول الإعدادات الذي يشير إليه (القيمة غير الموجودة فيه ← فارغ + ملاحظة)
    required: bool = False           # لا يقبل الفراغ (مثل الموظف في الحركات): القيمة الناقصة توقف النقل برسالة
    skip_orphans: bool = False       # مع required: السجلّ الذي يشير إلى غير موجود لا يُنقل ويُذكر في التقرير


@dataclass(frozen=True)
class TableMap:
    access_table: str
    table: str                       # مثل "hr.departments"
    title: str                       # «الأقسام» — للتقرير
    entity_label: str                # «قسم» — لسجلّ التعديلات
    fields: tuple[FieldMap, ...]
    key: str = "id"                  # المفتاح (نفسه في الطرفين)
    unique_text: str | None = "name"  # عمود فريد بصرف النظر عن حالة الأحرف (أو None)
    computed: tuple[tuple[str, str], ...] = ()   # (حقل الأكسس المحسوب، العمود المحسوب في PostgreSQL) — للمطابقة
    notes: tuple[str, ...] = ()      # ملاحظات ثابتة في التقرير (ما لا يُنقل كما هو، ولماذا)

    @property
    def columns(self) -> list[str]:
        cols = [self.key] + [f.column for f in self.fields]
        if any(f.kind == PHOTO for f in self.fields):
            cols.append(f"{next(f.column for f in self.fields if f.kind == PHOTO)}_mime")
        return cols


def _settings_map(access_table: str, table: str, title: str, label: str, name_field: str,
                  *extra: FieldMap) -> TableMap:
    return TableMap(access_table, table, title, label, (FieldMap(name_field, "name"), *extra))


# جداول الإعدادات الستّ (المرحلة 5، أوّل ما يُنقل).
SETTINGS_MAPS: tuple[TableMap, ...] = (
    _settings_map("TBDepart", "hr.departments", "الأقسام", "قسم", "departMent"),
    _settings_map("TBJop", "hr.professions", "المهن", "مهنة", "JoNA"),
    _settings_map("TBTypEMP", "hr.employment_types", "أنواع التعيين", "نوع تعيين", "Tuemp"),
    _settings_map("TBginsia", "hr.nationalities", "الجنسيات", "جنسية", "GinsiaT"),
    _settings_map("TBSTATus", "hr.employee_statuses", "حالات الموظف", "حالة موظف", "STU"),
    _settings_map("TbTYagaza", "hr.leave_types", "أنواع الأجازات", "نوع أجازة", "AgazaTy",
                  FieldMap("t6", "is_deducted", BOOL), FieldMap("t7", "is_not_deducted", BOOL)),
)

# ملف الموظفين (المرحلة 5): tbInformation ← hr.employees بالقاموس 3-1.
_EMPLOYEE_FIELDS: tuple[FieldMap, ...] = (
    FieldMap("number1", "serial_no", INT),
    FieldMap("ScanCode", "employee_no", POSITIVE),
    FieldMap("NAME123", "full_name"),
    FieldMap("numberHiw", "id_number_2"),
    FieldMap("NumberEqam", "id_number"),
    FieldMap("DhiwST", "id_issue_date", DATE),
    FieldMap("DhiwExit", "id_expiry_date", DATE),
    FieldMap("NumberEq", "residence_no"),
    FieldMap("dateEQmfirset", "residence_issue_date", DATE),
    FieldMap("dateEQmFinish", "residence_expiry_date", DATE),
    FieldMap("gawaz1", "passport_no"),
    FieldMap("dateFirstGaw", "passport_issue_date", DATE),
    FieldMap("dateEntGawaz", "passport_expiry_date", DATE),
    FieldMap("NumberJop", "work_card_no"),
    FieldMap("DIDjopST", "work_card_start_date", DATE),
    FieldMap("DIDJopHExit", "work_card_expiry_date", DATE),
    FieldMap("NumberTaam", "health_insurance_no"),
    FieldMap("DTaamST", "health_insurance_start_date", DATE),
    FieldMap("DTaamExit", "health_insurance_expiry_date", DATE),
    FieldMap("NumberIdseh", "health_card_no"),
    FieldMap("DIDSEHST", "health_card_start_date", DATE),
    FieldMap("DIIDSEHExit", "health_card_expiry_date", DATE),
    FieldMap("dateFir3aq", "contract_start_date", DATE),
    FieldMap("date3aqqdFini", "contract_end_date", DATE),
    FieldMap("datetaa3in", "hire_date", DATE),
    FieldMap("phone", "phone"),
    FieldMap("Dept-id", "department_id", INT, "hr.departments"),
    FieldMap("mehna-id", "profession_id", INT, "hr.professions"),
    FieldMap("ginsia-id", "nationality_id", INT, "hr.nationalities"),
    FieldMap("ta3in-id", "employment_type_id", INT, "hr.employment_types"),
    FieldMap("STU-id", "status_id", INT, "hr.employee_statuses"),
    FieldMap("TypTa3in", "employment_type_text"),
    FieldMap("Halt", "status_text"),
    FieldMap("SallaryMain", "basic_salary", FLOAT),
    FieldMap("Badelsak", "housing_allowance", FLOAT),
    FieldMap("BadelTrans", "transport_allowance", FLOAT),
    FieldMap("other", "other_allowance", FLOAT),
    FieldMap("Hour1", "work_hours", FLOAT),
    FieldMap("balanve", "leave_balance", INT),
    FieldMap("notes", "notes"),
    FieldMap("imagepath", "photo", PHOTO),
)
EMPLOYEES_MAP = TableMap(
    "tbInformation", "hr.employees", "الموظفون", "موظف", _EMPLOYEE_FIELDS, unique_text="full_name",
    computed=(("TotalSal", "total_salary"), ("totalBad", "total_allowances"), ("aggrY", "daily_wage"),
              ("aggarH", "hourly_wage")),
    notes=("«الرقم الوظيفي» (ScanCode) = 0 في الأكسس ← يُنقل فارغًا (الفهرس فريد، والبرنامج يقترح التالي عند "
           "الإضافة ويمكن كتابته يدويًّا).",
           "«صورة الموظف» في الأكسس مسار ملف (imagepath)، والصورة نفسها تُنقل إلى القاعدة فقط إن وُجد الملف "
           "فعلًا؛ وما لم يُنقل مذكور تحت «شاذّ».",
           "الحقول المحسوبة (إجمالي الراتب · إجمالي البدلات · الأجر اليومي · أجر الساعة) تحسبها القاعدة، "
           "وطوبقت بقيم الأكسس."))

# الغيابات (المرحلة 5): TB5iab ← hr.absences بالقاموس 3-3. الموظف = emp_id (و Code_id في الأكسس الرقم نفسه).
ABSENCES_MAP = TableMap(
    "TB5iab", "hr.absences", "الغيابات", "غياب",
    (FieldMap("number", "entry_no", INT),
     FieldMap("date123", "entry_date", DATE),
     FieldMap("emp_id", "employee_id", INT, "hr.employees", required=True),
     FieldMap("count5iab", "absence_days", FLOAT),
     FieldMap("aggrday", "daily_wage", FLOAT),
     FieldMap("Notes", "notes")),
    unique_text=None,
    computed=(("amount", "amount"), ("month123", "month"), ("year123", "year")),
    notes=("الموظف يُنقل من emp_id (حقل واحد بدل Code_id و emp_id — القرار 1).",
           "القيمة والشهر والسنة و«شهر-سنة» تحسبها القاعدة من الأجر والأيام والتاريخ، وطوبقت بقيم الأكسس.",
           "الأجر اليومي يُنقل كما سُجِّل في كلّ قيد (لا من راتب الموظف الحالي)."))

# المكافآت (المرحلة 5): Tbmokafaat ← hr.bonuses بالقاموس 3-2. الموظف = emp_id (و Code_id الرقم نفسه).
BONUSES_MAP = TableMap(
    "Tbmokafaat", "hr.bonuses", "المكافآت", "مكافأة",
    (FieldMap("number", "entry_no", INT),
     FieldMap("date123", "entry_date", DATE),
     FieldMap("emp_id", "employee_id", INT, "hr.employees", required=True, skip_orphans=True),
     FieldMap("Amount", "amount", FLOAT),
     FieldMap("Notes", "notes")),
    unique_text=None,
    computed=(("month123", "month"), ("year123", "year"), ("TMY", "month_year")),
    notes=("الموظف يُنقل من emp_id (حقل واحد بدل Code_id و emp_id — القرار 1).",
           "الشهر والسنة و«شهر-سنة» تحسبها القاعدة من التاريخ، وطوبقت بقيم الأكسس.",
           "مكافأة لموظف غير موجود في ملف الموظفين بالأكسس (محذوف) لا تُنقل، وتُذكر تحت «لم يُنقل» "
           "(قرار المستخدم 2026-12-11)."))

# الخصومات (المرحلة 5): TbDISCOUNT ← hr.deductions بالقاموس 3-2. الموظف = emp_id (و Code_id الرقم نفسه).
DEDUCTIONS_MAP = TableMap(
    "TbDISCOUNT", "hr.deductions", "الخصومات", "خصم",
    (FieldMap("number", "entry_no", INT),
     FieldMap("date123", "entry_date", DATE),
     FieldMap("emp_id", "employee_id", INT, "hr.employees", required=True, skip_orphans=True),
     FieldMap("Amount", "amount", FLOAT),
     FieldMap("Notes", "notes")),
    unique_text=None,
    computed=(("month123", "month"), ("year123", "year"), ("TMY", "month_year")),
    notes=("الموظف يُنقل من emp_id (حقل واحد بدل Code_id و emp_id — القرار 1).",
           "الشهر والسنة و«شهر-سنة» تحسبها القاعدة من التاريخ، وطوبقت بقيم الأكسس.",
           "خصم لموظف غير موجود في ملف الموظفين بالأكسس (محذوف) لا يُنقل، ويُذكر تحت «لم يُنقل» "
           "(قرار المستخدم 2026-12-11)."))

# السلف (المرحلة 5): TBSOLF ← hr.advances بالقاموس 3-2. الموظف = emp_id. الشاشة بخانة «مبلغ السلفة» وحدها (قرار
# المستخدم 2026-12-11)، و«أخرى» تُنقل كما هي إلى other_amount (صفر في البرنامج) ليبقى الإجماليّ مطابقًا لـ TTsolfa.
ADVANCES_MAP = TableMap(
    "TBSOLF", "hr.advances", "السلف", "سلفة",
    (FieldMap("number", "entry_no", INT),
     FieldMap("date123", "entry_date", DATE),
     FieldMap("emp_id", "employee_id", INT, "hr.employees", required=True, skip_orphans=True),
     FieldMap("amount", "amount", FLOAT),
     FieldMap("other", "other_amount", FLOAT),
     FieldMap("Notes", "notes")),
    unique_text=None,
    computed=(("TTsolfa", "total_amount"), ("month123", "month"), ("year123", "year"), ("TMY", "month_year")),
    notes=("الموظف يُنقل من emp_id (حقل واحد بدل Code_id و emp_id — القرار 1).",
           "الشاشة بخانة «مبلغ السلفة» وحدها (قرار المستخدم 2026-12-11)؛ و«أخرى» تُنقل كما هي، "
           "و«إجمالي السلفة» والشهر والسنة و«شهر-سنة» تحسبها القاعدة، وطوبقت بقيم الأكسس.",
           "سلفة لموظف غير موجود في ملف الموظفين بالأكسس (محذوف) لا تُنقل، وتُذكر تحت «لم يُنقل» "
           "(قرار المستخدم 2026-12-11)."))

# الإضافي (المرحلة 5): TBOverTime ← hr.overtime بالقاموس 3-4. الموظف = emp_id. القيمة = عدد الأيام × أجر اليوم
# (countHour × AggerHour) كالأكسس، والنوع «إضافة للرصيد / للراتب» كما هو (قرار المستخدم 2026-12-11).
OVERTIME_MAP = TableMap(
    "TBOverTime", "hr.overtime", "الإضافي", "إضافي",
    (FieldMap("number", "entry_no", INT),
     FieldMap("date123", "entry_date", DATE),
     FieldMap("emp_id", "employee_id", INT, "hr.employees", required=True, skip_orphans=True),
     FieldMap("Type", "overtime_type"),
     FieldMap("countHour", "days", FLOAT),
     FieldMap("AggerHour", "day_wage", FLOAT),
     FieldMap("bian", "notes")),
    unique_text=None,
    computed=(("amount", "amount"), ("month123", "month"), ("year123", "year"), ("TMY", "month_year")),
    notes=("الموظف يُنقل من emp_id (حقل واحد بدل Code_id و emp_id — القرار 1).",
           "«عدد الأيام» (countHour) و«أجر اليوم» (AggerHour) والنوع تُنقل كما سُجِّلت في كلّ قيد؛ والقيمة والشهر "
           "والسنة و«شهر-سنة» تحسبها القاعدة، وطوبقت بقيم الأكسس.",
           "حركة لموظف غير موجود في ملف الموظفين بالأكسس (محذوف أو بلا موظف) لا تُنقل، وتُذكر تحت «لم يُنقل» "
           "(قرار المستخدم 2026-12-11)."))

# الأجازات (المرحلة 5): TBAgazaNOTPaid ← hr.leaves بالقاموس 3-5. الموظف = emp_id. الرصيدان والأجر وتاريخ التعيين
# و«إضافي للرصيد» تُنقل كما حُفظت في كلّ قيد؛ وعدد الأيام وقيمة الأجازة والشهر تحسبها القاعدة (القرار 25).
LEAVES_MAP = TableMap(
    "TBAgazaNOTPaid", "hr.leaves", "الأجازات", "أجازة",
    (FieldMap("number", "entry_no", INT),
     FieldMap("date123", "entry_date", DATE),
     FieldMap("emp_id", "employee_id", INT, "hr.employees", required=True, skip_orphans=True),
     FieldMap("type_id", "leave_type_id", INT, "hr.leave_types"),
     FieldMap("dateFirest", "start_date", DATE),
     FieldMap("dateFinish", "end_date", DATE),
     FieldMap("Mopash", "return_date", DATE),
     FieldMap("Phone", "phone_during_leave"),
     FieldMap("dateFirestLAST", "previous_start_date", DATE),
     FieldMap("dateFinishLAST", "previous_return_date", DATE),
     FieldMap("Adress", "notes"),
     FieldMap("Notes", "notes_2"),
     FieldMap("t6", "salary_advance", BOOL),
     FieldMap("t7", "no_salary_advance", BOOL),
     FieldMap("h1", "type_is_deducted", BOOL),
     FieldMap("h2", "type_is_not_deducted", BOOL),
     FieldMap("t8", "ticket_obtained", BOOL),
     FieldMap("tamam", "ticket_status"),
     FieldMap("aggrday", "daily_wage", FLOAT),
     FieldMap("DateeTaa", "hire_date", DATE),
     FieldMap("leaveBa", "balance_before", FLOAT),
     FieldMap("leaveNew1", "balance_after", FLOAT),
     FieldMap("countAdd", "overtime_balance_days", FLOAT),
     FieldMap("type", "leave_type_text"),
     FieldMap("CPATION", "cpation_value", FLOAT)),
    unique_text=None,
    computed=(("count", "days"), ("safTo", "deduction_amount"), ("month123", "month"), ("year123", "year"),
              ("TMY", "month_year")),
    notes=("الموظف يُنقل من emp_id (حقل واحد بدل Code_id و emp_id — القرار 1).",
           "رصيد الأجازات السابق (leaveBa) والرصيد حتى تاريخه (leaveNew1) وأيام الإضافي للرصيد (countAdd) والأجر "
           "اليومي وتاريخ التعيين تُنقل كما حُفظت في كلّ قيد (لا يُعاد حسابها)؛ وعدد الأيام وقيمة الأجازة والشهر "
           "والسنة و«شهر-سنة» تحسبها القاعدة، وطوبقت بقيم الأكسس.",
           "حركة لموظف غير موجود في ملف الموظفين بالأكسس (محذوف أو بلا موظف) لا تُنقل، وتُذكر تحت «لم يُنقل» "
           "(قرار المستخدم 2026-12-11)."))

# السيارات (المرحلة 5): TbCAR ← hr.vehicles بالقاموس 3-6 (لا موظف ولا حقل محسوب). اسم السائق نصّ حرّ كالأكسس (قرار
# المستخدم 2026-12-12). ورقم اللوحة فريد في البرنامج الجديد (الأكسس لا يمنع التكرار): إن تكرّر أو فرغ في الأكسس يُنقل
# السجلّ بعلامة واضحة ويُذكر في التقرير (لا يُسقط سجلّ).
VEHICLES_MAP = TableMap(
    "TbCAR", "hr.vehicles", "السيارات", "سيارة",
    (FieldMap("number", "entry_no", INT),
     FieldMap("NameCar", "vehicle_name"),
     FieldMap("Typemark", "vehicle_type"),
     FieldMap("Numberlouh", "plate_no"),
     FieldMap("feeah", "category"),
     FieldMap("emara", "emirate"),
     FieldMap("year1", "model_year"),
     FieldMap("Delivery", "driver_name"),
     FieldMap("Comptaam", "insurance_company"),
     FieldMap("datetarkhis", "license_start_date", DATE),
     FieldMap("datetarkhisFin", "license_end_date", DATE),
     FieldMap("datefirsTaa", "insurance_start_date", DATE),
     FieldMap("datetfinTaam", "insurance_end_date", DATE),
     FieldMap("dateE3lanMarkF", "ad_permit_start_date", DATE),
     FieldMap("dateE3lanMarkFinish", "ad_permit_end_date", DATE),
     FieldMap("dateFoodF", "food_permit_start_date", DATE),
     FieldMap("dateFoodFInish", "food_permit_end_date", DATE),
     FieldMap("dateROKiadaInish", "driving_license_end_date", DATE)),
    unique_text="plate_no",
    notes=("اسم السائق (Delivery) نصّ حرّ كما في الأكسس — يُنقل كما هو (فيه «الباص الصينى» وليس اسم شخص).",
           "الأيام المتبقّية لكلّ وثيقة = تاريخ النهاية − اليوم، تُحسب في الشاشة ولا تُخزَّن."))

# سجلات المنشأة (المرحلة 5): TbSeglat2 ← hr.establishment_records بالقاموس 3-7 (اسم + بداية + نهاية، لا حقل محسوب).
# اسم السجلّ فريد في البرنامج الجديد (الأكسس لا يمنع التكرار): إن تكرّر أو فرغ يُنقل بعلامة ويُذكر في التقرير.
ESTABLISHMENT_RECORDS_MAP = TableMap(
    "TbSeglat2", "hr.establishment_records", "سجلات المنشأة", "سجلّ منشأة",
    (FieldMap("NameBand", "name"),
     FieldMap("DateFrist", "start_date", DATE),
     FieldMap("DateFinish", "end_date", DATE)),
    notes=("الأيام المتبقّية = تاريخ النهاية − اليوم (تقرير REPALLNAF)، تُحسب في الشاشة ولا تُخزَّن.",))

# عقود الشركة (المرحلة 5): Tb3aqood ← hr.company_contracts بالقاموس 3-7 — نفس حقول سجلات المنشأة (اسم + بداية + نهاية).
COMPANY_CONTRACTS_MAP = TableMap(
    "Tb3aqood", "hr.company_contracts", "عقود الشركة", "عقد شركة",
    (FieldMap("NameBand", "name"),
     FieldMap("DateFrist", "start_date", DATE),
     FieldMap("DateFinish", "end_date", DATE)),
    notes=("الأيام المتبقّية = تاريخ النهاية − اليوم (تقرير REPALLNAF3KK)، تُحسب في الشاشة ولا تُخزَّن.",))

GROUPS: dict[str, tuple[TableMap, ...]] = {"settings": SETTINGS_MAPS, "employees": (EMPLOYEES_MAP,),
                                           "absences": (ABSENCES_MAP,), "bonuses": (BONUSES_MAP,),
                                           "deductions": (DEDUCTIONS_MAP,), "advances": (ADVANCES_MAP,),
                                           "overtime": (OVERTIME_MAP,), "leaves": (LEAVES_MAP,),
                                           "vehicles": (VEHICLES_MAP,),
                                           "establishment_records": (ESTABLISHMENT_RECORDS_MAP,),
                                           "company_contracts": (COMPANY_CONTRACTS_MAP,)}
FLOAT_TOLERANCE = 1e-6


def clean_value(value: Any, kind: str) -> Any:
    if kind == BOOL:
        return bool(value)
    if kind == INT:
        return None if value is None else int(value)
    if kind == POSITIVE:
        return int(value) if value not in (None, "") and int(value) > 0 else None
    if kind == FLOAT:
        return None if value is None else float(value)
    if kind == DATE:
        if value is None:
            return None
        return value.date() if isinstance(value, dt.datetime) else value
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


_PHOTO_MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/bmp": (b"BM",),
                "image/gif": (b"GIF87a", b"GIF89a")}


def read_photo(path_text: str | None) -> tuple[bytes | None, str | None, str | None]:
    """(المحتوى، النوع، سبب عدم النقل) لمسار صورة من الأكسس — يُقرأ الملف فقط إن وُجد فعلًا وكان صورة."""
    if not path_text:
        return None, None, None
    path = Path(path_text)
    try:
        if not path.is_file():
            return None, None, f"الملف غير موجود: {path_text}"
        data = path.read_bytes()
    except OSError as exc:
        return None, None, f"تعذّرت قراءة الملف ({exc.__class__.__name__}): {path_text}"
    for mime, magics in _PHOTO_MAGIC.items():
        if any(data.startswith(m) for m in magics):
            return data, mime, None
    return None, None, f"الملف ليس صورة معروفة: {path_text}"


@dataclass
class TableResult:
    mapping: TableMap
    access_count: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    extra_in_pg: list[Any] = field(default_factory=list)      # أرقام في PostgreSQL ليست في الأكسس (تُترك)
    skipped: list[str] = field(default_factory=list)          # سجلّات لم تُنقل (موظف محذوف — skip_orphans)
    anomalies: list[str] = field(default_factory=list)
    diffs: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.diffs


@dataclass
class ImportResult:
    tables: list[TableResult]
    committed: bool
    report_path: Path | None = None

    @property
    def rows(self) -> int:
        return sum(t.access_count for t in self.tables)


def _read(source: Source, m: TableMap, result: TableResult) -> list[dict[str, Any]]:
    """صفوف الأكسس منظَّفة، بالسجلّات الشاذّة معلَّمة (لا يُسقط سجلّ)."""
    extra = [a for a, _c in m.computed]
    raw = source.rows(m.access_table, [m.key] + [f.access for f in m.fields] + extra, m.key)
    rows: list[dict[str, Any]] = []
    seen: dict[str, Any] = {}
    for values in raw:
        row = {m.key: int(values[0])}
        for access, value in zip(extra, values[1 + len(m.fields):]):
            row[f"__{access}"] = value                     # للمطابقة فقط (لا يُكتب)
        for f, value in zip(m.fields, values[1:]):
            if f.kind == PHOTO:
                data, mime, problem = read_photo(clean_value(value, TEXT))
                row[f.column], row[f"{f.column}_mime"] = data, mime
                if problem:
                    result.anomalies.append(f"السجلّ {row[m.key]}: الصورة لم تُنقل — {problem}")
                continue
            row[f.column] = clean_value(value, f.kind)
        if m.unique_text:
            text = row.get(m.unique_text)
            if not text:
                row[m.unique_text] = f"بدون اسم {row[m.key]}"
                result.anomalies.append(f"السجلّ {row[m.key]}: الاسم فارغ في الأكسس ← «{row[m.unique_text]}»")
            folded = row[m.unique_text].casefold()
            if folded in seen:
                old = row[m.unique_text]
                row[m.unique_text] = f"{old} ({row[m.key]})"
                result.anomalies.append(f"السجلّ {row[m.key]}: الاسم «{old}» مكرَّر (مع السجلّ {seen[folded]}) "
                                        f"← «{row[m.unique_text]}»")
            seen[row[m.unique_text].casefold()] = row[m.key]
        rows.append(row)
    result.access_count = len(rows)
    return rows


def _check_refs(tx, m: TableMap, rows: list[dict[str, Any]], result: TableResult) -> None:  # noqa: ANN001
    """قيمة تشير إلى سجلّ غير موجود في جدول الإعدادات ← تُنقل فارغة، وتُكتب ملاحظة (لا يسقط السجلّ)."""
    for f in m.fields:
        if not f.ref:
            continue
        known = {r["id"] for r in tx.fetch_all(f"SELECT id FROM {f.ref}")}
        if f.required and f.skip_orphans:
            kept = []
            for row in rows:
                value = row.get(f.column)
                if value is not None and value in known:
                    kept.append(row)
                    continue
                details = " · ".join(f"{c} = {_short(row.get(c))}" for c in (x.column for x in m.fields)
                                     if c != f.column and row.get(c) is not None)
                why = "فارغ في الأكسس (بلا موظف)" if value is None else f"غير موجود في {f.ref} (محذوف من الأكسس)"
                result.skipped.append(f"السجلّ {row[m.key]}: {f.access} = {value} {why} ← لم يُنقل [{details}]")
            rows[:] = kept
            continue
        for row in rows:
            value = row.get(f.column)
            if f.required and (value is None or value not in known):
                raise DataImportError(
                    f"{m.title}: السجلّ {row[m.key]} — {f.access} = {value} غير موجود في {f.ref} — "
                    "انقل الجدول المرجعيّ أوّلًا أو صحّح السجلّ في الأكسس ثم أعد النقل.")
            if value is not None and value not in known:
                row[f.column] = None
                result.anomalies.append(f"السجلّ {row[m.key]}: {f.access} = {value} غير موجود في {f.ref} ← فارغ")


def _import_table(tx, audit: AuditService, m: TableMap, rows: list[dict[str, Any]],  # noqa: ANN001 - Tx
                  result: TableResult) -> None:
    _check_refs(tx, m, rows, result)
    cols = m.columns
    select = ", ".join(cols)
    current = {r[m.key]: r for r in tx.fetch_all(f"SELECT {select} FROM {m.table}")}
    source_ids = {r[m.key] for r in rows}
    result.extra_in_pg = sorted(k for k in current if k not in source_ids)
    if m.unique_text:                    # اسم أُدخل من البرنامج برقم آخر يتعارض مع اسم من الأكسس
        by_name = {str(r[m.unique_text]).casefold(): k for k, r in current.items() if r.get(m.unique_text)}
        for row in rows:
            other = by_name.get(row[m.unique_text].casefold())
            if other is not None and other != row[m.key] and other not in source_ids:
                raise DataImportError(
                    f"{m.title}: الاسم «{row[m.unique_text]}» (رقم {row[m.key]} في الأكسس) مسجَّل في البرنامج "
                    f"برقم {other} — عدِّل أحدهما ثم أعد النقل.")
    updates = [c for c in cols if c != m.key]
    sql = (f"INSERT INTO {m.table} ({select}) VALUES ({', '.join(['%s'] * len(cols))}) "
           f"ON CONFLICT ({m.key}) DO UPDATE SET {', '.join(f'{c} = EXCLUDED.{c}' for c in updates)}")
    pending = []
    for row in rows:
        before = current.get(row[m.key])
        if before is not None and all(before[c] == row[c] for c in cols):
            result.unchanged += 1
            continue
        if before is not None and m.unique_text:     # يُفرَّغ الاسم مؤقّتًا حتى لا يصطدم بتبديل بين سجلّين
            tx.execute(f"UPDATE {m.table} SET {m.unique_text} = %s WHERE {m.key} = %s",
                       [f"__import_{row[m.key]}", row[m.key]])
        pending.append((row, before))
    for row, before in pending:
        tx.execute(sql, [row[c] for c in cols])
        after = tx.fetch_one(f"SELECT {select}, row_version FROM {m.table} WHERE {m.key} = %s", [row[m.key]])
        if before is None:
            result.inserted += 1
        else:
            result.updated += 1
        audit.record(tx, action="create" if before is None else "update", entity=m.table, entity_id=row[m.key],
                     entity_label=m.entity_label, record_label=str(row.get(m.unique_text or m.key)),
                     before=before, after=after, extra={"source": f"نقل من الأكسس [{m.access_table}]"})
    # العدّاد بعد أكبر رقم؛ والجدول الفارغ (مثل الغيابات: TB5iab فارغ) يبقى أوّل رقم فيه 1 لا 2.
    tx.execute(f"SELECT setval(pg_get_serial_sequence('{m.table}', '{m.key}'), "
               f"GREATEST((SELECT COALESCE(max({m.key}), 0) FROM {m.table}), 1), "
               f"(SELECT count(*) > 0 FROM {m.table}))")


def _reconcile(tx, m: TableMap, rows: list[dict[str, Any]], result: TableResult) -> None:  # noqa: ANN001
    """بعد النقل: كلّ سجلّ من الأكسس موجود برقمه وحقوله كما هي."""
    cols = m.columns
    stored = {r[m.key]: r for r in tx.fetch_all(f"SELECT {', '.join(cols)} FROM {m.table}")}
    present = [r for r in rows if r[m.key] in stored]
    if len(present) != len(rows):
        missing = sorted({r[m.key] for r in rows} - set(stored))
        result.diffs.append(f"العدد: في الأكسس {len(rows)} وفي PostgreSQL {len(present)} — الناقص: {missing}")
    for row in present:
        for c in cols:
            if stored[row[m.key]][c] != row[c]:
                result.diffs.append(f"السجلّ {row[m.key]}، الحقل {c}: الأكسس «{_short(row[c])}» ≠ PostgreSQL "
                                    f"«{_short(stored[row[m.key]][c])}»")
    if m.computed:                       # الحقول المحسوبة: قيمة الأكسس = حساب القاعدة
        calc = {r[m.key]: r for r in tx.fetch_all(
            f"SELECT {m.key}, {', '.join(c for _a, c in m.computed)} FROM {m.table}")}
        for row in present:
            for access, column in m.computed:
                mine, theirs = calc[row[m.key]][column], row.get(f"__{access}")
                if isinstance(mine, str) or isinstance(theirs, str):        # «شهر-سنة» نصّ
                    if (mine or None) == (str(theirs).strip() if theirs is not None else None):
                        continue
                    result.diffs.append(f"السجلّ {row[m.key]}، المحسوب {column}: الأكسس «{theirs}» ≠ PostgreSQL "
                                        f"«{mine}»")
                    continue
                if mine is None and theirs in (None, 0) or (mine is not None and theirs is not None
                                                             and abs(float(mine) - float(theirs)) <= FLOAT_TOLERANCE):
                    continue
                result.diffs.append(f"السجلّ {row[m.key]}، المحسوب {column}: الأكسس «{theirs}» ≠ PostgreSQL «{mine}»")


def _short(value: Any) -> Any:
    return f"<{len(value)} بايت>" if isinstance(value, (bytes, bytearray, memoryview)) else value


def _salary_history_after_import(tx) -> None:  # noqa: ANN001 - Tx
    """سجلّ الراتب (قرار المستخدم 27): الموظف المنقول بلا سجلّ ← أوّل سجلّ = راتبه من 01/01/2020؛ والموظف الذي له
    ذلك السجلّ وحده (لم يتغيّر راتبه في البرنامج) يأخذ راتب الأكسس الجديد عند إعادة النقل."""
    tx.execute("UPDATE hr.salary_history h SET basic_salary = COALESCE(e.basic_salary, 0) FROM hr.employees e "
               "WHERE h.employee_id = e.id AND h.effective_from = DATE '2020-01-01' "
               "AND (SELECT count(*) FROM hr.salary_history x WHERE x.employee_id = e.id) = 1 "
               "AND h.basic_salary IS DISTINCT FROM COALESCE(e.basic_salary, 0)")
    tx.fetch_value("SELECT hr.seed_salary_history()")


def run_import(db: Database, source: Source, maps: Sequence[TableMap], copy: SourceCopy | None = None,
               report_dir: Path | None = None, target_label: str = "") -> ImportResult:
    """ينقل الجداول في معاملة واحدة ثم يطابق؛ وإن لم يطابق شيء يتراجع ويُطلق ``DataImportError``."""
    missing = [m.access_table for m in maps if m.access_table not in source.table_names()]
    if missing:
        raise DataImportError(f"جداول غير موجودة في ملف الأكسس: {', '.join(missing)}")
    results = [TableResult(m) for m in maps]
    data = [_read(source, m, r) for m, r in zip(maps, results)]
    audit = AuditService(db)
    committed = False
    try:
        with db.atomic() as tx:
            for m, rows, r in zip(maps, data, results):
                _import_table(tx, audit, m, rows, r)
            if any(m.table == "hr.employees" for m in maps):
                _salary_history_after_import(tx)
            for m, rows, r in zip(maps, data, results):
                _reconcile(tx, m, rows, r)
            if not all(r.ok for r in results):
                raise DataImportError("المطابقة لم تنجح — تُرُوجِع عن النقل كلّه.")
        committed = True
    finally:
        result = ImportResult(results, committed)
        if report_dir is not None:
            result.report_path = write_report(result, Path(report_dir), copy, target_label)
    return result


def write_report(result: ImportResult, folder: Path, copy: SourceCopy | None, target_label: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = folder / f"نقل_الأكسس_{stamp}.md"
    n = 1
    while path.exists():                 # تقريران في الثانية نفسها: لا يُكتب أحدهما فوق الآخر
        n += 1
        path = folder / f"نقل_الأكسس_{stamp}_{n}.md"
    lines = ["# تقرير نقل البيانات من الأكسس", "",
             f"- الوقت: {dt.datetime.now():%d/%m/%Y %H:%M}",
             f"- القاعدة: {target_label or '—'}",
             f"- النتيجة: {'✓ نُقل واعتُمد' if result.committed else '✗ تُرُوجِع عن النقل؛ لم يتغيّر شيء'}"]
    if copy is not None:
        lines += [f"- الملف الأصلي (لم يُفتح): `{copy.original}`", f"- النسخة المقروءة: `{copy.copy}`",
                  f"- البصمة SHA-256: `{copy.sha256}`"]
    lines += ["", "| الجدول | الأكسس | في الأكسس | أُضيف | حُدِّث | كما هو | لم يُنقل | المطابقة |",
              "|---|---|---|---|---|---|---|---|"]
    for t in result.tables:
        lines.append(f"| {t.mapping.title} (`{t.mapping.table}`) | `{t.mapping.access_table}` | {t.access_count} | "
                     f"{t.inserted} | {t.updated} | {t.unchanged} | {len(t.skipped)} | {'✓' if t.ok else '✗'} |")
    for t in result.tables:
        notes = ([f"- ملاحظة: {n}" for n in t.mapping.notes] + [f"- لم يُنقل: {s}" for s in t.skipped]
                 + [f"- شاذّ: {a}" for a in t.anomalies] + [f"- فرق: {d}" for d in t.diffs]
                 + ([f"- أرقام في البرنامج ليست في الأكسس (تُركت): {t.extra_in_pg}"] if t.extra_in_pg else []))
        if notes:
            lines += ["", f"## {t.mapping.title}", *notes]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


__all__ = ["FieldMap", "TableMap", "SETTINGS_MAPS", "EMPLOYEES_MAP", "ABSENCES_MAP", "BONUSES_MAP", "LEAVES_MAP", "VEHICLES_MAP", "GROUPS", "read_photo", "DataImportError", "ImportResult", "TableResult",
           "run_import", "clean_value", "write_report"]
