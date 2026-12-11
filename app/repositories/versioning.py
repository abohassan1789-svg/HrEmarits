"""حماية التعديل المتزامن (Optimistic Locking) في أوامر SQL — منقولة من Itec.

كلّ أمر UPDATE / DELETE يأتي من شاشة يأخذ ``expected_version`` (الإصدار الذي فتحت به الشاشة السجلّ):

* ``None`` = دون تحقّق (للأوامر الداخلية).
* رقم = لا يُنفَّذ الأمر إلا إذا كان ``row_version`` ما زال كما هو؛ فإن حفظ جهاز آخر قبلك لم يتأثّر أيّ صفّ
  (``rowcount = 0``) وتُطلق الخدمة ``ConcurrentEditError``.

ويزيد الإصدار داخل القاعدة نفسها (المُشغِّل ``core.bump_row_version``)، ولا يكتبه البرنامج بيده أبدًا.
"""

from __future__ import annotations

from typing import Any


def version_clause(expected_version: int | None, column: str = "row_version") -> tuple[str, list[Any]]:
    """يُعيد ``(" AND row_version = %s", [N])``، أو ``("", [])`` إذا لم يُطلب تحقّق."""
    if expected_version is None:
        return "", []
    return f" AND {column} = %s", [int(expected_version)]
