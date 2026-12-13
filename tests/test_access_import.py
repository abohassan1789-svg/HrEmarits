"""نقل بيانات الأكسس شاشةً بعد شاشة (قرار المستخدم 2026-12-11) — أوّلها جداول الإعدادات الستّ.

على الخادم المؤقّت (لا HrEmarats). واختبار النقل من نسخة الأكسس الحقيقية يُتخطّى إن لم يوجد الملف أو المشغّل.
"""

from __future__ import annotations

import datetime as dt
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
    assert "✓ نُقل واعتُمد" in report and "| الأقسام (`hr.departments`) | `TBDepart` | 3 | 3 | 0 | 0 | 0 | ✓ |" in report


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


def test_two_runs_in_same_second_do_not_collide(db, tmp_path, monkeypatch):
    """نقل المجموعات واحدةً بعد واحدة قد يقع في الثانية نفسها: مجلّد عمل وتقرير جديدان لكلّ مرّة."""
    import app.data_import.access_source as acs
    import app.data_import.table_import as ti

    fixed = dt.datetime(2026, 12, 13, 16, 5, 37)

    class FixedDateTime(dt.datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ANN001, ANN206
            return fixed

    monkeypatch.setattr(acs, "datetime", FixedDateTime)
    monkeypatch.setattr(ti.dt, "datetime", FixedDateTime)
    original = tmp_path / "data2.accdb"
    original.write_bytes(b"access")
    first = make_working_copy(original, tmp_path / "work")
    second = make_working_copy(original, tmp_path / "work")
    assert first.copy.parent != second.copy.parent and second.copy.parent.name.endswith("_2")
    reports = [run_import(db, settings_source(), SETTINGS_MAPS, report_dir=tmp_path / "r").report_path for _ in range(2)]
    assert reports[0] != reports[1] and all(p.exists() for p in reports)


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


# ---- ملف الموظفين (tbInformation ← hr.employees) -----------------------------------------------------
def employees_source(photo: str | None = None) -> MemorySource:
    import datetime as dt

    from app.data_import.table_import import EMPLOYEES_MAP

    cols = ["id"] + [f.access for f in EMPLOYEES_MAP.fields] + [a for a, _c in EMPLOYEES_MAP.computed]
    base = {f.access: None for f in EMPLOYEES_MAP.fields}

    def person(eid: int, name: str, **values) -> tuple:
        row = dict(base, number1=eid, ScanCode=0.0, NAME123=name, SallaryMain=1000.0, Badelsak=1500.0,
                   BadelTrans=500.0, other=500.0, Hour1=10.0, balanve=0)
        row.update(values)
        total = row["SallaryMain"] + row["Badelsak"] + row["BadelTrans"] + row["other"]
        calc = {"TotalSal": total, "totalBad": row["Badelsak"] + row["BadelTrans"], "aggrY": total / 30,
                "aggarH": total / 30 / row["Hour1"]}
        return tuple([eid] + [row[f.access] for f in EMPLOYEES_MAP.fields] + [calc[a] for a, _c in EMPLOYEES_MAP.computed])

    rows = [person(1, "خالد مجمل سعيد باقروان", NumberEqam=" 784199717532933", **{"Dept-id": 1, "STU-id": 1},
                   datetaa3in=dt.datetime(2022, 6, 13), DhiwExit=dt.datetime(2028, 6, 10), imagepath=photo),
            person(4, "مشاهد خان ريحان", **{"Dept-id": 9, "mehna-id": 10}),        # قسم غير موجود
            person(7, " اختر  خان ", Hour1=8.0)]
    return MemorySource({"tbInformation": (cols, rows)})


def test_import_employees_with_reconcile_and_report(db, tmp_path):
    from app.data_import.table_import import EMPLOYEES_MAP

    run_import(db, settings_source(), SETTINGS_MAPS)
    image = tmp_path / "صورة.png"
    from tests.test_attachments import png_bytes

    image.write_bytes(png_bytes())
    result = run_import(db, employees_source(str(image)), (EMPLOYEES_MAP,), report_dir=tmp_path / "r")
    t = result.tables[0]
    assert result.committed and t.ok and t.access_count == 3 and t.inserted == 3
    rows = {r["id"]: r for r in db.fetch_all("SELECT * FROM hr.employees ORDER BY id")}
    assert list(rows) == [1, 4, 7] and all(r["employee_no"] is None for r in rows.values())   # ScanCode = 0
    assert rows[1]["id_number"] == "784199717532933" and rows[7]["full_name"] == "اختر خان"
    assert rows[1]["photo"] == png_bytes() and rows[1]["photo_mime"] == "image/png"
    assert rows[4]["department_id"] is None and rows[4]["profession_id"] == 10       # المهنة 10 موجودة
    assert rows[1]["total_salary"] == 3500 and rows[1]["daily_wage"] == pytest.approx(3500 / 30)
    # سجلّ الراتب (قرار المستخدم 27): أوّل سجلّ لكلّ موظف منقول = راتبه من 01/01/2020
    history = db.fetch_all("SELECT employee_id, effective_from, basic_salary FROM hr.salary_history ORDER BY 1")
    assert [(h["employee_id"], h["effective_from"]) for h in history] == [(i, dt.date(2020, 1, 1)) for i in (1, 4, 7)]
    assert history[0]["basic_salary"] == rows[1]["basic_salary"]
    assert any("Dept-id = 9" in a for a in t.anomalies)
    report = result.report_path.read_text(encoding="utf-8")
    assert "ScanCode" in report and "| الموظفون (`hr.employees`) | `tbInformation` | 3 | 3 | 0 | 0 | 0 | ✓ |" in report
    # إعادة النقل: لا تغيير؛ والصورة غير الموجودة تُذكر ولا تُنقل
    again = run_import(db, employees_source(str(tmp_path / "ليست موجودة.png")), (EMPLOYEES_MAP,))
    assert again.tables[0].updated == 1 and any("الملف غير موجود" in a for a in again.tables[0].anomalies)
    assert db.fetch_value("SELECT count(*) FROM hr.salary_history") == 3                 # لا سجلّ مكرَّر
    assert db.fetch_value("INSERT INTO hr.employees (full_name) VALUES ('جديد') RETURNING id") == 8


@pytest.mark.skipif(not REAL_ACCESS.exists() or not driver_available(),
                    reason="ملف الأكسس أو مشغّل ODBC غير موجود")
def test_real_access_copy_employees_and_leave_balance(db, tmp_path, qapp):
    """النقل من نسخة الأكسس الحقيقية: 41 موظفًا مطابقين (والمحسوبة)، ورصيد الموظف 1 = 17 يومًا في 11/12/2026
    بعد إضافة أجازاته المدفوعة وإضافيّه «للرصيد» من النسخة نفسها (كما تحسبه شاشة الأكسس FEMP1)."""
    import datetime as dt

    from app.data_import.table_import import EMPLOYEES_MAP
    from app.services.employee_service import leave_balance

    copy = make_working_copy(REAL_ACCESS, tmp_path / "work")
    with AccessSource(copy.copy) as source:
        run_import(db, source, SETTINGS_MAPS)
        result = run_import(db, source, (EMPLOYEES_MAP,), copy, tmp_path / "reports")
        leaves = source.rows("TBAgazaNOTPaid", ["Code_id", "dateFirest", "dateFinish", "t6", "date123"], "id")
        overtime = source.rows("TBOverTime", ["Code_id", "countHour", "Type", "date123"], "id")
    t = result.tables[0]
    assert result.committed and t.ok and t.access_count == 41
    assert all("الصورة لم تُنقل" in a for a in t.anomalies)                 # لا شذوذ آخر
    assert db.fetch_value("SELECT count(*) FROM hr.employees WHERE employee_no IS NOT NULL") == 0
    for code, start, end, paid, entry in leaves:
        if code == 1 and paid:
            db.execute("INSERT INTO hr.leaves (entry_date, employee_id, start_date, end_date, salary_advance) "
                       "VALUES (%s, 1, %s, %s, true)", [entry or start, start, end])
    for code, days, kind, entry in overtime:
        if code == 1 and kind == "إضافة للرصيد":
            db.execute("INSERT INTO hr.overtime (entry_date, employee_id, overtime_type, days) VALUES (%s, 1, %s, %s)",
                       [entry, kind, days])
    row = db.fetch_one(
        "SELECT hire_date, (SELECT COALESCE(sum(days), 0) FROM hr.leaves WHERE employee_id = 1 AND salary_advance) p,"
        " (SELECT COALESCE(sum(days), 0) FROM hr.overtime WHERE employee_id = 1 AND overtime_type = 'إضافة للرصيد') o"
        " FROM hr.employees WHERE id = 1")
    assert leave_balance(row["hire_date"], dt.date(2026, 12, 11), row["p"], row["o"]) == 17
