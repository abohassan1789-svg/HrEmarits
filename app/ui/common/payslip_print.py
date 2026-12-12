"""قالبا طباعة «إيصال راتب» و«كشف حساب موظف» بـHTML — تقريرا الأكسس ``EisalRAT`` و``HISSAPEMP`` بقالب الطباعة
المعتمد (``invoice_print``: ترويسة كحلية بشريط مرجاني وشعار المنشأة، وخانات بحافّة مرجانية، وتذييل «طُبع بواسطة …»).

```
 ┌ [شعار المنشأة] إيصال راتب · من … إلى … — A-H CODE ··························· [ كود N ] ┐
 ■ بيانات الموظف: الاسم · الرقم الوظيفي · القسم · المهنة / نوع الموظف · الراتب خلال فترة: من · إلى · تاريخ التعيين
 ■ تفاصيل الراتب: الاستحقاقات (الأساسي · البدلات · أخرى · المكافآت · الإضافي) | الاستقطاعات (الغيابات · السلف ·
   الخصومات · الأجازات) + الإجماليان
 [ صافي الراتب N ]  المبلغ بالحروف …         (اختياري)
 استلمت المبلغ — توقيع الموظف … التاريخ … / المحاسب … المدير …   (اختياري)
```

كشف الحساب: بيانات الموظف والفترة، وخانات البنود التسعة والصافي (اختياري)، وجدول الحركات (التاريخ · اليوم ·
الاستحقاقات · الاستقطاعات · البيان — رأسه يتكرّر في كلّ صفحة)، ثم تذييل الأكسس: الأساسي + البدلات + أخرى · إجمالي
الاستحقاقات · إجمالي الراتب · الاستقطاعات · صافي الراتب.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from app.services.payslip_service import DEDUCTIONS, EARNINGS, Payslip, money_text
from app.ui.common.invoice_print import BRAND, CSS, _css_string, esc, logo_uri, stamp
from app.ui.common.leave_print import company_logo_uri

EXTRA_CSS = """
.hd img.co { width: auto; height: 74px; padding: 4px 8px; }
h3 { color: #0B1F3A; font-size: 14px; margin: 12px 0 6px; border-right: 4px solid #FF6B57; padding-right: 8px; }
.ln { display: flex; gap: 14px; align-items: flex-end; margin: 22px 0 0; font-size: 12px; }
.ln span { white-space: nowrap; } .ln i { flex: 1; border-bottom: 1.5px dotted #94A3B8; height: 14px; min-width: 60px; }
table.sl td { border: 1px solid #D6DEE8; padding: 7px 10px; font-size: 13px; }
table.sl td.m { text-align: left; direction: ltr; font-weight: 900; width: 22%; }
table.sl td.e { color: #087443; } table.sl td.d { color: #B91C1C; }
table.sl tr.tt td { background: #F1F5F9; font-weight: 900; }
table.sl small { display: block; color: #64748B; font-size: 10px; font-weight: 700; }
.sum { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; margin-top: 10px; }
.sum div { border: 1px solid #D6DEE8; border-top: 3px solid #0B1F3A; border-radius: 8px; padding: 6px 10px; break-inside: avoid; }
.sum span { display: block; font-size: 10px; color: #64748B; }
.sum b { font-size: 15px; direction: ltr; unicode-bidi: isolate; }
.sum div.n { background: #FF6B57; border-color: #FF6B57; color: #fff; } .sum div.n span { color: #FFE4DE; }
td.mn { text-align: center; direction: ltr; white-space: nowrap; }
.foot { width: 55%; margin-right: auto; margin-top: 12px; break-inside: avoid; }
.empty { text-align: center; color: #64748B; padding: 14px; border: 1px dashed #CBD5E1; border-radius: 8px; }
"""


@dataclass
class PayslipPrint:
    """ما يحتاجه القالبان: نتيجة الحساب وخيارات الطباعة."""

    slip: Payslip
    show_words: bool = True              # إيصال: المبلغ بالحروف
    show_signatures: bool = True         # إيصال: سطور التوقيع
    show_summary: bool = True            # كشف الحساب: خانات البنود والصافي
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND


def fmt_date(day: dt.date | None) -> str:
    return day.strftime("%d/%m/%Y") if day else ""


def period_text(slip: Payslip) -> str:
    return f"من {fmt_date(slip.start)} إلى {fmt_date(slip.end)}"


def _page(doc: PayslipPrint, title: str, inner: str) -> str:
    slip = doc.slip
    when = doc.printed_at or dt.datetime.now()
    name = slip.employee.get("full_name") or ""
    footer = (f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {title} {name} {period_text(slip)}  "
              "|  صفحة ")
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head = (f"<div class=hd>{img}<div><h1>{esc(title)}</h1><small>{esc(period_text(slip))} — {esc(doc.brand)}</small>"
            f"</div><div class=sp></div><div class=no>كود {esc(slip.employee.get('id'))}</div></div>")
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(title)} {esc(name)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{inner}</div></body></html>")


def _cards(slip: Payslip, with_hire: bool) -> str:
    e = slip.employee
    items = [("اسم الموظف", e.get("full_name")), ("الرقم الوظيفي", e.get("employee_no")),
             ("القسم", e.get("department_name")), ("المهنة", e.get("profession_name")),
             ("نوع الموظف", e.get("employment_type_name")), ("الراتب خلال فترة: من", fmt_date(slip.start)),
             ("إلى", fmt_date(slip.end))]
    if with_hire:
        items.append(("تاريخ التعيين", fmt_date(e.get("hire_date"))))
    return "<div class=inf>" + "".join(
        f"<div><span>{esc(k)}</span>{esc(v if v not in (None, '') else '—')}</div>" for k, v in items) + "</div>"


def build_payslip_html(doc: PayslipPrint) -> str:
    slip = doc.slip
    earn = list(EARNINGS)
    ded: list[tuple[str, str] | None] = [*DEDUCTIONS, None]
    rows = ""
    for (ek, el), d in zip(earn, ded):
        note = f"<small>{esc(slip.basic_note())}</small>" if ek == "basic" and slip.multi_month else ""
        right = (f"<td class=d>{esc(d[1])}</td><td class=m>{money_text(slip.amounts[d[0]])}</td>" if d
                 else "<td></td><td class=m></td>")
        rows += f"<tr><td class=e>{esc(el)}{note}</td><td class=m>{money_text(slip.amounts[ek])}</td>{right}</tr>"
    rows += (f"<tr class=tt><td>إجمالي الاستحقاقات</td><td class=m>{money_text(slip.earnings)}</td>"
             f"<td>إجمالي الاستقطاعات</td><td class=m>{money_text(slip.deductions)}</td></tr>")
    words = (f"<div class=note><span>المبلغ بالحروف</span>{esc(slip.words())}</div>" if doc.show_words else "")
    signs = ("<div class=ln><span>استلمت المبلغ المذكور أعلاه — توقيع الموظف:</span><i></i><span>التاريخ:</span><i></i></div>"
             "<div class=ln><span>المحاسب:</span><i></i><span>المدير:</span><i></i></div>") if doc.show_signatures else ""
    inner = (f"<h3>بيانات الموظف</h3>{_cards(slip, True)}"
             "<h3>تفاصيل الراتب</h3><table class=sl><thead><tr><th colspan=2>الاستحقاقات</th>"
             f"<th colspan=2>الاستقطاعات</th></tr></thead><tbody>{rows}</tbody></table>"
             f"<div class=end><div class=endrow><div class=tot>صافي الراتب {money_text(slip.net)}</div>{words}</div></div>"
             f"{signs}")
    return _page(doc, "إيصال راتب", inner)


def build_statement_html(doc: PayslipPrint) -> str:
    slip = doc.slip
    summary = ""
    if doc.show_summary:
        boxes = [(label, slip.amounts[key]) for key, label in (*EARNINGS, *DEDUCTIONS)]
        summary = ("<div class=sum>" + "".join(f"<div><span>{esc(k)}</span><b>{money_text(v)}</b></div>" for k, v in boxes)
                   + f"<div class=n><span>صافي الراتب</span><b>{money_text(slip.net)}</b></div></div>")
    if slip.movements:
        body = "".join(
            f"<tr><td class=c>{m['entry_date']:%d-%m-%y}</td><td class=c>{esc(m['day_name'])}</td>"
            f"<td class=mn>{money_text(m['dr']) if m['dr'] else ''}</td>"
            f"<td class=mn>{money_text(m['cr']) if m['cr'] else ''}</td><td>{esc(m['statement'])}</td></tr>"
            for m in slip.movements)
        table = ("<table><thead><tr class=gap><th colspan=5></th></tr><tr><th>التاريخ</th><th>اليوم</th>"
                 f"<th>الاستحقاقات</th><th>الاستقطاعات</th><th>البيان</th></tr></thead><tbody>{body}</tbody></table>")
    else:
        table = "<div class=empty>لا توجد حركات للموظف في هذه الفترة.</div>"
    foot = "<table class='sl foot'><tbody>" + "".join(
        f"<tr{' class=tt' if i in (2, 4) else ''}><td>{esc(k)}</td><td class=m>{money_text(v)}</td></tr>"
        for i, (k, v) in enumerate(slip.summary_rows())) + "</tbody></table>"
    inner = f"{_cards(slip, False)}{summary}<h3>حركات الفترة ({len(slip.movements)})</h3>{table}{foot}"
    return _page(doc, "كشف حساب موظف", inner)


__all__ = ["PayslipPrint", "build_payslip_html", "build_statement_html", "fmt_date", "period_text"]
