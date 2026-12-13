"""يبني المثبّت النهائي ``release\AH-CODE-HR-Setup-<الإصدار>.exe`` (Inno Setup 6) من حزمة PyInstaller.

    python tools/build_installer.py            # يبني الـexe أوّلًا ثم المثبّت
    python tools/build_installer.py --skip-exe # يعيد المثبّت فقط من الحزمة الموجودة

وقبل المثبّت تُجهَّز أدوات PostgreSQL 18 للنسخ الاحتياطي (``pg_dump`` و``pg_restore`` و``psql`` ومكتباتها) في
``build\pgtools`` من PostgreSQL المثبّت على هذا الجهاز (منقول من HrGAD) — ويتحقّق أنّ كلّ أداة تعمل من المجلّد وحده.
مجلّد ``release`` مستثنى من GitHub (المثبّت لا يُرفع).
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import APP_VERSION  # noqa: E402

ISCC_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
]


def find_iscc() -> Path:
    for p in ISCC_CANDIDATES:
        if p.exists():
            return p
    raise SystemExit("لم أجد Inno Setup 6 (ISCC.exe).")


PG_EXES = ["pg_dump.exe", "pg_restore.exe", "psql.exe"]
PG_SKIP_DLL_PREFIXES = ("wx", "icu", "testplug")   # مكتبات pgAdmin واختبارات PostgreSQL — لا تحتاجها الأدوات


def pg_source() -> Path:
    """مجلّد bin لأعلى PostgreSQL مثبّت (أو ``AHHR_PG_SRC``)."""
    explicit = os.environ.get("AHHR_PG_SRC")
    if explicit:
        return Path(explicit)
    def version(path: str) -> float:
        name = Path(path).parent.parent.name
        return float(name) if name.replace(".", "", 1).isdigit() else -1.0

    pattern = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "PostgreSQL", "*", "bin", "pg_dump.exe")
    found = sorted(glob.glob(pattern), key=version, reverse=True)
    if not found:
        raise SystemExit("لم أجد PostgreSQL مثبّتًا على الجهاز (لأدوات النسخ الاحتياطي pgtools).")
    return Path(found[0]).parent


def stage_pgtools() -> Path:
    src = pg_source()
    dst = ROOT / "build" / "pgtools"
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for exe in PG_EXES:
        shutil.copy2(src / exe, dst / exe)
    for dll in src.glob("*.dll"):
        if not dll.name.lower().startswith(PG_SKIP_DLL_PREFIXES):
            shutil.copy2(dll, dst / dll.name)
    # كلّ أداة يجب أن تعمل من المجلّد وحده (دون PostgreSQL في PATH).
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    env = {"SystemRoot": system_root, "PATH": str(dst) + ";" + os.path.join(system_root, "System32")}
    for exe in PG_EXES:
        out = subprocess.run([str(dst / exe), "--version"], env=env, capture_output=True, text=True)
        if out.returncode != 0:
            raise SystemExit(f"{exe} لا يعمل من مجلّد pgtools وحده: {out.stderr}")
        print(f"  {out.stdout.strip()}")
    size = sum(f.stat().st_size for f in dst.rglob("*") if f.is_file()) / 1_048_576
    print(f"أدوات النسخ الاحتياطي: {dst}  ({size:,.0f} م.ب)")
    return dst


def main() -> int:
    if "--skip-exe" not in sys.argv:
        rc = subprocess.call([sys.executable, str(ROOT / "tools" / "build_exe.py")], cwd=ROOT)
        if rc != 0:
            return rc
    stage_pgtools()
    (ROOT / "release").mkdir(exist_ok=True)
    cmd = [str(find_iscc()), f"/DMyAppVersion={APP_VERSION}", str(ROOT / "installer" / "AH-CODE.iss")]
    print(" ".join(cmd))
    rc = subprocess.call(cmd, cwd=ROOT / "installer")
    if rc == 0:
        out = ROOT / "release" / f"AH-CODE-HR-Setup-{APP_VERSION}.exe"
        print(f"تمّ: {out}  ({out.stat().st_size / 1_048_576:,.0f} م.ب)")
    return rc


if __name__ == "__main__":
    sys.exit(main())
