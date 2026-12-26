"""Sales Invoice layout only. No invoice values, business rules, or requests.

The tab and its fields are owned by zatca_erpclick's fixtures, not ERPClick
Theme. Native Frappe Custom Field metadata is used for both new and existing
sites. Ordinary fields, role permissions, and POS Invoice remain unchanged.
"""
from json import dumps, loads
from pathlib import Path

import frappe

APP = "zatca_erpclick"
DOCTYPE = "Sales Invoice"
MODULE = "ZK ERP Click"
TAB = "custom_integrations"
ANCHOR = "custom_zatca_tab_anchor"
NEW_LAYOUT_FIELDS = {
    ANCHOR: "HTML",
    "custom_zatca_status_section": "Section Break",
    "custom_zatca_offline_section": "Section Break",
}


def _definitions():
    path = Path(__file__).resolve().parent / "fixtures" / "custom_field.json"
    return [row for row in loads(path.read_text(encoding="utf-8"))
            if row.get("dt") == DOCTYPE]


def _actual_fields():
    # Refresh metadata, not any Sales Invoice document.
    frappe.clear_cache(doctype=DOCTYPE)
    return list(frappe.get_meta(DOCTYPE, cached=False).fields)


def _tab_members(fields):
    active = None
    result = {}
    for field in fields:
        if field.fieldtype == "Tab Break":
            active = field.fieldname
        result[field.fieldname] = active
    return result


def _move_block(names, block):
    """Retain every unrelated field's relative order; keep the old tab position."""
    owned = set(block)
    result = []
    inserted = False
    for name in names:
        if name == TAB:
            if not inserted:
                result.extend(block)
                inserted = True
        elif name not in owned:
            result.append(name)
    if not inserted:
        result.extend(block)
    return result


def _layout_matches(fields, block):
    membership = _tab_members(fields)
    names = [field.fieldname for field in fields]
    return (
        [name for name in names if name in set(block)] == block
        and all(membership.get(name) == TAB for name in block if name != ANCHOR)
    )


def _repair_existing_field_order(fields, block):
    """Frappe v16 field_order Property Setters take priority over insert_after.

    Do not create a global property setter or override unrelated settings.
    If an existing, explicitly customized ordering still places the fields
    in other tabs, move only the owned block within that ordering.
    """
    if _layout_matches(fields, block):
        return False
    setters = frappe.get_all(
        "Property Setter",
        filters={"doc_type": DOCTYPE, "doctype_or_field": "DocType",
                 "property": "field_order"},
        fields=["name", "value"],
    )
    if len(setters) != 1:
        return False
    record = setters[0]
    try:
        old_order = loads(record.value)
        if not isinstance(old_order, list) or not all(isinstance(x, str) for x in old_order):
            return False
    except (TypeError, ValueError):
        return False
    names = [field.fieldname for field in fields]
    if not set(block).issubset(names):
        return False
    # Preserve the effective position/order of every unrelated field, including
    # custom fields absent from older property setter JSON.
    new_order = _move_block(names, block)
    if new_order == old_order:
        return False
    frappe.db.set_value("Property Setter", record.name, "value",
                        dumps(new_order, ensure_ascii=False), update_modified=False)
    return True


def apply_sales_invoice_zatca_tab():
    """Idempotent after-sync/after-migrate hook; also usable via bench execute.

    This function changes only labels and the insert_after relationships of
    existing app-owned metadata and creates three non-value layout fields.
    It deliberately does not rewrite field types, values, validation, links,
    permissions, defaults, or any Sales Invoice record.
    """
    if APP not in frappe.get_installed_apps():
        return {"installed": False, "status": "skipped_not_installed"}
    definitions = _definitions()
    block = [row["fieldname"] for row in definitions]
    rows = frappe.get_all("Custom Field", filters={"dt": DOCTYPE,
                         "fieldname": ("in", block)},
                         fields=["name", "fieldname", "fieldtype", "module",
                                 "insert_after", "label", "depends_on"])
    existing = {row.fieldname: row for row in rows}
    # Never adopt a different app's field or silently proceed on an incomplete
    # installation. This also prevents the theme from creating a tab alone.
    invalid = [
        definition["fieldname"] for definition in definitions
        if (definition["fieldname"] not in existing and
            definition["fieldname"] not in NEW_LAYOUT_FIELDS)
        or (definition["fieldname"] in existing and
            (existing[definition["fieldname"]].module != MODULE or
             existing[definition["fieldname"]].fieldtype != definition["fieldtype"]))
    ]
    if invalid:
        message = {"installed": True, "status": "review_missing_or_conflicting_fields",
                   "fields": invalid}
        print("[ZATCA layout]", message)
        return message

    # In a direct in-place update, preserve a locally customized visibility
    # condition from the old Offline-Integrations tab in its new section.
    legacy_tab = existing[TAB]
    transfer_offline_condition = legacy_tab.label != "ZATCA" or bool(legacy_tab.depends_on)
    changed = []
    for definition in definitions:
        if definition["fieldname"] == "custom_zatca_offline_section" and transfer_offline_condition:
            definition = dict(definition, depends_on=legacy_tab.depends_on)
        fieldname = definition["fieldname"]
        current = existing.get(fieldname)
        if current is None:
            # Two Section Breaks and one hidden HTML marker. None stores
            # transaction data or adds a Sales Invoice database value column.
            assert NEW_LAYOUT_FIELDS.get(fieldname) == definition["fieldtype"]
            doc = frappe.get_doc(dict(definition))
            doc.insert(ignore_permissions=True)
            changed.append(fieldname)
            continue
        updates = {}
        if current.insert_after != definition["insert_after"]:
            updates["insert_after"] = definition["insert_after"]
        if fieldname in (TAB, "custom_section_break_gqwpx") and current.label != definition["label"]:
            updates["label"] = definition["label"]
        if (fieldname == "custom_zatca_offline_section" and transfer_offline_condition
                and current.depends_on != definition["depends_on"]):
            updates["depends_on"] = definition["depends_on"]
        if fieldname == TAB and current.depends_on:
            # Tab remains available on installed sites. The old Saudi Arabia
            # condition is retained on the Offline Integrations section (fixture).
            updates["depends_on"] = None
        if updates:
            frappe.db.set_value("Custom Field", current.name, updates, update_modified=False)
            changed.append(fieldname)
    fields = _actual_fields()
    order_repaired = _repair_existing_field_order(fields, block)
    if order_repaired:
        fields = _actual_fields()
    membership = _tab_members(fields)
    wrong = [name for name in block if name != ANCHOR and membership.get(name) != TAB]
    effective_tab = next((field for field in fields if field.fieldname == TAB), None)
    # Detect site-specific Property Setters overriding the label/visibility.
    # Do not change any additional customized property behind the user's back.
    effective_label = getattr(effective_tab, "label", "ZATCA")
    tab_hidden = bool(getattr(effective_tab, "hidden", False))
    tab_dependency = getattr(effective_tab, "depends_on", None)
    layout_ok = (_layout_matches(fields, block) and effective_label == "ZATCA"
                 and not tab_hidden and not tab_dependency)
    result = {
        "installed": True,
        "tab": "ZATCA",
        "effective_tab_label": effective_label,
        "tab_hidden": tab_hidden,
        "tab_dependency": tab_dependency,
        "status": "ok" if layout_ok else "review_custom_layout",
        "changed_layout_fields": changed,
        "existing_field_order_repaired": order_repaired,
        "outside_zatca_tab": wrong,
    }
    if result["status"] != "ok":
        print("[ZATCA layout]", result)
    return result
