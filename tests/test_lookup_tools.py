"""اختبارات أدوات البحث المشتركة (المرحلة 3-ب):

* مصدر البيانات المجزّأ: أوّل 300 ثم التالية (LIMIT/OFFSET)، والبحث «يحتوي» (ILIKE) في القاعدة كلّها،
  ومجال البحث (الكلّ / حقل واحد)، والتهريب الحرفيّ لمحارف LIKE، والمطابقة التامّة للرقم المكتوب.
* نافذة البحث (البديل 2): «المعروض 300 من 750» و«عرض المزيد»، وأزرار مجال البحث، والاختيار بـ Enter.
* حقل الاختيار بأيقونة 🔍: الرقم المكتوب + Enter، والنافذة عند عدم المطابقة، والمسح، وإشارة التغيّر.
* القائمة المنسدلة: أوّل 300 + خيار «عرض المزيد»، والكتابة تبحث في القاعدة كلّها، والمختار يبقى ظاهرًا.

الجدول هنا ``lookup_people`` **مؤقّت للاختبار فقط** (750 سجلًّا)؛ واختبار الأدوات على ``hr.employees`` الحقيقي في
``test_hr_tables.py``.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QDialog

from app.services.lookup_source import (PAGE_SIZE, ListLookupSource, SearchField, SqlLookupSource,
                                        like_pattern)
from app.ui.common.lookup_field import LookupField
from app.ui.common.search_combo import MISSING, MORE, SearchCombo
from app.ui.dialogs.lookup_dialog import LookupDialog

TOTAL = 750
COLUMNS = [("employee_code", "الكود"), ("employee_no", "الرقم الوظيفي"), ("full_name", "الاسم"),
           ("department", "القسم")]
FIELDS = [SearchField("employee_code", "الكود"), SearchField("employee_no", "الرقم الوظيفي"),
          SearchField("full_name", "الاسم")]

SEED = f"""
CREATE TABLE lookup_people (id serial PRIMARY KEY, employee_code text, employee_no text, full_name text,
                           department text, is_active boolean NOT NULL DEFAULT true);
INSERT INTO lookup_people (employee_code, employee_no, full_name, department)
SELECT 'C' || g, (1000 + g)::text, 'موظف ' || g, CASE WHEN g % 2 = 0 THEN 'المحاسبة' ELSE 'المخازن' END
FROM generate_series(1, {TOTAL - 3}) g;
INSERT INTO lookup_people (employee_code, employee_no, full_name, department) VALUES
  ('X1', '9001', 'محمد أحمد علي', 'السائقون'),
  ('X2', '9002', 'أحمد سعيد', 'السائقون'),
  ('X3', '1010', 'نسبة 100%_خاصّة', 'المخازن');
UPDATE lookup_people SET is_active = false WHERE employee_code = 'X2';
"""


@pytest.fixture()
def source(temp_db):
    temp_db.execute_script(SEED)
    return SqlLookupSource("lookup_people", "id, employee_code, employee_no, full_name, department", FIELDS,
                           order_by="id", db=temp_db)


def ids(rows):
    return [r["id"] for r in rows]


# ---- مصدر البيانات -----------------------------------------------------------------------
def test_like_pattern_escapes_wildcards():
    assert like_pattern("أحم") == "%أحم%"
    assert like_pattern("100%_x\\") == "%100\\%\\_x\\\\%"


def test_sql_source_pages_search_whole_db_and_scope(source):
    first = source.fetch()
    assert len(first) == PAGE_SIZE and source.count() == TOTAL
    second = source.fetch(offset=PAGE_SIZE)
    assert len(second) == PAGE_SIZE and ids(first)[-1] < ids(second)[0]
    assert len(source.fetch(offset=2 * PAGE_SIZE)) == TOTAL - 2 * PAGE_SIZE
    # البحث في القاعدة كلّها: «أحمد» في آخر السجلّات (خارج أوّل 300) — وأيّ جزء من الاسم
    found = source.fetch("أحمد")
    assert [r["full_name"] for r in found] == ["محمد أحمد علي", "أحمد سعيد"] and source.count("أحمد") == 2
    assert [r["employee_code"] for r in source.fetch("مد ع")] == ["X1"]
    # مجال البحث: الحقل المختار وحده
    assert source.count("سعيد", "employee_no") == 0 and source.count("سعيد", "full_name") == 1
    assert source.count("1", "employee_no") == TOTAL - 1                 # كلّ الأرقام إلا 9002
    assert source.count("c", "employee_code") == TOTAL - 3 and source.count("c", "full_name") == 0
    assert source.count("c74", "employee_code") == 9                    # C74 و C740…C747 (دون حساسية الحالة)
    # محارف LIKE تُبحث حرفيًّا
    assert [r["employee_code"] for r in source.fetch("0%_")] == ["X3"]
    # المطابقة التامّة للرقم المكتوب، والسجلّ برقمه
    assert [r["full_name"] for r in source.find_exact("employee_no", " 9001 ")] == ["محمد أحمد علي"]
    assert source.find_exact("employee_no", "900") == []
    assert source.get(found[0]["id"])["employee_no"] == "9001" and source.get(-5) is None


def test_sql_source_fixed_where(temp_db, source):
    active = SqlLookupSource("lookup_people", "id, employee_no, full_name", FIELDS, order_by="id",
                             where="is_active = %s", where_params=[True], db=temp_db)
    assert active.count() == TOTAL - 1 and active.count("أحمد") == 1
    assert active.find_exact("employee_no", "9002") == []
    assert len(active.fetch("أحمد", "full_name")) == 1


def test_list_source_same_rules():
    rows = [{"id": i, "employee_no": str(1000 + i), "full_name": f"موظف {i}"} for i in range(1, 701)]
    src = ListLookupSource(rows, search_fields=FIELDS[1:])
    assert len(src.fetch()) == PAGE_SIZE and src.count() == 700
    assert ids(src.fetch(offset=600)) == list(range(601, 701))
    assert src.count("موظف 7") == 12 and src.count("1700", "employee_no") == 1
    assert src.count("1700", "full_name") == 0
    assert src.find_exact("employee_no", "1005")[0]["id"] == 5 and src.get(7)["full_name"] == "موظف 7"


# ---- نافذة البحث ---------------------------------------------------------------------------
def test_dialog_first_300_and_show_more(qapp, source):
    dialog = LookupDialog("الموظفون", COLUMNS, source=source, search_delay_ms=0)
    assert dialog.table.rowCount() == PAGE_SIZE
    assert dialog.count.text() == f"المعروض 300 من {TOTAL}"
    assert not dialog.more_button.isHidden() and dialog.more_button.text() == "عرض المزيد (300)"
    dialog.table.select_index(5)
    assert dialog.load_more() == PAGE_SIZE and dialog.table.rowCount() == 600
    assert dialog.table.selected_index() == 5                           # يبقى الصفّ المختار
    assert dialog.more_button.text() == "عرض المزيد (150)"
    assert dialog.load_more() == 150 and dialog.count.text() == f"عدد السجلّات: {TOTAL}"
    assert dialog.more_button.isHidden() and dialog.load_more() == 0


def test_dialog_scope_buttons_search_and_enter(qapp, source):
    dialog = LookupDialog("الموظفون", COLUMNS, source=source, search_delay_ms=0)
    assert list(dialog.scope_buttons) == ["", "employee_code", "employee_no", "full_name"]
    assert [b.text() for b in dialog.scope_buttons.values()] == ["الكلّ", "الكود", "الرقم الوظيفي", "الاسم"]
    assert dialog.scope_buttons[""].isChecked() and dialog.current_field() is None
    dialog.search.setText("أحمد")                                       # من القاعدة كلّها (آخر السجلّات)
    assert dialog.table.rowCount() == 2 and dialog.more_button.isHidden()
    dialog.search.setText("سعيد")
    dialog.set_field("employee_no")
    assert dialog.table.rowCount() == 0 and dialog.count.text() == "عدد السجلّات: 0"
    dialog.set_field("full_name")
    assert dialog.table.rowCount() == 1
    dialog.search.setText("1")
    dialog.set_field("employee_no")
    assert dialog.total == TOTAL - 1 and dialog.table.rowCount() == PAGE_SIZE
    assert dialog.load_more() == PAGE_SIZE                               # الصفحة التالية بالمجال نفسه
    # ↓ من خانة البحث ينقل في الجدول، و Enter يختار
    dialog.search.setText("9001")
    dialog.set_field(None)
    dialog.search.setText("أحمد")
    down = QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier)
    qapp.sendEvent(dialog.search, down)
    assert dialog.table.selected_index() == 1
    dialog.search.returnPressed.emit()
    assert dialog.result() == QDialog.Accepted and dialog.selected_row["full_name"] == "أحمد سعيد"
    assert dialog.selected_id == dialog.selected_row["id"]


def test_dialog_debounced_search_runs_on_enter(qapp, source):
    dialog = LookupDialog("الموظفون", COLUMNS, source=source, initial_text="سعيد")
    assert dialog.search_delay_ms > 0 and dialog.table.rowCount() == 1      # النصّ الأوّلي يُبحث فورًا
    dialog.search.setText("محمد أحمد")                                   # ينتظر توقّف الكتابة…
    assert dialog._timer.isActive() and dialog.table.rowCount() == 1
    dialog.search.returnPressed.emit()                                   # …و Enter يبحث ثم يختار
    assert dialog.selected_row["employee_no"] == "9001"


def test_dialog_old_style_rows_still_work(qapp):
    rows = [{"id": i, "username": f"user{i}"} for i in range(1, 401)]
    dialog = LookupDialog("المستخدمون", [("username", "المستخدم")], rows)
    assert not dialog.scope_buttons and dialog.table.rowCount() == PAGE_SIZE
    assert dialog.count.text() == "المعروض 300 من 400"
    dialog.search.setText("user39")
    assert dialog.table.rowCount() == 11 and dialog.count.text() == "عدد السجلّات: 11"


# ---- حقل الاختيار بأيقونة 🔍 -------------------------------------------------------------
def make_field(source):
    return LookupField(source, "الموظفون", COLUMNS, key_field="employee_no", display_field="full_name",
                       key_placeholder="الرقم الوظيفي")


def test_lookup_field_typed_number_and_clear(qapp, source):
    field = make_field(source)
    changes = []
    field.changed.connect(changes.append)
    assert field.name_edit.isReadOnly() and field.search_button.text() == "🔍"
    field.key_edit.setText("9001")
    field.key_edit.returnPressed.emit()
    assert field.record()["full_name"] == "محمد أحمد علي" and field.name_edit.text() == "محمد أحمد علي"
    assert changes == [field.value()]
    # رقم غير موجود + مغادرة الخانة دون Enter: يرجع الرقم السابق (لا نافذة)
    field.key_edit.setText("77777")
    field.key_edit.editingFinished.emit()
    assert field.key_edit.text() == "9001" and len(changes) == 1
    # set_value برقم السجلّ، ثم المسح
    other = source.find_exact("employee_no", "9002")[0]
    assert field.set_value(other["id"]) and field.name_edit.text() == "أحمد سعيد"
    field.clear_button.click()
    assert field.value() is None and field.key_edit.text() == "" and changes[-1] is None
    assert not field.set_value(-1) and field.value() is None


def test_lookup_field_opens_dialog_when_not_unique(qapp, source, monkeypatch):
    field = make_field(source)
    seen = {}

    def fake_exec(dialog):
        seen["text"], seen["rows"] = dialog.search.text(), dialog.table.rowCount()
        dialog.table.select_index(0)
        dialog._choose()
        return True

    monkeypatch.setattr(LookupDialog, "exec", fake_exec)
    field.key_edit.setText("مد أح")                                      # ليس رقمًا تامًّا ← النافذة بالنصّ
    field.key_edit.returnPressed.emit()
    assert seen == {"text": "مد أح", "rows": 1} and field.record()["employee_no"] == "9001"
    # 🔍 دون نصّ: النافذة على أوّل 300
    monkeypatch.setattr(LookupDialog, "exec", lambda d: seen.update(rows=d.table.rowCount()) or False)
    assert not field.open_dialog() and seen["rows"] == PAGE_SIZE
    assert field.key_edit.text() == "9001"                                # أُغلقت دون اختيار: يبقى ما كان
    field.setEnabled(False)
    assert not field.open_dialog()


# ---- القائمة المنسدلة ------------------------------------------------------------------------
def combo_with(source):
    combo = SearchCombo()
    combo.search_delay_ms = 0
    combo.set_source(source, text_fn=lambda r: r["full_name"],
                     search_fn=lambda r: f"{r['employee_code']} {r['employee_no']}")
    return combo


def test_search_combo_first_300_and_more_item(qapp, source):
    combo = combo_with(source)
    assert combo.count() == PAGE_SIZE + 1 and combo.itemData(PAGE_SIZE) is MORE
    assert combo.itemText(PAGE_SIZE) == "⬇ عرض المزيد (300)" and combo.value() is MISSING
    combo.setCurrentIndex(3)
    combo.activated.emit(3)
    combo.setCurrentIndex(PAGE_SIZE)                                     # اختيار «عرض المزيد»
    combo.activated.emit(PAGE_SIZE)
    assert combo.count() == 2 * PAGE_SIZE + 1 and combo.currentIndex() == 3   # يبقى الاختيار السابق
    assert combo.value() == combo.itemData(3)
    assert combo.load_more() == TOTAL - 2 * PAGE_SIZE and combo.count() == TOTAL
    assert all(combo.itemData(i) is not MORE for i in range(combo.count()))


def test_search_combo_typed_search_whole_db_and_keeps_selection(qapp, source):
    combo = combo_with(source)
    target = source.find_exact("employee_no", "9002")[0]
    combo.set_value(target["id"])                                        # خارج الصفحة الأولى: يُضاف أوّلها
    assert combo.currentText() == "أحمد سعيد" and combo.value() == target["id"]
    assert combo.count() == PAGE_SIZE + 2
    combo.lineEdit().setText("أحمد")
    combo.lineEdit().textEdited.emit("أحمد")                            # الكتابة ← بحث في القاعدة كلّها
    names = [combo.itemText(i) for i in range(combo.count())]
    assert names == ["محمد أحمد علي", "أحمد سعيد"] and combo.lineEdit().text() == "أحمد"
    assert combo.value() is MISSING                                      # النصّ وحده لا يطابق خيارًا
    combo.lineEdit().setText("موظف")
    combo.search("موظف")                                                 # كثير ← 300 + «عرض المزيد»
    assert combo.itemData(combo.count() - 1) is MORE and combo.lineEdit().text() == "موظف"
    assert combo.total == source.count("موظف") > PAGE_SIZE
    assert combo.load_more() == PAGE_SIZE and combo.count() == 2 * PAGE_SIZE + 1
    assert combo.load_more() == combo.total - 2 * PAGE_SIZE
    assert combo.count() == combo.total and combo.lineEdit().text() == "موظف"
    combo.setEditText("محمد أحمد علي")
    combo.search("محمد أحمد علي")
    combo.setEditText("محمد أحمد علي")
    assert combo.value() == source.find_exact("employee_no", "9001")[0]["id"]


def test_search_combo_static_items_unchanged(qapp):
    combo = SearchCombo()
    combo.set_items([(1, "مشروع أ", "عميل س"), (2, "مشروع ب", "")])
    combo.set_value(2)
    assert combo.value() == 2
    combo.setEditText("غير موجود")
    assert combo.value() is MISSING
    combo.setEditText("مشروع أ")
    assert combo.value() == 1 and combo.count() == 2


def test_dialog_name_column_wide_department_narrow(qapp, source):
    """طلب المستخدم: النافذة أعرض، وعمود الاسم يأخذ بقيّة العرض، والقسم على قدر محتواه."""
    from PySide6.QtWidgets import QHeaderView

    from app.ui.dialogs.lookup_dialog import DIALOG_SIZE

    field = make_field(source)
    dialog = field.make_dialog()
    assert (dialog.width(), dialog.height()) == DIALOG_SIZE and DIALOG_SIZE[0] > 820
    header = dialog.table.horizontalHeader()
    assert header.sectionResizeMode(2) == QHeaderView.Stretch and not header.stretchLastSection()
    dialog.show()
    qapp.processEvents()
    assert dialog.table.columnWidth(2) > 2 * dialog.table.columnWidth(3)      # الاسم أعرض بكثير من القسم
    dialog.load_more()
    assert header.sectionResizeMode(2) == QHeaderView.Stretch                   # يبقى بعد «عرض المزيد»
    dialog.close()
