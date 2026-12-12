# قاموس الجداول والحقول — المرحلة 4 (للموافقة قبل الإنشاء)

> **الحالة (2026-12-11):** **معتمد** بقراراتك (القسم 4)، والجداول مكتوبة في السكريبت `app/database/migrations/0006_hr_tables.sql` ومُختبَرة على قاعدة الاختبار المؤقّتة؛ وتُنشأ على HrEmarats تلقائيًّا عند فتح البرنامج.
> المصدر: نسخة مؤقّتة من `data2.accdb` (الأصل لم يُفتح)، وقُرئت منها أنواع الحقول وأحجامها و**معادلات الحقول المحسوبة** وتسمياتها، والقيم الموجودة فعلًا؛ ومن شاشات `HR03.accdb` تسمية كلّ حقل كما تظهر وطريقة ملئه.

---

## 1) القواعد العامّة

1. **المخطّط:** `hr`. الأسماء إنجليزية بحروف صغيرة وشرطة سفلية. والتصميم نفسه لجداول الأكسس (الحقول ومعانيها والحسابات)، بأسماء جديدة.
2. **الأنواع كما في الأكسس** (على نمط أحمد نور): رقم عشري ← `double precision` · رقم صحيح ← `integer` · تاريخ ← `date` · نصّ (N) ← `varchar(N)` · نعم/لا ← `boolean`. فتخرج الحسابات مطابقة للأكسس.
3. **المفتاح** `id` في كلّ جدول (تلقائي). ويُضاف لكلّ جدول عمود تقني واحد: `row_version` (حماية التعديل المتزامن، كأحمد نور). والمرفقات في `core.attachments` فلا حقول لها في الجداول.
4. **الحقول المحسوبة** تُبنى أعمدةً محسوبة داخل القاعدة (`GENERATED … STORED`) **بمعادلة الأكسس نفسها**؛ فلا تُكتب يدويًّا ولا تختلف بين شاشة وتقرير.
   *ملاحظة فنّية:* PostgreSQL لا يسمح لعمود محسوب أن يعتمد على عمود محسوب آخر، فتُكتب المعادلة كاملة (مثلًا الأجر اليومي = (الأساسي + السكن + المواصلات + أخرى) ÷ 30) — والنتيجة نفسها.
5. **رقم الموظف في الحركات (قرارك):** `Code_id` و`emp_id` (كلاهما = رقم الموظف نفسه؛ تأكّدتُ: لا يختلفان في أيّ سجلّ) ← حقل واحد `employee_id` مربوط بـ `hr.employees`.
6. **أرقام الحركات:** حقل «رقم» في كلّ شاشة (`number`) يقترحه الأكسس «أكبر رقم + 1» ← `entry_no` بالطريقة نفسها (تلقائي، ويمكن تعديله).
7. **الشهر والسنة و«شهر-سنة»** في كلّ حركة (`month123`, `year123`, `TMY`) ← `month`, `year`, `month_year` محسوبة من التاريخ (يستعملها تقرير الرواتب الشهري).
8. **كلّ حقول الأكسس تُنشأ (قرارك)** — حتى الفارغة في كلّ السجلّات أو المكرَّرة؛ ومذكورة تحت كلّ جدول بأسمائها الجديدة.

---

## 2) جداول الإعدادات (6 جداول بتصميم واحد)

| جدول الأكسس | الجدول الجديد | حقل الاسم في الأكسس ← الجديد | ملاحظات |
|---|---|---|---|
| `TBDepart` | `hr.departments` — الأقسام | `departMent` ← `name` varchar(90) | |
| `TBJop` | `hr.professions` — المهن | `JoNA` ← `name` varchar(90) | |
| `TBTypEMP` | `hr.employment_types` — أنواع التعيين | `Tuemp` ← `name` varchar(90) | الموجود: دائم، عقد خارجي، مؤقّت، تجربة، إعارة، كفالة… |
| `TBginsia` | `hr.nationalities` — الجنسيات | `GinsiaT` ← `name` varchar(90) | |
| `TBSTATus` | `hr.employee_statuses` — حالات الموظف | `STU` ← `name` varchar(90) | الموجود: نشط، غير نشط |
| `TbTYagaza` | `hr.leave_types` — أنواع الأجازات | `AgazaTy` ← `name` varchar(90) | + الحقلان أدناه |

**أنواع الأجازات — حقلا «تخصم / لا تخصم»:**

| الأكسس | الجديد | المعنى | النوع |
|---|---|---|---|
| `t6` | `is_deducted` | «تخصم من الراتب» — عمليًّا: أجازة **مدفوعة تُحسب من رصيد الأجازات** (الموجود: «إجازة مدفوعة (براتب)» فقط) | boolean |
| `t7` | `is_not_deducted` | «لا تخصم من الراتب» — عكس السابق (مرضية، إدارية، وفاة، بدون راتب، أبوّة) | boolean |

- **الاسم فريد** في كلّ جدول إعدادات (الأكسس يرفض الاسم المكرَّر عند الحفظ: «هذا القسم موجود بالفعل»).

---

## 3) الجداول الرئيسية

### 3-1) `tbInformation` ← `hr.employees` (الموظفون)

| الأكسس | الجديد | المعنى | النوع | ملاحظات |
|---|---|---|---|---|
| `id` | `id` | **كود الموظف** (يظهر «الكود» في نافذة البحث 🔍) | integer | المفتاح؛ هو `Code_id` في الحركات |
| `number1` | `serial_no` | **المسلسل** — يقترحه البرنامج (أكبر رقم + 1) | integer، افتراضي 0 | في الأكسس اسمه على الشاشة «رقم» |
| `ScanCode` | `employee_no` | **الرقم الوظيفي** — يقترحه البرنامج تلقائيًّا (التالي) ويمكن كتابته يدويًّا | integer | فريد (في الأكسس Double، و0 في كلّ السجلّات الحالية — يُعالَج عند نقل البيانات) |
| `NAME123` | `full_name` | اسم الموظف | varchar(120) | **فريد** (كالأكسس) |
| `NumberEqam` | `id_number` | رقم الهوية | varchar(50) | فريد (كالأكسس) |
| `DhiwST` | `id_issue_date` | تاريخ إصدار الهوية | date | |
| `DhiwExit` | `id_expiry_date` | تاريخ انتهاء الهوية | date | إشعار الهوية |
| `NumberEq` | `residence_no` | رقم الإقامة | varchar(35) | |
| `dateEQmfirset` | `residence_issue_date` | تاريخ إصدار الإقامة | date | |
| `dateEQmFinish` | `residence_expiry_date` | تاريخ انتهاء الإقامة | date | إشعار الإقامة |
| `gawaz1` | `passport_no` | رقم الجواز | varchar(40) | |
| `dateFirstGaw` | `passport_issue_date` | تاريخ إصدار الجواز | date | |
| `dateEntGawaz` | `passport_expiry_date` | تاريخ انتهاء الجواز | date | إشعار الجواز |
| `NumberJop` | `work_card_no` | رقم بطاقة العمل | varchar(35) | |
| `DIDjopST` | `work_card_start_date` | تاريخ بداية بطاقة العمل | date | |
| `DIDJopHExit` | `work_card_expiry_date` | تاريخ نهاية بطاقة العمل | date | إشعار بطاقة العمل |
| `NumberTaam` | `health_insurance_no` | رقم التأمين الصحي | varchar(35) | |
| `DTaamST` | `health_insurance_start_date` | تاريخ بداية التأمين الصحي | date | |
| `DTaamExit` | `health_insurance_expiry_date` | تاريخ نهاية التأمين الصحي | date | إشعار التأمين |
| `NumberIdseh` | `health_card_no` | رقم البطاقة الصحية | varchar(35) | |
| `DIDSEHST` | `health_card_start_date` | تاريخ بداية البطاقة الصحية | date | |
| `DIIDSEHExit` | `health_card_expiry_date` | تاريخ نهاية البطاقة الصحية | date | إشعار البطاقة الصحية |
| `dateFir3aq` | `contract_start_date` | تاريخ بداية عقد العمل | date | |
| `date3aqqdFini` | `contract_end_date` | تاريخ انتهاء عقد العمل | date | إشعار العقود |
| `datetaa3in` | `hire_date` | تاريخ التعيين | date | أساس رصيد الأجازات |
| `phone` | `phone` | الجوال | varchar(30) | |
| `Dept-id` | `department_id` | القسم | integer → `hr.departments` | |
| `mehna-id` | `profession_id` | المهنة | integer → `hr.professions` | |
| `ginsia-id` | `nationality_id` | الجنسية | integer → `hr.nationalities` | |
| `ta3in-id` | `employment_type_id` | نوع التعيين | integer → `hr.employment_types` | تسميته في الأكسس خطأً «القسم» |
| `STU-id` | `status_id` | حالة الموظف | integer → `hr.employee_statuses` | تسميته في الأكسس خطأً «القسم» |
| `SallaryMain` | `basic_salary` | الراتب الأساسي | double precision، افتراضي 0 | |
| `Badelsak` | `housing_allowance` | بدل السكن | double precision، افتراضي 0 | |
| `BadelTrans` | `transport_allowance` | بدل المواصلات | double precision، افتراضي 0 | |
| `other` | `other_allowance` | أخرى | double precision، افتراضي 0 | |
| `Hour1` | `work_hours` | عدد ساعات العمل اليومية | double precision، افتراضي 8 | |
| `TotalSal` | `total_salary` | **إجمالي الراتب** (محسوب) | double precision | = الأساسي + السكن + المواصلات + أخرى (في الأكسس اسمه على الشاشة «صافي الراتب») |
| `totalBad` | `total_allowances` | إجمالي البدلات (محسوب) | double precision | = السكن + المواصلات |
| `aggrY` | `daily_wage` | **الأجر اليومي** (محسوب) | double precision | = إجمالي الراتب ÷ 30 |
| `aggarH` | `hourly_wage` | أجر الساعة (محسوب) | double precision | = الأجر اليومي ÷ ساعات العمل (وفارغ إن كانت الساعات 0 بدل خطأ القسمة) |
| `imagepath` | `photo` + `photo_mime` | صورة الموظف **داخل القاعدة** (قرارك) | bytea + varchar(50) | بدل مسار الملف |
| `notes` | `notes` | ملاحظات | varchar(120) | |

**حقول غير مستعملة في الأكسس وتُنشأ كما هي (قرارك):** `numberHiw` ← `id_number_2` (رقم هوية ثانٍ، فارغ) · `balanve` ← `leave_balance` (0 دائمًا؛ الرصيد الفعلي يُحسب) · `TypTa3in` ← `employment_type_text` و`Halt` ← `status_text` (نصّا نوع التعيين والحالة القديمان).
**رصيد الأجازات لا يُخزَّن** بل يُحسب كالأكسس: (أشهر الخدمة من تاريخ التعيين × 2.5) − الأجازات المدفوعة المستهلكة + أيام الإضافي «إضافة للرصيد».

#### 3-1-أ) `hr.salary_history` (سجلّ الراتب الأساسي — جديد، قرارك 27 في 2026-12-11، السكريبت 0007)
لا مقابل له في الأكسس (فيه راتب واحد `SallaryMain` بلا تاريخ). **الأساسي وحده** له تاريخ سريان؛ البدلات تبقى في `hr.employees`.

| الحقل | المعنى | النوع | ملاحظات |
|---|---|---|---|
| `id` | الرقم | integer (تلقائي) | |
| `employee_id` | الموظف | integer → `hr.employees` | يُحذف مع الموظف |
| `effective_from` | يسري من | date | **أوّل الشهر دائمًا**: تكتب أيّ تاريخ وتختار «الشهر الحالي» (أوّل شهره) أو «الشهر القادم» (أوّل الذي بعده)؛ ولا يتكرّر الشهر للموظف (نفس الشهر = تصحيح) |
| `basic_salary` | الراتب الأساسي من هذا الشهر حتى التغيير التالي | double precision، ≥ 0 | |
| `notes` | ملاحظة | varchar(200) | «الشهر القادم — المستخدم التاريخ» / «الراتب المنقول من الأكسس» |
| `created_at` · `row_version` | وقت التسجيل · حماية التعديل المتزامن | | |

* **راتب أيّ شهر** = آخر سجلّ `effective_from` ≤ ذلك التاريخ (وقبل أوّل سجلّ = أوّله) — الدالّة `hr.basic_salary_on(الموظف، التاريخ)`، والأجر اليومي فيه `hr.daily_wage_on` = (الأساسي الساري + السكن + المواصلات + أخرى) ÷ 30.
* `hr.employees.basic_salary` = **الساري اليوم** (يُحدَّث عند فتح البرنامج وبعد كلّ تغيير)، فالإجمالي والأجر اليومي في الملف «الساري اليوم».
* **الأجر اليومي في الغياب والإضافي والأجازة = من راتب تاريخ القيد**، ويبقى ثابتًا للقيد إلا إذا تغيّر الموظف أو شهر القيد.
* البيانات المنقولة: أوّل سجلّ لكلّ موظف = راتبه الحالي من **01/01/2020**.

### 3-2) الحركات المالية البسيطة (3 جداول بالتصميم نفسه)

`Tbmokafaat` ← `hr.bonuses` (المكافآت) · `TbDISCOUNT` ← `hr.deductions` (الخصومات) · `TBSOLF` ← `hr.advances` (السلف)

| الأكسس | الجديد | المعنى | النوع | ملاحظات |
|---|---|---|---|---|
| `id` | `id` | المفتاح | integer | |
| `number` | `entry_no` | رقم الحركة (أكبر رقم + 1) | integer | |
| `date123` | `entry_date` | التاريخ | date | مطلوب |
| `Code_id` + `emp_id` | `employee_id` | الموظف | integer → `hr.employees` | حقل واحد (قرارك) |
| `Amount` / `amount` | `amount` | قيمة المكافأة / الخصم / السلفة | double precision، افتراضي 0 | |
| `other` (السلف فقط) | `other_amount` | أخرى | double precision، افتراضي 0 | |
| `TTsolfa` (السلف فقط) | `total_amount` | إجمالي السلفة (محسوب) | double precision | = القيمة + أخرى |
| `Notes` | `notes` | ملاحظات | varchar(150) | |
| `month123` · `year123` · `TMY` | `month` · `year` · `month_year` | الشهر · السنة · «شهر-سنة» (محسوبة) | smallint · smallint · varchar | من التاريخ |

### 3-3) `TB5iab` ← `hr.absences` (الغيابات)
الحقول المشتركة كما في 3-2 (`entry_no`, `entry_date`, `employee_id`, `notes`, `month`, `year`, `month_year`)، وزيادة:

| الأكسس | الجديد | المعنى | النوع | ملاحظات |
|---|---|---|---|---|
| `count5iab` | `absence_days` | عدد أيام الغياب | double precision، افتراضي 0 | |
| `aggrday` | `daily_wage` | الأجر اليومي **وقت التسجيل** | double precision، افتراضي 0 | يُجلب من الموظف عند اختياره (كالأكسس) **من راتب شهر القيد** (سجلّ الراتب 3-1-أ)، ويبقى ثابتًا ولو تغيّر الراتب بعده |
| `amount` | `amount` | قيمة الغياب (محسوب) | double precision | = الأجر اليومي × عدد الأيام |

### 3-4) `TBOverTime` ← `hr.overtime` (الإضافي)
الحقول المشتركة كما في 3-2، وزيادة:

| الأكسس | الجديد | المعنى | النوع | ملاحظات |
|---|---|---|---|---|
| `Type` | `overtime_type` | النوع: «إضافة للراتب» أو «إضافة للرصيد» | varchar(25) | «للرصيد» = أجر اليوم 0 وتُضاف الأيام لرصيد الأجازات |
| `countHour` | `days` | عدد الأيام | double precision، افتراضي 0 | اسمه في الأكسس «ساعات» لكن الشاشة «عدد الأيام» |
| `AggerHour` | `day_wage` | أجر اليوم | double precision، افتراضي 0 | يُجلب من الأجر اليومي للموظف، أو 0 في «للرصيد» |
| `amount` | `amount` | القيمة (محسوب) | double precision | = عدد الأيام × أجر اليوم |
| `bian` | `notes` | ملاحظات | varchar(150) | |

### 3-5) `TBAgazaNOTPaid` ← `hr.leaves` (الأجازات)
الحقول المشتركة: `entry_no`, `entry_date`, `employee_id`, `month`, `year`, `month_year`، وزيادة:

| الأكسس | الجديد | المعنى | النوع | ملاحظات |
|---|---|---|---|---|
| `type_id` | `leave_type_id` | نوع الأجازة | integer → `hr.leave_types` | |
| `dateFirest` | `start_date` | بداية الأجازة | date | |
| `dateFinish` | `end_date` | نهاية الأجازة | date | |
| `count` | `days` | عدد أيام الأجازة (محسوب) | integer | = (النهاية − البداية) + 1 |
| `Mopash` | `return_date` | تاريخ مباشرة العمل | date | |
| `Phone` | `phone_during_leave` | تليفون أثناء الأجازة | varchar(25) | |
| `Adress` | `notes` | ملاحظات | varchar(100) | الشاشة تكتب الملاحظات في هذا الحقل |
| `t6` | `salary_advance` | «راتب مقدم» — أجازة مدفوعة تُخصم من الرصيد | boolean | يُملأ من نوع الأجازة عند اختياره |
| `t7` | `no_salary_advance` | «بدون راتب مقدم» | boolean | عكس السابق |
| `t8` | `ticket_obtained` | الحصول على تذكرة | boolean | |
| `aggrday` | `daily_wage` | الأجر اليومي وقت التسجيل | double precision، افتراضي 0 | |
| `safTo` | `deduction_amount` | قيمة الأجازة (محسوب) | double precision | = عدد الأيام × الأجر اليومي |
| `DateeTaa` | `hire_date` | تاريخ التعيين وقت التسجيل | date | يُنسخ من الموظف (أساس الرصيد في الطلب المطبوع) |
| `leaveBa` | `balance_before` | رصيد الأجازات السابق | double precision، افتراضي 0 | يُحسب ويُحفظ وقت التسجيل (كالأكسس) |
| `leaveNew1` | `balance_after` | رصيد الأجازات حتى تاريخه | double precision، افتراضي 0 | |
| `countAdd` | `overtime_balance_days` | أيام الإضافي المضافة للرصيد وقت التسجيل | double precision، افتراضي 0 | |

**حقول إضافية من الأكسس تُنشأ كما هي (قرارك):** `h1` ← `type_is_deducted` و`h2` ← `type_is_not_deducted` (نسخة «تخصم / لا تخصم» من نوع الأجازة وقت التسجيل) · `tamam` ← `ticket_status` (نصّ «تم / لم يتم الحصول على تذكرة») · `Notes` ← `notes_2` (فارغ؛ الملاحظات في `Adress`) · `dateFirestLAST` ← `previous_start_date` و`dateFinishLAST` ← `previous_return_date` (مخفيّان) · `type` ← `leave_type_text` (فارغ) · `CPATION` ← `cpation_value` (0 دائمًا).

### 3-6) `TbCAR` ← `hr.vehicles` (السيارات)

| الأكسس | الجديد | المعنى | النوع |
|---|---|---|---|
| `number` | `entry_no` | الرقم (أكبر رقم + 1) | integer |
| `NameCar` | `vehicle_name` | اسم السيارة | varchar(50) |
| `Typemark` | `vehicle_type` | نوع المركبة | varchar(40) |
| `Numberlouh` | `plate_no` | رقم اللوحة | varchar(20) |
| `feeah` | `category` | الفئة | varchar(30) |
| `emara` | `emirate` | الإمارة | varchar(30) |
| `year1` | `model_year` | سنة الصنع | varchar(12) |
| `Delivery` | `driver_name` | اسم السائق | varchar(100) |
| `datetarkhis` | `license_start_date` | بداية الترخيص | date |
| `datetarkhisFin` | `license_end_date` | نهاية الترخيص — إشعار | date |
| `Comptaam` | `insurance_company` | شركة التأمين | varchar(60) |
| `datefirsTaa` | `insurance_start_date` | بداية التأمين | date |
| `datetfinTaam` | `insurance_end_date` | نهاية التأمين — إشعار | date |
| `dateE3lanMarkF` | `ad_permit_start_date` | بداية تصريح إعلان المركبة | date |
| `dateE3lanMarkFinish` | `ad_permit_end_date` | نهاية تصريح إعلان المركبة — إشعار | date |
| `dateFoodF` | `food_permit_start_date` | بداية تصريح نقل مواد غذائية | date |
| `dateFoodFInish` | `food_permit_end_date` | نهاية تصريح نقل مواد غذائية — إشعار | date |
| `dateROKiadaInish` | `driving_license_end_date` | انتهاء رخصة القيادة — إشعار | date |

**شاشة «السيارات» (القرار 29، 2026-12-12):** الأيام المتبقّية = تاريخ النهاية − اليوم (حساب في الشاشة والتقارير، لا يُخزَّن)؛ **اسم السائق نصّ حرّ**؛ و**رقم اللوحة مطلوب ولا يتكرّر** (السكريبت `0008_vehicles_plate_unique.sql`: فهرس فريد على `lower(btrim(plate_no))`) — الأكسس لا يمنع التكرار.

### 3-7) `TbSeglat2` ← `hr.establishment_records` (سجلات المنشأة) · `Tb3aqood` ← `hr.company_contracts` (عقود الشركة)
جدولان بالتصميم نفسه:

| الأكسس | الجديد | المعنى | النوع |
|---|---|---|---|
| `id` | `id` | الرقم | integer |
| `NameBand` | `name` | اسم السجلّ / اسم العقد | varchar(100) |
| `DateFrist` | `start_date` | تاريخ البداية | date |
| `DateFinish` | `end_date` | تاريخ النهاية — إشعار | date |

**شاشة «سجلات المنشأة» (القرار 30، 2026-12-12):** الأيام المتبقّية = تاريخ النهاية − اليوم (حساب في الشاشة والتقارير، لا يُخزَّن)؛ **اسم السجلّ مطلوب ولا يتكرّر** (السكريبت `0009_establishment_records_name_unique.sql`: فهرس فريد على `lower(btrim(name))`) و**تاريخ النهاية مطلوب ولا يسبق البداية** في الخدمة — الأكسس لا يشترط شيئًا. **وكذلك «عقود الشركة» (القرار 31):** نفس الشروط، والسكريبت `0010_company_contracts_name_unique.sql`.

---

## 4) قراراتك (2026-12-11)

1. **الرقمان كلاهما:** `number1` ← `serial_no` **المسلسل**، و`ScanCode` ← `employee_no` **الرقم الوظيفي** (تلقائي ويمكن كتابته يدويًّا، فريد) — وهو المكتوب في حقل الموظف 🔍.
2. **الحقلان المتعاكسان «نعم / لا»:** حقلان كما في الأكسس.
3. **كلّ حقول الأكسس تُنشأ** — حتى الفارغة أو المكرَّرة.
4. **الأسماء:** موافق كما في هذا القاموس.

**قيود أُضيفت لحماية البيانات:** الأسماء في جداول الإعدادات واسم الموظف ورقم الهوية والرقم الوظيفي فريدة (كالأكسس) · الموظف والتاريخ مطلوبان في كلّ حركة · لا يُحذف موظف له حركات ولا إعداد مستعمل · نهاية الأجازة لا تسبق بدايتها · نوع الإضافي «إضافة للراتب» أو «إضافة للرصيد».
