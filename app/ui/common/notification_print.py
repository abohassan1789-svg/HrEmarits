"""قالب طباعة «تقارير الإشعارات» بـHTML بقالب الطباعة المعتمد (القالب «ب» بقرار المستخدم 2026-12-12): ترويسة كحلية بشريط
مرجاني وشعار «مطبخ أكل الدار الشعبي» وتذييل «طُبع بواسطة …» — القرار 32.

ملخّص (العدد · منتهية · تنتهي خلال 60 يومًا · بلا تاريخ) ثم جدول بأعمدة الطباعة التي اختارها المستخدم (``ColumnPrefs``)،
والمتبقّي والحالة بلون الحالة (أخضر سارية · برتقالي قريبة · أحمر منتهية)، والصفوف مرتّبة بالأقرب انتهاءً. المعاينة والطباعة وPDF من
المسار نفسه (``html_print``)، والورقة A4 طوليّة. «تاريخ اليوم» يُكتب مرّة واحدة في العنوان الفرعي (بدل تكراره في كلّ سطر كالأكسس).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Sequence

from app.services.employee_service import EXPIRED, NONE, OK, SOON
from app.services.notification_service import WARN_DAYS, NotifyDef
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri
from app.ui.common.report_columns import ReportColumn

EXTRA_CSS = """
.hd img.co { width: auto; height: 74px; padding: 4px 8px; }
h3 { color: #0B1F3A; font-size: 14px; margin: 12px 0 6px; border-right: 4px solid #FF6B57; padding-right: 8px; }
td.mn { text-align: center; direction: ltr; white-space: nowrap; }
td.st-ok { color: #087443; } td.st-none { color: #64748B; } td.st-soon { color: #B45309; background: #FFF7ED !important; }
td.st-expired { color: #B91C1C; background: #FEF2F2 !important; }
.inf.c4 { grid-template-columns: repeat(4, 1fr); }
.empty { text-align: center; color: #64748B; padding: 14px; border: 1px dashed #CBD5E1; border-radius: 8px; }
"""


@dataclass
class NotificationPrint:
    """كلّ ما يحتاجه تقرير إشعار مطبوع."""

    notify: NotifyDef
    columns: Sequence[ReportColumn]
    rows: list[dict[str, Any]]
    today: dt.date
    subtitle: str = ""
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND


def fmt_date(day: dt.date | None) -> str:
    return day.strftime("%d/%m/%Y") if day else ""


def _symbol(kind: str) -> str:
    return {OK: "✔ ", SOON: "⏳ ", EXPIRED: "✖ "}.get(kind, "")


def cell(column: ReportColumn, row: dict[str, Any]) -> str:
    """خلية HTML لعمود: التاريخ ``dd/mm/yyyy``، والمتبقّي والحالة بلون الحالة، والنصّ فارغًا ← «—»."""
    kind = row.get("kind", NONE)
    value = row.get(column.key)
    if column.key == "left":
        return f"<td class='mn st-{kind}'>{'—' if value is None else value}</td>"
    if column.key == "state":
        return f"<td class='c st-{kind}'>{esc(_symbol(kind) + str(value or '—'))}</td>"
    if column.kind == "date":
        return f"<td class=c>{fmt_date(value) or '—'}</td>"
    if column.key == "number":
        return f"<td class=mn>{esc(str(value)) if value else '—'}</td>"
    if column.kind == "int":
        return f"<td class=c>{'' if value is None else value}</td>"
    return f"<td>{esc(str(value)) if value else ''}</td>"


def build_notification_html(doc: NotificationPrint) -> str:
    title = doc.notify.title
    expired = sum(1 for r in doc.rows if r.get("kind") == EXPIRED)
    soon = sum(1 for r in doc.rows if r.get("kind") == SOON)
    none = sum(1 for r in doc.rows if r.get("kind") == NONE)
    summary = (f"<div class='inf c4'><div><span>العدد</span>{len(doc.rows)}</div><div><span>منتهية</span>{expired}</div>"
               f"<div><span>تنتهي خلال {WARN_DAYS} يومًا</span>{soon}</div><div><span>بلا تاريخ</span>{none}</div></div>")
    if doc.rows:
        head = "".join(f"<th>{esc(c.title)}</th>" for c in doc.columns)
        body = ""
        for n, row in enumerate(doc.rows, 1):
            row = {**row, "seq": n}
            body += "<tr>" + "".join(cell(c, row) for c in doc.columns) + "</tr>"
        table = (f"<h3>{esc(title)} — بالأقرب انتهاءً (المتبقّي حتى {fmt_date(doc.today)})</h3>"
                 f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
    else:
        table = "<div class=empty>لا توجد سجلات بهذا الفلتر.</div>"
    sub = " — ".join(p for p in (doc.subtitle, doc.brand) if p)
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {title}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head_html = f"<div class=hd>{img}<div><h1>{esc(title)}</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(title)}</title>"
            f"<style>{css}</style></head><body>{head_html}<div class=wrap>{summary}{table}</div></body></html>")


__all__ = ["NotificationPrint", "build_notification_html", "cell", "fmt_date", "EXTRA_CSS"]
