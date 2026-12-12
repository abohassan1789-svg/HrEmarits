"""قالب طباعة «تقرير الرواتب» بـHTML بالقالب «ب» (الكحلي بشعار المنشأة) — **A4 بالعرض** (القرار 35).

ملخّص الكروت ثم «مسيّر الرواتب» بأعمدة الطباعة المختارة ورأس بصفّين: «الاستحقاقات» (أخضر) و«الاستقطاعات» (أحمر) فوق
أعمدتهما، والصافي كحليّ — مسطّحًا بصفّ إجمالي، أو **مجمَّعًا** بالقسم/الجنسية (سطر للمجموعة وإجماليها تحتها) — ثم
(اختياريًّا) **ملخّص** حسب القسم والجنسية، و**سطور التوقيع** «إعداد · مراجعة · اعتماد».
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Sequence

from app.services.salary_report_service import GROUP_TEXT, TITLE, group_label, groups_of
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri
from app.ui.common.movement_report_print import LANDSCAPE_CSS
from app.ui.common.overtime_report_print import EXTRA_CSS, NOWRAP_CSS, SUMMARY_TITLES, money
from app.ui.common.report_columns import ReportColumn
from app.ui.common.salary_report_columns import (BAND_COLOR, BAND_TITLE, CARDS, NET, NET_COLOR, SUBTOTALS, band_of, band_runs,
                                                 group_tail, visible)

SALARY_CSS = f"""
th.ge {{ background: {BAND_COLOR['earn'][0]} !important; }} th.ge2 {{ background: {BAND_COLOR['earn'][1]} !important; }}
th.gd {{ background: {BAND_COLOR['ded'][0]} !important; }} th.gd2 {{ background: {BAND_COLOR['ded'][1]} !important; }}
th.gn {{ background: {NET_COLOR} !important; }}
td.net {{ font-weight: 900; color: #0B1F3A; background: #EEF3FA !important; }}
td.neg {{ color: #B91C1C !important; }}
td.sub {{ background: #F1F5F9 !important; font-weight: 900; }}
tr.st td {{ background: #334155 !important; color: #fff; font-weight: 900; text-align: center; }}
tr.st td.tl {{ text-align: right; }}
.ina {{ color: #64748B; font-size: 10px; }}
.sg {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 40px; margin-top: 34px; text-align: center; color: #334155;
       break-inside: avoid; }}
.sg div {{ border-top: 1.5px solid #94A3B8; padding-top: 6px; font-weight: 900; }}
"""
SIGNATURES = ("إعداد", "مراجعة", "اعتماد")


@dataclass
class SalaryReportPrint:
    columns: Sequence[ReportColumn]
    rows: list[dict[str, Any]]
    totals: dict[str, Any]
    subtitle: str = ""
    group: str | None = None                                   # بُعد التجميع (None = مسطّح)
    show_details: bool = True
    summaries: tuple[str, ...] = ()                            # أبعاد الملخّص (department / nationality)
    signatures: bool = True
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND
    wrap: bool = True


def head_html(columns: Sequence[ReportColumn]) -> str:
    """رأس بصفّين: المجموعة فوق أعمدتها، والأعمدة الأخرى (م · الكود · الموظف · … · الصافي) بارتفاع الصفّين."""
    keys = [c.key for c in columns]
    if not any(band_of(k) for k in keys):
        return "<tr>" + "".join(f"<th{' class=gn' if c.key == NET else ''}>{esc(c.title)}</th>" for c in columns) + "</tr>"
    top, bottom = "", ""
    for band, start, count in band_runs(keys):
        if band is None:
            for c in columns[start:start + count]:
                top += f"<th rowspan=2{' class=gn' if c.key == NET else ''}>{esc(c.title)}</th>"
        else:
            cls = "ge" if band == "earn" else "gd"
            top += f"<th colspan={count} class={cls}>{BAND_TITLE[band]}</th>"
            bottom += "".join(f"<th class={cls}2>{esc(c.title)}</th>" for c in columns[start:start + count])
    return f"<tr>{top}</tr><tr>{bottom}</tr>"


def cell(column: ReportColumn, row: dict[str, Any]) -> str:
    value = row.get(column.key)
    if column.kind == "money":
        cls = "nm" + (" net" if column.key == NET else "") + (" sub" if column.key in SUBTOTALS else "")
        cls += " neg" if (column.key == NET and float(value or 0) < 0) else ""
        return f"<td class='{cls}'>{money(value)}</td>"
    if column.kind == "int":
        return f"<td class=c>{'' if value is None else value}</td>"
    if column.key == "employee_name":
        tag = " <span class=ina>(غير نشط)</span>" if row.get("inactive") else ""
        return f"<td>{esc(str(value or ''))}{tag}</td>"
    return f"<td>{esc(str(value)) if value else ''}</td>"


def total_row(columns: Sequence[ReportColumn], t: dict[str, Any], label: str, css: str = "tot") -> str:
    keys = [c.key for c in columns]
    first = next((i for i, c in enumerate(columns) if c.kind == "money"), len(keys))
    cells = f"<td colspan={max(first, 1)} class=tl>{esc(label)}</td>"
    for c in columns[max(first, 1):]:
        cells += f"<td>{money(t[c.key])}</td>" if c.kind == "money" else "<td></td>"
    return f"<tr class={css}>{cells}</tr>"


def _details(doc: SalaryReportPrint) -> str:
    columns = visible(list(doc.columns), doc.group)
    body, last = "", object()
    groups = {g["label"]: g for g in groups_of(doc.rows, doc.group)} if doc.group else {}
    for row in doc.rows:
        if doc.group:
            label = group_label(row, doc.group)
            if label != last:
                if last in groups:
                    body += total_row(columns, groups[last], f"إجمالي {last}", "st")
                body += f"<tr class=g1><td colspan={len(columns)}>{esc(label)}{group_tail(groups.get(label))}</td></tr>"
                last = label
        body += "<tr>" + "".join(cell(c, row) for c in columns) + "</tr>"
    if doc.group and last in groups:
        body += total_row(columns, groups[last], f"إجمالي {last}", "st")
    body += total_row(columns, doc.totals, f"الإجمالي — {doc.totals['employees']} موظفًا")
    title = "مسيّر الرواتب" + (f" مجمَّعًا ب{GROUP_TEXT[doc.group]}" if doc.group else "")
    return f"<h3>{title}</h3><table><thead>{head_html(columns)}</thead><tbody>{body}</tbody></table>"


def _summary(dim: str, rows: list[dict[str, Any]], t: dict[str, Any]) -> str:
    head = (f"<th>م</th><th>{GROUP_TEXT[dim]}</th><th>الموظفون</th><th>الرواتب</th><th>الإضافي</th><th>المكافآت</th>"
            "<th class=gd>الاستقطاعات</th><th class=gn>الصافي</th>")
    body = ""
    for n, g in enumerate(groups_of(rows, dim, by_net=True), 1):
        body += (f"<tr><td class=c>{n}</td><td>{esc(g['label'])}</td><td class=c>{g['employees']}</td>"
                 + "".join(f"<td class=nm>{money(g[k])}</td>" for k in ("salary", "overtime", "bonuses", "deductions_total"))
                 + f"<td class='nm net'>{money(g['net_salary'])}</td></tr>")
    foot = (f"<tr class=tot><td colspan=2 class=tl>الإجمالي</td><td>{t['employees']}</td>"
            + "".join(f"<td>{money(t[k])}</td>" for k in ("salary", "overtime", "bonuses", "deductions_total", "net_salary"))
            + "</tr>")
    return f"<h3>ملخّص {SUMMARY_TITLES[dim]}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}{foot}</tbody></table>"


def build_salary_html(doc: SalaryReportPrint) -> str:
    t = doc.totals
    cards = "<div class='inf c5'>" + "".join(f"<div><span>{esc(c.title)}</span>{esc(c.value(t))}</div>" for c in CARDS) + "</div>"
    if not doc.rows:
        sections = "<div class=empty>لا يوجد موظفون بهذا الفلتر.</div>"
    else:
        sections = _details(doc) if doc.show_details else ""
        sections += "".join(_summary(dim, doc.rows, t) for dim in doc.summaries)
        if doc.signatures:
            sections += "<div class=sg>" + "".join(f"<div>{s}</div>" for s in SIGNATURES) + "</div>"
    sub = " — ".join(p for p in (doc.subtitle, doc.brand) if p)
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {TITLE}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head = f"<div class=hd>{img}<div><h1>{esc(TITLE)}</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    css = (CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS + SALARY_CSS + LANDSCAPE_CSS
           + ("" if doc.wrap else NOWRAP_CSS))
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(TITLE)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{cards}{sections}</div></body></html>")


__all__ = ["SalaryReportPrint", "build_salary_html", "head_html", "cell", "total_row", "SIGNATURES", "SALARY_CSS"]
