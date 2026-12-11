"""حماية التعديل المتزامن (Optimistic Locking) — منقولة من Itec.

* تحفظ الشاشة ``row_version`` الذي فتحت به السجلّ، وترسله مع «حفظ» و«حذف» (``expected_version``).
* داخل المعاملة تقفل الخدمة الصفّ (``FOR UPDATE``) ← ``guard.check`` يقارن الإصدار
  ← ثم يُنفَّذ UPDATE / DELETE بشرط ``AND row_version = …`` ← و``guard.ensure`` إن لم يتأثّر أيّ صفّ.
* أيّ اختلاف = ``ConcurrentEditError`` برسالة عربية فيها من عدّل ومتى ومن أيّ جهاز (من ``sec.audit_log``)،
  ولا يُحفظ شيء ولا يُحذف شيء.

``expected_version``:

* ``None`` = دون تحقّق (للأوامر الداخلية).
* ``0`` = «رأت الشاشة أنّ السجلّ غير موجود»؛ فإن سجّله جهاز آخر في الأثناء فهو تعارض أيضًا.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.database.db import Database, Executor, get_db
from app.repositories.audit_repository import AuditRepository
from app.services.errors import ConcurrentEditError

LRI, PDI = "⁦", "⁩"           # عزل النصّ الإنجليزي والأرقام حتى لا ينقلب داخل الجملة العربية
REFRESH_HINT = "اضغط «تحديث» ثم عدِّل من جديد."


def _ltr(text: Any) -> str:
    return f"{LRI}{text}{PDI}"


def _when(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone().strftime("%d/%m/%Y %H:%M")
    return str(value or "")


def conflict_message(change: dict | None, deleted: bool = False) -> str:
    """«عُدِّل هذا السجلّ من جهاز آخر (المستخدم، الوقت) — اضغط «تحديث» ثم عدِّل من جديد.»"""
    head = "حُذف هذا السجلّ من جهاز آخر" if deleted else "عُدِّل هذا السجلّ من جهاز آخر"
    change = change or {}
    parts = [_ltr(v) for v in (change.get("username"), _when(change.get("occurred_at"))) if v]
    who = f" ({'، '.join(parts)})" if parts else ""
    tail = "اضغط «تحديث»." if deleted else REFRESH_HINT
    text = f"{head}{who} — {tail}"
    if change.get("device_name"):          # في سطر مستقلّ حتى لا يُربك اسمُ الجهاز الإنجليزي الجملةَ
        text += f"\nالجهاز: {_ltr(change['device_name'])}"
    return text


class ConcurrencyGuard:
    def __init__(self, db: Database | None = None, audit: AuditRepository | None = None) -> None:
        self.audit = audit or AuditRepository(db or get_db())

    def conflict(self, ex: Executor, entity: str, entity_id: Any, actions: tuple[str, ...] | None = None,
                 deleted: bool | None = None) -> ConcurrentEditError:
        """الخطأ برسالته (من ومتى، من آخر سطر في سجلّ التعديلات لهذا السجلّ)."""
        change = self.audit.last_change(entity, entity_id, actions, ex=ex)
        if deleted is None:
            deleted = bool(change and change["action"] == "delete")
        elif deleted:
            change = self.audit.last_change(entity, entity_id, ("delete",), ex=ex) or change
        return ConcurrentEditError(conflict_message(change, deleted), deleted=deleted,
                                   changed_by=(change or {}).get("username"),
                                   changed_at=(change or {}).get("occurred_at"),
                                   device=(change or {}).get("device_name"))

    def check(self, ex: Executor, row: dict | None, expected_version: int | None, *, entity: str,
              entity_id: Any, field: str = "row_version", actions: tuple[str, ...] | None = None) -> None:
        """هل ما زال الصفّ (المقفول ``FOR UPDATE``) على الإصدار الذي فتحت به الشاشة السجلّ؟"""
        if expected_version is None:
            return
        expected = int(expected_version)
        if row is None:
            if expected == 0:
                return
            raise self.conflict(ex, entity, entity_id, deleted=True)
        if expected == 0 or int(row[field]) != expected:
            raise self.conflict(ex, entity, entity_id, actions, deleted=False)

    def ensure(self, ex: Executor, affected: int, expected_version: int | None, *, entity: str,
               entity_id: Any, actions: tuple[str, ...] | None = None) -> None:
        """بعد ``UPDATE/DELETE … AND row_version = …``: إن لم يتأثّر أيّ صفّ فقد سبقك جهاز آخر."""
        if expected_version is not None and not affected:
            raise self.conflict(ex, entity, entity_id, actions)
