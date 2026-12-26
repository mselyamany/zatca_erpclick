app_name = "zatca_erpclick"
app_title = "Zatca ERPClick"
app_publisher = "Click Business Solutions"
app_description = "Implementaiton of Saudi E-Invoicing Phase-2 on Frappe ERPNext"
app_email = ""  # No Click support email was supplied.
app_license = "mit"
app_home = "/app/zk-erp-click"

from frappe import _

from . import __version__ as app_version

add_to_apps_screen = [
    {
        "name": app_name,
        "logo": "/assets/zatca_erpclick/images/click.png",
        "title": app_title,
        "route": "/app/zk-erp-click",  # <-- add leading /app/
    }
]


scheduler_events = {
    "cron": {
        "*/30 * * * *": [
            "zatca_erpclick.zk_erp_click.scheduler_event.submit_invoices_to_zatca_background_process"
        ]
    }
}


doc_events = {
    "Sales Invoice": {
        # "before_insert":"zatca_erpclick.zk_erp_click.sales_invoice_hooks.set_draft_series",
        "before_cancel": "zatca_erpclick.zk_erp_click.validations.before_save",
        "before_submit": "zatca_erpclick.zk_erp_click.tax_error.validate_sales_invoice_taxes",
        "after_insert": "zatca_erpclick.zk_erp_click.validations.duplicating_invoice",
        "on_submit": [
            # "zatca_erpclick.zk_erp_click.sales_invoice_hooks.rename_invoice_on_submit",
             "zatca_erpclick.zk_erp_click.sign_invoice.zatca_background_on_submit"
            ]
    },
    "POS Invoice": {
        "before_cancel": "zatca_erpclick.zk_erp_click.validations.before_save",
        "before_submit": "zatca_erpclick.zk_erp_click.tax_error.validate_sales_invoice_taxes",
        "after_insert": "zatca_erpclick.zk_erp_click.validations.duplicating_invoice",
        "on_submit": "zatca_erpclick.zk_erp_click.pos_sign.zatca_background_on_submit",
    },
}




jinja = {
    "methods": [
        "zatca_erpclick.zk_erp_click.utils.arabic_money_in_words",
        "zatca_erpclick.zk_erp_click.utils.arabic_number",
        "zatca_erpclick.zk_erp_click.print_utils.saudi_riyal_font_face",
        "zatca_erpclick.invoice_print.get_invoice_print_context",
        "zatca_erpclick.purchase_invoice_print.get_purchase_invoice_print_context",
    ]
}

doctype_js = {
    "Sales Invoice": [
        # "public/js/draft.js",
        "public/js/our_sales_invoice.js",
        "public/js/print.js",
        "public/js/badge.js"
       
    ],
    "Company": "public/js/company.js",
    "POS Invoice": ["public/js/our_pos_invoice.js", "public/js/badge_pos.js"],
    "Purchase Invoice": "public/js/purchase_invoice.js",
}

doctype_list_js = {
    "Sales Invoice": "public/js/resubmit.js",
    "POS Invoice": "public/js/resubmitpos.js",
}

app_include_css = [
    "/assets/zatca_erpclick/css/tooltip.css",
    "/assets/zatca_erpclick/css/saudi_riyal.css",
]
web_include_css = ["/assets/zatca_erpclick/css/saudi_riyal.css"]
app_include_js = [
    "/assets/zatca_erpclick/js/tooltip.js",
    "/assets/zatca_erpclick/js/sales_item.js",
    "/assets/zatca_erpclick/js/click_credits.js",
    "/assets/zatca_erpclick/js/display_branding.js",
]

# Display labels only, including on sites installed before this branding update.
after_install = "zatca_erpclick.branding.apply_display_branding"
after_migrate = [
    "zatca_erpclick.branding.apply_display_branding",
    "zatca_erpclick.invoice_zatca_tab.apply_sales_invoice_zatca_tab",
    "zatca_erpclick.invoice_print.install_print_format",
    "zatca_erpclick.purchase_invoice_zatca_tab.apply_purchase_invoice_zatca_tab",
    "zatca_erpclick.purchase_invoice_print.install_purchase_print_format",
]
# On a fresh installation, fixtures are synchronized after after_install.
after_sync = [
    "zatca_erpclick.invoice_zatca_tab.apply_sales_invoice_zatca_tab",
    "zatca_erpclick.invoice_print.install_print_format",
    "zatca_erpclick.purchase_invoice_zatca_tab.apply_purchase_invoice_zatca_tab",
    "zatca_erpclick.purchase_invoice_print.install_purchase_print_format",
]

fixtures = [
    {
        "dt": "Desktop Icon",
        "filters": [["label", "=", "Zatca ERPClick"]]
    },
    {"dt": "Custom Field", "filters": [["module", "=", "ZK ERP Click"]]},
]
import zatca_erpclick.overrides.return_validation