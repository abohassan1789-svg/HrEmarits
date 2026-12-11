-- 0006: سجلّ النسخ الاحتياطي — منقول من برنامج HrGAD كما هو (طلب المستخدم 2026-12-03).
-- يُمنع تعديل هذا الملف بعد تنفيذه؛ وأيّ تغيير يكون في سكريبت جديد برقم أكبر.
--
-- صفّ واحد لكلّ محاولة نسخ (يدوي / عند الفتح / عند الإغلاق) بنتيجتها (ناجحة / فاشلة) ورسالة الخطأ إن فشلت.
-- النسخة نفسها ملفّ SQL نصّي يكتبه pg_dump في مجلّد النسخ على الجهاز — وهذا الجدول لا يحفظ محتوى النسخة
-- ولا أيّ ملفّ، بل معلومات كلّ تشغيل فقط. وهو جدول فنّي مستقلّ (لا حقول جديدة في جداول الأكسس).

CREATE TABLE core.backup_logs (
    id              serial       PRIMARY KEY,
    backup_type     varchar(20)  NOT NULL,                  -- manual / startup / shutdown
    file_name       varchar(255),
    file_path       text,
    status          varchar(20)  NOT NULL,                  -- success / failed
    error_message   text,
    created_at      timestamptz  NOT NULL DEFAULT now(),
    created_by      integer                                 -- رقم المستخدم (فارغ في النسخة عند الفتح قبل الدخول)
);

CREATE INDEX backup_logs_created_at_idx ON core.backup_logs (created_at);
CREATE INDEX backup_logs_backup_type_idx ON core.backup_logs (backup_type);
CREATE INDEX backup_logs_status_idx ON core.backup_logs (status);

COMMENT ON TABLE core.backup_logs IS 'سجلّ النسخ الاحتياطي (pg_dump بصيغة SQL نصّية) — معلومات كلّ تشغيل فقط';
COMMENT ON COLUMN core.backup_logs.backup_type IS 'manual = يدوي · startup = عند الفتح · shutdown = عند الإغلاق';
COMMENT ON COLUMN core.backup_logs.status IS 'success = ناجحة · failed = فاشلة';
