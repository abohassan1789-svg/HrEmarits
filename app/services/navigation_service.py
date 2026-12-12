"""شجرة القائمة (الشريط الأخضر + القائمة المنبثقة) من سجلّ الشاشات — دون Qt.

``can`` دالة تبيّن هل للمستخدم هذه الصلاحية أم لا (والواجهة الرئيسية ترسل ``SESSION.can`` للمستخدم
الداخل؛ و``allow_all`` للاختبارات فقط):

* الشاشة التي ليس لك عليها صلاحية «عرض» **لا تظهر**.
* القسم الذي مُنعت من شاشاته كلّها **لا يظهر**.
* المجموعة التي لها ``entry`` (تقارير الإشعارات) يظهر لها **زرّ واحد** بدل أزرار أهدافها (``menu=False``)، ويُفتح لمن له
  «عرض» على أيّ منها (``view_codes``).
"""

from __future__ import annotations

from typing import Any, Callable

from app.services import permission_registry as reg

CanFn = Callable[[str], bool]


def allow_all(_code: str) -> bool:
    return True


def view_code(module_code: str, target_code: str) -> str:
    return reg.permission_code(module_code, target_code, "view")


def menu_tree(can: CanFn = allow_all) -> list[dict[str, Any]]:
    tree: list[dict[str, Any]] = []
    for s in reg.SECTIONS:
        has_targets = bool(s.targets())
        groups = []
        for g in s.groups:
            items = [{"key": t.code, "module": s.id, "title": t.name_ar, "icon": t.icon or s.icon,
                      "kind": t.kind}
                     for t in g.targets if t.menu and can(view_code(s.id, t.code))]
            if g.entry is not None:
                # زرّ واحد يجمع أهداف المجموعة المخفيّة (تقارير الإشعارات): يظهر لمن له «عرض» على أيّها.
                codes = [view_code(s.id, t.code) for t in g.targets if not t.menu and can(view_code(s.id, t.code))]
                if codes:
                    key, title, icon = g.entry
                    items.append({"key": key, "module": s.id, "title": title, "icon": icon, "kind": "report",
                                  "view_codes": codes})
            if items:
                groups.append({"title": g.title, "icon": g.icon, "items": items})
        if has_targets and not groups:
            continue
        tree.append({"id": s.id, "title": s.title, "icon": s.icon, "bottom": s.bottom,
                     "separated": s.separated,
                     "coming_soon": not has_targets, "groups": groups,
                     "count": sum(len(g["items"]) for g in groups)})
    return tree


def find_item(tree: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    for sec in tree:
        for group in sec["groups"]:
            for item in group["items"]:
                if item["key"] == key:
                    return item
    return None
