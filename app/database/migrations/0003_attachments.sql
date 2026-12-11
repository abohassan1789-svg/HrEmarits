-- 0005: المرفقات لكلّ الشاشات (المرحلة 8-ب) — الملف نفسه داخل قاعدة البيانات.
-- يُمنع تعديل هذا الملف بعد تنفيذه؛ وأيّ تغيير يكون في سكريبت جديد برقم أكبر.
--
-- قرار المستخدم (2026-12-02، القرار 11): **يُرفع الملف نفسه إلى PostgreSQL، ولا يُحفظ مسار ولا مجلّد أبدًا**،
-- حتى يُفتح ويُنزَّل من أيّ جهاز متّصل بالقاعدة (الشبكة المحلّية أو Tailscale). صور أو PDF، وأكثر من ملف
-- في المرّة الواحدة.
--
-- جداول البرنامج (hr) لا تُضاف لها حقول؛ فالمرفقات في **جدول فنّي مستقلّ واحد** لكلّ الشاشات،
-- يربط الملف بالسجلّ باسم جدوله (entity، مثل hr.employees — الاسم نفسه في سجلّ التعديلات)
-- ورقمه (record_id). وحقول image_path / image_path2 المنقولة من الأكسس تبقى كما هي دون استعمال.

CREATE TABLE core.attachments (
    id               bigserial    PRIMARY KEY,
    entity           varchar(60)  NOT NULL,                 -- جدول السجلّ صاحب المرفق (hr.…)
    record_id        bigint       NOT NULL,                 -- رقم السجلّ (id) في ذلك الجدول
    file_name        varchar(255) NOT NULL,                 -- اسم الملف كما يظهر ويُنزَّل
    file_kind        varchar(10)  NOT NULL,                 -- image / pdf
    mime_type        varchar(100) NOT NULL,
    size_bytes       integer      NOT NULL,
    sha256           char(64)     NOT NULL,                 -- بصمة المحتوى (للتحقّق عند التنزيل)
    content          bytea        NOT NULL,                 -- الملف نفسه
    note             varchar(300),                          -- ملاحظة على الملف
    created_at       timestamptz  NOT NULL DEFAULT now(),
    created_by_id    integer      REFERENCES sec.app_users (id) ON DELETE SET NULL,
    created_by_name  varchar(60),                           -- اسم المستخدم وقت الإضافة (يبقى ولو حُذف المستخدم)
    row_version      integer      NOT NULL DEFAULT 1,
    CONSTRAINT attachments_kind_chk CHECK (file_kind IN ('image', 'pdf')),
    CONSTRAINT attachments_size_chk CHECK (size_bytes > 0),
    CONSTRAINT attachments_name_uq UNIQUE (entity, record_id, file_name)   -- الاسم المكرَّر يُحفظ «نسخة_1_…»
);

-- الصور وملفات PDF مضغوطة أصلًا: تُخزَّن خارج الصفّ دون محاولة ضغطها مرّة أخرى.
ALTER TABLE core.attachments ALTER COLUMN content SET STORAGE EXTERNAL;

-- القائمة والعدد لكلّ سجلّ يأتيان من فهرس القيد الفريد (entity, record_id, file_name).
CREATE INDEX attachments_created_by_id_idx ON core.attachments (created_by_id);

COMMENT ON TABLE core.attachments IS 'مرفقات الشاشات (صور و PDF) — الملف نفسه داخل القاعدة، لا مسار';
COMMENT ON COLUMN core.attachments.entity IS 'جدول السجلّ صاحب المرفق، مثل hr.employees';
COMMENT ON COLUMN core.attachments.record_id IS 'رقم السجلّ (id) في جدول entity';
COMMENT ON COLUMN core.attachments.content IS 'محتوى الملف';
