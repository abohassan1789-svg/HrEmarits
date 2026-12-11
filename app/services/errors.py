"""أخطاء قواعد العمل — رسالتها بالعربية وتُعرض للمستخدم كما هي."""


class BusinessError(Exception):
    """خطأ متوقَّع (بيانات ناقصة، أو ممنوع، أو مكرَّر…) — وليس خللًا برمجيًّا."""


class PermissionDenied(BusinessError):
    """ليس للمستخدم صلاحية على العملية."""

    def __init__(self, message: str = "ليس لديك صلاحية لتنفيذ هذه العملية.") -> None:
        super().__init__(message)


class ConcurrentEditError(BusinessError):
    """عُدِّل السجلّ (أو حُذف) من جهاز آخر بعد أن فتحته الشاشة (Optimistic Locking).

    تتضمّن الرسالة من عدّل ومتى (من ``sec.audit_log``)، وتبقى الشاشة في وضع التعديل بما كتبه المستخدم.
    """

    def __init__(self, message: str, *, deleted: bool = False, changed_by: str | None = None,
                 changed_at=None, device: str | None = None) -> None:  # noqa: ANN001 - datetime
        super().__init__(message)
        self.deleted = deleted
        self.changed_by = changed_by
        self.changed_at = changed_at
        self.device = device
