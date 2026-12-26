"""Metadata-only tests; no database, no real Sales Invoice or authority API."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "zatca_erpclick"
DEFS = [x for x in json.loads((ROOT / "fixtures/custom_field.json").read_text()) if x["dt"] == "Sales Invoice"]
BLOCK = [x["fieldname"] for x in DEFS]
TYPES = {x["fieldname"]: x["fieldtype"] for x in DEFS}
NATIVE = ["customer", "due_date", "items", "terms_tab", "terms", "connections_tab"]
NATIVE_TYPES = {"terms_tab": "Tab Break", "connections_tab": "Tab Break"}


class FakeFrappe:
    """Contract fake for the metadata APIs only. Database writes are recorded."""
    def __init__(self, installed=True, old=False, customized_order=False):
        self.installed = installed
        self.calls = []
        self.rows = {}
        for row in DEFS:
            if old and row["fieldname"] in {"custom_zatca_tab_anchor", "custom_zatca_status_section",
                                             "custom_zatca_offline_section"}:
                continue
            self.rows[row["fieldname"]] = dict(row)
        if old:
            self.rows["custom_integrations"].update(label="Offline-Integrations",
                insert_after="connections_tab", depends_on=DEFS[-2]["depends_on"])
            self.rows["custom_uuid"]["insert_after"] = "due_date"
            self.rows["custom_section_break_gqwpx"].update(label="ZATCA Integration Feilds",insert_after="amended_from")
        self.order = None
        if customized_order:
            old_names = NATIVE + list(BLOCK)
            old_names.remove("custom_uuid")
            old_names.insert(2, "custom_uuid")
            old_names.insert(2, "unrelated_custom_field")
            self.order = old_names
        self.db = NS(set_value=self.set_value)

    def get_installed_apps(self):
        return ["frappe", "erpnext", "zatca_erpclick"] if self.installed else ["frappe", "erpnext", "erpclick_theme"]

    def get_all(self, dt, filters, fields):
        self.calls.append(("read", dt))
        if dt == "Custom Field":
            assert filters["dt"] == "Sales Invoice"
            return [NS(**row) for row in self.rows.values()]
        if dt == "Property Setter":
            return [] if self.order is None else [NS(name="Sales Invoice-main-field_order",value=json.dumps(self.order))]
        raise AssertionError(dt)

    def set_value(self, dt, name, field, value=None, update_modified=False):
        self.calls.append(("write", dt, name, field, value))
        if dt == "Custom Field":
            assert name.startswith("Sales Invoice-")
            self.rows[name.removeprefix("Sales Invoice-")].update(field)
        elif dt == "Property Setter":
            assert field == "value"
            self.order = json.loads(value)
        else:
            raise AssertionError("No writes outside layout metadata")

    def get_doc(self, row):
        def insert(ignore_permissions=False):
            assert ignore_permissions
            assert row["fieldtype"] in ("Section Break", "HTML")
            self.rows[row["fieldname"]] = row
            self.calls.append(("insert", "Custom Field", row["fieldname"]))
        return NS(insert=insert)

    def clear_cache(self, doctype):
        assert doctype == "Sales Invoice"

    def get_meta(self, doctype, cached=False):
        assert doctype == "Sales Invoice" and not cached
        names = self.order or NATIVE + list(self.rows)
        return NS(fields=[NS(fieldname=n,fieldtype=TYPES.get(n,NATIVE_TYPES.get(n,"Data"))) for n in names])


def load_module(fake):
    with patch.dict(sys.modules, {"frappe": fake}):
        spec=importlib.util.spec_from_file_location("test_z_layout",ROOT/"invoice_zatca_tab.py")
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class LayoutTests(unittest.TestCase):
    def test_fixture_chain_and_visibility(self):
        self.assertEqual(len(DEFS),34)
        self.assertEqual(DEFS[0]["fieldname"],"custom_zatca_tab_anchor")
        self.assertEqual(DEFS[0]["fieldtype"],"HTML")
        self.assertEqual(DEFS[0]["hidden"],1)
        self.assertEqual(DEFS[1]["fieldname"],"custom_integrations")
        self.assertEqual(DEFS[1]["label"],"ZATCA")
        self.assertEqual(DEFS[1]["fieldtype"],"Tab Break")
        self.assertIsNone(DEFS[1]["depends_on"])
        self.assertEqual(DEFS[1]["insert_after"],DEFS[0]["fieldname"])
        for before,after in zip(DEFS,DEFS[1:]):
            self.assertEqual(after["insert_after"],before["fieldname"])
        by={x["fieldname"]:x for x in DEFS}
        self.assertIn("Saudi Arabia",by["custom_zatca_offline_section"]["depends_on"])
        self.assertEqual(by["custom_zatca_pos_name"]["options"],"ZATCA Multiple Setting")
        self.assertEqual(by["ksa_einv_qr"]["hidden"],1)
        self.assertEqual(by["custom_ksa_einvoicing_xml"]["hidden"],1)
        self.assertEqual(by["custom_uuid"]["read_only"],1)

    def test_no_zatca_app_does_nothing(self):
        f=FakeFrappe(installed=False)
        m=load_module(f)
        self.assertEqual(m.apply_sales_invoice_zatca_tab()["status"],"skipped_not_installed")
        self.assertEqual(f.calls,[])

    def test_fresh_fixture_no_write(self):
        f=FakeFrappe()
        m=load_module(f)
        r=m.apply_sales_invoice_zatca_tab()
        self.assertEqual(r["status"],"ok")
        self.assertEqual(r["outside_zatca_tab"],[])
        self.assertEqual(r["changed_layout_fields"],[])
        self.assertFalse(any(c[0] in ("write","insert") for c in f.calls))

    def test_conflicting_field_fails_closed(self):
        f=FakeFrappe()
        f.rows["custom_uuid"]["module"]="Other Application"
        m=load_module(f)
        self.assertEqual(m.apply_sales_invoice_zatca_tab()["status"],"review_missing_or_conflicting_fields")
        self.assertFalse(any(c[0] in ("write","insert") for c in f.calls))

    def test_existing_field_order_moves_only_app_fields(self):
        f=FakeFrappe(customized_order=True)
        m=load_module(f)
        before=[x for x in f.order if x not in BLOCK]
        r=m.apply_sales_invoice_zatca_tab()
        self.assertEqual(r["status"],"ok")
        self.assertTrue(r["existing_field_order_repaired"])
        self.assertEqual([x for x in f.order if x not in BLOCK],before)
        self.assertEqual([x for x in f.order if x in BLOCK],BLOCK)
        second=m.apply_sales_invoice_zatca_tab()
        self.assertFalse(second["existing_field_order_repaired"])

    def test_old_existing_install_scoped_updates(self):
        f=FakeFrappe(old=True,customized_order=True)
        m=load_module(f)
        r=m.apply_sales_invoice_zatca_tab()
        self.assertEqual(r["status"],"ok")
        self.assertEqual(f.rows["custom_integrations"]["label"],"ZATCA")
        self.assertIsNone(f.rows["custom_integrations"]["depends_on"])
        writes=[c for c in f.calls if c[0]=="write" and c[1]=="Custom Field"]
        self.assertTrue(writes)
        self.assertTrue(all(set(c[3]) <= {"insert_after","label","depends_on"} for c in writes))
        self.assertEqual(sum(c[0]=="insert" for c in f.calls),3)
        self.assertEqual(m.apply_sales_invoice_zatca_tab()["changed_layout_fields"],[])

if __name__=="__main__":
    unittest.main()
