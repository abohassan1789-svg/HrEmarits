# -*- mode: python ; coding: utf-8 -*-
"""مواصفات PyInstaller لبرنامج AH-CODE HR (نمط onedir — أسرع تشغيلًا وأنسب لمحرّك Chromium المدمج للطباعة).

التشغيل من جذر المشروع:  python tools/build_exe.py   (وهو يستدعي هذا الملف).

* يضمّ الموارد اللازمة فقط: ``app/assets`` (الشعار والأيقونة) و``app/database/migrations`` (سكريبتات القاعدة)؛
* ويستثني ما لا يحتاجه المستخدم النهائي: الاختبارات وأدوات الاستيراد من الأكسس (``app.data_import``) ومكتبات التطوير؛
* ولا يضمّ أيّ ملف اتصال ولا كلمة مرور ولا بيانات.
"""

from pathlib import Path

ROOT = Path(SPECPATH).parent          # جذر المشروع (SPECPATH = مجلّد هذا الملف)

datas = [
    (str(ROOT / "app" / "assets"), "app/assets"),
    (str(ROOT / "app" / "database" / "migrations"), "app/database/migrations"),
]

excludes = [
    "lxml", "tzdata", "tkinter", "matplotlib", "numpy", "PIL", "pytest", "IPython", "unittest",
    "psycopg2", "pyodbc", "pandas", "scipy",
    "qfluentwidgets", "qframelesswindow", "win32com", "pythoncom",
    "app.data_import",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtBluetooth",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtNetworkAuth",
]

a = Analysis(
    [str(ROOT / "app" / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=["psycopg_binary", "psycopg.types", "openpyxl.cell._writer"],
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AH-CODE-HR",
    debug=False,
    strip=False,
    upx=False,
    console=False,                                   # دون شاشة أوامر
    icon=str(ROOT / "app" / "assets" / "app_icon.ico"),
    version=str(ROOT / "installer" / "version_info.txt"),
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False,
    name="AH-CODE-HR",
)
