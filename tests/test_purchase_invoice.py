"""Purchase-only metadata and print regressions, using mock Frappe APIs."""
from copy import deepcopy
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from test_invoice_print import FakeFrappe

ROOT = Path(__file__).resolve().parents[1]
DEFS = [x for x in json.loads((ROOT/"zatca_erpclick/fixtures/custom_field.json").read_text()) if x["dt"]=="Purchase Invoice"]
BLOCK = [x["fieldname"] for x in DEFS]
NATIVE = ["supplier","bill_no","items","terms_tab","terms","connections_tab"]
MODULES = ["zatca_erpclick.invoice_print","zatca_erpclick.invoice_zatca_tab",
           "zatca_erpclick.purchase_invoice_print","zatca_erpclick.purchase_invoice_zatca_tab"]

def load(fake, module):
    with patch.dict(sys.modules, {"frappe":fake}):
        for m in MODULES: sys.modules.pop(m,None)
        return importlib.import_module("zatca_erpclick."+module)

class PrintFake(FakeFrappe):
    def __init__(self):
        super().__init__()
        self.rows.update({
            ("Supplier","S"): {"supplier_name":"Supplier One","custom_supplier_name_in_arabic":"المورد الأول","tax_id":"SUP-VAT"},
            ("Address","Addr S"): {"address_line1":"Supplier Street","city":"Dammam","phone":"333","email_id":"s@example.test"},
            ("Bank Account","Supplier Bank"): {"bank":"Supplier Bank","bank_account_no":"SUP-ACCOUNT","iban":"SUP-IBAN"},
        })
    def get_all(self,dt,filters,**kw):
        if dt=="Bank Account":
            assert filters["party_type"]=="Supplier" and filters["party"]=="S"
            if filters.get("name") and filters["name"]!="Supplier Bank": return []
            return ["Supplier Bank"]
        return super().get_all(dt,filters,**kw)

def sample():
    return {"doctype":"Purchase Invoice","name":"PINV-001","company":"A","supplier":"S",
        "billing_address":"Addr A","supplier_address":"Addr S","currency":"SAR","conversion_rate":2,
        "posting_date":"2026-12-24","due_date":"2027-01-24","bill_no":"SUP-2026-498","bill_date":"2026-12-23",
        "total":200,"net_total":200,"total_taxes_and_charges":30,"grand_total":230,
        "items":[{"name":"line1","item_code":"A1","description":"<p>Service &amp; support</p>","rate":200,"qty":1,
                  "net_amount":200,"purchase_order":"PO-1"}],
        "taxes":[{"name":"vat","account_head":"VAT","charge_type":"On Net Total",
            "category":"Total","add_deduct_tax":"Add","rate":15,"tax_amount_after_discount_amount":30}],
        "item_wise_tax_details":[{"item_row":"line1","tax_row":"vat","rate":15,"amount":60}],
        "terms":"Payment due in 30 days."}

class PurchasePrintTests(unittest.TestCase):
    def setUp(self):
        self.fake=PrintFake()
        self.m=load(self.fake,"purchase_invoice_print")
    def test_parties_and_company_switch(self):
        d=sample();original=deepcopy(d)
        c=self.m.get_purchase_invoice_print_context(d)
        self.assertEqual(d,original)
        self.assertEqual(c["seller_en"],"Supplier One")
        self.assertEqual(c["seller_ar"],"المورد الأول")
        self.assertEqual(c["seller_tax"],"SUP-VAT")
        self.assertEqual(c["buyer_tax"],"VAT-A")
        self.assertEqual(c["buyer_en"],"Company Alpha")
        self.assertEqual(c["buyer_email"],"a@example.test")
        self.assertEqual(c["seller_email"],"s@example.test")
        self.assertEqual(c["bank"]["iban"],"SUP-IBAN")
        self.assertEqual(c["bill_no"],"SUP-2026-498")
        self.assertEqual(c["po"],"PO-1")
        self.assertNotIn("qr",c)
        d.update(company="B",billing_address="Addr B",bank_account="Bank-B")
        b=self.m.get_purchase_invoice_print_context(d)
        self.assertEqual(b["buyer_en"],"Company Beta")
        self.assertEqual(b["buyer_tax"],"VAT-B")
        self.assertEqual(b["seller_tax"],"SUP-VAT")
        self.assertEqual(b["bank"]["iban"],"SUP-IBAN")
    def test_tax_deduct_and_valuation(self):
        d=sample()
        d["taxes"] += [
            {"name":"deduct","category":"Total","add_deduct_tax":"Deduct","charge_type":"On Net Total","rate":5,"tax_amount_after_discount_amount":10},
            {"name":"valuation","category":"Valuation","add_deduct_tax":"Add","tax_amount_after_discount_amount":80}]
        d["item_wise_tax_details"] += [{"item_row":"line1","tax_row":"deduct","rate":5,"amount":-20},
                                      {"item_row":"line1","tax_row":"valuation","rate":40,"amount":160}]
        d.update(total_taxes_and_charges=20,grand_total=220)
        c=self.m.get_purchase_invoice_print_context(d)
        self.assertEqual(c["items"][0]["tax"],"20.00")
        self.assertEqual(c["items"][0]["total"],"220.00")
        self.assertEqual(c["totals"][-1][2],"SAR 220.00")
        self.assertEqual(c["items"][0]["rate"],"15% / -5%")
        # legacy stores deduction unsigned in company currency.
        d["item_wise_tax_details"]=[]
        d["taxes"][0]["item_wise_tax_detail"]='{"A1":[15,60]}'
        d["taxes"][1]["item_wise_tax_detail"]='{"A1":[5,20]}'
        self.assertEqual(self.m.get_purchase_invoice_print_context(d)["items"][0]["tax"],"20.00")
    def test_return_and_rounding(self):
        d=sample()
        d.update(is_return=1,total=-200,net_total=-200,total_taxes_and_charges=-30,grand_total=-230,
                 rounded_total=-231,rounding_adjustment=-1)
        d["taxes"][0]["tax_amount_after_discount_amount"]=-30
        d["items"][0].update(qty=-1,net_amount=-200)
        d["item_wise_tax_details"][0]["amount"]=-60
        c=self.m.get_purchase_invoice_print_context(d)
        self.assertEqual(c["items"][0]["tax"],"-30.00")
        self.assertEqual(c["items"][0]["total"],"-230.00")
        self.assertEqual(c["totals"][-1][2],"SAR -231.00")
    def test_bad_allocations_not_fabricated(self):
        d=sample()
        d["items"].append(dict(d["items"][0],name="line2"))
        d["taxes"][0]["item_wise_tax_detail"]='{"A1":[15,120]}'
        d["item_wise_tax_details"]=[]
        d.update(total_taxes_and_charges=60,grand_total=460)
        d["taxes"][0]["tax_amount_after_discount_amount"]=60
        c=self.m.get_purchase_invoice_print_context(d)
        self.assertEqual([r["tax"] for r in c["items"]],["—","—"])
        self.assertEqual(c["totals"][-1][2],"SAR 460.00")
    def test_print_install_idempotent_and_safe_default(self):
        f=self.fake
        formats={"Sales format":{"doc_type":"Sales Invoice","html":"unchanged"}}
        f.get_installed_apps=lambda: ["zatca_erpclick"]
        f.db.exists=lambda dt,name: name in formats if dt=="Print Format" else True
        f.get_meta=lambda dt: NS(has_field=lambda _:True,default_print_format="Existing custom purchase format")
        def get_doc(*args):
            if len(args)==2:return formats[args[1]]
            row=args[0]
            def insert(ignore_permissions):
                assert ignore_permissions
                formats[row["name"]]=dict(row)
            return NS(insert=insert)
        f.get_doc=get_doc
        f.clear_cache=lambda **kw:None
        self.assertEqual(self.m.install_purchase_print_format()["status"],"created")
        self.assertEqual(formats[self.m.FORMAT]["doc_type"],"Purchase Invoice")
        self.assertIn(self.m.REVISION,formats[self.m.FORMAT]["html"])
        formats[self.m.FORMAT]["html"]+="<!-- custom edit -->"
        self.assertEqual(self.m.install_purchase_print_format()["status"],"unchanged")
        self.assertIn("custom edit",formats[self.m.FORMAT]["html"])
        self.assertEqual(formats["Sales format"]["html"],"unchanged")
        formats[self.m.FORMAT]["doc_type"]="Sales Invoice"
        self.assertEqual(self.m.install_purchase_print_format()["status"],"review_name_conflict")
        self.assertEqual(formats[self.m.FORMAT]["doc_type"],"Sales Invoice")

    def test_r1_template_upgrade_and_backup(self):
        f=self.fake
        class Existing(dict):
            def save(self,ignore_permissions=False):
                assert ignore_permissions
                self["saved"] = True
        old=Existing(doc_type="Purchase Invoice",html="<!-- ZATCA-ERPCLICK-PURCHASE-R1 -->",css="old CSS",margin_top=7)
        f.get_installed_apps=lambda: ["zatca_erpclick"]
        f.db.exists=lambda dt,name: True
        f.get_meta=lambda dt: NS(has_field=lambda _:True,default_print_format=self.m.FORMAT)
        f.get_doc=lambda dt,name: old
        f.clear_cache=lambda **kw: None
        self.m.R1_HTML_HASH=self.m._format_hash(old["html"])
        self.m.R1_CSS_HASH=self.m._format_hash(old["css"])
        backups=[]
        self.m._backup_purchase_print_format=lambda doc: backups.append(dict(doc)) or "/private/files/purchase-backup.json"
        old["html"]+="<!-- edited by user -->"
        self.assertEqual(self.m.install_purchase_print_format()["status"],"review_customized_r1")
        self.assertEqual(backups,[])
        old["html"]="<!-- ZATCA-ERPCLICK-PURCHASE-R1 -->"
        self.assertEqual(self.m.install_purchase_print_format()["status"],"updated")
        self.assertEqual(len(backups),1)
        self.assertIn(self.m.REVISION,old["html"])
        self.assertEqual(old["margin_top"],7)
        self.assertEqual(self.m.install_purchase_print_format()["status"],"unchanged")
        self.assertEqual(len(backups),1)
        old["html"]+="<!-- edited by user -->"
        self.assertEqual(self.m.install_purchase_print_format(force=True)["status"],"updated")
        self.assertEqual(len(backups),2)

    def test_render(self):
        from jinja2.sandbox import SandboxedEnvironment
        t=SandboxedEnvironment(autoescape=True).from_string((self.m.TEMPLATES/"zatca_purchase_invoice.html").read_text())
        html=t.render(doc=sample(),get_purchase_invoice_print_context=self.m.get_purchase_invoice_print_context)
        assert "PURCHASE INVOICE" in html
        header=html.split('class="zi-cover"')[1].split('class="zi-main"')[0]
        assert "Company Alpha" in header and "Supplier One" not in header
        assert "SUP-2026-498" in html and "PO-1" in html
        section=html.split('class="zi-parties zi-supplier"')[1].split('class="zi-items"')[0]
        assert "SUPPLIER DETAILS" in section and "Supplier One" in section and "SUP-VAT" in section
        assert "Company Alpha" not in section and "VAT-A" not in section
        assert "BUYER" not in section and "SELLER" not in section
        assert "TERMS AND CONDITIONS" not in html and "الشروط والأحكام" not in html
        assert "SUP-IBAN" not in html and "Supplier Bank" not in html
        assert "Payment due in 30 days" not in html
        assert "Sales Invoice Additional Fields" not in html and "ZATCA QR" not in html
        assert "Service &amp; support" in html
        with self.assertRaises(ValueError):
            self.m.get_purchase_invoice_print_context({"doctype":"Sales Invoice"})


class LayoutFake:
    def __init__(self,old=False,installed=True):
        self.installed=installed
        self.rows={r["fieldname"]:deepcopy(r) for r in DEFS if not old or r["fieldname"] not in BLOCK[:2]}
        self.writes=[]
        self.order=None
        if old:
            self.rows["custom_company_country"]["insert_after"]="company"
            self.rows["custom_section_break_fse8j"]["insert_after"]="amended_from"
            self.rows["custom_section_break_fse8j"]["label"]="Zatca Integration feilds"
            self.order=NATIVE+["unrelated_custom"]+BLOCK[2:]
            self.order.remove("custom_company_country");self.order.insert(1,"custom_company_country")
        self.db=NS(exists=lambda *args:True,set_value=self.set_value)
    def get_installed_apps(self):
        return ["zatca_erpclick"] if self.installed else ["erpclick_theme"]
    def get_all(self,dt,filters,fields):
        if dt=="Custom Field":
            assert filters["dt"]=="Purchase Invoice"
            return [NS(**r) for r in self.rows.values()]
        if dt=="Property Setter":
            assert filters["doc_type"]=="Purchase Invoice"
            return [NS(name="setter",value=json.dumps(self.order))] if self.order else []
        raise AssertionError(dt)
    def set_value(self,dt,name,field,value=None,**kw):
        self.writes.append((dt,field))
        if dt=="Custom Field":
            assert set(field)<= {"insert_after","label"}
            self.rows[name.removeprefix("Purchase Invoice-")].update(field)
        else:
            assert dt=="Property Setter" and field=="value"
            self.order=json.loads(value)
    def get_doc(self,row):
        def insert(ignore_permissions):
            assert ignore_permissions and row["fieldtype"] in ("HTML","Tab Break")
            n=row["fieldname"];self.rows[n]=row
            if self.order is not None:self.order.append(n)
        return NS(insert=insert)
    def clear_cache(self,doctype):assert doctype=="Purchase Invoice"
    def get_meta(self,doctype,cached=False):
        assert doctype=="Purchase Invoice"
        order=self.order or NATIVE+list(self.rows)
        return NS(fields=[NS(**self.rows[n]) if n in self.rows else NS(fieldname=n,fieldtype="Tab Break" if n.endswith("_tab") else "Data") for n in order])

class PurchaseLayoutTests(unittest.TestCase):
    def test_fixture(self):
        self.assertEqual(len(BLOCK),12)
        self.assertEqual(DEFS[1]["label"],"ZATCA")
        self.assertEqual(DEFS[1]["fieldtype"],"Tab Break")
        self.assertEqual(DEFS[2]["fieldtype"],"Section Break")
        self.assertIn("Saudi Arabia",DEFS[2]["depends_on"])
        self.assertTrue(DEFS[3]["hidden"])
        for a,b in zip(DEFS,DEFS[1:]):self.assertEqual(b["insert_after"],a["fieldname"])
    def test_fresh(self):
        f=LayoutFake();m=load(f,"purchase_invoice_zatca_tab")
        self.assertEqual(m.apply_purchase_invoice_zatca_tab()["status"],"ok")
        self.assertEqual(f.writes,[])
    def test_existing_custom_order(self):
        f=LayoutFake(old=True);m=load(f,"purchase_invoice_zatca_tab")
        unrelated=[n for n in f.order if n not in BLOCK]
        result=m.apply_purchase_invoice_zatca_tab()
        self.assertEqual(result["status"],"ok")
        self.assertEqual(f.order,unrelated+BLOCK)
        self.assertEqual(m.apply_purchase_invoice_zatca_tab()["changed_layout_fields"],[])
    def test_not_installed(self):
        f=LayoutFake(installed=False);m=load(f,"purchase_invoice_zatca_tab")
        self.assertEqual(m.apply_purchase_invoice_zatca_tab()["status"],"skipped_not_installed")
        self.assertFalse(f.writes)
    def test_conflict(self):
        f=LayoutFake();m=load(f,"purchase_invoice_zatca_tab")
        f.rows["custom_zatca_tax_category"]["module"]="Other"
        self.assertEqual(m.apply_purchase_invoice_zatca_tab()["status"],"review_missing_or_conflicting_fields")
        self.assertFalse(f.writes)

if __name__=="__main__":unittest.main()
