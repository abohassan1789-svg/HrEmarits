"""الاتصال بقاعدة البيانات (psycopg 3) — على غرار Itec.

* إعدادات الاتصال من ملف الاتصال فقط (``connection_config``) — لا كلمة مرور في متغيّرات البيئة ولا في ‎.env.
* اتصال واحد بوضع autocommit يُعاد فتحه إذا انقطع (مهلة الاتصال 5 ثوانٍ).
* يُفتح كلّ اتصال بمهلات مناسبة للعمل على الشبكة:
  ``lock_timeout`` 5 ثوانٍ · ``statement_timeout`` 30 ثانية · ``idle_in_transaction_session_timeout`` دقيقة،
  مع TCP keepalive ليُكتشَف الاتصال المنقطع سريعًا.
* إذا انقطع الاتصال، تُعاد **أوامر القراءة** (``SELECT``/``SHOW`` خارج المعاملة) تلقائيًّا مرّة واحدة على اتصال جديد.
  أمّا الكتابة فلا تُعاد أبدًا — ويجب أن تكون داخل ``db.atomic()``.
* ``with db.atomic() as tx:`` لأيّ عملية تحتاج إلى عدّة أوامر تُنفَّذ كلّها أو لا يُنفَّذ أيّ منها.
* تُعاد الصفوف على هيئة dict.

في هذه المرحلة (التأسيس) ما زالت القاعدة فارغة بلا أيّ جدول؛ وستُنشأ الجداول في المرحلتين 6 و7.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator, Sequence

import psycopg
from psycopg.rows import dict_row

from app import APP_DIRNAME
from app.config import connection_config as cc

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 5
LOCK_TIMEOUT_MS = 5_000
STATEMENT_TIMEOUT_MS = 30_000
IDLE_IN_TX_TIMEOUT_MS = 60_000
KEEPALIVE = {"keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10, "keepalives_count": 3}
_READ_PREFIXES = ("select", "show")
APPLICATION_NAME = APP_DIRNAME

Params = Sequence[Any] | dict[str, Any] | None


def session_options() -> str:
    """إعدادات كلّ اتصال (المهلات) — تُرسَل مع الاتصال نفسه (``-c name=value``)."""
    return (f"-c lock_timeout={LOCK_TIMEOUT_MS} -c statement_timeout={STATEMENT_TIMEOUT_MS} "
            f"-c idle_in_transaction_session_timeout={IDLE_IN_TX_TIMEOUT_MS}")


def is_read_only(query: Any) -> bool:
    """هل هو أمر قراءة فقط (تجوز إعادته بأمان إذا انقطع الاتصال)؟ — SELECT / SHOW نصًّا عاديًّا."""
    return isinstance(query, str) and query.lstrip().lower().startswith(_READ_PREFIXES)


class Database:
    def __init__(self, profile: cc.ConnectionProfile | None = None) -> None:
        self.profile = profile or cc.load() or cc.ConnectionProfile()
        self._conn: psycopg.Connection | None = None

    # ---- الاتصال ----------------------------------------------------------
    def connect_kwargs(self) -> dict[str, Any]:
        return {
            **self.profile.conninfo(),
            "connect_timeout": CONNECT_TIMEOUT_SECONDS,
            "application_name": APPLICATION_NAME,
            "options": session_options(),
            **KEEPALIVE,
        }

    def connection(self) -> psycopg.Connection:
        if self._conn is None or self._conn.closed or self._conn.broken:
            self._conn = psycopg.connect(row_factory=dict_row, autocommit=True, **self.connect_kwargs())
            logger.info("اتصال جديد بالقاعدة %s على %s:%s",
                        self.profile.db_name, self.profile.server_address, self.profile.server_port)
        return self._conn

    def close(self) -> None:
        if self._conn is not None and not self._conn.closed:
            self._conn.close()
        self._conn = None

    def _lost(self, conn: psycopg.Connection) -> bool:
        if conn.closed or conn.broken:
            self.close()
            return True
        return False

    def _run(self, fn, query: Any = None):  # noqa: ANN001
        conn = self.connection()
        try:
            return fn(conn)
        except psycopg.OperationalError:
            if self._lost(conn) and is_read_only(query):
                logger.warning("انقطع الاتصال بالقاعدة — تُعاد القراءة على اتصال جديد")
                return fn(self.connection())
            raise

    # ---- أوامر سريعة (كلّ أمر على حدة) --------------------------------------
    def execute(self, query: Any, params: Params = None) -> int:
        return self._run(lambda c: c.execute(query, params).rowcount)

    def fetch_all(self, query: Any, params: Params = None) -> list[dict[str, Any]]:
        return self._run(lambda c: c.execute(query, params).fetchall(), query)

    def fetch_one(self, query: Any, params: Params = None) -> dict[str, Any] | None:
        return self._run(lambda c: c.execute(query, params).fetchone(), query)

    def fetch_value(self, query: Any, params: Params = None) -> Any:
        row = self.fetch_one(query, params)
        return next(iter(row.values())) if row else None

    def execute_script(self, sql: str) -> None:
        """نصّ برمجي يضمّ عدّة أوامر (دون معاملات)."""
        self._run(lambda c: c.execute(sql))

    # ---- Transactions ---------------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[psycopg.Cursor]:
        """كتلة معاملة (transaction): إمّا أن تُنفَّذ أوامرها كلّها وإمّا أن يُتراجَع عنها كلّها."""
        conn = self.connection()
        try:
            with conn.transaction():
                with conn.cursor() as cur:
                    yield cur
        except psycopg.OperationalError:
            self._lost(conn)
            raise

    @contextmanager
    def atomic(self) -> Iterator["Tx"]:
        with self.transaction() as cur:
            yield Tx(cur)

    # ---- معلومات ----------------------------------------------------------
    def server_version(self) -> str:
        return str(self.fetch_value("SHOW server_version") or "")


class Tx:
    """أوامر داخل معاملة (transaction) مفتوحة (بواجهة ``Database`` نفسها)."""

    def __init__(self, cursor: psycopg.Cursor) -> None:
        self.cursor = cursor

    def execute(self, query: Any, params: Params = None) -> int:
        return self.cursor.execute(query, params).rowcount

    def fetch_all(self, query: Any, params: Params = None) -> list[dict[str, Any]]:
        return self.cursor.execute(query, params).fetchall()

    def fetch_one(self, query: Any, params: Params = None) -> dict[str, Any] | None:
        return self.cursor.execute(query, params).fetchone()

    def fetch_value(self, query: Any, params: Params = None) -> Any:
        row = self.fetch_one(query, params)
        return next(iter(row.values())) if row else None


Executor = Database | Tx

_default: Database | None = None


def get_db() -> Database:
    """القاعدة المشتركة للبرنامج كلّه."""
    global _default
    if _default is None:
        _default = Database()
    return _default


def reset_db() -> None:
    """بعد تغيير ملف الاتصال: نُغلق الاتصال ونبدأ من جديد بالإعدادات الجديدة."""
    global _default
    if _default is not None:
        _default.close()
    _default = None
