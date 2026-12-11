"""اختبارات شاشة «السلف» (المرحلة 5 — نفس تصميم «الغيابات» + «سلفة جماعية» البديل أ).

* الخدمة: رقم القيد المقترح والفريد، والمبلغ كما يُكتب، والشهر من التاريخ، والتحقّق، وسجلّ التعديلات و``row_version``،
  والحذف مع المرفقات، والصلاحيات.
* القائمة: آخر 100 حركة (الأحدث أوّلًا) و«عرض المزيد» +20، وفلتر الموظف والتاريخ.
* البطاقات الأربع: الموظفون الذين صُرفت لهم سلف · عدد سلف الموظف المختار · إجمالي السلف · سلف الموظف.
* الصرف الجماعي: قيود متتالية بمبلغ كلّ موظف، وكلّه أو لا شيء؛ والنافذة (الفلاتر، والتشيك بوكس، والمبلغ الافتراضي
  والمعدّل، والإجماليات، وتنبيه التاريخ المكرَّر).
* النقل من الأكسس (TBSOLF ← hr.advances) بالمطابقة، والسلفة لموظف محذوف لا تُنقل وتُذكر في التقرير.

كلّها على قاعدة مؤقّتة في خادم الاختبار (لا تمسّ HrEmarats).
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.data_import.access_source import MemorySource
from app.data_import.table_import import ADVANCES_MAP, run_import
from app.services import permission_registry as reg
from app.services.attachment_service import AttachmentService
from app.services.advance_service import AdvanceService, count_text, parse_amount
from app.services.errors import BusinessError, ConcurrentEditError, PermissionDenied
from app.ui.dialogs import bulk_advance_dialog as bd
from app.ui.screen_registry import SCREEN_FACTORIES
from app.ui.screens import advances_screen as bs
from tests.test_absences_screen import EMPLOYEES, TODAY, env, login_with  # noqa: F401 - env fixture
from tests.test_attachments import png_bytes


def entry(employee_id: int = 4, amount: float = 50, date: dt.date = dt.date(2026, 12, 6), **extra) -> dict:
    out = {"employee_id": employee_id, "amount": amount, "entry_date": date, "notes": "سلفة شخصية"}
    out.update(extra)
    return out


def many(service: AdvanceService, count: int) -> list[int]:
    """قيود متتالية التواريخ على موظفين بالتناوب (الأحدث = الأخير)، مبلغ كلّ قيد = 10 × ترتيبه."""
    ids = []
    start = dt.date(2026, 1, 1)
    for i in range(count):
        ids.append(service.create(entry(EMPLOYEES[i % len(EMPLOYEES)][0], 10, start + dt.timedelta(days=i),
                                        notes="")))
    return ids


def screen_for(service: AdvanceService | None = None) -> bs.AdvancesScreen:
    return bs.AdvancesScreen(service, today=TODAY)


# ---- دوالّ خالصة ---------------------------------------------------------------------------------------
def test_helpers_and_registration():
    assert [count_text(x) for x in (0, 1, 2, 3, 10, 11)] == ["لا سلف", "سلفة واحدة", "سلفتان", "3 سلف",
                                                            "10 سلف", "11 سلفة"]
    assert parse_amount("1,250.5") == 1250.5 and parse_amount(41.6) == 41.6
    for bad in ("", None, "x", 0, -5, 10_000_001):
        with pytest.raises(BusinessError):
            parse_amount(bad)
    assert "advances" in SCREEN_FACTORIES
    assert (bs.AdvancesScreen.MODULE, bs.AdvancesScreen.TARGET) == ("trx", "advances")
    assert bs.AdvancesScreen.ATTACH_ENTITY == "hr.advances"
    assert set(reg.find_target("trx", "advances").action_codes()) >= {"view", "create", "edit", "save", "delete",
                                                                     "print", "export", "attach", "bulk"}
    assert set(reg.find_target("trx", "absences").action_codes()) >= {"attach", "bulk"}
    assert reg.ACTION_NAMES_AR["bulk"] == "تسجيل جماعي" and reg.ACTION_NAMES_AR["attach"] == "المرفقات"
    assert bd.parse_money("200") == 200 and bd.parse_money("0") is None and bd.parse_money("x") is None
    assert bs.words_of(41.6) == "واحد وأربعون درهم وستون فلس لا غير"


# ---- الخدمة --------------------------------------------------------------------------------------------
def test_create_update_audit_and_version(env):
    db = env["db"]
    service = AdvanceService(db)
    assert service.next_entry_no() == 1
    bid = service.create(entry(4, "1,000.50"))
    row = service.get(bid)
    assert row["entry_no"] == 1 and row["amount"] == pytest.approx(1000.5)
    assert row["employee_name"] == "مشاهد خان ريحان" and row["department_name"] == "المطبخ - K"
    assert (row["month"], row["year"], row["month_year"]) == (12, 2026, "12-2026") and row["row_version"] == 1
    service.update(bid, entry(5, 41.6, date=dt.date(2024, 6, 13), notes="  بدل  إجازة "), expected_version=1)
    row = service.get(bid)
    assert (row["employee_id"], row["amount"], row["notes"]) == (5, pytest.approx(41.6), "بدل إجازة")
    assert row["month_year"] == "6-2024" and row["row_version"] == 2
    with pytest.raises(ConcurrentEditError):
        service.update(bid, entry(5, 1), expected_version=1)
    audit = db.fetch_all("SELECT action, record_label, details FROM sec.audit_log WHERE entity = 'hr.advances' "
                         "ORDER BY id")
    assert [a["action"] for a in audit] == ["create", "update"]
    assert "مشاهد خان ريحان" in audit[0]["record_label"] and "amount" in audit[1]["details"]["changed"]


def test_entry_number_suggested_manual_and_unique(env):
    service = AdvanceService(env["db"])
    a = service.create(entry(4))
    b = service.create(entry(5, entry_no="20"))
    assert service.get(a)["entry_no"] == 1 and service.get(b)["entry_no"] == 20 and service.next_entry_no() == 21
    with pytest.raises(BusinessError, match="رقم القيد 20 مسجَّل"):
        service.create(entry(7, entry_no=20))
    service.update(b, entry(5, 60, entry_no=20), expected_version=1)          # رقمه نفسه في التعديل مسموح
    with pytest.raises(BusinessError, match="رقمًا صحيحًا"):
        service.create(entry(7, entry_no="x"))


@pytest.mark.parametrize("bad, message", [
    ({"amount": 0}, "أكبر من صفر"), ({"amount": ""}, "مطلوب"), ({"amount": "ب"}, "رقمًا"),
    ({"employee_id": None}, "اختر الموظف"), ({"entry_date": None}, "التاريخ مطلوب"),
    ({"notes": "س" * 151}, "أطول من المسموح"), ({"employee_id": 999}, "غير موجود"),
])
def test_validation(env, bad, message):
    with pytest.raises(BusinessError, match=message):
        AdvanceService(env["db"]).create({**entry(), **bad})


def test_delete_with_attachments(env):
    db = env["db"]
    service = AdvanceService(db)
    bid = service.create(entry(4))
    AttachmentService("hr.advances", db=db).add_data(bid, [("قرار.png", png_bytes())])
    service.delete(bid, expected_version=1)
    assert service.get(bid) is None
    assert db.fetch_value("SELECT count(*) FROM core.attachments WHERE entity = 'hr.advances'") == 0
    assert db.fetch_value("SELECT count(*) FROM sec.audit_log WHERE entity = 'hr.advances' AND action = 'delete'") == 1


def test_recent_paging_filters_and_totals(env):
    service = AdvanceService(env["db"])
    ids = many(service, 130)
    recent = service.recent()
    assert len(recent) == 100 and recent[0]["id"] == ids[-1]                       # الأحدث أوّلًا
    assert [r["entry_date"] for r in recent] == sorted((r["entry_date"] for r in recent), reverse=True)
    assert len(service.recent(limit=120)) == 120 and service.count() == 130
    mine = service.recent(4)
    assert len(mine) == 26 and {r["employee_id"] for r in mine} == {4} and service.count(4) == 26
    day = dt.date(2026, 1, 1)
    assert [r["id"] for r in service.recent(on_date=day)] == [ids[0]] and service.count(1, day) == 1
    t = service.totals(4)
    assert (t.employees, t.entries, t.amount) == (5, 130, pytest.approx(1300))
    assert (t.emp_entries, t.emp_amount) == (26, pytest.approx(260))
    none = service.totals(None)
    assert none.emp_entries == 0 and none.employees == 5


def test_bulk_sequential_amounts_and_all_or_nothing(env):
    db = env["db"]
    service = AdvanceService(db)
    service.create(entry(1, entry_no=7))
    ids = service.create_bulk(dt.date(2026, 12, 10), [(4, 200), (5, "250.5"), (7, 300)], "سلفة جماعية")
    rows = [service.get(i) for i in ids]
    assert [r["entry_no"] for r in rows] == [8, 9, 10]
    assert [(r["employee_id"], r["amount"]) for r in rows] == [(4, 200), (5, 250.5), (7, 300)]
    assert {r["notes"] for r in rows} == {"سلفة جماعية"} and {r["entry_date"] for r in rows} == {dt.date(2026, 12, 10)}
    sources = db.fetch_all("SELECT details FROM sec.audit_log WHERE entity = 'hr.advances' ORDER BY id")
    assert [(s["details"].get("extra") or {}).get("source") for s in sources] == [None] + ["سلفة جماعية"] * 3
    before = service.count()
    with pytest.raises(BusinessError, match="غير موجودين"):
        service.create_bulk(TODAY, [(4, 1), (999, 1)])
    with pytest.raises(BusinessError, match="الموظف كود 5"):
        service.create_bulk(TODAY, [(4, 1), (5, 0)])
    with pytest.raises(BusinessError, match="مكرَّر"):
        service.create_bulk(TODAY, [(4, 1), (4, 2)])
    with pytest.raises(BusinessError, match="موظفًا واحدًا"):
        service.create_bulk(TODAY, [])
    assert service.count() == before                                              # لا شيء من المحاولات الفاشلة
    assert service.advances_on(dt.date(2026, 12, 10)) == {4: 200, 5: 250.5, 7: 300}


def test_permissions(env):
    db = env["db"]
    AdvanceService(db).create(entry(4))
    login_with(db, ["trx.advances.view"])
    service = AdvanceService(db)
    assert service.count() == 1
    with pytest.raises(PermissionDenied):
        service.create(entry(5))
    with pytest.raises(PermissionDenied):
        service.create_bulk(TODAY, [(5, 1)])
    screen = screen_for(service)
    assert not screen.new_button.isEnabled() and not screen.bulk_button.isEnabled()
    assert not screen.delete_button.isEnabled() and not screen.export_button.isEnabled()
    assert screen.lookup_button.isEnabled()
    assert not screen.attach_button.isEnabled() and "صلاحية «المرفقات»" in screen.attach_button.toolTip()
    screen.close()
    # «إضافة» و«حفظ» لا تكفيان للصرف الجماعي: صلاحية «تسجيل جماعي» مستقلّة (قرار المستخدم 2026-12-11)
    login_with(db, ["trx.advances.view", "trx.advances.create", "trx.advances.save"], "u2")
    service = AdvanceService(db)
    service.create(entry(5))
    with pytest.raises(PermissionDenied):
        service.create_bulk(TODAY, [(7, 100)])
    screen = screen_for(service)
    assert screen.new_button.isEnabled() and not screen.bulk_button.isEnabled()
    screen.open_bulk()
    assert not hasattr(screen, "bulk_dialog")
    screen.close()
    login_with(db, ["trx.advances.view", "trx.advances.bulk", "trx.advances.attach"], "u3")
    service = AdvanceService(db)
    assert len(service.create_bulk(TODAY, [(7, 100)])) == 1
    screen = screen_for(service)
    assert screen.bulk_button.isEnabled() and not screen.new_button.isEnabled() and screen.attach_button.isEnabled()
    screen.close()


# ---- الشاشة --------------------------------------------------------------------------------------------
def test_screen_last_100_more_20_and_cards(env):
    service = AdvanceService(env["db"])
    ids = many(service, 130)
    screen = screen_for(service)
    assert len(screen.table.rows) == 100 and screen.current_id == ids[-1]
    assert screen.count_label.text() == "المعروض 100 من 130" and screen.more_button.isEnabled()
    assert "آخر 100 حركة" in screen.list_info.text() and screen.position_label.text() == "1 من 100"
    screen.show_more()
    assert len(screen.table.rows) == 120 and screen.current_id == ids[-1]
    screen.show_more()
    assert len(screen.table.rows) == 130 and not screen.more_button.isEnabled()
    # البطاقات: الموظف المختار = موظف القيد المعروض (الأحدث: قيد رقم 130 ← الموظف 9)
    assert screen.card_employees.value.text() == "5 موظفًا"
    assert screen.card_amount.value.text() == "1,300.00"
    assert screen.card_my_count.value.text() == "26 سلفة" and "دلجان خان" in screen.card_my_count.sub.text()
    assert screen.card_my_amount.value.text() == "260.00"
    # فلتر الموظف: حركاته وحده، والبطاقتان له، و«عرض الكلّ» يرجع لآخر 100
    screen.filter_employee.set_value(4)
    assert {r["employee_id"] for r in screen.table.rows} == {4} and len(screen.table.rows) == 26
    assert "مشاهد خان ريحان" in screen.list_info.text() and screen.current_record["employee_id"] == 4
    assert screen.card_my_amount.value.text() == "260.00"
    screen.go_next()
    assert screen.position_label.text() == "2 من 26"
    screen.show_all()
    assert len(screen.table.rows) == 100 and screen.filter_employee.value() is None
    screen.filter_date.set_value(dt.date(2026, 1, 1))
    assert [r["id"] for r in screen.table.rows] == [ids[0]]
    screen.close()


def test_screen_new_picks_employee_filters_and_saves(env):
    service = AdvanceService(env["db"])
    many(service, 6)
    screen = screen_for(service)
    screen.new_record()
    assert screen.mode == "new" and screen.entry_no.text() == "7" and screen.entry_date.value() == TODAY
    assert screen.amount.text() == ""
    screen.employee.set_value(4)                                      # كأنّه اختير من 🔍
    assert screen.department.text() == "المطبخ - K" and screen.profession.text() == "طباخ"
    assert screen.filter_employee.value() == 4 and {r["employee_id"] for r in screen.table.rows} == {4}
    screen.amount.setText("41.6")
    assert "واحد وأربعون درهم وستون فلس" in screen.words_label.text()
    assert screen.month.text() == "12-2026"
    screen.save()
    assert env["shown"][-1] == "saved" and screen.mode == "view"
    row = service.get(screen.current_id)
    assert (row["entry_no"], row["employee_id"], row["amount"]) == (7, 4, pytest.approx(41.6))
    assert screen.table.rows[0]["id"] == screen.current_id                       # الأحدث أوّلًا في قائمة الموظف
    assert screen.amount.text() == "41.60" and screen.card_my_count.value.text() == "سلفتان"
    # تكرار نفس اليوم ← تنبيه لا يمنع
    screen.new_record()
    assert screen.employee.value() == 4                                           # القائمة مفلترة ← الموظف مقترح
    assert "سلفة مسجَّلة" in screen.warning.text() and not screen.warning.isHidden()
    screen.cancel()
    assert screen.mode == "view" and screen.current_id is not None
    screen.close()


def test_screen_edit_delete_export_print_lookup(env):
    service = AdvanceService(env["db"])
    bid = service.create(entry(4, 250))
    other = service.create(entry(5, 75, date=dt.date(2026, 11, 1)))
    screen = screen_for(service)
    assert screen.current_id == bid
    screen.edit_record()
    assert not screen.warning.isVisible()                          # قيده نفسه ليس تكرارًا
    screen.amount.setText("300")
    screen.save()
    assert service.get(bid)["amount"] == pytest.approx(300)
    path = env["tmp"] / "سلف.xlsx"
    assert screen.export_to(path) and path.exists()
    from openpyxl import load_workbook

    sheet = load_workbook(path).active
    assert [c.value for c in sheet[1]][:4] == ["رقم القيد", "التاريخ", "الكود", "اسم الموظف"]
    assert sheet.max_row == 3 and sheet["G2"].value == 300
    page = screen.print_html()
    assert "إشعار سلفة" in page and "مشاهد خان ريحان" in page and "300.00" in page and "ثلاثمائة درهم" in page
    dialog = screen.make_lookup_dialog()
    assert dialog.total == 2
    dialog.close()
    screen.delete()
    assert service.get(bid) is None and screen.current_id == other
    screen.close()


def test_bulk_dialog_select_edit_totals_and_save(env):
    service = AdvanceService(env["db"])
    service.create(entry(5, 99, date=TODAY))                                           # له سلفة في التاريخ نفسه
    dialog = bd.BulkAdvanceDialog(service, today=TODAY, search_delay_ms=0)
    assert dialog.total == 5 and dialog.table.rowCount() == 5
    assert "⚠" in dialog.table.item(dialog.row_of(5), bd.NAME).text()
    assert dialog.table.item(dialog.row_of(4), bd.SALARY).text() == "3,000.00"
    assert not dialog.set_checked(4, True) and not dialog.selected                     # المبلغ الافتراضي فارغ
    dialog.department.set_value(2)                                                     # المطبخ
    dialog.reload()
    assert {int(r["id"]) for r in dialog.loaded} == {4, 5, 7}
    dialog.default_amount.setText("200")
    dialog.select_all.setChecked(True)
    dialog._on_select_all(True)
    assert dialog.selected == {4: 200, 5: 200, 7: 200}
    dialog.set_checked(5, False)                                                       # المكرَّر لا يُسجَّل
    assert dialog.set_amount(7, "350.5") and 7 in dialog.edited
    assert dialog.table.item(dialog.row_of(7), bd.AMOUNT).background().color().name() == "#eff6ff"
    assert not dialog.set_amount(4, "0") and dialog.selected[4] == 200
    assert dialog.totals() == (2, 550.5)
    assert dialog.save_button.text() == "💾 حفظ السلف (2 قيدًا)"
    dialog.search.setText("حسنين")                                                    # فلتر بالاسم: التحديد يبقى
    dialog.reload()
    assert [int(r["id"]) for r in dialog.loaded] == [5] and len(dialog.selected) == 2
    dialog.search.setText("")
    dialog.only_selected.setChecked(True)
    assert {int(r["id"]) for r in dialog.loaded} == {4, 7}
    dialog.apply_default()
    assert dialog.selected == {4: 200, 7: 200} and not dialog.edited
    dialog.notes.setText("عيد الاتحاد")
    dialog.save()
    assert len(dialog.created_ids) == 2 and "2 قيدًا" in env["asked"][-1] and "400.00" in env["asked"][-1]
    rows = [service.get(i) for i in dialog.created_ids]
    assert [(r["employee_id"], r["amount"], r["notes"]) for r in rows] == [(4, 200, "عيد الاتحاد"),
                                                                           (7, 200, "عيد الاتحاد")]
    dialog.close()


def test_screen_opens_bulk_and_refreshes(env):
    service = AdvanceService(env["db"])
    screen = screen_for(service)
    assert screen.table.rows == [] and screen.card_my_count.value.text() == "—"
    ids = service.create_bulk(TODAY, [(4, 100), (5, 100)])
    screen.after_bulk(ids)
    assert len(screen.table.rows) == 2 and screen.current_id == ids[-1]
    assert screen.card_employees.value.text() == "2 موظفًا" and screen.card_amount.value.text() == "200.00"
    screen.close()


# ---- النقل من الأكسس --------------------------------------------------------------------------------------
def advances_source(rows: list[tuple]) -> MemorySource:
    cols = ["id"] + [f.access for f in ADVANCES_MAP.fields] + [a for a, _c in ADVANCES_MAP.computed]
    return MemorySource({"TBSOLF": (cols, rows)})


def test_import_advances_reconciles_and_skips_orphans(env, tmp_path):
    db = env["db"]
    rows = [(3, 1, dt.datetime(2024, 5, 10), 4, 50.0, 0.0, None, 50.0, 5, 2024, "5-2024"),
            (11, 9, dt.datetime(2024, 5, 10), 12, 50.0, 0.0, None, 50.0, 5, 2024, "5-2024"),       # الموظف 12 محذوف
            (14, 12, dt.datetime(2024, 6, 13), 5, 41.6, 0.0, "سلفة شخصية 11/6/2024", 41.6, 6, 2024, "6-2024")]
    result = run_import(db, advances_source(rows), (ADVANCES_MAP,), report_dir=tmp_path)
    table = result.tables[0]
    assert result.committed and table.ok and table.access_count == 3 and table.inserted == 2
    assert len(table.skipped) == 1 and "السجلّ 11" in table.skipped[0] and "emp_id = 12" in table.skipped[0]
    stored = db.fetch_all("SELECT id, entry_no, employee_id, amount, other_amount, total_amount, month_year "
                         "FROM hr.advances ORDER BY id")
    assert [(r["id"], r["entry_no"], r["employee_id"], r["amount"], r["other_amount"], r["total_amount"],
             r["month_year"]) for r in stored] == [
        (3, 1, 4, 50, 0, 50, "5-2024"), (14, 12, 5, pytest.approx(41.6), 0, pytest.approx(41.6), "6-2024")]
    report = result.report_path.read_text(encoding="utf-8")
    assert "لم يُنقل: السجلّ 11" in report and "| 3 | 2 | 0 | 0 | 1 | ✓ |" in report
    service = AdvanceService(db)
    assert service.next_entry_no() == 13 and service.create(entry(4)) == 15         # العدّاد بعد أكبر رقم
    again = run_import(db, advances_source(rows), (ADVANCES_MAP,))                      # إعادة النقل: كما هو
    assert again.committed and again.tables[0].unchanged == 2 and len(again.tables[0].skipped) == 1


def test_import_advances_detects_month_mismatch(env):
    rows = [(1, 1, dt.datetime(2024, 5, 10), 4, 50.0, 0.0, None, 50.0, 5, 2024, "6-2024")]
    from app.data_import.table_import import DataImportError

    with pytest.raises(DataImportError, match="المطابقة"):
        run_import(env["db"], advances_source(rows), (ADVANCES_MAP,))
    assert env["db"].fetch_value("SELECT count(*) FROM hr.advances") == 0
