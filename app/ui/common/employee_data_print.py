"""قالب طباعة «تقرير بيانات الموظفين» بـHTML بالقالب «ب» (الكحلي بشعار المنشأة) — القرار 37.

**A4 بالطول** للأعمدة الافتراضية (9)، و**بالعرض تلقائيًّا** إن زادت أعمدة الطباعة المختارة عن 9. ملخّص (الكروت) ثمّ الجدول
بأعمدة الطباعة — مسطّحًا بصفّ العدد، أو **مجمَّعًا** بالبُعد المختار (سطر للمجموعة بعددها وعدد تحتها) — ثمّ (اختياريًّا)
ملخّصات بعدد الموظفين ونسبتهم حسب القسم/المهنة/الجنسية/نوع التعيين. التواريخ المنتهية بالأحمر وخلال 60 يومًا بالبرتقالي.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Sequence

from app.services.employee_data_service import (EXPIRED, EXPIRY_KEYS, GROUP_TEXT, SOON, TITLE, expiry_state, group_label,
                                                groups_of, is_landscape)
from app.ui.common.employee_data_columns import NUMBER_KEYS, cards, cell_text, group_tail, visible
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri
from app.ui.common.movement_report_print import LANDSCAPE_CSS
from app.ui.common.overtime_report_print import EXTRA_CSS, NOWRAP_CSS
from app.ui.common.report_columns import ReportColumn

SUMMARY_DIMS = ("department", "profession", "nationality", "employment_type")
SUMMARY_TITLES = {d: f"حسب {GROUP_TEXT[d]}" for d in SUMMARY_DIMS}
DATA_CSS = """
.inf.c5 { grid-template-columns: repeat(5, 1fr); }
td.bad { color: #B91C1C !important; font-weight: 900; }
td.soon { color: #B45309 !important; font-weight: 900; }
td.ina { color: #64748B; }
tr.st td { background: #334155 !important; color: #fff; font-weight: 900; text-align: right; }
"""


@dataclass
class EmployeeDataPrint:
    columns: Sequence[ReportColumn]
    rows: list[dict[str, Any]]
    totals: dict[str, Any]
    today: dt.date
    subtitle: str = ""
    group: str | None = None                                   # بُعد التجميع (None = مسطّح)
    show_details: bool = True
    summaries: tuple[str, ...] = ()                            # أبعاد ملخّص العدد
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND
    wrap: bool = True

    @property
    def landscape(self) -> bool:
        return is_landscape(len(visible(list(self.columns), self.group)))


def cell(column: ReportColumn, row: dict[str, Any], today: dt.date) -> str:
    value = row.get(column.key)
    text = esc(cell_text(column, value))
    cls = []
    if column.key in EXPIRY_KEYS:
        state = expiry_state(value, today)
        cls.append({EXPIRED: "bad", SOON: "soon"}.get(state or "", ""))
    if column.key != "employee_name":                         # كلّ الخلايا في الوسط إلا اسم الموظف
        cls.append("nm" if column.key in NUMBER_KEYS else "c")
    if column.key == "status_name" and not row.get("active"):
        cls.append("bad")
    if column.key == "employee_name" and not row.get("active"):
        cls.append("ina")
    attr = " ".join(c for c in cls if c)
    return f"<td class='{attr}'>{text}</td>" if attr else f"<td>{text}</td>"


def _details(doc: EmployeeDataPrint) -> str:
    columns = visible(list(doc.columns), doc.group)
    head = "<tr>" + "".join(f"<th>{esc(c.title)}</th>" for c in columns) + "</tr>"
    body, last = "", object()
    groups = {g["label"]: g for g in groups_of(doc.rows, doc.group)} if doc.group else {}
    for row in doc.rows:
        if doc.group:
            label = group_label(row, doc.group)
            if label != last:
                if last in groups:
                    body += f"<tr class=st><td colspan={len(columns)}>عدد {esc(last)}: {groups[last]['employees']} موظف</td></tr>"
                body += f"<tr class=g1><td colspan={len(columns)}>{esc(label)}{esc(group_tail(groups.get(label)))}</td></tr>"
                last = label
        body += "<tr>" + "".join(cell(c, row, doc.today) for c in columns) + "</tr>"
    if doc.group and last in groups:
        body += f"<tr class=st><td colspan={len(columns)}>عدد {esc(last)}: {groups[last]['employees']} موظف</td></tr>"
    body += f"<tr class=tot><td colspan={len(columns)} class=tl>الإجمالي — {doc.totals['employees']} موظفًا</td></tr>"
    title = "بيانات الموظفين" + (f" مجمَّعة ب{GROUP_TEXT[doc.group]}" if doc.group else "")
    return f"<h3>{title}</h3><table><thead>{head}</thead><tbody>{body}</tbody></table>"


def _summary(dim: str, doc: EmployeeDataPrint) -> str:
    total = doc.totals["employees"] or 1
    rows = sorted(groups_of(doc.rows, dim), key=lambda g: (-g["employees"], g["label"]))
    body = "".join(f"<tr><td class=c>{n}</td><td>{esc(g['label'])}</td><td class=c>{g['employees']}</td>"
                   f"<td class=c>{g['active']}</td><td class=c>{g['employees'] / total:.0%}</td></tr>"
                   for n, g in enumerate(rows, 1))
    t = doc.totals
    foot = (f"<tr class=tot><td colspan=2 class=tl>الإجمالي</td><td>{t['employees']}</td><td>{t['active']}</td>"
            "<td>100%</td></tr>")
    head = f"<th>م</th><th>{GROUP_TEXT[dim]}</th><th>الموظفون</th><th>منهم نشط</th><th>النسبة</th>"
    return f"<h3>ملخّص {SUMMARY_TITLES[dim]}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}{foot}</tbody></table>"


def build_employee_data_html(doc: EmployeeDataPrint) -> str:
    t = doc.totals
    tiles = [(c.title, c.value(t)) for c in cards()]
    tiles_html = "<div class='inf c5'>" + "".join(f"<div><span>{esc(a)}</span>{esc(v)}</div>" for a, v in tiles) + "</div>"
    if not doc.rows:
        sections = "<div class=empty>لا يوجد موظفون بهذا الفلتر.</div>"
    else:
        sections = _details(doc) if doc.show_details else ""
        sections += "".join(_summary(dim, doc) for dim in doc.summaries)
    sub = " — ".join(p for p in (doc.subtitle, doc.brand) if p)
    when = doc.printed_at or dt.datetime.now()
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {TITLE}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head = f"<div class=hd>{img}<div><h1>{esc(TITLE)}</h1><small>{esc(sub)}</small></div><div class=sp></div></div>"
    css = (CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS + DATA_CSS
           + (LANDSCAPE_CSS if doc.landscape else "") + ("" if doc.wrap else NOWRAP_CSS))
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(TITLE)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{tiles_html}{sections}</div></body></html>")


__all__ = ["EmployeeDataPrint", "build_employee_data_html", "cell", "SUMMARY_DIMS", "SUMMARY_TITLES", "DATA_CSS"]
