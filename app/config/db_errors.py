"""تحويل أخطاء PostgreSQL / psycopg إلى رسائل عربية واضحة (على غرار Itec).

* أخطاء الاتصال: الخادم غير متاح / بيانات الدخول خاطئة / القاعدة غير موجودة.
* أخطاء التشغيل: تكرار قيمة، سجلّ مرتبط به، قيمة مطلوبة، شرط غير متحقّق…

تُحذَف كلمة المرور من أيّ رسالة قبل عرضها.
"""

from __future__ import annotations

_UNREACHABLE_MARKERS = (
    "timeout expired",
    "connection timeout",
    "timed out",
    "could not connect",
    "connection refused",
    "could not translate host name",
    "name or service not known",
    "no route to host",
    "network is unreachable",
    "host is unreachable",
    "could not receive data from server",
    "server closed the connection unexpectedly",
    "connection is lost",
    "the connection is closed",
)


def _scrub(text: str, password: str) -> str:
    return text.replace(password, "******") if password else text


def is_missing_database(exc: BaseException) -> bool:
    low = str(exc).lower()
    return getattr(exc, "sqlstate", None) == "3D000" or ("database" in low and "does not exist" in low)


def describe_connection_error(
    exc: BaseException,
    *,
    host: str = "",
    port: int | str = "",
    db_name: str = "",
    password: str = "",
    fallback_prefix: str = "تعذّر الاتصال بقاعدة البيانات",
) -> str:
    sqlstate = getattr(exc, "sqlstate", None)
    text = _scrub(str(exc), password)
    low = text.lower()

    if sqlstate in {"28P01", "28000"} or "password authentication failed" in low \
            or "authentication failed" in low or "no password supplied" in low:
        return "بيانات دخول قاعدة البيانات غير صحيحة: اسم المستخدم أو كلمة المرور خاطئة."

    if is_missing_database(exc):
        return (
            f"قاعدة البيانات «{db_name or '؟'}» غير موجودة على الخادم.\n"
            "تأكّد من اسم قاعدة البيانات في إعدادات الاتصال."
        )

    if sqlstate is None and any(marker in low for marker in _UNREACHABLE_MARKERS):
        where = f" ({host}:{port})" if host else ""
        return (
            f"تعذّر الوصول إلى خادم قاعدة بيانات PostgreSQL{where}.\n"
            "تحقّق من الآتي:\n"
            f"• عنوان الخادم في إعدادات الاتصال (الحالي: {host or 'غير محدّد'}).\n"
            "• أنّ خدمة PostgreSQL تعمل على الخادم.\n"
            "• أنّ جدار الحماية (Firewall) يسمح بالاتصال.\n"
            f"• أنّ المنفذ {port or 5432} مفتوح وأنّ الجهاز متصل بالشبكة."
        )

    return f"{fallback_prefix}:\n{text}"


# أخطاء التشغيل بحسب SQLSTATE
_OPERATION_MESSAGES = {
    "23505": "هذه القيمة مسجّلة من قبل ولا يجوز تكرارها.",
    "23503": "لا يمكن المتابعة: هذا السجلّ مرتبط ببيانات أخرى (أو يشير إلى سجلّ غير موجود).",
    "23502": "يوجد بيان مطلوب لم يُملأ بعد.",
    "23514": "توجد قيمة مخالفة لشروط البيانات.",
    "22001": "النصّ أطول من المسموح.",
    "22003": "الرقم أكبر من المسموح.",
    "22007": "صيغة التاريخ أو الوقت غير صحيحة.",
    "22008": "التاريخ أو الوقت خارج النطاق المسموح.",
    "22P02": "توجد قيمة مكتوبة بصيغة غير صحيحة.",
    "40001": "حدث تعارض مع جهاز آخر يعدّل البيانات نفسها في اللحظة نفسها — أعد المحاولة.",
    "40P01": "حدث تعارض مع جهاز آخر يعدّل البيانات نفسها في اللحظة نفسها — أعد المحاولة.",
    "55P03": "هذا السجلّ مستخدَم من جهاز آخر الآن — أعد المحاولة بعد قليل.",
    "57014": "أُلغيت العملية لأنها استغرقت وقتًا أطول من المسموح.",
    "25P03": "أُغلق الاتصال بالقاعدة لأنّ عملية ظلّت مفتوحة مدّة طويلة دون نشاط — أعد المحاولة.",
    "57P01": "انقطع الاتصال بالخادم — أعد المحاولة (يعيد البرنامج الاتصال تلقائيًّا).",
    "42501": "ليس لمستخدم قاعدة البيانات صلاحية على هذه العملية.",
}

_DROPPED_MARKERS = ("server closed the connection unexpectedly", "consuming input failed",
                    "connection is lost", "the connection is closed")
_DROPPED_MESSAGE = ("انقطع الاتصال بالخادم في أثناء العملية — أعد المحاولة (يعيد البرنامج الاتصال تلقائيًّا).\n"
                    "إذا تكرّرت الرسالة فتأكّد من أنّ الجهاز متصل بالشبكة وأنّ الخادم يعمل.")


def describe_db_error(exc: BaseException, *, password: str = "") -> str:
    """رسالة عربية لأيّ خطأ في قاعدة البيانات في أثناء العمل العادي."""
    sqlstate = getattr(exc, "sqlstate", None)
    diag = getattr(exc, "diag", None)

    if sqlstate == "P0001":                         # رسائل المشغّلات (Triggers) مكتوبة بالعربية أصلًا
        primary = getattr(diag, "message_primary", None) or str(exc)
        return _scrub(primary, password)

    if sqlstate in _OPERATION_MESSAGES:
        message = _OPERATION_MESSAGES[sqlstate]
        constraint = getattr(diag, "constraint_name", None)
        if constraint:
            message += f"\n(القيد: {constraint})"
        return message

    if sqlstate is None and any(marker in str(exc).lower() for marker in _DROPPED_MARKERS):
        return _DROPPED_MESSAGE

    if sqlstate is None or str(sqlstate).startswith("08"):
        return describe_connection_error(exc, password=password)

    return "حدث خطأ في قاعدة البيانات:\n" + _scrub(str(exc), password)
