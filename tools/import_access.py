"""أداة نقل بيانات الأكسس إلى PostgreSQL — شاشةً بعد شاشة (قرار المستخدم 2026-12-11).

أمثلة:

    # نقل تجريبي إلى قاعدة على خادم مؤقّت (مصادقة trust محلّية، دون كلمة مرور):
    python tools/import_access.py settings --pg-port 55432 --pg-db hr_trial

    # نقل جداول الإعدادات إلى HrEmarats (ملف الاتصال المحفوظ) — **بطلب المستخدم فقط**:
    python tools/import_access.py settings --target hremarats

* المجموعات: ``settings`` (الأقسام · المهن · أنواع التعيين · الجنسيات · حالات الموظف · أنواع الأجازات) ·
  ``employees`` (ملف الموظفين — بعد ``settings``) · ``absences`` (الغيابات — بعد ``employees``) ·
  ``bonuses`` (المكافآت — بعد ``employees``) · ``deductions`` (الخصومات — بعد ``employees``) ·
  ``advances`` (السلف — بعد ``employees``) · ``overtime`` (الإضافي — بعد ``employees``) ·
  ``leaves`` (الأجازات — بعد ``employees`` و``settings``) و
  ``vehicles`` (السيارات — مستقلّة)؛ وتُضاف مجموعة لكلّ شاشة بعد بنائها.
* يقرأ **نسخة** من ``Rev1\\data2.accdb`` (أو ``--source``) في ``%LOCALAPPDATA%\\AHCODE_HR\\import``؛ والأصل لا يُفتح.
* التقرير في ``import_reports\\`` (لا يُرفع إلى GitHub). رمز الخروج 0 إن نُقل وطابق، و2 إن تُرُوجِع.
* لا يُنفّذ سكريبتات القاعدة: البرنامج نفسه يُنشئ الجداول عند فتحه (ومع الخادم المؤقّت تُنفَّذ قبل النقل).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import connection_config as cc  # noqa: E402
from app.config.paths import app_root, user_data_dir  # noqa: E402
from app.data_import.access_source import AccessSource, make_working_copy  # noqa: E402
from app.data_import.table_import import GROUPS, DataImportError, run_import  # noqa: E402
from app.database import migrator  # noqa: E402
from app.database.db import Database  # noqa: E402


def _args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="نقل بيانات الأكسس إلى PostgreSQL (شاشةً بعد شاشة)")
    p.add_argument("group", choices=sorted(GROUPS), help="مجموعة الجداول المنقولة")
    p.add_argument("--source", type=Path, default=app_root() / "Rev1" / "data2.accdb", help="ملف الأكسس الأصلي")
    p.add_argument("--target", choices=("hremarats", "local"), default="local",
                   help="hremarats = القاعدة الحقيقية من ملف الاتصال · local = خادم مؤقّت بمصادقة trust")
    p.add_argument("--pg-host", default="127.0.0.1")
    p.add_argument("--pg-port", type=int, default=5432)
    p.add_argument("--pg-db", default="hr_trial")
    p.add_argument("--pg-user", default="postgres")
    p.add_argument("--work-dir", type=Path, default=user_data_dir() / "import")
    p.add_argument("--report-dir", type=Path, default=app_root() / "import_reports")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    a = _args(argv)
    if a.target == "hremarats":
        profile = cc.load()
        if profile is None:
            print("لا يوجد ملف اتصال محفوظ.", file=sys.stderr)
            return 1
        label = f"{profile.db_name} على {profile.server_address}:{profile.server_port}"
    else:
        profile = cc.ConnectionProfile(server_address=a.pg_host, server_port=a.pg_port, db_name=a.pg_db,
                                       db_user=a.pg_user, db_password="", sslmode="disable")
        label = f"{a.pg_db} على {a.pg_host}:{a.pg_port} (خادم مؤقّت)"

    db = Database(profile)
    try:
        if a.target == "local":
            migrator.migrate(db)
        missing = [m.table for m in GROUPS[a.group]
                   if not db.fetch_value("SELECT to_regclass(%s) IS NOT NULL", [m.table])]
        if missing:
            print(f"الجداول غير موجودة في القاعدة ({', '.join(missing)}) — افتح البرنامج مرّة أوّلًا.", file=sys.stderr)
            return 1
        copy = make_working_copy(a.source, a.work_dir)
        print(f"نُسخ ملف الأكسس إلى: {copy.copy}")
        with AccessSource(copy.copy) as source:
            try:
                result = run_import(db, source, GROUPS[a.group], copy, a.report_dir, label)
            except DataImportError as exc:
                print(f"✗ {exc}", file=sys.stderr)
                return 2
    finally:
        db.close()

    for t in result.tables:
        print(f"{t.mapping.title}: في الأكسس {t.access_count} · أُضيف {t.inserted} · حُدِّث {t.updated} · "
              f"كما هو {t.unchanged} · {'مطابق ✓' if t.ok else 'غير مطابق ✗'}"
              + (f" · لم يُنقل {len(t.skipped)}" if t.skipped else "")
              + (f" · شاذّ {len(t.anomalies)}" if t.anomalies else ""))
    skipped = sum(len(t.skipped) for t in result.tables)
    print(f"✓ تمّ النقل واعتُمد ({result.rows} سجلًّا في الأكسس"
          + (f"، لم يُنقل منها {skipped} — انظر التقرير" if skipped else "") + f") — القاعدة: {label}")
    print(f"التقرير: {result.report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
