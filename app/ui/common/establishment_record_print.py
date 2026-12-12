"""قالب طباعة «كشف سجلات المنشأة» بـHTML بقالب الطباعة المعتمد (``invoice_print``: ترويسة كحلية بشريط مرجاني
وشعار المنشأة وتذييل «طُبع بواسطة …») — القرار 30.

شاشة الأكسس ``Fseglat2`` ليس فيها طباعة (وتقرير ``REPALLNAF`` يُبنى في مرحلة التقارير)، فهذا زرّ زائد بموافقة المستخدم:
ملخّص (عدد السجلات · منتهية · تنتهي خلال 60 يومًا) ثم جدول: م · اسم السجلّ · البداية · النهاية · الأيام المتبقّية · الحالة
(بلون الحالة: أخضر سارية · برتقالي قريبة · أحمر منتهية)، مرتّبًا بالأقرب انتهاءً.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.services.employee_service import EXPIRED, OK, SOON
from app.services.establishment_record_service import WARN_DAYS, record_status
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri

EXTRA_CSS = """
.hd img.co { width: auto; height: 74px; padding: 4px 8px; }
h3 { color: #0B1F3A; font-size: 14px; margin: 12px 0 6px; border-right: 4px solid #FF6B57; padding-right: 8px; }
td.mn { text-align: center; direction: ltr; white-space: nowrap; }
td.st-ok, td.st-none { color: #087443; } td.st-soon { color: #B45309; background: #FFF7ED !important; }
td.st-expired { color: #B91C1C; background: #FEF2F2 !important; }
.inf.c3 { grid-template-columns: repeat(3, 1fr); }
.empty { text-align: center; color: #64748B; padding: 14px; border: 1px dashed #CBD5E1; border-radius: 8px; }
"""


@dataclass
class RecordsListPrint:
    """كشف سجلات المنشأة."""

    records: list[dict[str, Any]]
    today: dt.date
    subtitle: str = ""
    show_summary: bool = True
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND


def fmt_date(day: dt.date | None) -> str:
    return day.strftime("%d/%m/%Y") if day else ""


def _symbol(kind: str) -> str:
    return {OK: "✔ ", SOON: "⏳ ", EXPIRED: "✖ "}.get(kind, "")


def build_records_list_html(doc: RecordsListPrint) -> str:
    body = ""
    expired = soon = 0
    for n, r in enumerate(doc.records, 1):
        kind, text, left = record_status(r, doc.today)
        expired += kind == EXPIRED
        soon += kind == SOON
        body += (f"<tr><td class=c>{n}</td><td>{esc(r.get('name') or '')}</td><td class=c>{fmt_date(r.get('start_date')) or '—'}</td>"
                 f"<td class=c>{fmt_date(r.get('end_date')) or '—'}</td>"
                 f"<td class='mn st-{kind}'>{'—' if left is None else left}</td>"
                 f"<td class='c st-{kind}'>{esc(_symbol(kind) + text)}</td></tr>")
    summary = ""
    if doc.show_summary:
        summary = (f"<div class='inf c3'><div><span>عدد السجلات</span>{len(doc.records)}</div>"
                   f"<div><span>منتهية</span>{expired}</div>"
                   f"<div><span>تنتهي خلال {WARN_DAYS} يومًا</span>{soon}</div></div>")
    if doc.records:
        table = ("<h3>سجلات المنشأة (مرتّبة بالأقرب انتهاءً)</h3><table><thead><tr><th>م</th><th>اسم السجلّ</th>"
                 "<th>تاريخ البداية</th><th>تاريخ النهاية</th><th>الأيام المتبقّية</th><th>الحالة</th></tr></thead>"
                 f"<tbody>{body}</tbody></table>")
    else:
        table = "<div class=empty>لا توجد سجلات بهذا الفلتر.</div>"
    sub = " — ".join(p for p in (f"حتى {fmt_date(doc.today)}", doc.subtitle, doc.brand) if p)
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — كشف سجلات المنشأة  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head = f"<div class=hd>{img}<div><h1>كشف سجلات المنشأة</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>كشف سجلات المنشأة</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{summary}{table}</div></body></html>")


__all__ = ["RecordsListPrint", "build_records_list_html"]
