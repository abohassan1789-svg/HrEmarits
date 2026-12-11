-- 0001: إنشاء المخطّطات (schemas) والدالة المشتركة لإصدار السجلّ.
-- يُمنع تعديل هذا الملف بعد تنفيذه؛ وأيّ تغيير يكون في سكريبت جديد برقم أكبر.

CREATE SCHEMA IF NOT EXISTS sec;
COMMENT ON SCHEMA sec  IS 'الأمان: المستخدمون والمجموعات والصلاحيات وسجلّ الدخول وسجلّ التعديلات (منقول من Itec)';

CREATE SCHEMA IF NOT EXISTS core;
COMMENT ON SCHEMA core IS 'الإعدادات العامّة ومعلومات القاعدة';

-- معلومات ثابتة عن القاعدة.
CREATE TABLE IF NOT EXISTS core.app_info (
    key        text PRIMARY KEY,
    value      text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE core.app_info IS 'معلومات عن القاعدة والبرنامج';

INSERT INTO core.app_info (key, value) VALUES
    ('app_name', 'AH-CODE HR — برنامج الموارد البشرية'),
    ('created_at', now()::text)
ON CONFLICT (key) DO NOTHING;

-- ---------------------------------------------------------------------------
-- حماية التعديل المتزامن (Optimistic Locking) — كما في Itec:
-- كلّ جدول يُعدَّل من شاشة له عمود row_version يبدأ بـ 1، ويزيد بمقدار واحد بالضبط مع أيّ تعديل
-- حقيقي (أو عند طلب الزيادة صراحةً). والبارامترات (TG_ARGV) أعمدة لا يُحتسب تغييرها تعديلًا.
-- ---------------------------------------------------------------------------
CREATE FUNCTION core.bump_row_version() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    ignored text[] := ARRAY['row_version', 'updated_at'] || TG_ARGV;
BEGIN
    IF NEW.row_version IS DISTINCT FROM OLD.row_version
       OR (to_jsonb(NEW) - ignored) IS DISTINCT FROM (to_jsonb(OLD) - ignored) THEN
        NEW.row_version := OLD.row_version + 1;
    END IF;
    RETURN NEW;
END $$;
COMMENT ON FUNCTION core.bump_row_version() IS
    'يزيد row_version بواحد مع أيّ تعديل حقيقي (أو طلب صريح)؛ والبارامترات أعمدة لا تُحتسب';
