"""Native Purchase Invoice layout only; no business data or integration writes."""
from json import dumps, loads
from pathlib import Path

import frappe

from .invoice_zatca_tab import _tab_members

APP = "zatca_erpclick"
DOCTYPE = "Purchase Invoice"
MODULE = "ZK ERP Click"
TAB = "custom_zatca_tab"
ANCHOR = "custom_zatca_tab_anchor"
SECTION = "custom_section_break_fse8j"
NEW = {ANCHOR: "HTML", TAB: "Tab Break"}


def _definitions():
    p = Path(__file__).resolve().parent / "fixtures" / "custom_field.json"
    return [row for row in loads(p.read_text(encoding="utf-8")) if row.get("dt") == DOCTYPE]


def _actual_fields():
    frappe.clear_cache(doctype=DOCTYPE)
    return list(frappe.get_meta(DOCTYPE, cached=False).fields)


def _layout_matches(fields, block):
    names = [f.fieldname for f in fields]
    members = _tab_members(fields)
    if ANCHOR not in names:
        return False
    start = names.index(ANCHOR)
    return (names[start:start + len(block)] == block
            and all(members.get(name) == TAB for name in block[1:])
            and not any(members.get(name) == TAB and name not in block for name in names))


def _repair_order(fields, block):
    if _layout_matches(fields, block):
        return False
    setters = frappe.get_all("Property Setter", filters={"doc_type": DOCTYPE,
        "doctype_or_field": "DocType", "property": "field_order"}, fields=["name", "value"])
    if len(setters) != 1:
        return False
    try:
        previous = loads(setters[0].value)
        if not isinstance(previous, list) or not all(isinstance(n, str) for n in previous):
            return False
    except (ValueError, TypeError):
        return False
    names = [f.fieldname for f in fields]
    if not set(block).issubset(names):
        return False
    # Keep all other fields in their existing relative order. Do not put
    # unrelated custom fields into the newly added ZATCA tab.
    updated = [n for n in names if n not in block] + block
    if updated == previous:
        return False
    frappe.db.set_value("Property Setter", setters[0].name, "value",
                        dumps(updated, ensure_ascii=False), update_modified=False)
    return True


def apply_purchase_invoice_zatca_tab():
    if APP not in frappe.get_installed_apps() or not frappe.db.exists("DocType", DOCTYPE):
        return {"status": "skipped_not_installed"}
    definitions = _definitions()
    block = [r["fieldname"] for r in definitions]
    rows = frappe.get_all("Custom Field", filters={"dt": DOCTYPE, "fieldname": ("in", block)},
        fields=["name", "fieldname", "fieldtype", "module", "insert_after", "label"])
    existing = {r.fieldname:r for r in rows}
    invalid = [r["fieldname"] for r in definitions
               if (r["fieldname"] not in existing and r["fieldname"] not in NEW)
               or (r["fieldname"] in existing and
                   (existing[r["fieldname"]].module != MODULE or
                    existing[r["fieldname"]].fieldtype != r["fieldtype"]))]
    if invalid:
        result = {"status":"review_missing_or_conflicting_fields", "fields":invalid}
        print("[Purchase ZATCA layout]", result)
        return result
    changed = []
    for d in definitions:
        n = d["fieldname"]
        old = existing.get(n)
        if old is None:
            frappe.get_doc(dict(d)).insert(ignore_permissions=True)
            changed.append(n)
            continue
        updates = {}
        if old.insert_after != d["insert_after"]:
            updates["insert_after"] = d["insert_after"]
        if n in (TAB, SECTION) and old.label != d["label"]:
            updates["label"] = d["label"]
        if updates:
            frappe.db.set_value("Custom Field", old.name, updates, update_modified=False)
            changed.append(n)
    fields = _actual_fields()
    repaired = _repair_order(fields, block)
    if repaired:
        fields = _actual_fields()
    tab = next((f for f in fields if f.fieldname == TAB), None)
    ok = (_layout_matches(fields, block) and tab and tab.label == "ZATCA"
          and not getattr(tab, "hidden", False) and not getattr(tab, "depends_on", None))
    result = {"status": "ok" if ok else "review_custom_layout", "tab": "ZATCA",
              "changed_layout_fields": changed, "existing_field_order_repaired": repaired}
    if not ok:
        print("[Purchase ZATCA layout]", result)
    return result
