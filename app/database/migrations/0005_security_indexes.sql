-- 0005: فهارس أعمدة الربط في جداول الصلاحيات (كانت في سكريبت فهارس أحمد نور 0004 مع جداوله الأخرى).
-- يُمنع تعديل هذا الملف بعد تنفيذه؛ وأيّ تغيير يكون في سكريبت جديد برقم أكبر.

CREATE INDEX IF NOT EXISTS role_permissions_permission_id_idx ON sec.role_permissions (permission_id);
CREATE INDEX IF NOT EXISTS user_permissions_permission_id_idx ON sec.user_permissions (permission_id);

ANALYZE sec.role_permissions, sec.user_permissions;
