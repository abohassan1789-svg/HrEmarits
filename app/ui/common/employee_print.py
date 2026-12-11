"""قالب طباعة «بيانات الموظف» بـHTML — بأسلوب طباعة أحمد نور (``invoice_print``: ترويسة كحلية بشريط مرجاني،
وخانات بحافّة مرجانية، وجدول برأس كحلي، وتذييل «طُبع بواسطة … | صفحة x من y»).

```
 ┌ ترويسة كحلية: [شعار] بيانات الموظف · اسم الموظف — A-H CODE ··················· [ كود N ] ┐
 └ شريط مرجاني ─────────────────────────────────────────────────────────────────────────┘
   ┌ الصورة ┐  ┌ خانة ┐ ┌ خانة ┐ ┌ خانة ┐ ┌ خانة ┐      بيانات الموظف
   └────────┘  ┌ خانة ┐ ┌ خانة ┐ …
   الراتب والبدلات:  ┌ خانة ┐ ┌ خانة ┐ …   [ إجمالي الراتب 3,500.00 ]
   الوثائق والعقد: جدول (الوثيقة · الرقم · البداية · النهاية · الحالة)
   ملاحظات …
```

يُحوَّل إلى PDF بـ``html_print.html_to_pdf``؛ والصورة مدمجة في الصفحة (``data:``).
"""

from __future__ import annotations

import base64
import datetime as dt
from dataclasses import dataclass, field

from app.ui.common.invoice_print import BRAND, CORAL, CSS, NAVY, _css_string, cell_text, esc, logo_uri, stamp

EXTRA_CSS = f"""
.top {{ display: flex; gap: 12px; align-items: stretch; }}
.ph {{ width: 34mm; min-height: 40mm; border: 1px solid #D6DEE8; border-top: 3px solid {CORAL}; border-radius: 8px;
  display: flex; align-items: center; justify-content: center; overflow: hidden; color: #94A3B8; font-size: 11px; }}
.ph img {{ width: 100%; height: 100%; object-fit: cover; }}
.top .inf {{ flex: 1; }}
h3 {{ color: {NAVY}; font-size: 14px; margin: 12px 0 6px; border-right: 4px solid {CORAL}; padding-right: 8px; }}
.badge {{ border-radius: 10px; padding: 2px 10px; font-size: 10px; white-space: nowrap; }}
.k-ok {{ background: #ECFDF3; color: #087443; }}
.k-soon {{ background: #FFF7ED; color: #9A3412; }}
.k-expired {{ background: #FEF2F2; color: #B91C1C; }}
.tot2 {{ display: inline-block; background: {CORAL}; color: #fff; border-radius: 10px; padding: 8px 22px;
  font-size: 16px; font-weight: 900; margin-top: 8px; }}
"""


@dataclass
class DocumentLine:
    title: str
    number: str
    start: str
    end: str
    status: str
    kind: str = "none"                 # ok · soon · expired · none


@dataclass
class EmployeePrint:
    """ما يحتاجه القالب (نصوص جاهزة)؛ والقوائم الفارغة لا تظهر أقسامها."""

    name: str
    code: str
    footer_title: str
    cards: list[tuple[str, str]] = field(default_factory=list)          # بيانات الموظف
    salary_cards: list[tuple[str, str]] = field(default_factory=list)   # الراتب والبدلات والحسابات
    total: str | None = None                                            # إجمالي الراتب (الشارة)
    documents: list[DocumentLine] = field(default_factory=list)
    notes: str | None = None
    photo: bytes | None = None
    photo_mime: str | None = None
    show_photo: bool = True
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    title: str = "بيانات الموظف"
    brand: str = BRAND


def _cards(items: list[tuple[str, str]], per_row: int = 4) -> str:
    cells = "".join(f"<div><span>{esc(label)}</span>{esc(cell_text(value))}</div>" for label, value in items)
    return f"<div class=inf style='grid-template-columns:repeat({per_row},1fr)'>{cells}</div>" if items else ""


def build_employee_html(doc: EmployeePrint) -> str:
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {doc.footer_title}  |  صفحة "
    logo = logo_uri()
    img = f"<img src='{logo}' alt=''>" if logo else ""
    head = (f"<div class=hd>{img}<div><h1>{esc(doc.title)}</h1><small>{esc(doc.name)} — {esc(doc.brand)}</small>"
            f"</div><div class=sp></div><div class=no>كود {esc(doc.code)}</div></div>")
    parts: list[str] = []
    photo = ""
    if doc.show_photo:
        if doc.photo:
            data = base64.b64encode(doc.photo).decode("ascii")
            photo = f"<div class=ph><img src='data:{esc(doc.photo_mime or 'image/png')};base64,{data}' alt=''></div>"
        else:
            photo = "<div class=ph>لا توجد صورة</div>"
    if photo or doc.cards:
        parts.append(f"<div class=top>{photo}{_cards(doc.cards, 3 if photo else 4)}</div>")
    if doc.salary_cards or doc.total:
        parts.append("<h3>الراتب والبدلات</h3>")
        parts.append(_cards(doc.salary_cards, 4))
        if doc.total:
            parts.append(f"<div class=tot2>إجمالي الراتب &nbsp; {esc(doc.total)}</div>")
    if doc.documents:
        rows = "".join(
            f"<tr><td>{esc(d.title)}</td><td class=c>{esc(cell_text(d.number))}</td><td class=c>{esc(cell_text(d.start))}"
            f"</td><td class=c>{esc(cell_text(d.end))}</td><td class=c><span class='badge k-{esc(d.kind)}'>"
            f"{esc(d.status)}</span></td></tr>" for d in doc.documents)
        parts.append("<h3>الوثائق والعقد</h3>"
                     "<table><thead><tr><th>الوثيقة</th><th>الرقم</th><th>البداية</th><th>النهاية</th><th>الحالة</th>"
                     f"</tr></thead><tbody>{rows}</tbody></table>")
    if doc.notes:
        parts.append(f"<div class=end><div class=note><span>ملاحظات</span>{esc(doc.notes)}</div></div>")
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(doc.footer_title)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{''.join(parts)}</div></body></html>")


__all__ = ["DocumentLine", "EmployeePrint", "build_employee_html"]
