"""قالب طباعة «طلب أجازة» بـHTML — تقرير الأكسس ``kash7`` بأقسامه، بأسلوب طباعة أحمد نور (``invoice_print``: ترويسة
كحلية بشريط مرجاني، وخانات بحافّة مرجانية، وجدول برأس كحلي، وتذييل «طُبع بواسطة … | صفحة x من y»).

```
 ┌ ترويسة كحلية: [شعار] طلب أجازة · التاريخ — A-H CODE ·························· [ رقم N ] ┐
 ■ يعبأ بواسطة الموظف: الاسم · رقم الهوية · التاريخ / الجنسية · القسم · الوظيفة · نوع الأجازة /
   البداية · النهاية · عدد الأيام · رقم الجوال / الملاحظات — والتعهّد وتوقيع طالب الأجازة
 ■ يعبأ من قبل الرئيس المباشر: موافق / غير موافق، البديل، العهد، التوقيعات
 ■ يعبأ من قبل إدارة الموارد البشرية: تاريخ بداية الخدمة · رصيد الأجازات · تاريخ آخر أجازة · الأيام الممنوحة ·
   تاريخ بداية الأجازة الفعلي — وملاحظات الإدارة
 ■ اعتماد السيد المدير العام
```

«رصيد الأجازات» = الرصيد حتى تاريخه المحفوظ مع القيد (``LeaveN`` في الأكسس)، و«تاريخ آخر أجازة» = بداية الأجازة
**السابقة** لهذه (قرار المستخدم 2026-12-11؛ الأكسس كان يطبع آخر أجازة مسجَّلة).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import base64

from app.config.paths import resource_root
from app.ui.common.invoice_print import BRAND, CORAL, CSS, NAVY, _css_string, cell_text, esc, logo_uri, stamp

# شعار المنشأة «مطبخ أكل الدار الشعبي» في ترويسة الطلب (طلب المستخدم 2026-12-11) بدل شعار البرنامج.
COMPANY_LOGO = resource_root() / "app" / "assets" / "company" / "company_logo.png"

PLEDGE = ("أتعهّد أنا الموقّع أدناه بأن أباشر مهام عملي بعد عودتي من الأجازة الممنوحة لي من الشركة، وعند تأخّري "
          "أتحمّل كافّة الإجراءات النظامية المتّبعة في الشركة.")

EXTRA_CSS = f"""
.hd img.co {{ width: auto; height: 74px; padding: 4px 8px; }}
h3 {{ color: {NAVY}; font-size: 14px; margin: 12px 0 6px; border-right: 4px solid {CORAL}; padding-right: 8px; }}
p.pl {{ margin: 8px 0 4px; line-height: 1.9; font-size: 12px; }}
.ln {{ display: flex; gap: 14px; align-items: flex-end; margin: 9px 0 0; font-size: 12px; }}
.ln span {{ white-space: nowrap; }}
.ln i {{ flex: 1; border-bottom: 1.5px dotted #94A3B8; height: 14px; min-width: 60px; }}
.bx {{ border: 1px solid #D6DEE8; border-radius: 8px; padding: 2px 12px 10px; break-inside: avoid; }}
.ck {{ display: inline-block; width: 12px; height: 12px; border: 1.5px solid {NAVY}; border-radius: 3px;
  vertical-align: middle; margin-left: 5px; }}
table.hr td {{ text-align: center; border: 1px solid #D6DEE8; padding: 8px 4px; font-size: 13px; }}
"""


@dataclass
class LeaveRequestPrint:
    """ما يحتاجه القالب (نصوص جاهزة)."""

    number: str
    date: str
    employee_cards: list[tuple[str, str]] = field(default_factory=list)   # يعبأ بواسطة الموظف
    notes: str | None = None
    hire_date: str = ""
    balance: str = ""
    last_leave: str = ""
    granted_days: str = ""
    actual_start: str = ""
    show_manager: bool = True                    # قسم «يعبأ من قبل الرئيس المباشر»
    show_hr: bool = True                         # قسم «يعبأ من قبل إدارة الموارد البشرية»
    show_approve: bool = True                    # «اعتماد السيد المدير العام»
    printed_by: str = ""
    printed_at: dt.datetime | None = None
    brand: str = BRAND


def company_logo_uri() -> str:
    """شعار المنشأة مدمجًا في الصفحة (وإن لم يوجد الملف: شعار البرنامج)."""
    try:
        data = base64.b64encode(COMPANY_LOGO.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return f"data:image/png;base64,{data}"


def _line(*parts: str) -> str:
    """سطر توقيعات: نصّ يليه خطّ منقّط (``…``)."""
    return "<div class=ln>" + "".join(f"<span>{esc(p)}</span><i></i>" for p in parts) + "</div>"


def build_leave_request_html(doc: LeaveRequestPrint) -> str:
    when = doc.printed_at or dt.datetime.now()
    footer_title = f"طلب أجازة رقم {doc.number}"
    footer = f"طُبع بواسطة: {doc.printed_by} — {stamp(when)}  |  {doc.brand} — {footer_title}  |  صفحة "
    company = company_logo_uri()
    logo = company or logo_uri()
    img = f"<img{' class=co' if company else ''} src='{logo}' alt=''>" if logo else ""
    head = (f"<div class=hd>{img}<div><h1>طلب أجازة</h1><small>{esc(doc.date)} — {esc(doc.brand)}</small></div>"
            f"<div class=sp></div><div class=no>رقم {esc(doc.number)}</div></div>")
    cards = "".join(f"<div><span>{esc(label)}</span>{esc(cell_text(value))}</div>" for label, value in doc.employee_cards)
    note = f"<div style='grid-column:span 4'><span>الملاحظات</span>{esc(cell_text(doc.notes))}</div>"
    employee = (f"<h3>يعبأ بواسطة الموظف</h3><div class=inf>{cards}{note}</div><p class=pl>{esc(PLEDGE)}</p>"
                + _line("توقيع طالب الأجازة:", "التاريخ:"))
    ck = "<b class=ck></b>"
    manager = ("<h3>يعبأ من قبل الرئيس المباشر</h3><div class=bx>"
               f"<div class=ln><span>{ck}موافق · Approved</span><span>اعتبارًا من:</span><i></i><span>وحتى:</span><i></i>"
               "<span>ولمدّة (&nbsp;&nbsp;&nbsp;&nbsp;) يوم</span></div>"
               f"<div class=ln><span>{ck}غير موافق · Not Approved</span><span>الأسباب · Reasons:</span><i></i></div>"
               f"<div class=ln><span>البديل · Replacement:</span><span>{ck}يحتاج · Required</span>"
               f"<span>{ck}لا يحتاج · Not Required</span></div>"
               + _line("اسم البديل · Replacement Name:", "التوقيع · Signature:")
               + _line("العهد المدرجة:", "يتمّ تسليمها لـ:")
               + _line("اسم الرئيس المباشر:", "مدير الإدارة:")
               + _line("التوقيع:", "التوقيع:") + "</div>")
    hr = ("<h3>يعبأ من قبل إدارة الموارد البشرية</h3><table class=hr><thead><tr><th>تاريخ بداية الخدمة</th>"
          "<th>رصيد الأجازات</th><th>تاريخ آخر أجازة</th><th>عدد الأيام الممنوحة</th><th>تاريخ بداية الأجازة الفعلي</th>"
          f"</tr></thead><tbody><tr><td>{esc(cell_text(doc.hire_date))}</td><td>{esc(cell_text(doc.balance))}</td>"
          f"<td>{esc(cell_text(doc.last_leave))}</td><td>{esc(cell_text(doc.granted_days))}</td>"
          f"<td>{esc(cell_text(doc.actual_start))}</td></tr></tbody></table>"
          + _line("ملاحظات إدارة الموارد البشرية:") + _line("إدارة الموارد البشرية:"))
    approve = "<h3>اعتماد السيد المدير العام</h3>" + _line("الاسم:", "التوقيع:")
    css = CSS.replace("{FOOTER}", _css_string(footer)) + EXTRA_CSS
    return (f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>{esc(footer_title)}</title>"
            f"<style>{css}</style></head><body>{head}<div class=wrap>{employee}{manager if doc.show_manager else ''}{hr if doc.show_hr else ''}"
            f"{approve if doc.show_approve else ''}</div>"
            "</body></html>")


__all__ = ["LeaveRequestPrint", "build_leave_request_html", "company_logo_uri", "COMPANY_LOGO", "PLEDGE"]
