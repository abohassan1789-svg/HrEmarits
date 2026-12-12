"""قالب طباعة تقرير «الوقت الإضافي» بـHTML بالقالب «ب» (الكحلي بشعار المنشأة — قرار المستخدم، القرار 33).

يتكوّن من: ملخّص (الحركات · الموظفون · إجمالي الأيام · أيام «للرصيد» · إجمالي القيمة)، ثم **التفصيل** بأعمدة الطباعة التي اختارها
المستخدم — مسطّحًا بصفّ إجمالي، أو **مجمَّعًا** (سطر لكلّ مجموعة بعدد حركاتها وأيامها وقيمتها)، ثم (اختياريًّا) **جداول ملخّصة**
بالقسم والجنسية والموظف والشهر. المعاينة والطباعة وPDF من المسار نفسه (``html_print``)، والورقة A4 طوليّة.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Sequence

from app.repositories.overtime_report_repository import TYPE_SALARY
from app.services.overtime_report_service import GROUP_TEXT, PRINT_TITLE, group_label
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri
from app.ui.common.overtime_report_columns import visible
from app.ui.common.report_columns import ReportColumn

EXTRA_CSS = """
.hd img.co { width: auto; height: 74px; padding: 4px 8px; }
h3 { color: #0B1F3A; font-size: 14px; margin: 12px 0 6px; border-right: 4px solid #FF6B57; padding-right: 8px; }
td.nm { text-align: center; direction: ltr; unicode-bidi: isolate; white-space: nowrap; }
td.sm { font-size: 10.5px; width: 26%; }
.inf.c5 { grid-template-columns: repeat(5, 1fr); }
tr.g1 td { background: #E8EEF7 !important; font-weight: 900; color: #0B1F3A; text-align: right; }
tr.tot td { background: #0B1F3A !important; color: #fff; font-weight: 900; font-size: 13px; text-align: center; }
tr.tot td.tl { text-align: right; }
.pb { color: #087443; } .np { color: #1D4ED8; }
.empty { text-align: center; color: #64748B; padding: 14px; border: 1px dashed #CBD5E1; border-radius: 8px; }
"""
NOWRAP_CSS = """
td, th { white-space: nowrap; }
td.sm { max-width: 200px; overflow: hidden; text-overflow: ellipsis; }
"""
SUMMARY_TITLES = {"department": "حسب القسم", "nationality": "حسب الجنسية", "employee": "حسب الموظف", "month": "حسب الشهر"}


@dataclass
class OvertimeReportPrint:
    columns: Sequence[ReportColumn]
    rows: list[dict[str, Any]]
    totals: dict[str, Any]
    subtitle: str = ""
    group: str | None = None                                   # بُعد التجميع (None = مسطّح)
    group_totals: dict[str, dict[str, Any]] = field(default_factory=dict)       # تسمية المجموعة ← إجماليها
    show_details: bool = True
    summaries: dict[str, list[dict[str, Any]]] = field(default_factory=dict)    # بُعد ← مجموعاته (للجداول الملخّصة)
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND
    wrap: bool = True                                           # التفاف النصّ الطويل (بدونه سطر واحد لكلّ خلية)


def fmt_date(day: dt.date | None) -> str:
    return day.strftime("%d/%m/%Y") if day else ""


def money(value: Any) -> str:
    return f"{float(value or 0):,.2f}"


def num(value: Any) -> str:
    x = float(value or 0)
    return f"{x:g}" if abs(x - round(x)) > 1e-9 else str(int(round(x)))


def cell(column: ReportColumn, row: dict[str, Any]) -> str:
    value = row.get(column.key)
    if column.key == "overtime_type":
        return f"<td class='c {'pb' if value == TYPE_SALARY else 'np'}'>{esc(value or '—')}</td>"
    if column.kind == "date":
        return f"<td class=c>{fmt_date(value) or '—'}</td>"
    if column.kind == "money":
        return f"<td class=nm>{money(value)}</td>"
    if column.kind == "qty":
        return f"<td class=nm>{num(value)}</td>"
    if column.kind == "int":
        return f"<td class=c>{'' if value is None else value}</td>"
    if column.key == "notes":
        return f"<td class=sm>{esc(str(value)) if value else '—'}</td>"
    return f"<td>{esc(str(value)) if value else ''}</td>"


def _total_row(columns: Sequence[ReportColumn], totals: dict[str, Any], label: str) -> str:
    keys = [c.key for c in columns]
    first = next((i for i, k in enumerate(keys) if k in ("days", "amount")), len(keys))
    cells = f"<td colspan={max(first, 1)} class=tl>{esc(label)}</td>"
    for k in keys[first:]:
        cells += (f"<td>{num(totals['days'])}</td>" if k == "days" else f"<td>{money(totals['amount'])}</td>" if k == "amount"
                  else "<td></td>")
    return f"<tr class=tot>{cells}</tr>"


def _details(doc: OvertimeReportPrint) -> str:
    columns = visible(list(doc.columns), doc.group)
    head = "".join(f"<th>{esc(c.title)}</th>" for c in columns)
    body, last = "", object()
    for row in doc.rows:
        if doc.group:
            label = group_label(row, doc.group)
            if label != last:
                t = doc.group_totals.get(label)
                tail = (f" — {t['entries']} حركة · {num(t['days'])} يوم · {money(t['amount'])} درهم" if t else "")
                body += f"<tr class=g1><td colspan={len(columns)}>{esc(label)}{tail}</td></tr>"
                last = label
        body += "<tr>" + "".join(cell(c, row) for c in columns) + "</tr>"
    t = doc.totals
    body += _total_row(columns, t, f"الإجمالي — {t['entries']} حركة · {t['employees']} موظفًا")
    title = "الحركات" + (f" مجمَّعة ب{GROUP_TEXT[doc.group]}" if doc.group else " بالتاريخ")
    return f"<h3>{title}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _summary(dim: str, groups: list[dict[str, Any]], totals: dict[str, Any]) -> str:
    with_emps = dim != "employee"
    head = (f"<th>م</th><th>{GROUP_TEXT[dim]}</th>" + ("<th>الموظفون</th>" if with_emps else "") +
            "<th>الحركات</th><th>الأيام</th><th>للرصيد</th><th>للراتب</th><th>القيمة</th>")
    body = ""
    for n, g in enumerate(groups, 1):
        body += (f"<tr><td class=c>{n}</td><td>{esc(g['label'])}</td>" + (f"<td class=c>{g['employees']}</td>" if with_emps else "") +
                 f"<td class=c>{g['entries']}</td><td class=nm>{num(g['days'])}</td><td class=nm>{num(g['balance_days'])}</td>"
                 f"<td class=nm>{num(g['salary_days'])}</td><td class=nm>{money(g['amount'])}</td></tr>")
    foot = ("<tr class=tot><td colspan=2 class=tl>الإجمالي</td>" + (f"<td>{totals['employees']}</td>" if with_emps else "") +
            f"<td>{totals['entries']}</td><td>{num(totals['days'])}</td><td>{num(totals['balance_days'])}</td>"
            f"<td>{num(totals['salary_days'])}</td><td>{money(totals['amount'])}</td></tr>")
    return f"<h3>ملخّص {SUMMARY_TITLES[dim]}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}{foot}</tbody></table>"


def build_overtime_html(doc: OvertimeReportPrint) -> str:
    t = doc.totals
    cards = [("عدد الحركات", t["entries"]), ("عدد الموظفين", t["employees"]), ("إجمالي الأيام", num(t["days"])),
             ("أيام «للرصيد»", num(t["balance_days"])), ("إجمالي القيمة", money(t["amount"]))]
    summary = "<div class='inf c5'>" + "".join(f"<div><span>{esc(str(a))}</span>{b}</div>" for a, b in cards) + "</div>"
    if not doc.rows and not doc.summaries:
        sections = "<div class=empty>لا توجد حركات بهذا الفلتر.</div>"
    else:
        sections = (_details(doc) if doc.show_details and doc.rows else "")
        sections += "".join(_summary(dim, groups, t) for dim, groups in doc.summaries.items())
    sub = " — ".join(p for p in (doc.subtitle, doc.brand) if p)
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {PRINT_TITLE}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head_html = f"<div class=hd>{img}<div><h1>{esc(PRINT_TITLE)}</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS + ("" if doc.wrap else NOWRAP_CSS)
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(PRINT_TITLE)}</title>"
            f"<style>{css}</style></head><body>{head_html}<div class=wrap>{summary}{sections}</div></body></html>")


__all__ = ["OvertimeReportPrint", "build_overtime_html", "cell", "fmt_date", "money", "num", "SUMMARY_TITLES", "EXTRA_CSS"]
