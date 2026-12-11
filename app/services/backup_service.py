"""النسخ الاحتياطي لقاعدة البيانات — منقول من برنامج HrGAD كما هو (طلب المستخدم 2026-12-03).

ينشئ نسخة احتياطية **ملفّ SQL نصّيًّا** بـ``pg_dump`` ويسجّل كلّ محاولة (ناجحة أو فاشلة) في ``core.backup_logs``.

القواعد (ضيّقة عمدًا — لا تمسّ هذه الوحدة شيئًا آخر):

* المخرَج دائمًا ملفّ ``.sql`` نصّي (``pg_dump --format plain``)؛ لا صيغ أخرى ولا نسخ لملفّات القاعدة.
* الاتصال من ملف الاتصال نفسه (``connection_config``) — لا شيء مكتوب في الكود.
* كلمة المرور تصل إلى ``pg_dump`` بالمتغيّر ``PGPASSWORD`` فقط — لا في سطر الأوامر ولا في السجلّ ولا في الشاشة.
* النسخة عند الفتح وعند الإغلاق **لا ترفع خطأً أبدًا** فلا تمنع فتح البرنامج ولا إغلاقه؛ والنسخة اليدوية
  تُعيد نتيجة تعرض منها الشاشة رسالة واضحة.
* **نسخة تلقائية عند كلّ فتح وعند كلّ إغلاق** (حسب الإعداد) — لا «مرّة في اليوم» (قرار المستخدم 2026-12-09).
* **كلّ نسخة تُفحَص بعد إنشائها** (:func:`verify_backup_file`): الملف موجود في مجلّد النسخ وغير فارغ، وفي آخره
  علامة اكتمال ``pg_dump`` («PostgreSQL database dump complete»)؛ وإلا فهي فاشلة ويُحذف ملفّها الناقص.
* الحذف مقصور على ملفّات ``.sql`` الموجودة **مباشرةً داخل مجلّد النسخ** — فلا يمكن أن تحذف هذه الوحدة أيّ بيانات.

المسارات (على مستوى الجهاز، كملف الاتصال):

* الإعدادات ``%ProgramData%\\AHCODE_HR\\backup_settings.json``:
  ``backup_on_startup`` · ``backup_on_shutdown`` · ``max_backups`` (0 = بلا حدّ) · ``backup_dir`` (يكتبه المثبّت).
* مجلّد النسخ: ``backup_dir`` من الإعدادات، وإلا ``%ProgramData%\\AHCODE_HR\\Backups``. **يختاره المستخدم مرّة
  واحدة** (قرار المستخدم 2026-12-03): في صفحة المثبّت عند أوّل تثبيت، أو يسأله البرنامج بعد الدخول إن لم يكن مختارًا؛
  ثم يغيّره متى شاء بزرّ «تغيير مجلّد النسخ» في شاشة النسخ الاحتياطي (والتحديث لا يغيّره).
* ``pg_dump``: من ``PATH``، ثم أعلى إصدار PostgreSQL مثبّت على الجهاز، ثم النسخة المرفقة بالبرنامج
  (``<مجلّد البرنامج>\\pgtools\\pg_dump.exe``) لأجهزة الشبكة التي ليس عليها PostgreSQL.
* للاختبارات: ``AHHR_BACKUP_DIR`` و``AHHR_BACKUP_SETTINGS_PATH`` و``AHHR_PG_DUMP_PATH``.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.config import connection_config as cc
from app.config.paths import app_root, machine_data_dir

# ---- الثوابت ------------------------------------------------------------------
BACKUP_TYPE_MANUAL = "manual"
BACKUP_TYPE_STARTUP = "startup"
BACKUP_TYPE_SHUTDOWN = "shutdown"
BACKUP_TYPES: tuple[str, ...] = (BACKUP_TYPE_MANUAL, BACKUP_TYPE_STARTUP, BACKUP_TYPE_SHUTDOWN)

STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"

BACKUP_FILE_EXTENSION = "sql"
BACKUP_DIR_NAME = "Backups"
SETTINGS_FILE_NAME = "backup_settings.json"

DEFAULT_BACKUP_ON_STARTUP = True
DEFAULT_BACKUP_ON_SHUTDOWN = True
DEFAULT_MAX_BACKUPS = 20          # 0 (أو أقلّ) = الاحتفاظ بكلّ النسخ

ENV_BACKUP_DIR = "AHHR_BACKUP_DIR"
ENV_SETTINGS_PATH = "AHHR_BACKUP_SETTINGS_PATH"
ENV_PG_DUMP_PATH = "AHHR_PG_DUMP_PATH"

_CREATE_NO_WINDOW = 0x08000000    # لا تظهر شاشة أوامر سوداء أثناء النسخ

# المشغّل يُعيد ``(رمز الخروج، رسالة الخطأ)``؛ ويُستبدل في الاختبارات.
DumpRunner = Callable[[list[str], dict[str, str]], "tuple[int, str]"]


class BackupError(Exception):
    """فشل في النسخ برسالة عربية واضحة للمستخدم."""


@dataclass(frozen=True)
class BackupResult:
    success: bool
    backup_type: str
    file_name: str
    file_path: str
    error_message: str | None = None
    log_id: int | None = None


def _default_dump_runner(command: list[str], env: dict[str, str]) -> tuple[int, str]:
    """يشغّل pg_dump ويُعيد ``(رمز الخروج، رسالة الخطأ)``."""
    proc = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0)
    return proc.returncode, proc.stderr or ""


DUMP_COMPLETE_MARK = "PostgreSQL database dump complete"
_VERIFY_TAIL_BYTES = 64 * 1024     # العلامة في آخر الملف (يتبعها في pg_dump 18 سطر \unrestrict فقط)


def verify_backup_file(path: str | os.PathLike[str]) -> str | None:
    """فحص النسخة بعد إنشائها: ``None`` إن كانت سليمة، وإلا سبب الفشل بالعربية.

    سليمة = الملف موجود، وغير فارغ، وفي آخره علامة اكتمال pg_dump — فالنسخة التي انقطعت في منتصفها (انقطاع الشبكة،
    امتلاء القرص، إغلاق الجهاز) لا تُحسب ناجحة."""
    file = Path(path)
    if not file.is_file():
        return "لم يُنشأ ملف النسخة الاحتياطية في مجلّد النسخ."
    size = file.stat().st_size
    if size == 0:
        return "ملف النسخة الاحتياطية فارغ."
    with file.open("rb") as handle:
        handle.seek(max(0, size - _VERIFY_TAIL_BYTES))
        tail = handle.read().decode("utf-8", errors="replace")
    if DUMP_COMPLETE_MARK not in tail:
        return "ملف النسخة الاحتياطية غير مكتمل (لا توجد في آخره علامة اكتمال pg_dump)."
    return None


def default_settings_path() -> Path:
    return Path(os.getenv(ENV_SETTINGS_PATH) or (machine_data_dir() / SETTINGS_FILE_NAME))


def default_backup_dir() -> Path:
    return machine_data_dir() / BACKUP_DIR_NAME


def bundled_tool(name: str) -> Path:
    """أداة PostgreSQL المرفقة بالبرنامج (``pgtools``) بجوار ملف التشغيل."""
    return app_root() / "pgtools" / name


def local_pg_tools(name: str) -> list[Path]:
    """الأداة من PostgreSQL المثبّت على الجهاز (من PATH ثم ``Program Files``) — الإصدار الأعلى أوّلًا؛
    فـpg_dump الأحدث ينسخ خادمًا أقدم، والعكس لا."""
    found: list[Path] = []
    on_path = shutil.which(name.removesuffix(".exe"))
    if on_path:
        found.append(Path(on_path))
    program_dirs = [os.environ.get("ProgramFiles", r"C:\Program Files"),
                    os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                    os.environ.get("ProgramW6432", r"C:\Program Files")]
    candidates: list[str] = []
    for base in filter(None, dict.fromkeys(program_dirs)):
        candidates.extend(glob.glob(os.path.join(base, "PostgreSQL", "*", "bin", name)))

    def _version(path: str) -> float:
        parts = Path(path).parts
        try:
            return float(parts[parts.index("PostgreSQL") + 1])
        except (ValueError, IndexError):
            return -1.0

    for path in sorted((p for p in candidates if os.path.isfile(p)), key=_version, reverse=True):
        if Path(path) not in found:
            found.append(Path(path))
    return found


class BackupService:
    def __init__(self, repository: Any | None = None, backup_dir: str | os.PathLike[str] | None = None,
                 pg_dump_path: str | None = None, settings_path: str | os.PathLike[str] | None = None,
                 dump_runner: DumpRunner | None = None,
                 profile: cc.ConnectionProfile | None = None) -> None:
        self._repository = repository
        self.settings_path = Path(settings_path) if settings_path else default_settings_path()
        self._backup_dir = backup_dir
        explicit = pg_dump_path or os.getenv(ENV_PG_DUMP_PATH)
        self.pg_dump_path = explicit or self._discover_pg_dump()
        self._dump_runner = dump_runner or _default_dump_runner
        self._profile = profile

    @property
    def repository(self):  # noqa: ANN201 — يُنشأ عند أوّل استعمال (فلا اتصال بالقاعدة لمجرّد قراءة الإعدادات)
        if self._repository is None:
            from app.repositories.backup_repository import BackupRepository

            self._repository = BackupRepository()
        return self._repository

    # ---- pg_dump ---------------------------------------------------------------
    @staticmethod
    def _discover_pg_dump() -> str:
        """pg_dump دون حاجة إلى ضبط PATH: المثبّت على الجهاز (الأعلى إصدارًا)، ثم المرفق بالبرنامج؛ وإلا
        الاسم المجرّد فتظهر رسالة «تعذّر العثور» المعتادة."""
        local = local_pg_tools("pg_dump.exe" if os.name == "nt" else "pg_dump")
        if local:
            return str(local[0])
        bundled = bundled_tool("pg_dump.exe")
        if bundled.is_file():
            return str(bundled)
        return "pg_dump"

    # ---- المجلّد -----------------------------------------------------------------
    @property
    def backup_dir(self) -> str:
        """مجلّد النسخ: الممرَّر صراحةً ← ``AHHR_BACKUP_DIR`` ← المجلّد المختار في المثبّت ← الافتراضي."""
        chosen = self._backup_dir or os.getenv(ENV_BACKUP_DIR) or str(self.get_settings().get("backup_dir") or "")
        return str(chosen).strip() or str(default_backup_dir())

    def has_chosen_backup_dir(self) -> bool:
        """هل اختار المستخدم مجلّد النسخ (في المثبّت أو من البرنامج)؟ — يُسأل عنه مرّة واحدة فقط."""
        return bool(str(self.get_settings().get("backup_dir") or "").strip())

    def set_backup_dir(self, folder: str | os.PathLike[str]) -> str:
        """يجعل ``folder`` مجلّد كلّ النسخ على هذا الجهاز بعد التأكّد أنّه يمكن إنشاؤه والكتابة فيه."""
        path = Path(str(folder).strip())
        if not str(folder).strip():
            raise BackupError("اختر مجلّد النسخ الاحتياطي.")
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / "ahcode_write_test.tmp"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            raise BackupError(f"لا يمكن حفظ النسخ في هذا المجلّد:\n{path}\n\n({exc})") from exc
        self.save_settings({"backup_dir": str(path)})
        self._backup_dir = None
        return str(path)

    def ensure_backup_dir(self) -> str:
        """ينشئ مجلّد النسخ إن لم يكن موجودًا ويُعيد مساره."""
        folder = self.backup_dir
        os.makedirs(folder, exist_ok=True)
        return folder

    # ---- التسمية -----------------------------------------------------------------
    @staticmethod
    def build_file_name(backup_type: str, moment: datetime | None = None) -> str:
        """``backup_<النوع>_YYYYMMDD_HHMMSS.sql`` (SQL نصّي، دائمًا .sql)."""
        stamp = (moment or datetime.now()).strftime("%Y%m%d_%H%M%S")
        return f"backup_{backup_type}_{stamp}.{BACKUP_FILE_EXTENSION}"

    # ---- الاتصال -----------------------------------------------------------------
    def _resolve_connection(self) -> cc.ConnectionProfile:
        profile = self._profile or cc.load()
        if profile is None:
            raise BackupError("لا يوجد ملف اتصال بقاعدة البيانات على هذا الجهاز.")
        return profile

    def _run_pg_dump(self, conn: cc.ConnectionProfile, target_path: str) -> None:
        """يشغّل pg_dump بصيغة SQL نصّية إلى ``target_path``. كلمة المرور بـPGPASSWORD فقط، و``--no-password``
        يمنع أيّ سؤال عنها إن كانت خاطئة أو فارغة."""
        command = [
            self.pg_dump_path,
            "--host", str(conn.server_address),
            "--port", str(conn.server_port),
            "--username", str(conn.db_user),
            "--dbname", str(conn.db_name),
            "--format", "plain",
            "--encoding", "UTF8",
            "--no-password",
            "--file", target_path,
        ]
        env = dict(os.environ)
        env.pop("PGPASSWORD", None)
        if conn.db_password:
            env["PGPASSWORD"] = conn.db_password
        if conn.sslmode:
            env["PGSSLMODE"] = conn.sslmode
        env.setdefault("PGCONNECT_TIMEOUT", "15")
        try:
            returncode, stderr = self._dump_runner(command, env)
        except FileNotFoundError as exc:
            raise BackupError("تعذّر العثور على أداة pg_dump. تأكّد من تثبيت PostgreSQL على هذا الجهاز "
                              "أو من وجود مجلّد pgtools بجوار البرنامج.") from exc
        if returncode != 0:
            detail = self._scrub(stderr, conn.db_password).strip()
            raise BackupError(detail or f"فشل pg_dump (رمز الخروج {returncode}).")

    # ---- الإنشاء -----------------------------------------------------------------
    def create_backup(self, backup_type: str, created_by: int | None = None) -> BackupResult:
        """ينشئ نسخة SQL واحدة ويسجّل النتيجة في السجلّ (ناجحة أو فاشلة دائمًا). فشل pg_dump لا يرفع خطأً:
        النتيجة المُعادة تحمل رسالته، والمستدعي يقرّر كيف يعرضها."""
        if backup_type not in BACKUP_TYPES:
            raise ValueError(f"نوع نسخة احتياطية غير معروف: {backup_type}")

        status = STATUS_SUCCESS
        error_message: str | None = None
        password = ""
        file_name = self.build_file_name(backup_type)
        file_path = ""
        try:
            folder = self.ensure_backup_dir()
            file_path = os.path.join(folder, file_name)
            # نسختان في الثانية نفسها (الاسم نفسه) ← لاحقة قصيرة، فلا تُستبدل نسخة سابقة أبدًا.
            base, ext = os.path.splitext(file_name)
            counter = 2
            while os.path.exists(file_path):
                file_name = f"{base}_{counter}{ext}"
                file_path = os.path.join(folder, file_name)
                counter += 1
            conn = self._resolve_connection()
            password = conn.db_password
            self._run_pg_dump(conn, file_path)
            problem = verify_backup_file(file_path)          # «اختبار إن النسخة اتحطت» (طلب المستخدم 2026-12-09)
            if problem:
                raise BackupError(problem)
        except Exception as exc:  # noqa: BLE001 — يُسجَّل كلّ فشل ولا يتوقّف البرنامج
            status = STATUS_FAILED
            error_message = self._scrub(str(exc), password) or "فشل إنشاء النسخة الاحتياطية."
            if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
                error_message = f"تعذّر الكتابة في مجلّد النسخ «{self.backup_dir}»: {error_message}"
            # يُحذف الملف الناقص/الفارغ حتى لا يُظنّ نسخة سليمة.
            self._delete_backup_file_safely(file_path)

        log_id = self._record(backup_type, file_name, file_path or None, status, error_message, created_by)

        if status == STATUS_SUCCESS:
            try:
                self.apply_retention()
            except Exception:  # noqa: BLE001 — الحدّ الأقصى للنسخ اجتهاد، ولا تفشل نسخة سليمة بسببه
                pass

        return BackupResult(success=status == STATUS_SUCCESS, backup_type=backup_type, file_name=file_name,
                            file_path=file_path, error_message=error_message, log_id=log_id)

    def _record(self, backup_type: str, file_name: str, file_path: str | None, status: str,
                error_message: str | None, created_by: int | None) -> int | None:
        try:
            row = self.repository.insert_log(backup_type, file_name, file_path, status, error_message, created_by)
            return int(row["id"]) if row else None
        except Exception:  # noqa: BLE001 — حتى لو فشل التسجيل (القاعدة متوقّفة) لا يتوقّف المستدعي
            return None

    # ---- النسخ التلقائي (عند الفتح وعند الإغلاق) -----------------------------------
    def run_startup_backup(self, created_by: int | None = None) -> BackupResult | None:
        """النسخة عند الفتح: **عند كلّ فتح** حسب الإعداد (قرار المستخدم 2026-12-09)، ولا ترفع خطأً أبدًا."""
        if not self.is_backup_on_startup_enabled():
            return None
        try:
            return self.create_backup(BACKUP_TYPE_STARTUP, created_by)
        except Exception:  # noqa: BLE001
            return None

    def run_shutdown_backup(self, created_by: int | None = None) -> BackupResult | None:
        """النسخة عند الإغلاق: **عند كلّ إغلاق** حسب الإعداد (قرار المستخدم 2026-12-09)، ولا ترفع خطأً أبدًا."""
        if not self.is_backup_on_shutdown_enabled():
            return None
        try:
            return self.create_backup(BACKUP_TYPE_SHUTDOWN, created_by)
        except Exception:  # noqa: BLE001
            return None

    # ---- السجلّ -----------------------------------------------------------------
    def list_backups(self, limit: int = 500) -> list[dict[str, Any]]:
        return self.repository.list_logs(limit)

    def delete_backup(self, log_id: int) -> None:
        """يحذف النسخة: ملفّها ``.sql`` (إن كان داخل مجلّد النسخ) وصفّها في السجلّ."""
        row = self.repository.get_log(log_id)
        if row:
            self._delete_backup_file_safely(row.get("file_path"))
        self.repository.delete_log(log_id)

    # ---- الحدّ الأقصى لعدد النسخ ------------------------------------------------------
    def apply_retention(self) -> int:
        """يُبقي أحدث ``max_backups`` نسخة ناجحة فقط: يحذف ملفّات الأقدم الزائدة وصفوفها، ويُعيد عددها.
        الحدّ 0 (أو أقلّ) = لا حذف."""
        max_backups = self.get_settings().get("max_backups", DEFAULT_MAX_BACKUPS)
        try:
            max_backups = int(max_backups)
        except (TypeError, ValueError):
            max_backups = DEFAULT_MAX_BACKUPS
        if max_backups <= 0:
            return 0
        removed = 0
        for row in self.repository.oldest_success_logs(max_backups):
            self._delete_backup_file_safely(row.get("file_path"))
            self.repository.delete_log(int(row["id"]))
            removed += 1
        return removed

    # ---- الإعدادات (backup_settings.json) ---------------------------------------------
    def get_settings(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "backup_on_startup": DEFAULT_BACKUP_ON_STARTUP,
            "backup_on_shutdown": DEFAULT_BACKUP_ON_SHUTDOWN,
            "max_backups": DEFAULT_MAX_BACKUPS,
        }
        try:
            stored = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                data.update(stored)
        except (OSError, json.JSONDecodeError):
            pass
        return data

    def save_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        """يحفظ الإعدادات (ويُبقي ``backup_dir`` الذي كتبه المثبّت كما هو)."""
        current = self.get_settings()
        current.update(settings or {})
        current["backup_on_startup"] = bool(current.get("backup_on_startup"))
        current["backup_on_shutdown"] = bool(current.get("backup_on_shutdown"))
        try:
            current["max_backups"] = max(0, int(current.get("max_backups", DEFAULT_MAX_BACKUPS)))
        except (TypeError, ValueError):
            current["max_backups"] = DEFAULT_MAX_BACKUPS
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        return current

    def is_backup_on_startup_enabled(self) -> bool:
        return bool(self.get_settings().get("backup_on_startup", DEFAULT_BACKUP_ON_STARTUP))

    def is_backup_on_shutdown_enabled(self) -> bool:
        return bool(self.get_settings().get("backup_on_shutdown", DEFAULT_BACKUP_ON_SHUTDOWN))

    # ---- مساعدات -----------------------------------------------------------------
    def _delete_backup_file_safely(self, file_path: str | None) -> None:
        """يحذف الملف فقط إن كان ``.sql`` مباشرةً داخل مجلّد النسخ — الحارس الوحيد الذي يجعل الحذف عاجزًا
        عن لمس أيّ بيانات أو ملفّ خارج مجلّد النسخ."""
        if not file_path:
            return
        try:
            path = Path(file_path).resolve()
            folder = Path(self.backup_dir).resolve()
            if path.parent == folder and path.suffix.lower() == ".sql" and path.is_file():
                path.unlink()
        except OSError:
            pass

    @staticmethod
    def _scrub(text: str | None, secret: str) -> str:
        """يمحو كلمة مرور القاعدة من أيّ نصّ قبل تسجيله أو عرضه."""
        if not text:
            return ""
        cleaned = str(text)
        if secret:
            cleaned = cleaned.replace(secret, "******")
        return cleaned
