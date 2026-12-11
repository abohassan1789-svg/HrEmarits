"""تشفير كلمة مرور قاعدة البيانات (على غرار Itec).

لا تُكتب كلمة المرور على القرص نصًّا صريحًا أبدًا. والناتج نصّ يصف نفسه:

* ``dpapi:<base64>`` — Windows DPAPI على مستوى الجهاز (يستطيع أيّ مستخدم على الجهاز نفسه فكّه،
  ولا يستطيع أحد فكّه على جهاز آخر).
* ``plain:<base64>`` — احتياط أخير إذا لم يتوافر DPAPI (ليس تشفيرًا بل تمويه فقط، ويُسجَّل تحذير).

تميّز :func:`decrypt` بالبادئة، وإذا جاء النصّ بلا بادئة عدّته نصًّا قديمًا صريحًا.
"""

from __future__ import annotations

import base64
import logging
import os

logger = logging.getLogger(__name__)

DPAPI_PREFIX = "dpapi:"
PLAIN_PREFIX = "plain:"
_CRYPTPROTECT_LOCAL_MACHINE = 0x4


def dpapi_available() -> bool:
    return os.name == "nt"


def _dpapi_crypt(data: bytes, encrypt: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    func = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    ok = func(
        ctypes.byref(blob_in), None, None, None, None,
        _CRYPTPROTECT_LOCAL_MACHINE, ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError("فشل تشفير/فكّ تشفير DPAPI")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def encrypt(secret: str | None) -> str:
    raw = (secret or "").encode("utf-8")
    if dpapi_available():
        try:
            return DPAPI_PREFIX + base64.b64encode(_dpapi_crypt(raw, encrypt=True)).decode("ascii")
        except OSError as exc:
            logger.warning("DPAPI غير متاح (%s) — ستُخزَّن كلمة المرور مموّهة فقط.", exc)
    logger.warning("كلمة المرور مخزَّنة بترميز base64 فقط (لا يتوافر DPAPI على هذا الجهاز).")
    return PLAIN_PREFIX + base64.b64encode(raw).decode("ascii")


def decrypt(token: str | None) -> str:
    if not token:
        return ""
    if token.startswith(DPAPI_PREFIX):
        return _dpapi_crypt(base64.b64decode(token[len(DPAPI_PREFIX):]), encrypt=False).decode("utf-8")
    if token.startswith(PLAIN_PREFIX):
        return base64.b64decode(token[len(PLAIN_PREFIX):]).decode("utf-8")
    return token


def is_encrypted(token: str | None) -> bool:
    return bool(token) and token.startswith((DPAPI_PREFIX, PLAIN_PREFIX))
