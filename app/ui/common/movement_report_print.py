"""قالب طباعة تقارير الحركات الخمسة بـHTML بالقالب «ب» (الكحلي بشعار المنشأة) — نفس قالب «تقرير الوقت الإضافي» (القرار 33/34).

ملخّص الكروت، ثم **التفصيل** بأعمدة الطباعة المختارة — مسطّحًا بصفّ إجمالي، أو **مجمَّعًا** (سطر لكلّ مجموعة بعدد حركاتها
ومجاميعها) — ثم (اختياريًّا) **جداول ملخّصة** بالقسم والجنسية والموظف والشهر. والورقة A4 طوليّة، و**بالعرض لتقرير الأجازات**
(11 عمودًا: تُقرأ بالخطّ نفسه دون تصغير).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Sequence

from app.services.movement_report_service import GROUP_TEXT, group_label
from app.services.leave_service import TICKET_YES
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri
from app.ui.common.movement_report_columns import UiSpec, visible
from app.ui.common.overtime_report_print import EXTRA_CSS, NOWRAP_CSS, SUMMARY_TITLES, fmt_date, money, num
from app.ui.common.report_columns import ReportColumn

LANDSCAPE_CSS = "@page { size: A4 landscape; }\n"


@dataclass
class MovementReportPrint:
    spec: UiSpec
    columns: Sequence[ReportColumn]
    rows: list[dict[str, Any]]
    totals: dict[str, Any]
    subtitle: str = ""
    group: str | None = None                                   # بُعد التجميع (None = مسطّح)
    group_totals: dict[str, dict[str, Any]] = field(default_factory=dict)       # تسمية المجموعة ← إجماليها
    show_details: bool = True
    summaries: dict[str, list[dict[str, Any]]] = field(default_factory=dict)    # بُعد ← مجموعاته
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND
    wrap: bool = True


def metric_text(metric, value: Any) -> str:  # noqa: ANN001
    return num(value) if metric.kind == "qty" else money(value)


def group_tail(spec: UiSpec, t: dict[str, Any] | None) -> str:
    """«— 3 حركة · 4 يوم · 120.00 درهم» لسطر المجموعة."""
    if not t:
        return ""
    parts = [f"{t['entries']} {spec.entry_word}"]
    parts += [f"{metric_text(m, t[m.key])} {m.unit}" for m in spec.report.sql.metrics if m.line]
    return " — " + " · ".join(parts)


def total_label(spec: UiSpec, t: dict[str, Any]) -> str:
    return f"الإجمالي — {t['entries']} {spec.entry_word} · {t['employees']} موظفًا"


def cell(spec: UiSpec, column: ReportColumn, row: dict[str, Any]) -> str:
    value = row.get(column.key)
    if column.key == "ticket_status":
        return f"<td class='c {'pb' if row.get('ticket_obtained') else 'mu'}'>{esc(value or '—')}</td>"
    if column.key in spec.colored:
        return f"<td class='c np'>{esc(value or '—')}</td>"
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


def _total_row(spec: UiSpec, columns: Sequence[ReportColumn], totals: dict[str, Any], label: str) -> str:
    keys = [c.key for c in columns]
    metrics = {m.key: m for m in spec.report.sql.metrics}
    first = next((i for i, k in enumerate(keys) if k in metrics), len(keys))
    cells = f"<td colspan={max(first, 1)} class=tl>{esc(label)}</td>"
    for k in keys[max(first, 1):]:
        cells += f"<td>{metric_text(metrics[k], totals[k])}</td>" if k in metrics else "<td></td>"
    return f"<tr class=tot>{cells}</tr>"


def _details(doc: MovementReportPrint) -> str:
    columns = visible(list(doc.columns), doc.group)
    head = "".join(f"<th>{esc(c.title)}</th>" for c in columns)
    body, last = "", object()
    for row in doc.rows:
        if doc.group:
            label = group_label(row, doc.group)
            if label != last:
                tail = group_tail(doc.spec, doc.group_totals.get(label))
                body += f"<tr class=g1><td colspan={len(columns)}>{esc(label)}{tail}</td></tr>"
                last = label
        body += "<tr>" + "".join(cell(doc.spec, c, row) for c in columns) + "</tr>"
    body += _total_row(doc.spec, columns, doc.totals, total_label(doc.spec, doc.totals))
    title = "الحركات" + (f" مجمَّعة ب{GROUP_TEXT[doc.group]}" if doc.group else " بالتاريخ")
    return f"<h3>{title}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _metric_title(spec: UiSpec, key: str) -> str:
    return next((c.title for c in spec.columns() if c.key == key), key)


def _summary(spec: UiSpec, dim: str, groups: list[dict[str, Any]], totals: dict[str, Any]) -> str:
    metrics = [m for m in spec.report.sql.metrics if m.line]
    with_emps = dim != "employee"
    head = (f"<th>م</th><th>{GROUP_TEXT[dim]}</th>" + ("<th>الموظفون</th>" if with_emps else "") + "<th>الحركات</th>" +
            "".join(f"<th>{esc(_metric_title(spec, m.key))}</th>" for m in metrics))
    body = ""
    for n, g in enumerate(groups, 1):
        body += (f"<tr><td class=c>{n}</td><td>{esc(g['label'])}</td>" + (f"<td class=c>{g['employees']}</td>" if with_emps else "")
                 + f"<td class=c>{g['entries']}</td>" + "".join(f"<td class=nm>{metric_text(m, g[m.key])}</td>" for m in metrics)
                 + "</tr>")
    foot = ("<tr class=tot><td colspan=2 class=tl>الإجمالي</td>" + (f"<td>{totals['employees']}</td>" if with_emps else "") +
            f"<td>{totals['entries']}</td>" + "".join(f"<td>{metric_text(m, totals[m.key])}</td>" for m in metrics) + "</tr>")
    return f"<h3>ملخّص {SUMMARY_TITLES[dim]}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}{foot}</tbody></table>"


def build_movement_html(doc: MovementReportPrint) -> str:
    spec, t = doc.spec, doc.totals
    cards = [(c.title, c.excel(t) if c.key == "top" else c.value(t)) for c in spec.cards]     # «الأعلى»: الاسم والقيمة
    summary = "<div class='inf c5'>" + "".join(f"<div><span>{esc(str(a))}</span>{esc(str(b))}</div>" for a, b in cards) + "</div>"
    if not doc.rows and not doc.summaries:
        sections = "<div class=empty>لا توجد حركات بهذا الفلتر.</div>"
    else:
        sections = (_details(doc) if doc.show_details and doc.rows else "")
        sections += "".join(_summary(spec, dim, groups, t) for dim, groups in doc.summaries.items())
    sub = " — ".join(p for p in (doc.subtitle, doc.brand) if p)
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {spec.title}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head_html = f"<div class=hd>{img}<div><h1>{esc(spec.title)}</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    css = (CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS + ".mu { color: #64748B; }\n" +
           (LANDSCAPE_CSS if spec.landscape else "") + ("" if doc.wrap else NOWRAP_CSS))
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(spec.title)}</title>"
            f"<style>{css}</style></head><body>{head_html}<div class=wrap>{summary}{sections}</div></body></html>")


__all__ = ["MovementReportPrint", "build_movement_html", "cell", "group_tail", "total_label", "metric_text", "LANDSCAPE_CSS",
           "TICKET_YES"]
