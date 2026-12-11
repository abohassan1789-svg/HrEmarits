"""يولّد أيقونة البرنامج ``app/assets/app_icon.ico`` من ``app/assets/app_icon.svg`` (الأيقونة 9 — اختيار المستخدم 2026-12-02).

* كلّ حجم يُرسَم من الـ SVG مباشرةً بمتصفّح Edge دون واجهة (فيبقى حادًّا حتى 16 بكسل)، بخلفية شفّافة.
* ملف ICO بصيغة PNG داخلية (ويندوز Vista فما بعد): 16 · 20 · 24 · 32 · 40 · 48 · 64 · 96 · 128 · 256.
* ويُحفظ أيضًا ``app/assets/app_icon.png`` (256) للاستعمال في ملف التثبيت إن لزم.

التشغيل: ``python tools/make_app_icon.py``
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "app" / "assets" / "app_icon.svg"
ICO = ROOT / "app" / "assets" / "app_icon.ico"
PNG = ROOT / "app" / "assets" / "app_icon.png"
# نسخة باسم آخر لاختصار سطح المكتب على جهاز التطوير: ويندوز يحفظ الأيقونة بمسار ملفها، فالمسار الجديد يُظهر
# الأيقونة الجديدة دون الحاجة لمسح ذاكرة الأيقونات (2026-12-02). وملف التثبيت يستعمل app_icon.ico.
DESKTOP_ICO = ROOT / "app" / "assets" / "app_icon_desktop.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
EDGES = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")


def render_sheet(svg: str, work: Path) -> Path:
    """صفحة فيها كلّ الأحجام صفًّا واحدًا (كلّ حجم في خانة 256 + 8) ← لقطة شفّافة واحدة."""
    cells = ""
    for i, s in enumerate(SIZES):
        sized = svg.replace("<svg ", '<svg width="%d" height="%d" ' % (s, s), 1)
        cells += f'<div style="position:absolute;left:{i * 264}px;top:0;width:{s}px;height:{s}px">{sized}</div>'
    page = work / "icon_sheet.html"
    page.write_text('<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:transparent}'
                    f'svg{{display:block}}</style></head><body>{cells}</body></html>', encoding="utf-8")
    out = work / "icon_sheet.png"
    edge = next(p for p in EDGES if Path(p).exists())
    subprocess.Popen([edge, "--headless=new", "--disable-gpu", "--no-first-run",
                      f"--user-data-dir={work / ('edge_' + uuid.uuid4().hex[:8])}", "--hide-scrollbars",
                      f"--window-size={264 * len(SIZES)},256", "--force-device-scale-factor=1",
                      "--default-background-color=00000000", f"--screenshot={out}", page.as_uri()],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(240):
        if out.exists() and out.stat().st_size > 0:
            time.sleep(1)
            return out
        time.sleep(0.5)
    raise RuntimeError("تعذّر رسم الأيقونة بمتصفّح Edge")


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    svg = SVG.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        sheet = QImage(str(render_sheet(svg, Path(tmp))))
        app.processEvents()
        images: list[bytes] = []
        for i, size in enumerate(SIZES):
            image = sheet.copy(i * 264, 0, size, size)
            buffer = QBuffer()
            buffer.open(QIODevice.WriteOnly)
            image.save(buffer, "PNG")
            images.append(bytes(buffer.data()))
            if size == 256:
                image.save(str(PNG), "PNG")
    # ICO: ترويسة + مدخل لكلّ حجم + بيانات PNG
    header = struct.pack("<HHH", 0, 1, len(SIZES))
    offset = 6 + 16 * len(SIZES)
    entries, blobs = b"", b""
    for size, data in zip(SIZES, images):
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    ICO.write_bytes(header + entries + blobs)
    DESKTOP_ICO.write_bytes(header + entries + blobs)
    print(f"written: {ICO} ({len(SIZES)} أحجام) و {PNG} و {DESKTOP_ICO}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
