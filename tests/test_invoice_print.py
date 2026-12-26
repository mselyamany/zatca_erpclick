"""Offline tests for the new read-only Print Format and company isolation."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "zatca_erpclick"


class FakeFrappe:
    def __init__(self):
        self.rows = {
            ("Company", "A"): {"company_name": "Company Alpha", "custom__company_name_in_arabic__": "ألفا",
                               "tax_id": "VAT-A", "phone_no": "111", "email": "a@example.test", "custom_company_registration": "CR-A", "default_bank_account": "GL-A"},
            ("Company", "B"): {"company_name": "Company Beta", "custom__company_name_in_arabic__": "بيتا",
                               "tax_id": "VAT-B", "phone_no": "222", "email": "b@example.test", "custom_company_registration": "CR-B", "default_bank_account": "GL-B"},
            ("Customer", "C"): {"customer_name": "Buyer & Co", "zatca_customer_name_in_arabic": "العميل", "tax_id": "VAT-C"},
            ("Address", "Addr A"): {"address_line1": "Street A", "city": "Riyadh"},
            ("Address", "Addr B"): {"address_line1": "Street B", "city": "Jeddah"},
            ("Bank Account", "Bank-A"): {"bank": "Bank Alpha", "bank_account_no": "ACCOUNT-A", "iban": "IBAN-A"},
            ("Bank Account", "Bank-B"): {"bank": "Bank Beta", "bank_account_no": "ACCOUNT-B", "iban": "IBAN-B"},
        }
        self.db = NS(get_value=self.get_value, exists=lambda *args: True)
        self.DoesNotExistError = KeyError

    def get_meta(self, dt):
        return NS(has_field=lambda f: True)

    def get_value(self, dt, name, fields, as_dict=False):
        if dt == "File":
            return None
        result = self.rows.get((dt, name), {})
        return {f: result.get(f) for f in fields}

    def get_all(self, dt, filters, **kw):
        if dt == "Bank Account":
            return ["Bank-" + filters["company"]]
        if dt == "Dynamic Link":
            return []
        raise AssertionError(dt)

    def throw(self, message):
        raise ValueError(message)


def load():
    fake = FakeFrappe()
    with patch.dict(sys.modules, {"frappe": fake}):
        spec = importlib.util.spec_from_file_location("invoice_print_test", ROOT / "invoice_print.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod, fake


def invoice(company="A"):
    return dict(doctype="Sales Invoice", name="SINV-001", company=company,
                company_address="Addr " + company, customer="C", currency="SAR", docstatus=1,
                posting_date="2026-12-24", due_date="2027-01-24", total=200, net_total=200,
                discount_amount=0, total_taxes_and_charges=30, grand_total=230, conversion_rate=1,
                taxes=[dict(name="tax1", account_head="VAT 15%")],
                items=[dict(name="line1", item_code="SVC", description="<p>Service &amp; support</p>", rate=200, qty=1, net_amount=200)],
                item_wise_tax_details=[dict(item_row="line1", tax_row="tax1", rate=15, amount=30)],
                terms="Payment in 30 days.<br>Bank Details:<br>Name of Bank:- Old bank<br>IBAN:- OLD")


class InvoicePrintTest(unittest.TestCase):
    def setUp(self):
        self.m, self.frappe = load()

    def test_company_isolation_and_bank_details(self):
        a = self.m.get_invoice_print_context(invoice("A"))
        b = self.m.get_invoice_print_context(invoice("B"))
        for data, letter in [(a,"A"),(b,"B")]:
            self.assertEqual(data["seller_tax"], "VAT-" + letter)
            self.assertIn("Street " + letter, data["seller_address"])
            self.assertEqual(data["bank"]["iban"], "IBAN-" + letter)
            self.assertEqual(data["terms"], "Payment in 30 days.")
            self.assertEqual(data["buyer_tax"], "VAT-C")
        self.assertNotEqual(a["seller_en"], b["seller_en"])
        self.assertNotEqual(a["seller_phone"], b["seller_phone"])

    def test_invoice_amounts_and_tax(self):
        c = self.m.get_invoice_print_context(invoice())
        self.assertEqual(c["items"][0]["tax"], "30.00")
        self.assertEqual(c["items"][0]["rate"], "15%")
        self.assertEqual(c["items"][0]["total"], "230.00")
        self.assertEqual(c["totals"][-1][2], "SAR 230.00")
        self.assertEqual(c["qr"], "")

    def test_bilingual_company_name_logo_and_address(self):
        from jinja2.sandbox import SandboxedEnvironment
        company = self.frappe.rows[("Company", "A")]
        company.update(company_name="مؤسسة ألفا", custom__company_name_in_arabic__="مؤسسة ألفا",
                       company_logo="/files/company.png")
        self.frappe.rows[("Address", "Addr A")].update(phone="111", email_id="a@example.test", country="Saudi Arabia")
        d = invoice()
        d["company_address_display"] = "Street A<br>Phone: 111<br>Email: a@example.test"
        d["contact_mobile"] = "333"
        self.m._local_image = lambda url, attached_to=None: "data:image/png;base64,logo" if url == "/files/company.png" else ""
        c = self.m.get_invoice_print_context(d)
        self.assertEqual(c["seller_ar"], "مؤسسة ألفا")
        self.assertEqual(c["seller_en"], "")
        self.assertEqual(c["seller_address"], "Street A, Riyadh\nSaudi Arabia")
        self.assertEqual(c["buyer_phone"], "333")
        template = SandboxedEnvironment(autoescape=True).from_string(
            (ROOT / "templates/print_formats/zatca_tax_invoice.html").read_text())
        h = template.render(doc=d, get_invoice_print_context=self.m.get_invoice_print_context)
        header = h.split('class="zi-cover"', 1)[1].split('class="zi-main"', 1)[0]
        self.assertIn("data:image/png;base64,logo", header)
        self.assertIn("مؤسسة ألفا", header)
        self.assertNotIn('class="zi-name-en"', header)
        company["custom_company_name_in_english"] = "Alpha Trading"
        h = template.render(doc=d, get_invoice_print_context=self.m.get_invoice_print_context)
        header = h.split('class="zi-cover"', 1)[1].split('class="zi-main"', 1)[0]
        self.assertIn("Alpha Trading", header)
        self.assertIn("مؤسسة ألفا", header)
        self.assertIn("data:image/png;base64,logo", header)
        company["company_logo"] = None
        h = template.render(doc=d, get_invoice_print_context=self.m.get_invoice_print_context)
        header = h.split('class="zi-cover"', 1)[1].split('class="zi-main"', 1)[0]
        self.assertIn("Alpha Trading", header)
        self.assertIn("مؤسسة ألفا", header)
        self.assertNotIn('class="zi-logo"', header)

    def test_legacy_address_does_not_duplicate_contact(self):
        row, address = self.m._address("Missing", "Old road, 12345<br>Phone: 123<br>البريد الإلكتروني: x@y.test")
        self.assertNotIn("Phone", address)
        self.assertNotIn("x@y.test", address)
        self.assertEqual(address, "Old road, 12345")

    def test_foreign_currency_and_duplicate_lines(self):
        d = invoice()
        d["conversion_rate"] = 2
        d["items"].append(dict(d["items"][0], name="line2"))
        d["item_wise_tax_details"] = [dict(item_row="line1", tax_row="tax1", rate=15, amount=60),
                                      dict(item_row="line2", tax_row="tax1", rate=5, amount=20)]
        c = self.m.get_invoice_print_context(d)
        self.assertEqual([r["tax"] for r in c["items"]], ["30.00", "10.00"])
        d["item_wise_tax_details"] = []
        d["taxes"][0]["item_wise_tax_detail"] = '{"SVC": [15, 80]}'
        c = self.m.get_invoice_print_context(d)
        self.assertEqual([r["tax"] for r in c["items"]], ["—", "—"])

    def test_no_external_image_or_wrong_doctype(self):
        self.assertEqual(self.m._local_image("https://example.test/logo.png"), "")
        self.assertEqual(self.m._local_image("/files/../secret.png"), "")
        with self.assertRaises(ValueError):
            self.m.get_invoice_print_context({"doctype": "Purchase Invoice"})

    def test_inclusive_tax_and_rounding(self):
        d = invoice()
        d["total"] = 230
        d["taxes"][0].update(included_in_print_rate=1, tax_amount=30)
        d["items"][0]["net_rate"] = 200
        c = self.m.get_invoice_print_context(d)
        self.assertEqual(c["totals"][0][2], "SAR 200.00")
        self.assertEqual(c["items"][0]["price"], "SAR 200.00")
        d.update(rounded_total=231, rounding_adjustment=1)
        self.assertEqual(self.m.get_invoice_print_context(d)["totals"][-1][2], "SAR 231.00")

    def test_template_render_and_escape(self):
        try:
            from jinja2.sandbox import SandboxedEnvironment
        except ImportError:
            self.skipTest("Jinja2 unavailable in this interpreter")
        d = invoice()
        d["items"][0]["description"] = "&lt;script&gt;alert(1)&lt;/script&gt;"
        env = SandboxedEnvironment(autoescape=True)
        h = env.from_string((ROOT / "templates/print_formats/zatca_tax_invoice.html").read_text()).render(
            doc=d, get_invoice_print_context=self.m.get_invoice_print_context)
        self.assertIn("TAX INVOICE", h)
        self.assertIn("فاتورة ضريبية", h)
        self.assertIn("Bank Alpha", h)
        self.assertNotIn("<script>", h)
        self.assertIn("data:font/ttf;base64,", h)

    def test_no_optional_table_or_unmigrated_column(self):
        self.frappe.db.table_exists = lambda doctype: doctype not in ("Bank Account", "Contact", "Letter Head")
        self.frappe.db.has_column = lambda doctype, field: field != "custom__company_name_in_arabic__"
        self.frappe.rows[("Company", "A")]["custom_company_name_in_arabic"] = "ألفا بديل"
        c = self.m.get_invoice_print_context(invoice())
        self.assertEqual(c["seller_ar"], "ألفا بديل")
        self.assertEqual(c["bank"], {})
        self.assertEqual(c["seller_tax"], "VAT-A")

    def test_single_line_missing_tax_allocations(self):
        d = invoice()
        d["item_wise_tax_details"] = []
        d["taxes"][0].update(charge_type="On Net Total", rate=15)
        c = self.m.get_invoice_print_context(d)
        self.assertEqual(c["items"][0]["tax"], "30.00")
        self.assertEqual(c["items"][0]["rate"], "15%")
        self.assertEqual(c["items"][0]["total"], "230.00")

    def test_reconciled_tax_allocations_and_rejection_of_ambiguous_tax(self):
        d = invoice()
        d["items"].append(dict(d["items"][0], name="second"))
        d["item_wise_tax_details"] = []
        d["taxes"][0].update(charge_type="On Net Total", rate=15, tax_amount_after_discount_amount=60)
        d["total_taxes_and_charges"] = 60
        self.assertEqual([r["tax"] for r in self.m.get_invoice_print_context(d)["items"]], ["30.00", "30.00"])
        d["total_taxes_and_charges"] = 61
        self.assertEqual([r["tax"] for r in self.m.get_invoice_print_context(d)["items"]], ["—", "—"])

    def test_missing_data_labels_render_and_seller_contact(self):
        from jinja2.sandbox import SandboxedEnvironment
        self.frappe.rows[("Company", "A")]["default_sales_contact"] = "A contact"
        self.frappe.rows[("Contact", "A contact")] = {"mobile_no": "333"}
        self.frappe.db.table_exists = lambda dt: dt != "Bank Account"
        c = self.m.get_invoice_print_context(invoice())
        self.assertEqual(c["seller_mobile"], "333")
        self.assertNotIn("Old bank", c["terms"])
        self.assertEqual(c["terms"], "Payment in 30 days.")
        h = SandboxedEnvironment(autoescape=True).from_string(
            (ROOT / "templates/print_formats/zatca_tax_invoice.html").read_text()).render(
            doc=invoice(), get_invoice_print_context=self.m.get_invoice_print_context)
        for expected in ("Name of Bank", "Account No.", "IBAN", "QR unavailable", "333", "VAT No.", "CR."):
            self.assertIn(expected, h)

    def test_qr_attachment_old_field_metadata(self):
        # The file URL must belong to this invoice, even if attached_to_field was omitted.
        queries = []
        orig = self.frappe.db.get_value
        def get_value(dt, name, fields, as_dict=False):
            if dt == "File":
                queries.append(name.copy())
                return "valid-qr" if name.get("attached_to_name") == "SINV-001" and "attached_to_field" not in name else None
            return orig(dt, name, fields, as_dict)
        class ImageFile:
            def get(self, field): return 0
            def get_content(self): return b"\x89PNG\r\n\x1a\n" + b"test"
        self.frappe.db.get_value = get_value
        self.frappe.get_doc = lambda dt, name: ImageFile()
        d = invoice()
        d["ksa_einv_qr"] = "/private/files/qr.png"
        self.assertTrue(self.m.get_invoice_print_context(d)["qr"].startswith("data:image/png;base64,"))
        self.assertTrue(all(q["attached_to_name"] == d["name"] and q["attached_to_doctype"] == "Sales Invoice" for q in queries))


class PrintFormatRepairTest(unittest.TestCase):
    class Format(dict):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.saves = 0
        def save(self, ignore_permissions=False):
            assert ignore_permissions
            self.saves += 1
        def as_dict(self):
            return dict(self)

    def setUp(self):
        self.m, self.frappe = load()
        self.existing = self.Format(doc_type="Sales Invoice", name=self.m.FORMAT,
            html="{% set item = frappe.get_doc('Sales Invoice Additional Fields', doc.name) %}",
            print_format_builder_beta=1, format_data="old", custom_format=0, css="old")
        self.other = self.Format(doc_type="Sales Invoice", name="Other format", html="do not touch")
        self.formats = {self.m.FORMAT: self.existing, "Other format": self.other}
        self.frappe.get_installed_apps = lambda: ["frappe", "erpnext", "zatca_erpclick"]
        self.frappe.db.exists = lambda dt, name: name in self.formats if dt == "Print Format" else True
        self.frappe.get_doc = lambda dt, name: self.formats[name]
        self.frappe.get_meta = lambda dt: NS(has_field=lambda f: True, default_print_format=self.m.FORMAT)
        self.frappe.clear_cache = lambda **kw: None
        self.backups = []
        self.m._backup_print_format = lambda old: self.backups.append(old.as_dict()) or "/private/files/old.json"

    def test_repairs_exact_screenshot_error_and_preserves_other_print_formats(self):
        report = self.m.install_print_format()
        self.assertEqual(report["status"], "updated")
        self.assertEqual(report["backup"], "/private/files/old.json")
        self.assertIn("Sales Invoice Additional Fields", self.backups[0]["html"])
        self.assertNotIn("Sales Invoice Additional Fields", self.existing["html"])
        self.assertIn(self.m.REVISION, self.existing["html"])
        self.assertEqual(self.existing["print_format_builder_beta"], 0)
        self.assertEqual(self.existing["custom_format"], 1)
        self.assertIsNone(self.existing["format_data"])
        self.assertEqual(self.other["html"], "do not touch")
        self.assertEqual(self.other.saves, 0)
        self.assertEqual(self.m.verify_print_format()["current_template"], True)
        self.assertEqual(self.m.install_print_format()["status"], "unchanged")
        self.assertEqual(len(self.backups), 1)

    def test_updates_previous_release_and_preserves_new_user_edits(self):
        self.existing["html"] = "<!-- ZATCA-ERPCLICK-PRINT-R2 -->" + self.m.PREVIOUS_TEMPLATE_SIGNATURE + "\nOld template"
        self.assertEqual(self.m.install_print_format()["status"], "updated")
        self.existing["html"] += "\n<!-- manual edit -->"
        self.assertEqual(self.m.install_print_format()["status"], "unchanged")
        self.assertEqual(self.m.repair_print_format()["status"], "updated")
        self.assertEqual(len(self.backups), 2)
        self.assertIn("manual edit", self.backups[-1]["html"])

    def test_wrong_doctype_never_overwritten(self):
        self.existing["doc_type"] = "Purchase Invoice"
        with self.assertRaises(ValueError):
            self.m.repair_print_format()
        self.assertEqual(self.backups, [])
        self.assertEqual(self.existing.saves, 0)


if __name__ == "__main__":
    unittest.main()
