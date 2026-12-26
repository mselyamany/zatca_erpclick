"""Display-only branding updates for fresh and previously installed sites.

Database record names, module names, DocTypes, routes and operational data
are intentionally left unchanged.
"""
import json

import frappe

OLD = "ZK ERP Click"
NEW = "Zatca ERPClick"
APP = "zatca_erpclick"

LABELS = {
    OLD: NEW,
    OLD + " Setting": NEW + " Setting",
    OLD + " Success Log": NEW + " Success Log",
    OLD + " Event Log": NEW + " Event Log",
    OLD + " Dashboard": NEW + " Dashboard",
}


def _set_unique_label(doctype, name, field):
    """Change branding only, and do not collide with an already created icon."""
    if not frappe.db.exists(doctype, name):
        return
    if frappe.db.get_value(doctype, name, field) != OLD:
        return
    conflict = frappe.db.exists(doctype, {field: NEW, "name": ("!=", name)})
    if not conflict:
        frappe.db.set_value(doctype, name, field, NEW, update_modified=False)


def _update_workspace_header():
    if not frappe.db.exists("Workspace", OLD):
        return
    content = frappe.db.get_value("Workspace", OLD, "content")
    try:
        blocks = json.loads(content or "[]")
    except (TypeError, ValueError):
        return
    if not isinstance(blocks, list):
        return
    changed = False
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "header":
            continue
        data = block.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("text"), str):
            continue
        original = data["text"]
        # This is the Workspace header's display copy, not a route or identifier.
        if OLD in original:
            data["text"] = original.replace(OLD, NEW)
            changed = True
    if changed:
        frappe.db.set_value(
            "Workspace",
            OLD,
            "content",
            json.dumps(blocks, ensure_ascii=False, separators=(",", ":")),
            update_modified=False,
        )


def _update_sidebar_items(child_doctype, parent_doctype, parents):
    if not parents or not frappe.db.table_exists(child_doctype):
        return
    rows = frappe.get_all(
        child_doctype,
        filters={
            "parenttype": parent_doctype,
            "parent": ("in", list(parents)),
            "label": ("in", list(LABELS)),
        },
        fields=["name", "label", "link_to"],
    )
    for row in rows:
        # Preserve user-customized labels and unrelated links.
        if row.label == row.link_to and row.label in LABELS:
            frappe.db.set_value(
                child_doctype, row.name, "label", LABELS[row.label], update_modified=False
            )


def apply_display_branding():
    """Idempotent after-install / after-migrate label repair.

    Never deletes or renames documents, and never changes link_to, module or
    other routing keys. Workspace name/title/label remain stable for v15/v16;
    their visible text is mapped by the language files and branding.js.
    """
    _update_workspace_header()

    if frappe.db.table_exists("Desktop Icon"):
        _set_unique_label("Desktop Icon", OLD, "label")
        # Handle a generated App icon whose ID differs from the fixture's key.
        icons = frappe.get_all(
            "Desktop Icon", filters={"app": APP, "label": OLD}, pluck="name"
        )
        for name in icons:
            _set_unique_label("Desktop Icon", name, "label")

    # Frappe 16's original workspace-sidebar implementation (title is display
    # text, while name stays the stable Link target, as in the upstream patch).
    if frappe.db.table_exists("Workspace Sidebar"):
        _set_unique_label("Workspace Sidebar", OLD, "title")
        _update_sidebar_items("Workspace Sidebar Item", "Workspace Sidebar", {OLD})

    # Newer v16 builds use module sidebars. Keep their title/name consistent,
    # and change only persisted row labels; the title is translated on render.
    if frappe.db.table_exists("Sidebar"):
        parents = set(
            frappe.get_all("Sidebar", filters={"module": OLD}, pluck="name")
        )
        if frappe.db.exists("Sidebar", OLD):
            parents.add(OLD)
        _update_sidebar_items("Sidebar Item", "Sidebar", parents)

    frappe.clear_cache()
