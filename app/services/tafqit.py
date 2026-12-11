"""التفقيط (المبلغ كتابةً) — منقول حرفيًّا من دالّة الأكسس ``NoToTxt`` (الوحدة ``KMA-Tafqit``).

* يُستعمل في شاشة «الإيصال» («المبلغ كتابةً») وفي طباعة سند الصرف (``PrintSand``، المرحلة 9-ب) بالنصّ نفسه:
  ``NoToTxt([Amount], DLookUp("[r]","sd"), DLookUp("[h]","sd")) & " لا غير"``.
* **لا يُصحَّح فيه شيء** (القاعدة 2: الحسابات كما في الأكسس): المسافة في أوّل النصّ («ReMark»)، و«ثلاثمائة وعشرة
  ألف»، و«إثنى عشر»، و« عشر» بمسافة، كلّها كما تكتبها الدالّة.
* ``Format(TheNo, "000000000000.00")`` في VBA يقرّب النصف إلى الأعلى (لا تقريب المصرفيّين)، فيُقرَّب هنا كذلك.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

# MyArry1 / MyArry2 / MyArry3 في الدالّة
_HUNDREDS = ("", "مائة", "مائتان", "ثلاثمائة", "أربعمائة", "خمسمائة", "ستمائة", "سبعمائة", "ثمانمائة", "تسعمائة")
_TENS = ("", " عشر", "عشرون", "ثلاثون", "أربعون", "خمسون", "ستون", "سبعون", "ثمانون", "تسعون")
_ONES = ("", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة")
_AND = " و"
SUFFIX = " لا غير"


def no_to_txt(number: Any, currency: str, sub_currency: str) -> str:
    """``NoToTxt(TheNo, MyCur, MySubCur)`` كما هي سطرًا سطرًا."""
    value = float(number or 0)
    if value > 999999999999:
        return ""
    if value < 0:
        value = -value
        remark = "يتبقى لكم "
    else:
        remark = " "
    if value == 0:
        return "صفر"
    digits = format(Decimal(repr(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "015.2f")
    billion = million = thousand = hundred = fraction = ""
    my11 = my12 = ""
    i = 0
    while i < 15:
        group = digits[i:i + 3] if i < 12 else "0" + digits[i + 1:i + 3]
        if int(group) > 0:
            my100 = _HUNDREDS[int(group[0])]
            my1 = _ONES[int(group[2])]
            my10 = _TENS[int(group[1])]
            last_two = int(group[1:3])
            if last_two == 11:
                my11 = "إحدى عشر"
            if last_two == 12:
                my12 = "إثنى عشر"
            if last_two == 10:
                my10 = "عشرة"
            if int(group[0]) > 0 and last_two > 0:
                my100 += _AND
            if int(group[2]) > 0 and int(group[1]) > 1:
                my1 += _AND
            text = my100 + my1 + my10
            if group[2] == "1" and group[1] == "1":
                text = my100 + my11
                if group[0] == "0":
                    text = my11
            if group[2] == "2" and group[1] == "1":
                text = my100 + my12
                if group[0] == "0":
                    text = my12
            whole = int(group)
            if i == 0 and text:
                if whole > 10:
                    billion = text + " مليار"
                else:
                    billion = text + " مليارات"
                    if whole == 2:
                        billion = " ملياران"      # في الأكسس سطران متتاليان والأخير هو النافذ
            if i == 3 and text:
                if whole > 10:
                    million = text + " مليون"
                else:
                    million = text + " ملايين"
                    if whole == 1:
                        million = " مليون"
                    if whole == 2:
                        million = " مليونان"
            if i == 6 and text:
                if whole > 10:
                    thousand = text + " ألف"
                else:
                    thousand = text + " آلاف"
                    if group[2] == "1":
                        thousand = " ألف"
                    if group[2] == "2":
                        thousand = " ألفان"
            if i == 9 and text:
                hundred = text
            if i == 12 and text:
                fraction = text
        i += 3
    if billion and (million or thousand or hundred):
        billion += _AND
    if million and (thousand or hundred):
        million += _AND
    if thousand and hundred:
        thousand += _AND
    if fraction:
        if billion or million or thousand or hundred:
            return remark + billion + million + thousand + hundred + " " + currency + _AND + fraction + " " + sub_currency
        return remark + fraction + " " + sub_currency
    return remark + billion + million + thousand + hundred + " " + currency


def amount_in_words(number: Any, currency: str, sub_currency: str) -> str:
    """نصّ سند الصرف: ``NoToTxt(...) & " لا غير"``."""
    return no_to_txt(number, currency, sub_currency) + SUFFIX


__all__ = ["SUFFIX", "amount_in_words", "no_to_txt"]
