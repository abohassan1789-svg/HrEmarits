"""يبني ملف التشغيل (PyInstaller، onedir) في ``build\\exe\\dist\\AH-CODE-HR`` — الخطوة الأولى من بناء المثبّت.

    python tools/build_exe.py

* يولّد ``installer\\version_info.txt`` من ``app.APP_VERSION`` (خصائص الملف في ويندوز).
* ثم يشغّل PyInstaller بـ``installer\\AH-CODE.spec``، ويتحقّق أنّ الناتج يضمّ الموارد والمحرّك.
* مجلّد ``build`` مستثنى من GitHub.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import APP_NAME, APP_SUBTITLE, APP_VERSION  # noqa: E402

BUILD = ROOT / "build" / "exe"
DIST = BUILD / "dist"
OUT = DIST / "AH-CODE-HR"


def write_version_info() -> Path:
    parts = [int(p) for p in APP_VERSION.split(".")] + [0] * 4
    a, b, c, d = parts[:4]
    text = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers=({a}, {b}, {c}, {d}), prodvers=({a}, {b}, {c}, {d}), mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'AH-CODE HR'),
      StringStruct('FileDescription', '{APP_NAME} - {APP_SUBTITLE}'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('InternalName', 'AH-CODE-HR'),
      StringStruct('OriginalFilename', 'AH-CODE-HR.exe'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    path = ROOT / "installer" / "version_info.txt"
    path.write_text(text, encoding="utf-8")
    return path


def trim_bundle(out: Path) -> int:
    """يحذف ما لا يحتاجه البرنامج من ملفّات Qt (أدوات التطوير وملفّات التصحيح والترجمات غير المستعملة)؛
    ويُبقي ترجمتَي العربية والإنجليزية فقط (نوافذ الملفّات والطباعة) ومحرّك الطباعة كاملًا."""
    qt = out / "_internal" / "PySide6"
    removed = 0
    keep_loc = {"en-US.pak", "ar.pak"}
    victims = [*qt.glob("resources/*.debug.*"), *qt.glob("resources/qtwebengine_devtools_resources.pak")]
    victims += [f for f in (qt / "translations" / "qtwebengine_locales").glob("*.pak") if f.name not in keep_loc]
    victims += [f for f in (qt / "translations").glob("*.qm")
                if not f.stem.endswith(("_ar", "_en")) and f.stem not in {"qt_ar", "qt_en"}]
    for f in victims:
        try:
            removed += f.stat().st_size
            f.unlink()
        except OSError:
            pass
    print(f"حُذف {removed / 1_048_576:,.0f} م.ب من الملفّات غير المستعملة")
    return removed


def main() -> int:
    write_version_info()
    if BUILD.exists():
        shutil.rmtree(BUILD)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--workpath", str(BUILD / "work"), "--distpath", str(DIST),
           str(ROOT / "installer" / "AH-CODE.spec")]
    print(" ".join(cmd))
    rc = subprocess.call(cmd, cwd=ROOT)
    if rc != 0:
        return rc
    trim_bundle(OUT)
    internal = OUT / "_internal"
    required = [OUT / "AH-CODE-HR.exe", internal / "app" / "assets" / "app_icon.ico",
                internal / "app" / "assets" / "home" / "company_logo.png",
                internal / "app" / "database" / "migrations" / "0001_schemas.sql"]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        print("ناقص في الحزمة:", *missing, sep="\n  ")
        return 1
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1_048_576
    print(f"تمّ: {OUT}  ({size:,.0f} م.ب)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
