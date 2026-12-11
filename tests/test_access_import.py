"""نقل بيانات الأكسس شاشةً بعد شاشة (قرار المستخدم 2026-12-11) — أوّلها جداول الإعدادات الستّ.

على الخادم المؤقّت (لا HrEmarats). واختبار النقل من نسخة الأكسس الحقيقية يُتخطّى إن لم يوجد الملف أو المشغّل.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.data_import.access_source import AccessSource, MemorySource, driver_available, make_working_copy
from app.data_import.table_import import SETTINGS_MAPS, DataImportError, clean_value, run_import
from app.database import migrator
from app.services.settings_service import SettingsService

ROOT = Path(__file__).resolve().parents[1]
REAL_ACCESS = ROOT / "Rev1" / "data2.accdb"


def settings_source(**overrides) -> MemorySource:
    tables = {
        "TBDepart": (["id", "departMent"], [(1, "الإدارة - M"), (2, " المطبخ  - K "), (5, "النظافة - C")]),
        "TBJop": (["id", "JoNA"], [(1, "محاسب"), (10, "سائق")]),
        "TBTypEMP": (["id", "Tuemp"], [(6, "دائم"), (7, "عقد خارجى")]),
        "TBginsia": (["id", "GinsiaT"], [(1, "الامارات"), (3, "مصر")]),
        "TBSTATus": (["id", "STU"], [(1, "نشط"), (2, "غير نشط")]),
        "TbTYagaza": (["id", "AgazaTy", "t6", "t7"], [(1, "إجازة مدفوعة (براتب)", True, False),
                                                       (2, "مرضية", False, True), (9, "أبوة", None, None)]),
    }
    tables.update(overrides)
    return MemorySource(tables)


@pytest.fixture()
def db(temp_db):
    migrator.migrate(temp_db)
    return temp_db


def names(db, table: str) -> dict[int, str]:  # noqa: ANN001
    return {r["id"]: r["name"] for r in db.fetch_all(f"SELECT id, name FROM {table} ORDER BY id")}


def test_clean_value():
    assert clean_value("  a   b ", "text") == "a b" and clean_value("  ", "text") is None
    assert clean_value(None, "bool") is False and clean_value(1, "bool") is True


def test_import_settings_keeps_ids_and_reconciles(db, tmp_path):
    result = run_import(db, settings_source(), SETTINGS_MAPS, report_dir=tmp_path)
    assert result.committed and result.rows == 14 and all(t.ok for t in result.tables)
    assert names(db, "hr.departments") == {1: "الإدارة - M", 2: "المطبخ - K", 5: "النظافة - C"}
    leave = {r["id"]: (r["is_deducted"], r["is_not_deducted"])
             for r in db.fetch_all("SELECT id, is_deducted, is_not_deducted FROM hr.leave_types")}
    assert leave == {1: (True, False), 2: (False, True), 9: (False, False)}       # كما في الأكسس تمامًا
    # العدّاد بعد أكبر رقم: الإضافة من الشاشة تأخذ الرقم التالي
    assert db.fetch_value("INSERT INTO hr.departments (name) VALUES ('جديد') RETURNING id") == 6
    audit = db.fetch_all("SELECT action, details FROM sec.audit_log WHERE entity = 'hr.departments' ORDER BY id")
    assert [a["action"] for a in audit] == ["create"] * 3
    assert "TBDepart" in audit[0]["details"]["extra"]["source"]
    report = result.report_path.read_text(encoding="utf-8")
    assert "✓ نُقل واعتُمد" in report and "| الأقسام (`hr.departments`) | `TBDepart` | 3 | 3 | 0 | 0 | ✓ |" in report


def test_rerun_updates_only_changes(db):
    run_import(db, settings_source(), SETTINGS_MAPS)
    changed = settings_source(TBJop=(["id", "JoNA"], [(1, "محاسب أوّل"), (10, "سائق"), (11, "علاقات عامة")]))
    result = run_import(db, changed, SETTINGS_MAPS)
    jobs = next(t for t in result.tables if t.mapping.table == "hr.professions")
    assert (jobs.inserted, jobs.updated, jobs.unchanged) == (1, 1, 1)
    assert names(db, "hr.professions") == {1: "محاسب أوّل", 10: "سائق", 11: "علاقات عامة"}
    swapped = settings_source(TBSTATus=(["id", "STU"], [(1, "غير نشط"), (2, "نشط")]))     # تبديل اسمين
    run_import(db, swapped, SETTINGS_MAPS)
    assert names(db, "hr.employee_statuses") == {1: "غير نشط", 2: "نشط"}


def test_anomalies_are_kept_and_reported(db, tmp_path):
    source = settings_source(TBginsia=(["id", "GinsiaT"], [(1, "مصر"), (2, "  "), (3, "مصر")]))
    result = run_import(db, source, SETTINGS_MAPS, report_dir=tmp_path)
    assert names(db, "hr.nationalities") == {1: "مصر", 2: "بدون اسم 2", 3: "مصر (3)"}
    nat = next(t for t in result.tables if t.mapping.table == "hr.nationalities")
    assert len(nat.anomalies) == 2 and "مكرَّر" in nat.anomalies[1]
    assert "شاذّ" in result.report_path.read_text(encoding="utf-8")


def test_conflict_with_name_entered_in_program_rolls_back(db):
    db.execute("INSERT INTO hr.departments (id, name) VALUES (40, 'الإدارة - M')")
    with pytest.raises(DataImportError, match="مسجَّل في البرنامج برقم 40"):
        run_import(db, settings_source(), SETTINGS_MAPS)
    assert names(db, "hr.departments") == {40: "الإدارة - M"}                    # لم يتغيّر شيء
    assert db.fetch_value("SELECT count(*) FROM hr.professions") == 0


def test_missing_access_table(db):
    source = settings_source()
    del source._t["TBJop"]
    with pytest.raises(DataImportError, match="TBJop"):
        run_import(db, source, SETTINGS_MAPS)


@pytest.mark.skipif(not REAL_ACCESS.exists() or not driver_available(),
                    reason="ملف الأكسس أو مشغّل ODBC غير موجود")
def test_real_access_copy_settings(db, tmp_path, qapp):
    copy = make_working_copy(REAL_ACCESS, tmp_path / "work")
    assert copy.copy != REAL_ACCESS
    with AccessSource(copy.copy) as source:
        result = run_import(db, source, SETTINGS_MAPS, copy, tmp_path / "reports")
    counts = {t.mapping.table: t.access_count for t in result.tables}
    assert result.committed and all(t.ok and not t.anomalies for t in result.tables)
    assert counts == {"hr.departments": 4, "hr.professions": 12, "hr.employment_types": 7, "hr.nationalities": 9,
                      "hr.employee_statuses": 2, "hr.leave_types": 6}
    assert names(db, "hr.departments")[2] == "المطبخ - K"
    from app.security.session import SESSION
    from app.services.auth_service import AuthService
    from app.services.permissions_sync_service import PermissionsSyncService
    from tests.sec_helpers import ADMIN, ADMIN_PW, FAST, seed_admin

    PermissionsSyncService(db).sync()
    seed_admin(db)
    SESSION.clear()
    assert AuthService(db, hasher=FAST).login(ADMIN, ADMIN_PW).ok
    leave = SettingsService("leave_types", db).list_page()
    assert [r["deduction_text"] for r in leave] == ["تخصم"] + ["لا تخصم"] * 5
    SESSION.clear()
