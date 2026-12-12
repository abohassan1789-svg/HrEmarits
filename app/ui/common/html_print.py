"""محرّك طباعة الشاشات بـHTML (المرحلة 9-ب — قرار المستخدم 2026-12-03: المخرَج HTML).

الفكرة: كلّ طباعة تُولِّد **صفحة HTML** من قالبها (مثل ``invoice_print.py``)، ثم يحوِّلها هذا المحرّك إلى **PDF**
بمحرّك Chromium المدمج في PySide6 (``QWebEnginePage.printToPdf``) فيحافظ على الـCSS الحديث (تدرّج وشبكة واتجاه rtl
وخطّ عريض)، وبعدها:

* «معاينة»: يُفتح الـPDF مباشرةً في قارئ PDF (كمعاينة التقارير).
* «حفظ PDF»: نافذة «حفظ باسم» ثم يُفتح الملفّ.
* «طباعة»: نافذة اختيار الطابعة ثم تُرسَل صفحات الـPDF إلى الطابعة.

والجدول الطويل يمتدّ على صفحات: رأس الجدول يتكرّر (``thead``)، والبند لا ينقسم بين صفحتين، وتذييل كلّ صفحة
يحمل «صفحة x من y» (صندوق هامش ``@page``). وهامش الصفحة العلوي والجانبي صفر (وتُضبط المسافات داخل القالب)
لأنّ ترويسة القالب تمتدّ لحافّة الورقة؛ وهامشها السفلي لتذييل الصفحات فقط.
"""

from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path

from PySide6.QtCore import QEventLoop, QMarginsF, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QPageLayout, QPageSize

from app.ui.common.report_print import open_file, preview_dir

TIMEOUT_MS = 60_000                      # أقصى انتظار لتحميل الصفحة أو لكتابة الـPDF
FOOTER_MM = 14.0                         # ارتفاع هامش تذييل الصفحات (مم)
PRINT_DPI = 300                          # دقّة رسم الصفحة على الطابعة

_profile = None
_page = None


def _orientation(landscape: bool) -> QPageLayout.Orientation:
    return QPageLayout.Landscape if landscape else QPageLayout.Portrait


def page_layout(landscape: bool = False) -> QPageLayout:
    """A4 طولي (أو بالعرض ``landscape`` — للتقارير ذات الأعمدة الكثيرة كتقرير الأجازات) بلا هوامش عدا تذييل الصفحات."""
    return QPageLayout(QPageSize(QPageSize.A4), _orientation(landscape), QMarginsF(0, 0, 0, FOOTER_MM),
                       QPageLayout.Millimeter)


def _engine():
    """صفحة Chromium واحدة تُعاد استعمالها (إنشاؤها أوّل مرّة يستغرق نصف ثانية تقريبًا)، بملفّ تعريف مؤقّت دون تخزين."""
    global _profile, _page
    if _page is None:
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile

        _profile = QWebEngineProfile(None)               # off-the-record: لا كوكيز ولا ذاكرة مؤقّتة على القرص
        _page = QWebEnginePage(_profile)
        app = QGuiApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(_shutdown)
    return _page


def warm_up() -> None:
    """يهيّئ المحرّك في الخلفية (دون انتظار) أثناء اختيار المستخدم في نافذة الطباعة، فلا تتأخّر أوّل معاينة
    (التهيئة الباردة نحو 4 ثوانٍ، وبعدها أقلّ من نصف ثانية)."""
    try:
        _engine().load(QUrl("about:blank"))
    except Exception:  # noqa: BLE001 - التهيئة المسبقة تحسين فقط
        pass


def _shutdown() -> None:
    """إغلاق المحرّك قبل خروج البرنامج (الصفحة قبل ملفّ التعريف)."""
    global _profile, _page
    if _page is not None:
        _page.deleteLater()
    _page = _profile = None


def _wait(signal, start, *, ok_index: int | None = None) -> bool:
    """يشغّل ``start()`` وينتظر ``signal`` (بحلقة أحداث محلّية) حتى مهلة التوقيت؛ ويرجع قيمة الإشارة المنطقية."""
    loop = QEventLoop()
    result: dict[str, bool] = {"ok": False}

    def done(*args) -> None:  # noqa: ANN002
        result["ok"] = bool(args[ok_index]) if ok_index is not None else True
        loop.quit()

    signal.connect(done)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(TIMEOUT_MS)
    try:
        start()
        loop.exec()
    finally:
        timer.stop()
        signal.disconnect(done)
    return result["ok"]


def html_to_pdf(page_html: str, path: Path, landscape: bool = False) -> int:
    """يكتب ``page_html`` ملفّ PDF في ``path`` ويرجع عدد الصفحات."""
    page = _engine()
    source = preview_dir() / f"print_{uuid.uuid4().hex}.html"
    source.write_text(page_html, encoding="utf-8")
    try:
        if not _wait(page.loadFinished, lambda: page.load(QUrl.fromLocalFile(str(source))), ok_index=0):
            raise RuntimeError("تعذّر تجهيز صفحة الطباعة.")
        path.parent.mkdir(parents=True, exist_ok=True)
        if not _wait(page.pdfPrintingFinished, lambda: page.printToPdf(str(path), page_layout(landscape)), ok_index=1):
            raise RuntimeError("تعذّرت كتابة ملفّ PDF.")
    finally:
        try:
            source.unlink()
        except OSError:
            pass
    return pdf_pages(path)


def pdf_pages(path: Path) -> int:
    from PySide6.QtPdf import QPdfDocument

    document = QPdfDocument()
    document.load(str(path))
    count = document.pageCount()
    document.close()
    return count


def safe_name(text: str) -> str:
    return "".join(ch if ch not in '\\/:*?"<>|' else "_" for ch in text).strip() or "طباعة"


def _clean_old(folder: Path) -> None:
    cutoff = dt.datetime.now().timestamp() - 86400
    for old in list(folder.glob("*.pdf")) + list(folder.glob("print_*.html")):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass


class _Busy:
    """مؤشّر الانتظار أثناء التحويل."""

    def __enter__(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.setOverrideCursor(Qt.WaitCursor)

    def __exit__(self, *exc) -> None:  # noqa: ANN002
        from PySide6.QtWidgets import QApplication

        QApplication.restoreOverrideCursor()


def preview_pdf(title: str, page_html: str, landscape: bool = False) -> Path:
    """«معاينة»: يكتب الـPDF مؤقّتًا ويفتحه مباشرةً في قارئ PDF (وتُحذف ملفّات المعاينة الأقدم من يوم)."""
    folder = preview_dir()
    _clean_old(folder)
    path = folder / f"{safe_name(title)}_{dt.datetime.now():%Y%m%d_%H%M%S}.pdf"
    with _Busy():
        html_to_pdf(page_html, path, landscape)
    open_file(path)
    return path


def save_pdf_dialog(parent, title: str, page_html: str, default_name: str | None = None,  # noqa: ANN001
                    landscape: bool = False) -> Path | None:
    """«حفظ PDF»: نافذة «حفظ باسم» (يختار المستخدم أين يحفظ)، وبعد الحفظ يُفتح الملفّ."""
    from PySide6.QtWidgets import QFileDialog

    suggestion = default_name or f"{safe_name(title)}_{dt.datetime.now():%Y%m%d}.pdf"
    chosen, _ = QFileDialog.getSaveFileName(parent, "حفظ PDF", suggestion, "PDF (*.pdf)")
    if not chosen:
        return None
    path = Path(chosen)
    if path.suffix.lower() != ".pdf":
        path = path.with_suffix(".pdf")
    with _Busy():
        html_to_pdf(page_html, path, landscape)
    open_file(path)
    return path


def paint_pdf_on_printer(printer, path: Path, landscape: bool = False) -> int:  # noqa: ANN001
    """يرسم صفحات الـPDF على ``printer`` (طابعة أو ملفّ PDF) صفحةً صفحة بدقّة ``PRINT_DPI``؛ ويرجع عدد الصفحات."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter
    from PySide6.QtPdf import QPdfDocument

    printer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), _orientation(landscape), QMarginsF(0, 0, 0, 0),
                                      QPageLayout.Millimeter))
    document = QPdfDocument()
    document.load(str(path))
    pages = document.pageCount()
    painter = QPainter()
    if not painter.begin(printer):
        document.close()
        raise RuntimeError("تعذّر بدء الطباعة على الطابعة المختارة.")
    try:
        target = QRectF(printer.pageRect(printer.Unit.DevicePixel))
        for index in range(pages):
            size = document.pagePointSize(index)
            image = document.render(index, (size * (PRINT_DPI / 72.0)).toSize())
            if index:
                printer.newPage()
            painter.drawImage(target, image)
    finally:
        painter.end()
        document.close()
    return pages


def print_dialog(parent, title: str, page_html: str, landscape: bool = False) -> bool:  # noqa: ANN001
    """«طباعة»: نافذة اختيار الطابعة ثم الطباعة (عبر ملفّ PDF مؤقّت)."""
    from PySide6.QtPrintSupport import QPrintDialog, QPrinter

    printer = QPrinter(QPrinter.HighResolution)
    printer.setPageSize(QPageSize(QPageSize.A4))
    printer.setPageOrientation(_orientation(landscape))
    dialog = QPrintDialog(printer, parent)
    dialog.setWindowTitle(f"طباعة — {title}")
    if dialog.exec() != QPrintDialog.Accepted:
        return False
    folder = preview_dir()
    path = folder / f"{safe_name(title)}_{uuid.uuid4().hex[:8]}.pdf"
    with _Busy():
        html_to_pdf(page_html, path, landscape)
        paint_pdf_on_printer(printer, path, landscape)
    return True


__all__ = ["FOOTER_MM", "html_to_pdf", "page_layout", "paint_pdf_on_printer", "pdf_pages", "preview_pdf", "print_dialog",
           "safe_name", "save_pdf_dialog", "warm_up"]
