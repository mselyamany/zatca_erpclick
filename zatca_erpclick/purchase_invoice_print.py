"""Read-only purchase invoice rendition using the approved R3 paper design."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
from json import loads, dumps
from hashlib import sha256

import frappe

from .invoice_print import (APP, TEMPLATES, _asset, _get, _has_field, _table_ready,
    _linked_address, _address, _first, _bilingual_name, _seller_logo, _plain,
    _number, _fmt, _fmt_line_money, _vat, _effective_rate, _fallback_tax_details,
    _format_values)

FORMAT = "ZATCA ERPClick Purchase Invoice"
REVISION = "ZATCA-ERPCLICK-PURCHASE-R2"
R1_HTML_HASH = "6eb59f0b2c0f1aa9e63163aae7f9a4ba6adf477c3b68982584168261cfb8077f"
R1_CSS_HASH = "f6694d6b80c74c78e60b9bfb8786937c5cde3cad6f3a99b4960f0c1518c9b16f"
COMPANY_FIELDS = ("company_name", "company_logo", "tax_id", "phone_no", "email",
    "custom__company_name_in_arabic__", "custom_company_name_in_arabic", "custom_company_name_arabic",
    "company_name_in_arabic", "custom_company_name_in_english", "custom_company_name_english",
    "company_name_in_english", "custom__company_name_in_english__", "custom_registration_type",
    "custom_company_registration", "default_letter_head", "custom_letterhead", "mobile_no",
    "custom_mobile_no", "custom_mobile")
SUPPLIER_FIELDS = ("supplier_name", "tax_id", "supplier_primary_address", "supplier_primary_contact",
    "supplier_name_in_arabic", "custom_supplier_name_in_arabic", "custom_supplier_name_arabic",
    "zatca_supplier_name_in_arabic", "supplier_name_in_english", "custom_supplier_name_in_english",
    "custom_supplier_name_english", "phone", "mobile_no", "email_id")


def _supplier_bank(doc):
    supplier = doc.get("supplier")
    if not supplier or not _table_ready("Bank Account"):
        return {}
    if not all(_has_field("Bank Account", f) for f in ("party_type", "party")):
        return {}
    filters = {"party_type": "Supplier", "party": supplier}
    for key in ("disabled", "is_company_account"):
        if _has_field("Bank Account", key):
            filters[key] = 0
    options = {"pluck": "name", "limit_page_length": 2}
    if _has_field("Bank Account", "company"):
        # Include both NULL and empty shared-company links. Do not use accounts
        # belonging to another company, even if the supplier matches.
        options["or_filters"] = [["company", "=", doc.get("company") or ""],
                                 ["company", "is", "not set"]]
    explicit = _first(doc, "supplier_bank_account", "bank_account")
    if explicit:
        candidates = frappe.get_all("Bank Account", filters=dict(filters, name=explicit), **options)
        if candidates:
            return _get("Bank Account", candidates[0], ("bank", "bank_account_no", "iban"))
    candidates = []
    if _has_field("Bank Account", "is_default"):
        candidates = frappe.get_all("Bank Account", filters=dict(filters, is_default=1), **options)
    if not candidates:
        candidates = frappe.get_all("Bank Account", filters=filters, **options)
    return _get("Bank Account", candidates[0], ("bank", "bank_account_no", "iban")) if len(candidates) == 1 else {}


def _allocations(doc, items, taxes, precision):
    """Use signed v16 base allocations or unsigned legacy allocations.

    Exclude valuation-only tax rows; accept per-row allocations only if their
    sum reconciles to the recorded payable taxes and charges.
    """
    total = _number(doc.get("total_taxes_and_charges"))
    if total is None:
        return {}
    q = Decimal(1).scaleb(-precision)
    def same(a, b):
        return a.quantize(q, rounding=ROUND_HALF_UP) == b.quantize(q, rounding=ROUND_HALF_UP)
    names = [i.get("name") for i in items]
    if not names or not all(names) or len(names) != len(set(names)):
        return {}
    if not taxes:
        return {n: [] for n in names} if total == 0 else {}
    conversion = _number(doc.get("conversion_rate"))
    details = doc.get("item_wise_tax_details") or []
    allocations = defaultdict(list)
    codes = Counter(i.get("item_code") or i.get("item_name") for i in items)
    # v16 already signs deductions; legacy JSON does not.
    for tax in taxes:
        sign = -1 if tax.get("add_deduct_tax") == "Deduct" else 1
        recorded = _number(tax.get("tax_amount_after_discount_amount"))
        expected = recorded * sign if recorded is not None else (total if len(taxes) == 1 else None)
        entries = {}
        if conversion and details and tax.get("name"):
            for d in details:
                if d.get("tax_row") != tax.get("name") or d.get("item_row") not in names:
                    continue
                a = _number(d.get("amount"))
                if a is None or d.get("item_row") in entries:
                    entries = {}
                    break
                rate = _number(d.get("rate")) if tax.get("charge_type") == "On Net Total" else None
                entries[d.get("item_row")] = (rate * sign if rate is not None else None, a / conversion)
        elif conversion:
            raw = tax.get("item_wise_tax_detail")
            try:
                raw = loads(raw) if isinstance(raw, str) else raw or {}
            except (TypeError, ValueError):
                raw = {}
            if isinstance(raw, dict):
                for item in items:
                    code = item.get("item_code") or item.get("item_name")
                    pair = raw.get(code)
                    if codes[code] != 1 or not isinstance(pair, (tuple, list)) or len(pair) < 2:
                        continue
                    a = _number(pair[1])
                    rate = _number(pair[0]) if tax.get("charge_type") == "On Net Total" else None
                    if a is not None:
                        entries[item.get("name")] = (rate * sign if rate is not None else None, a * sign / conversion)
        if len(entries) != len(names) or expected is None or not same(sum((a for _, a in entries.values()), Decimal(0)), expected):
            if len(items) == 1 and expected is not None:
                rate = _effective_rate(tax, items[0])
                entries = {names[0]: (rate * sign if rate is not None else None, expected)}
            else:
                # No invented proportional allocations. For standard additive
                # percentage rows, use the same reconciled fallback as Sales.
                if details or any(t.get("item_wise_tax_detail") for t in taxes) or any(
                    t.get("add_deduct_tax") == "Deduct" for t in taxes):
                    return {}
                candidate = _fallback_tax_details({"items":items,"taxes":taxes,
                    "total_taxes_and_charges":total}, {}, precision)
                return candidate if all(len(candidate.get(n, [])) == len(taxes) for n in names) else {}
        for n in names:
            allocations[n].append(entries[n])
    return allocations if same(sum((a for rows in allocations.values() for _, a in rows), Decimal(0)), total) else {}


def get_purchase_invoice_print_context(doc):
    if doc.get("doctype") != "Purchase Invoice":
        frappe.throw("This format is for Purchase Invoice only.")
    company_name, supplier_name = doc.get("company"), doc.get("supplier")
    company = _get("Company", company_name, COMPANY_FIELDS)
    supplier = _get("Supplier", supplier_name, SUPPLIER_FIELDS)
    company_address, buyer_address = _address(doc.get("billing_address") or
        _linked_address("Company", company_name), doc.get("billing_address_display"))
    supplier_address, seller_address = _address(doc.get("supplier_address") or
        supplier.get("supplier_primary_address") or _linked_address("Supplier", supplier_name), doc.get("address_display"))
    buyer_en, buyer_ar = _bilingual_name(company.get("company_name") or company_name,
        _first(company, "custom__company_name_in_arabic__", "custom_company_name_in_arabic", "custom_company_name_arabic", "company_name_in_arabic"),
        _first(company, "custom_company_name_in_english", "custom_company_name_english", "company_name_in_english", "custom__company_name_in_english__"))
    seller_en, seller_ar = _bilingual_name(doc.get("supplier_name") or supplier.get("supplier_name") or supplier_name,
        _first(supplier, "zatca_supplier_name_in_arabic", "custom_supplier_name_in_arabic", "custom_supplier_name_arabic", "supplier_name_in_arabic"),
        _first(supplier, "custom_supplier_name_in_english", "custom_supplier_name_english", "supplier_name_in_english"))
    buyer_phone = _first(company,"phone_no") or _first(company_address,"phone","mobile_no")
    buyer_mobile = _first(company,"mobile_no","custom_mobile_no","custom_mobile") or _first(company_address,"mobile_no","custom_mobile_no","custom_mobile")
    if buyer_phone == buyer_mobile:
        buyer_mobile = ""
    buyer_email = company.get("email") or company_address.get("email_id") or ""
    seller_contact = _get("Contact", doc.get("contact_person") or supplier.get("supplier_primary_contact"), ("phone","mobile_no","email_id"))
    seller_phone = (_first(doc,"contact_mobile","contact_phone") or _first(seller_contact,"phone","mobile_no")
                    or _first(supplier_address,"phone","mobile_no") or _first(supplier,"phone","mobile_no"))
    seller_email = doc.get("contact_email") or seller_contact.get("email_id") or supplier_address.get("email_id") or supplier.get("email_id") or ""
    currency = str(doc.get("currency") or "")
    precision = 2
    try:
        precision = max(0, min(8, int(doc.precision("grand_total"))))
    except (AttributeError, ValueError, TypeError):
        pass
    items = doc.get("items") or []
    taxes = [t for t in doc.get("taxes") or [] if t.get("category") != "Valuation"]
    tax_total = _number(doc.get("total_taxes_and_charges"))
    allocations = _allocations(doc, items, taxes, precision)
    all_vat = (all(_vat(t) and t.get("add_deduct_tax") != "Deduct" for t in taxes)
               if taxes else tax_total == 0)
    included = any(t.get("included_in_print_rate") for t in taxes)
    item_rows = []
    for row in items:
        entries = allocations.get(row.get("name"))
        complete = entries is not None
        a = sum((v for _,v in entries),Decimal(0)) if complete else None
        rates = " / ".join(dict.fromkeys(_fmt(r,6,trim=True)+"%" for r,_ in entries if r is not None)) if complete else ""
        net = _number(row.get("net_amount") if row.get("net_amount") is not None else row.get("amount"))
        rate = _number(row.get("net_rate") if included else row.get("rate"))
        item_rows.append({"description":_plain(row.get("description") or row.get("item_name") or row.get("item_code"),True),
            "price":_fmt_line_money(rate,currency),"qty":_fmt(_number(row.get("qty")),6,trim=True),
            "net":_fmt_line_money(net,currency),"rate":rates or ("0%" if complete and not taxes else "—"),
            "tax":_fmt(a,precision),"total":_fmt(net+a if net is not None and a is not None else None,precision)})
    totals = [("Items Total","إجمالي الأصناف",_number(doc.get("total"))),
      ("Discount Amount","قيمة الخصم",_number(doc.get("discount_amount") or 0)),
      ("Net Total","صافي المبلغ",_number(doc.get("net_total"))),
      ("Total VAT" if all_vat else "Net Taxes and Charges",
       "إجمالي ضريبة القيمة المضافة" if all_vat else "صافي الضرائب والرسوم",tax_total)]
    payable = _number(doc.get("grand_total"))
    rounded = _number(doc.get("rounded_total"))
    adjustment = _number(doc.get("rounding_adjustment"))
    if not doc.get("disable_rounded_total") and adjustment and rounded is not None:
        totals.append(("Rounding Adjustment","فرق التقريب",adjustment))
        payable = rounded
    totals.append(("Invoice Total","إجمالي الفاتورة",payable))
    terms = _plain(doc.get("terms"),True)
    po = ", ".join(dict.fromkeys(str(i.get("purchase_order")) for i in items if i.get("purchase_order")))
    registration_type = company.get("custom_registration_type")
    return {"header":_asset("images/invoice/header.png","image/png"),"green":_asset("images/invoice/green.png","image/png"),
      "footer":_asset("images/invoice/footer.png","image/png"),"font":_asset("fonts/Almarai-Regular.ttf","font/ttf"),
      "font_bold":_asset("fonts/Almarai-Bold.ttf","font/ttf"),"logo":_seller_logo(company,doc),
      "seller_en":seller_en,"seller_ar":seller_ar,"seller_address":seller_address,"seller_phone":seller_phone,
      "seller_email":seller_email,"seller_tax":doc.get("tax_id") or supplier.get("tax_id") or "",
      "buyer_en":buyer_en,"buyer_ar":buyer_ar,"buyer_address":buyer_address,"buyer_tax":company.get("tax_id") or "",
      "buyer_phone":buyer_phone or buyer_mobile,"buyer_mobile":buyer_mobile if buyer_phone else "",
      "buyer_email":buyer_email,"buyer_cr":company.get("custom_company_registration") or "",
      "registration_label":"CR." if not registration_type or registration_type == "CRN" else str(registration_type),
      "po":po,"number":doc.get("name") or "","issue":str(doc.get("posting_date") or ""),
      "due":str(doc.get("due_date") or ""),"bill_no":doc.get("bill_no") or "","bill_date":str(doc.get("bill_date") or ""),
      "items":item_rows,"totals":[(en,ar,_fmt(n,precision,currency)) for en,ar,n in totals],
      "terms":terms,"bank":_supplier_bank(doc),"is_return":bool(doc.get("is_return")),
      "tax_label_ar":"الضريبة" if all_vat else "الضرائب والرسوم"}


def _format_hash(value):
    return sha256(str(value or "").replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def _backup_purchase_print_format(existing):
    """Private backup of just the existing purchase template before a revision."""
    from frappe.utils.file_manager import save_file
    content = dumps(existing.as_dict(), default=str, ensure_ascii=False, indent=2).encode("utf-8")
    filename = "zatca-purchase-invoice-before-r2-" + sha256(content).hexdigest()[:12] + ".json"
    return save_file(filename, content, "Print Format", FORMAT, is_private=1).file_url


def install_purchase_print_format(make_default=False, force=False):
    """Create or upgrade the bundled R1 only; custom formats require consent."""
    if APP not in frappe.get_installed_apps() or not frappe.db.exists("DocType","Purchase Invoice"):
        return {"status":"skipped_not_installed"}
    values = _format_values()
    values.update(name=FORMAT,doc_type="Purchase Invoice",
        html=(TEMPLATES / "zatca_purchase_invoice.html").read_text(encoding="utf-8"),
        css=(TEMPLATES / "zatca_purchase_invoice.css").read_text(encoding="utf-8"))
    meta = frappe.get_meta("Print Format")
    values = {k:v for k,v in values.items() if k in ("doctype","name") or meta.has_field(k)}
    status = "unchanged"
    backup = None
    if not frappe.db.exists("Print Format",FORMAT):
        frappe.get_doc(values).insert(ignore_permissions=True)
        status = "created"
    else:
        existing = frappe.get_doc("Print Format",FORMAT)
        if existing.get("doc_type") != "Purchase Invoice":
            return {"status":"review_name_conflict","print_format":FORMAT}
        old_html, old_css = existing.get("html"), existing.get("css")
        is_r1 = _format_hash(old_html) == R1_HTML_HASH and _format_hash(old_css) == R1_CSS_HASH
        differs = any(_format_hash(existing.get(k)) != _format_hash(values[k]) for k in ("html", "css"))
        if differs and (is_r1 or force):
            backup = _backup_purchase_print_format(existing)
            # Deliberately touch only the two template fields, not default,
            # letterhead, page settings or any sales format.
            existing.update({"html": values["html"], "css": values["css"]})
            existing.save(ignore_permissions=True)
            status = "updated"
        elif differs and "ZATCA-ERPCLICK-PURCHASE-R1" in str(old_html or ""):
            status = "review_customized_r1"
    current = frappe.get_meta("Purchase Invoice").default_print_format
    if current != FORMAT and (make_default or not current or current == "Standard"):
        from frappe.custom.doctype.property_setter.property_setter import make_property_setter
        make_property_setter("Purchase Invoice",None,"default_print_format",FORMAT,"Data",for_doctype=True)
    if status in ("created", "updated"):
        frappe.clear_cache(doctype="Print Format")
        frappe.clear_cache(doctype="Purchase Invoice")
    return {"status":status,"print_format":FORMAT,"revision":REVISION,"backup":backup}
