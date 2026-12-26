import frappe

def execute():
    if not frappe.db.table_exists("Workspace Sidebar"):
        return
    frappe.db.sql("""
        UPDATE `tabWorkspace Sidebar`
        SET title = 'ZK ERP Click'
        WHERE title = 'ZK ERP Click'
    """)