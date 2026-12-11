"""قالب الطباعة بـHTML من أحمد نور — التصميم المعتمد هناك «كحلي ومرجاني» (منقول كما هو؛ تستعمله طباعة «ملف الموظفين»).

قالب **واحد مشترك** لكلّ ما شكله رأس + بنود: فاتورة الشراء الآن، وفاتورة المقاول وحركة حساب العامل لاحقًا؛
يتغيّر **المحتوى فقط** (العنوان وخانات الرأس وأعمدة البنود)، لا التصميم ولا هذا الملفّ.

```
 ┌ ترويسة كحلية: [شعار] العنوان · التاريخ — A-H CODE ···················· [ رقم N ] ┐
 └ شريط مرجاني ──────────────────────────────────────────────────────────────────┘
   ┌ خانة ┐ ┌ خانة ┐ ┌ خانة ┐ ┌ خانة ┐      (حافّة علوية مرجانية، أربع في كلّ صفّ)
   جدول البنود: رأس كحلي (يتكرّر في كلّ صفحة) وصفوف مخطّطة
   [ إجمالى الفاتورة 25,450.00 ]   المبلغ بالحروف …      ملاحظات …
                 طُبع بواسطة … | A-H CODE — فاتورة شراء رقم N | صفحة x من y
```

* يُحوَّل إلى PDF بـ``html_print.html_to_pdf``؛ والصفحات المتعدّدة: رأس الجدول يتكرّر (صفّ فاصل شفّاف يعطي الهامش
  العلوي في الصفحات التالية)، والصفّ لا ينقسم، والإجمالي لا يُترك وحده في صفحة.
* الشعار مدمج في الصفحة (``data:``) فتبقى الصفحة وحدةً واحدة.
"""

from __future__ import annotations

import base64
import datetime as dt
import html
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Sequence

from app.config.paths import resource_root

BRAND = "A-H CODE"
NAVY, CORAL = "#0B1F3A", "#FF6B57"
EMPTY = "—"
KINDS = ("text", "center")            # text: محاذاة لليمين (rtl) · center: أرقام وعلامات قصيرة


@dataclass(frozen=True)
class PrintCol:
    """عمود بنود: مفتاحه في السطر، وعنوانه، وهل هو نصّ (يمين) أم رقم (وسط)."""

    key: str
    title: str
    kind: str = "text"


@dataclass
class InvoicePrint:
    """ما يحتاجه القالب: الترويسة، وخانات الرأس، وأعمدة البنود وسطورها (نصوص جاهزة)، والإجمالي، وسطر التذييل."""

    title: str                                           # «فاتورة شراء»
    footer_title: str                                    # «فاتورة شراء رقم 36» (في تذييل كلّ صفحة)
    number: str | None = None                            # شارة الرقم (تُحذف إن لم تُحدَّد)
    date: str | None = None                              # تاريخ الفاتورة (تحت العنوان)
    cards: list[tuple[str, str]] = field(default_factory=list)       # (التسمية، القيمة)
    columns: list[PrintCol] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)         # مفتاح العمود ← النصّ
    total_label: str = "إجمالى الفاتورة"
    total: str = ""
    words: str | None = None                             # «المبلغ بالحروف»
    notes: str | None = None                             # «ملاحظات الفاتورة»
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def cell_text(value: Any) -> str:
    text = "" if value is None else str(value).strip()
    return text if text else EMPTY


@lru_cache(maxsize=1)
def logo_uri() -> str:
    """شعار البرنامج مدمجًا في الصفحة."""
    path = resource_root() / "app" / "assets" / "app_icon.svg"
    try:
        data = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return f"data:image/svg+xml;base64,{data}"


def stamp(when: dt.datetime) -> str:
    """«03/12/2026 11:30 ص»."""
    hour = when.hour % 12 or 12
    return f"{when:%d/%m/%Y} {hour:02d}:{when:%M} {'ص' if when.hour < 12 else 'م'}"


def _css_string(text: str) -> str:
    """نصّ بين علامتَي اقتباس في CSS (``content``)."""
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


CSS = f"""
@page {{ size: A4; margin: 0 0 14mm 0;
  @bottom-center {{ content: "{{FOOTER}}" counter(page) " من " counter(pages); font: 700 9px 'Segoe UI', Tahoma, sans-serif; color: #94A3B8; }} }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; }}
body {{ font-family: 'Segoe UI', Tahoma, sans-serif; font-weight: 700; color: #111827; font-size: 12px;
  -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.hd {{ background: {NAVY}; color: #fff; padding: 8mm 10mm; display: flex; align-items: center; gap: 14px;
  border-bottom: 8px solid {CORAL}; }}
.hd img {{ width: 50px; height: 50px; background: #fff; border-radius: 10px; padding: 4px; }}
.hd h1 {{ margin: 0; font-size: 30px; font-weight: 900; }}
.hd small {{ color: #FFB4A8; font-size: 12px; }}
.hd .sp {{ flex: 1; }}
.no {{ background: {CORAL}; color: #fff; border-radius: 10px; padding: 8px 18px; font-size: 20px; font-weight: 900; }}
.wrap {{ padding: 7mm 10mm 0; }}
.inf {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }}
.inf div {{ border: 1px solid #D6DEE8; border-top: 3px solid {CORAL}; border-radius: 8px; padding: 7px 12px;
  break-inside: avoid; overflow-wrap: anywhere; }}
.inf span {{ display: block; font-size: 10px; color: #64748B; }}
table {{ border-collapse: collapse; width: 100%; }}
thead {{ display: table-header-group; }}
tr {{ break-inside: avoid; }}
th {{ background: {NAVY}; color: #fff; padding: 7px 4px; font-size: 11px; }}
thead tr.gap th {{ background: none; border: 0; padding: 0; height: 7mm; }}
td {{ padding: 6px 6px; border-bottom: 1px solid #E2E8F0; }}
tbody tr:nth-child(even) td {{ background: #F8FAFC; }}
.c {{ text-align: center; white-space: nowrap; }}
.end {{ margin-top: 14px; break-before: avoid; break-inside: avoid; }}
.endrow {{ display: flex; gap: 12px; align-items: stretch; }}
.tot {{ background: {CORAL}; color: #fff; border-radius: 10px; padding: 11px 28px; font-size: 20px; font-weight: 900;
  white-space: nowrap; align-self: flex-start; }}
.note {{ flex: 1; border: 1px solid #D6DEE8; border-right: 4px solid {CORAL}; border-radius: 8px; padding: 7px 12px;
  overflow-wrap: anywhere; }}
.note span {{ display: block; font-size: 10px; color: #64748B; }}
.note + .note {{ margin-top: 8px; }}
.notes {{ flex: 1; display: flex; flex-direction: column; gap: 8px; }}
"""


def build_invoice_html(doc: InvoicePrint) -> str:
    """صفحة HTML كاملة للفاتورة (تُحوَّل إلى PDF)."""
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {doc.footer_title}  |  صفحة "
    subtitle = " — ".join(part for part in (esc(doc.date) if doc.date else "", esc(doc.brand)) if part)
    logo = logo_uri()
    img = f"<img src='{logo}' alt=''>" if logo else ""
    badge = f"<div class=no>رقم {esc(doc.number)}</div>" if doc.number else ""
    head = (f"<div class=hd>{img}<div><h1>{esc(doc.title)}</h1><small>{subtitle}</small></div>"
            f"<div class=sp></div>{badge}</div>")
    cards = "".join(f"<div><span>{esc(label)}</span>{esc(cell_text(value))}</div>" for label, value in doc.cards)
    count = len(doc.cards)
    columns_n = count if 1 <= count <= 5 else (3 if count == 6 else 4)       # صفّ واحد حتى خمس خانات
    cards_html = (f"<div class=inf style='grid-template-columns:repeat({columns_n},1fr)'>{cards}</div>"
                  if cards else "")

    cols = doc.columns
    heads = "".join(f"<th>{esc(c.title)}</th>" for c in cols)
    body = []
    for row in doc.rows:
        tds = "".join(f"<td{' class=c' if c.kind == 'center' else ''}>{esc(cell_text(row.get(c.key)))}</td>" for c in cols)
        body.append(f"<tr>{tds}</tr>")
    table = (f"<table><thead><tr class=gap><th colspan={max(len(cols), 1)}></th></tr><tr>{heads}</tr></thead>"
             f"<tbody>{''.join(body)}</tbody></table>")

    notes = []
    if doc.words:
        notes.append(f"<div class=note><span>المبلغ بالحروف</span>{esc(doc.words)}</div>")
    if doc.notes:
        notes.append(f"<div class=note><span>ملاحظات الفاتورة</span>{esc(doc.notes)}</div>")
    notes_html = f"<div class=notes>{''.join(notes)}</div>" if notes else ""
    end = (f"<div class=end><div class=endrow><div class=tot>{esc(doc.total_label)} &nbsp; {esc(doc.total)}</div>"
           f"{notes_html}</div></div>")
    css = CSS.replace("{FOOTER}", _css_string(footer))
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(doc.footer_title)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{cards_html}{table}{end}</div></body></html>")


def rows_from(lines: Sequence[dict[str, Any]], columns: Sequence[PrintCol], formatters: dict[str, Any]) -> list[dict[str, str]]:
    """سطور الجدول: لكلّ عمود تنسيقه في ``formatters`` (دالّة تأخذ السطر) وإلا نصّ القيمة."""
    out = []
    for index, line in enumerate(lines, 1):
        row = {}
        for column in columns:
            fmt = formatters.get(column.key)
            row[column.key] = fmt(line, index) if fmt else ("" if line.get(column.key) is None else str(line.get(column.key)))
        out.append(row)
    return out


__all__ = ["BRAND", "InvoicePrint", "PrintCol", "build_invoice_html", "cell_text", "esc", "rows_from", "stamp"]
