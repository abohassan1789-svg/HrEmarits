"""قالبا طباعة «بيانات سيارة» و«كشف السيارات والوثائق» بـHTML بقالب الطباعة المعتمد (``invoice_print``: ترويسة كحلية
بشريط مرجاني وشعار المنشأة، وخانات بحافّة مرجانية، وتذييل «طُبع بواسطة …») — القرار 29.

شاشة الأكسس ``FCar`` ليس فيها طباعة (وتقارير الإشعارات الخمسة تُبنى في مرحلة التقارير)، فهذان زرّان زائدان بموافقة
المستخدم:

```
 ┌ [شعار المنشأة] بيانات سيارة · تويوتا — باص هايس — A-H CODE ························ [ رقم N ] ┐
 ■ بيانات السيارة: اسم السيارة · نوع المركبة · رقم اللوحة · الإمارة / الفئة · سنة الصنع · اسم السائق · شركة التأمين
 ■ الوثائق والتصاريح (المتبقّي حتى اليوم): الوثيقة · تاريخ البداية · تاريخ النهاية · الأيام المتبقّية · الحالة
```

«كشف السيارات والوثائق»: ملخّص (عدد السيارات · وثائق منتهية · تنتهي خلال 60 يومًا) ثم جدول: م · السيارة · اللوحة ·
والوثائق الخمس (تاريخ النهاية والأيام المتبقّية بلون الحالة: أخضر سارية · برتقالي قريبة · أحمر منتهية).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.services.employee_service import EXPIRED, NONE, OK, SOON
from app.services.vehicle_service import DOCS, WARN_DAYS, vehicle_documents, vehicle_title
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri

EXTRA_CSS = """
.hd img.co { width: auto; height: 74px; padding: 4px 8px; }
h3 { color: #0B1F3A; font-size: 14px; margin: 12px 0 6px; border-right: 4px solid #FF6B57; padding-right: 8px; }
td.mn { text-align: center; direction: ltr; white-space: nowrap; }
td.st-ok, td.st-none { color: #087443; } td.st-soon { color: #B45309; background: #FFF7ED !important; }
td.st-expired { color: #B91C1C; background: #FEF2F2 !important; }
.inf.c3 { grid-template-columns: repeat(3, 1fr); }
table.lst td, table.lst th { font-size: 10px; padding: 5px 3px; }
table.lst td.d { text-align: center; line-height: 1.5; }
table.lst td.d b { display: block; direction: ltr; font-size: 11px; }
table.lst small { display: block; color: #64748B; font-size: 9px; }
.empty { text-align: center; color: #64748B; padding: 14px; border: 1px dashed #CBD5E1; border-radius: 8px; }
"""


@dataclass
class VehiclePrint:
    """بيانات سيارة واحدة."""

    vehicle: dict[str, Any]
    today: dt.date
    show_basics: bool = True
    show_docs: bool = True
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND


@dataclass
class VehiclesListPrint:
    """كشف السيارات والوثائق."""

    vehicles: list[dict[str, Any]]
    today: dt.date
    subtitle: str = ""
    show_driver: bool = True
    show_summary: bool = True
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND
    counts: dict[str, int] = field(default_factory=dict)


def fmt_date(day: dt.date | None) -> str:
    return day.strftime("%d/%m/%Y") if day else ""


def _page(title: str, subtitle: str, badge: str, inner: str, footer_title: str, printed_by: str,
          printed_at: dt.datetime | None, brand: str) -> str:
    when = printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {printed_by} — {stamp(when)}  |  {brand} — {footer_title}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    no = f"<div class=no>{esc(badge)}</div>" if badge else ""
    head = f"<div class=hd>{img}<div><h1>{esc(title)}</h1><small>{esc(subtitle)}</small></div><div class=sp></div>{no}</div>"
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(footer_title)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{inner}</div></body></html>")


def _symbol(kind: str) -> str:
    return {OK: "✔ ", SOON: "⏳ ", EXPIRED: "✖ "}.get(kind, "")


def build_vehicle_html(doc: VehiclePrint) -> str:
    v = doc.vehicle
    parts = []
    if doc.show_basics:
        items = [("اسم السيارة", v.get("vehicle_name")), ("نوع المركبة", v.get("vehicle_type")),
                 ("رقم اللوحة", v.get("plate_no")), ("الإمارة", v.get("emirate")), ("الفئة", v.get("category")),
                 ("سنة الصنع", v.get("model_year")), ("اسم السائق", v.get("driver_name")),
                 ("شركة التأمين", v.get("insurance_company"))]
        cards = "".join(f"<div><span>{esc(k)}</span>{esc(val or '')}</div>" for k, val in items)
        parts.append(f"<h3>بيانات السيارة</h3><div class=inf>{cards}</div>")
    if doc.show_docs:
        rows = ""
        for r in vehicle_documents(v, doc.today):
            left = "—" if r["left"] is None else str(r["left"])
            rows += (f"<tr><td>{esc(r['label'])}</td><td class=c>{fmt_date(r['start']) or '—'}</td>"
                     f"<td class=c>{fmt_date(r['end']) or '—'}</td><td class='mn st-{r['kind']}'>{left}</td>"
                     f"<td class='c st-{r['kind']}'>{esc(_symbol(r['kind']) + r['text'])}</td></tr>")
        parts.append(f"<h3>الوثائق والتصاريح (المتبقّي حتى {fmt_date(doc.today)})</h3><table><thead><tr>"
                     "<th>الوثيقة / التصريح</th><th>تاريخ البداية</th><th>تاريخ النهاية</th><th>الأيام المتبقّية</th>"
                     f"<th>الحالة</th></tr></thead><tbody>{rows}</tbody></table>")
    title = vehicle_title(v)
    return _page("بيانات سيارة", f"{title} — {doc.brand}", f"رقم {v.get('entry_no') or ''}", "".join(parts),
                 f"بيانات سيارة {title} ({v.get('plate_no') or ''})", doc.printed_by, doc.printed_at, doc.brand)


def build_vehicles_list_html(doc: VehiclesListPrint) -> str:
    heads = "".join(f"<th>{esc(d.short)}</th>" for d in DOCS)
    body = ""
    expired = soon = 0
    for n, v in enumerate(doc.vehicles, 1):
        tds = ""
        for r in vehicle_documents(v, doc.today):
            if r["kind"] == EXPIRED:
                expired += 1
            elif r["kind"] == SOON:
                soon += 1
            if r["end"] is None:
                tds += "<td class='d st-none'>—</td>"
            else:
                tds += f"<td class='d st-{r['kind']}'>{fmt_date(r['end'])}<b>{r['left']}</b></td>"
        driver = f"<small>{esc(v.get('driver_name') or '')}</small>" if doc.show_driver and v.get("driver_name") else ""
        body += (f"<tr><td class=c>{n}</td><td>{esc(vehicle_title(v))}{driver}</td>"
                 f"<td class=c>{esc(v.get('plate_no') or '')}</td>{tds}</tr>")
    summary = ""
    if doc.show_summary:
        summary = (f"<div class='inf c3'><div><span>عدد السيارات</span>{len(doc.vehicles)}</div>"
                   f"<div><span>وثائق منتهية</span>{expired}</div>"
                   f"<div><span>وثائق تنتهي خلال {WARN_DAYS} يومًا</span>{soon}</div></div>")
    if doc.vehicles:
        table = (f"<h3>تاريخ النهاية والأيام المتبقّية لكلّ وثيقة (حتى {fmt_date(doc.today)})</h3>"
                 "<table class=lst><thead><tr class=gap><th colspan=8></th></tr><tr><th>م</th><th>السيارة</th>"
                 f"<th>اللوحة</th>{heads}</tr></thead><tbody>{body}</tbody></table>")
    else:
        table = "<div class=empty>لا توجد سيارات بهذا الفلتر.</div>"
    sub = " — ".join(p for p in (f"حتى {fmt_date(doc.today)}", doc.subtitle, doc.brand) if p)
    return _page("كشف السيارات والوثائق", sub, "", summary + table, "كشف السيارات والوثائق", doc.printed_by,
                 doc.printed_at, doc.brand)


__all__ = ["VehiclePrint", "VehiclesListPrint", "build_vehicle_html", "build_vehicles_list_html"]
