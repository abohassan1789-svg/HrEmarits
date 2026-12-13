"""قالب طباعة «حاسبتي الأجازات» بـHTML بالقالب «ب» (الكحلي بشعار المنشأة) — **A4 بالعرض** (القرار 36).

ملخّص (تاريخ الاستحقاق + الكروت الخمسة) ثم جدول الحاسبة بأعمدة الطباعة المختارة — مسطّحًا بصفّ إجمالي، أو **مجمَّعًا**
بالقسم/الجنسية (سطر للمجموعة وإجماليها تحتها) — ثم (اختياريًّا) **ملخّص** حسب القسم والجنسية، وتحت الجدول سطر المعادلة.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Sequence

from app.services.leave_calc_service import GROUP_TEXT, MethodSpec, group_label, groups_of
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_calc_columns import BALANCE, DAY_KEYS, cards_for, cell_text, days_text, formula_text, group_tail, visible
from app.ui.common.leave_print import company_logo_uri
from app.ui.common.movement_report_print import LANDSCAPE_CSS
from app.ui.common.overtime_report_print import EXTRA_CSS, NOWRAP_CSS, SUMMARY_TITLES, fmt_date
from app.ui.common.report_columns import ReportColumn

CALC_CSS = """
.inf.c6 { grid-template-columns: repeat(6, 1fr); }
th.gn { background: #1E3A8A !important; }
td.net { font-weight: 900; color: #0B1F3A; background: #EEF3FA !important; }
td.neg { color: #B91C1C !important; }
tr.st td { background: #334155 !important; color: #fff; font-weight: 900; text-align: center; }
tr.st td.tl { text-align: right; }
.ina { color: #64748B; font-size: 10px; }
.fx { color: #475569; font-size: 11px; margin-top: 8px; }
"""


@dataclass
class LeaveCalcPrint:
    spec: MethodSpec
    columns: Sequence[ReportColumn]
    rows: list[dict[str, Any]]
    totals: dict[str, Any]
    due_date: dt.date
    subtitle: str = ""
    group: str | None = None                                   # بُعد التجميع (None = مسطّح)
    show_details: bool = True
    summaries: tuple[str, ...] = ()                            # أبعاد الملخّص (department / nationality)
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND
    wrap: bool = True


def cell(column: ReportColumn, row: dict[str, Any], spec: MethodSpec) -> str:
    value = row.get(column.key)
    if column.key in DAY_KEYS:
        cls = "nm" + (" net" if column.key == BALANCE else "")
        cls += " neg" if (column.key == BALANCE and value is not None and value < 0) else ""
        return f"<td class='{cls}'>{cell_text(column.key, value, spec)}</td>"
    if column.kind == "date":
        return f"<td class=c>{fmt_date(value) if value else 'بلا تاريخ'}</td>"
    if column.kind == "int":
        return f"<td class=c>{'—' if value is None else value}</td>"
    if column.key == "employee_name":
        tag = " <span class=ina>(غير نشط)</span>" if row.get("inactive") else ""
        return f"<td>{esc(str(value or ''))}{tag}</td>"
    return f"<td>{esc(str(value)) if value else ''}</td>"


def total_row(columns: Sequence[ReportColumn], t: dict[str, Any], label: str, spec: MethodSpec, css: str = "tot") -> str:
    first = next((i for i, c in enumerate(columns) if c.key in DAY_KEYS), len(columns))
    cells = f"<td colspan={max(first, 1)} class=tl>{esc(label)}</td>"
    for c in columns[max(first, 1):]:
        cells += f"<td>{cell_text(c.key, t[c.key], spec)}</td>" if c.key in DAY_KEYS else "<td></td>"
    return f"<tr class={css}>{cells}</tr>"


def _details(doc: LeaveCalcPrint) -> str:
    columns = visible(list(doc.columns), doc.group)
    head = "<tr>" + "".join(f"<th{' class=gn' if c.key == BALANCE else ''}>{esc(c.title)}</th>" for c in columns) + "</tr>"
    body, last = "", object()
    groups = {g["label"]: g for g in groups_of(doc.rows, doc.group)} if doc.group else {}
    for row in doc.rows:
        if doc.group:
            label = group_label(row, doc.group)
            if label != last:
                if last in groups:
                    body += total_row(columns, groups[last], f"إجمالي {last}", doc.spec, "st")
                body += f"<tr class=g1><td colspan={len(columns)}>{esc(label)}{group_tail(groups.get(label), doc.spec)}</td></tr>"
                last = label
        body += "<tr>" + "".join(cell(c, row, doc.spec) for c in columns) + "</tr>"
    if doc.group and last in groups:
        body += total_row(columns, groups[last], f"إجمالي {last}", doc.spec, "st")
    body += total_row(columns, doc.totals, f"الإجمالي — {doc.totals['employees']} موظفًا", doc.spec)
    title = "رصيد أجازات الموظفين" + (f" مجمَّعًا ب{GROUP_TEXT[doc.group]}" if doc.group else "")
    return f"<h3>{title}</h3><table><thead>{head}</thead><tbody>{body}</tbody></table>"


def _summary(dim: str, doc: LeaveCalcPrint) -> str:
    d = doc.spec.decimals
    head = (f"<th>م</th><th>{GROUP_TEXT[dim]}</th><th>الموظفون</th><th>إجمالي الرصيد</th><th>الإضافي</th><th>أجازة برصيد</th>"
            "<th class=gn>الرصيد المستحق</th><th>أجازة بدون رصيد</th>")
    body = ""
    for n, g in enumerate(groups_of(doc.rows, dim, by_balance=True), 1):
        body += (f"<tr><td class=c>{n}</td><td>{esc(g['label'])}</td><td class=c>{g['employees']}</td>"
                 f"<td class=nm>{days_text(g['earned'], d)}</td><td class=nm>{days_text(g['overtime_days'])}</td>"
                 f"<td class=nm>{days_text(g['paid_days'])}</td><td class='nm net'>{days_text(g[BALANCE], d)}</td>"
                 f"<td class=nm>{days_text(g['unpaid_days'])}</td></tr>")
    t = doc.totals
    foot = (f"<tr class=tot><td colspan=2 class=tl>الإجمالي</td><td>{t['employees']}</td><td>{days_text(t['earned'], d)}</td>"
            f"<td>{days_text(t['overtime_days'])}</td><td>{days_text(t['paid_days'])}</td><td>{days_text(t[BALANCE], d)}</td>"
            f"<td>{days_text(t['unpaid_days'])}</td></tr>")
    return f"<h3>ملخّص {SUMMARY_TITLES[dim]}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}{foot}</tbody></table>"


def build_leave_calc_html(doc: LeaveCalcPrint) -> str:
    t = doc.totals
    title = doc.spec.title
    tiles = [("تاريخ الاستحقاق", fmt_date(doc.due_date))] + [(c.title, c.value(t)) for c in cards_for(doc.spec)]
    cards = "<div class='inf c6'>" + "".join(f"<div><span>{esc(a)}</span>{esc(v)}</div>" for a, v in tiles) + "</div>"
    if not doc.rows:
        sections = "<div class=empty>لا يوجد موظفون بهذا الفلتر.</div>"
    else:
        sections = _details(doc) if doc.show_details else ""
        sections += "".join(_summary(dim, doc) for dim in doc.summaries)
        sections += f"<p class=fx>{esc(formula_text(doc.spec))}.</p>"
    sub = " — ".join(p for p in (doc.subtitle, doc.brand) if p)
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {title}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head = f"<div class=hd>{img}<div><h1>{esc(title)}</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    css = (CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS + CALC_CSS + LANDSCAPE_CSS
           + ("" if doc.wrap else NOWRAP_CSS))
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(title)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{cards}{sections}</div></body></html>")


__all__ = ["LeaveCalcPrint", "build_leave_calc_html", "cell", "total_row", "CALC_CSS"]
