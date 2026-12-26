"""Read-only bilingual Sales Invoice print format; no ZATCA lifecycle changes."""
from base64 import b64encode
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import lru_cache
from html.parser import HTMLParser
from json import loads, dumps
from pathlib import Path
import re
from hashlib import sha256
from urllib.parse import unquote, urlsplit

import frappe

APP = "zatca_erpclick"
FORMAT = "ZATCA ERPClick Tax Invoice"
ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "templates" / "print_formats"
REVISION = "ZATCA-ERPCLICK-PRINT-R3"
PREVIOUS_TEMPLATE_SIGNATURE = "{% set c = get_invoice_print_context(doc) %}"


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif not self.skip and tag in ("p", "div", "br", "li", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif not self.skip and tag in ("p", "div", "li", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _plain(value, multiline=False):
    parser = _PlainText()
    parser.feed(str(value or ""))
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    return ("\n" if multiline else ", ").join(line for line in lines if line)


def _has_field(doctype, field):
    """Avoid reading optional custom fields that were not migrated to this site."""
    if field != "name" and not frappe.get_meta(doctype).has_field(field):
        return False
    has_column = getattr(frappe.db, "has_column", None)
    return bool(has_column(doctype, field)) if has_column else True


def _table_ready(doctype):
    if not frappe.db.exists("DocType", doctype):
        return False
    table_exists = getattr(frappe.db, "table_exists", None)
    return bool(table_exists(doctype)) if table_exists else True


def _get(doctype, name, fields):
    if not name or not _table_ready(doctype):
        return {}
    fields = [f for f in fields if _has_field(doctype, f)]
    return (frappe.db.get_value(doctype, name, fields, as_dict=True) or {}) if fields else {}


def _linked_address(doctype, name):
    if not name or not _table_ready("Dynamic Link") or not _table_ready("Address"):
        return None
    links = frappe.get_all("Dynamic Link", filters={"parenttype": "Address",
        "link_doctype": doctype, "link_name": name}, pluck="parent")
    if not links:
        return None
    filters = {"name": ["in", links]}
    if _has_field("Address", "disabled"):
        filters["disabled"] = 0
    order = "is_primary_address desc, name asc" if _has_field("Address", "is_primary_address") else "name asc"
    rows = frappe.get_all("Address", filters=filters, pluck="name", order_by=order, limit_page_length=1)
    return rows[0] if rows else None


def _address(name, fallback=""):
    fields = ("address_line1", "address_line2", "custom_building_number",
        "city", "state", "pincode", "country", "phone", "email_id", "mobile_no", "custom_mobile_no",
        "custom_mobile")
    row = _get("Address", name, fields)
    # A formatted Address display can append phone and email. Prefer the
    # actual address fields, with contact details rendered separately.
    parts = list(dict.fromkeys(_plain(row[f]) for f in fields[:6] if row.get(f)))
    country = _plain(row.get("country"))
    if parts or country:
        return row, "\n".join(filter(None, (", ".join(parts), country)))
    # Legacy invoices may have only an address display. Remove labelled
    # contact details without treating address/building numbers as phone numbers.
    lines = []
    for line in _plain(fallback, multiline=True).splitlines():
        clean = re.split(r"(?i)(?:phone|mobile|tel(?:ephone)?|e-?mail|هاتف|تليفون|الجوال|جوال|البريد الإلكتروني|البريد الالكتروني)\s*[:：]", line, maxsplit=1)[0]
        clean = clean.strip(" ,،;")
        if clean:
            lines.append(clean)
    return row, "\n".join(lines)


def _first(record, *names):
    return next((record.get(name) for name in names if record.get(name) not in (None, "")), "")


def _bilingual_name(primary, explicit_ar="", explicit_en=""):
    """Never duplicate an Arabic-only primary name as an English name.

    Use a separately stored translation when available, without inventing one.
    A mixed-language legal name is preserved verbatim in one slot.
    """
    main, ar, en = (_plain(value) for value in (primary, explicit_ar, explicit_en))
    if main:
        if re.search(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]", main):
            ar = ar or main
        else:
            en = en or main
    if en and ar and en.casefold() == ar.casefold():
        if re.search(r"[\u0600-\u06ff]", ar):
            en = ""
        else:
            ar = ""
    return en, ar


def _fmt_line_money(n, currency=""):
    # Always keep at least two decimals; retain originally meaningful extra
    # rate precision up to the previous format's six decimal places.
    if n is None:
        return "—"
    text = format(n, ",.6f")
    whole, fractional = text.rsplit(".", 1)
    fraction = fractional.rstrip("0").ljust(2, "0")
    return (currency + " " if currency else "") + whole + "." + fraction


def _seller_logo(company, doc):
    logo = _local_image(company.get("company_logo"))
    if logo:
        return logo
    # Company-specific, existing Letter Head image only, not arbitrary HTML or other companies.
    for name in dict.fromkeys(filter(None, (company.get("custom_letterhead"),
                                            company.get("default_letter_head")))):
        # Neither a global default nor an unrelated invoice letterhead is used.
        head = _get("Letter Head", name, ("image", "disabled"))
        if head and not head.get("disabled"):
            logo = _local_image(head.get("image"))
            if logo:
                return logo
    return ""


def _image_data(data, mime):
    return "data:" + mime + ";base64," + b64encode(data).decode("ascii")


@lru_cache(maxsize=8)
def _asset(relative, mime):
    return _image_data((ROOT / "public" / relative).read_bytes(), mime)


def _local_image(url, attached_to=None):
    """Load only registered site-local images. No external fetching or arbitrary paths."""
    if not url:
        return ""
    path = unquote(str(url))
    parsed = urlsplit(path)
    if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
        return ""
    if not path.startswith(("/files/", "/private/files/")) or ".." in path.split("/") or "\\" in path:
        return ""
    if not _table_ready("File"):
        return ""
    filters = {"file_url": str(url)}
    if attached_to:
        filters.update(attached_to)
    name = frappe.db.get_value("File", filters, "name")
    if not name and attached_to and "attached_to_field" in filters:
        filters.pop("attached_to_field")
        name = frappe.db.get_value("File", filters, "name")
    if not name:
        return ""
    try:
        file = frappe.get_doc("File", name)
        if file.get("file_size") and file.file_size > 8 * 1024 * 1024:
            return ""
        raw = file.get_content()
        if not isinstance(raw, bytes) or len(raw) > 8 * 1024 * 1024:
            return ""
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif raw.startswith((b"GIF87a", b"GIF89a")):
            mime = "image/gif"
        else:
            return ""
        return _image_data(raw, mime)
    except (OSError, frappe.DoesNotExistError):
        return ""


def _number(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _fmt(n, precision=2, currency="", trim=False):
    if n is None:
        return "—"
    value = format(n, ",." + str(precision) + "f")
    if trim and "." in value:
        value = value.rstrip("0").rstrip(".")
    return (currency + " " if currency else "") + value


def _vat(row):
    label = " ".join(str(row.get(k) or "") for k in ("description", "account_head")).casefold()
    return any(s in label for s in ("vat", "value added", "value-added", "القيمة المضافة", "ضريبه القيمه المضافه"))


def _tax_details(doc):
    """Use ERPNext's persisted item-level allocations; never assume 15%.

    v16 stores item-wise rows in company currency. Older releases store an
    aggregate per item code in the tax row, safe only when that code occurs once.
    """
    items = doc.get("items") or []
    taxes = doc.get("taxes") or []
    details = doc.get("item_wise_tax_details") or []
    tax_names = {t.get("name"): t for t in taxes if t.get("name")}
    result = defaultdict(list)
    if details:
        conversion = _number(doc.get("conversion_rate") or 1)
        for d in details:
            tax = tax_names.get(d.get("tax_row"))
            amount = _number(d.get("amount"))
            if tax is None or amount is None or not conversion:
                continue
            result[d.get("item_row")].append((_number(d.get("rate")), amount / conversion))
    elif taxes:
        codes = Counter(i.get("item_code") or i.get("item_name") for i in items)
        for tax in taxes:
            raw = tax.get("item_wise_tax_detail")
            try:
                data = loads(raw) if isinstance(raw, str) else raw or {}
            except (ValueError, TypeError):
                data = {}
            if not isinstance(data, dict):
                continue
            for item in items:
                key = item.get("item_code") or item.get("item_name")
                value = data.get(key)
                if codes[key] == 1 and isinstance(value, (list, tuple)) and len(value) >= 2:
                    amount = _number(value[1])
                    # ERPNext's legacy item_wise_tax_detail amount is also in base currency.
                    conversion = _number(doc.get("conversion_rate") or 1)
                    if amount is not None and conversion:
                        result[item.get("name")].append((_number(value[0]), amount / conversion))
    return result


def _effective_rate(tax, item):
    if tax.get("charge_type") not in (None, "", "On Net Total"):
        return None
    raw = item.get("item_tax_rate")
    try:
        rates = loads(raw) if isinstance(raw, str) else raw or {}
    except (ValueError, TypeError):
        return None
    if not isinstance(rates, dict):
        return None
    account = tax.get("account_head")
    if account in rates:
        return _number(rates[account])
    # An item template without a stored effective rate may have changed
    # since this invoice was posted. Never fetch or guess its present rate.
    if item.get("item_tax_template"):
        return None
    return _number(tax.get("rate"))


def _fallback_tax_details(doc, allocations, precision):
    """Fill missing allocations only when the result is determined by stored invoice data.

    A one-line invoice has exactly one owner for its recorded tax amount.
    For multiple items only unambiguous On Net Total calculations are used,
    with reconciliation to each stored post-discount tax total. No tax rate is hardcoded.
    """
    items = doc.get("items") or []
    taxes = doc.get("taxes") or []
    if not items or not taxes or all(len(allocations.get(i.get("name"), [])) == len(taxes) for i in items):
        return allocations
    if len(items) == 1:
        row = items[0]
        if len(taxes) == 1:
            native_total = _number(doc.get("total_taxes_and_charges"))
            if native_total is not None:
                existing = allocations.get(row.get("name"), [])
                rate = existing[0][0] if len(existing) == 1 and existing[0][0] is not None else _effective_rate(taxes[0], row)
                return {row.get("name"): [(rate, native_total)]}
        # Multiple tax rows: use recorded transaction-currency allocations only.
        amounts = [_number(t.get("tax_amount_after_discount_amount")) for t in taxes]
        native_total = _number(doc.get("total_taxes_and_charges"))
        if native_total is not None and all(a is not None for a in amounts) and sum(amounts, Decimal(0)) == native_total:
            return {row.get("name"): [(_effective_rate(t, row), a) for t, a in zip(taxes, amounts)]}
        return allocations

    # Do not replace partially stored rows with inferred splits.
    if any(allocations.values()):
        return allocations
    names = [i.get("name") for i in items]
    if not all(names) or len(set(names)) != len(names):
        return allocations
    quantum = Decimal(1).scaleb(-precision)
    candidate = defaultdict(list)
    for tax in taxes:
        if tax.get("charge_type") != "On Net Total":
            return allocations
        actual = _number(tax.get("tax_amount_after_discount_amount"))
        if actual is None and len(taxes) == 1:
            actual = _number(doc.get("total_taxes_and_charges"))
        if actual is None:
            return allocations
        entries = []
        for row in items:
            net = _number(row.get("net_amount"))
            rate = _effective_rate(tax, row)
            if net is None or rate is None:
                return allocations
            entries.append((rate, (net * rate / 100).quantize(quantum, rounding=ROUND_HALF_UP)))
        if sum((a for _, a in entries), Decimal(0)) != actual.quantize(quantum, rounding=ROUND_HALF_UP):
            return allocations
        for name, entry in zip(names, entries):
            candidate[name].append(entry)
    native_total = _number(doc.get("total_taxes_and_charges"))
    if native_total is None or sum((amount for entries in candidate.values() for _, amount in entries), Decimal(0)) != native_total.quantize(quantum, rounding=ROUND_HALF_UP):
        return allocations
    return candidate


def _bank(company, company_name):
    if not company_name or not _table_ready("Bank Account"):
        return {}
    if not all(_has_field("Bank Account", f) for f in ("company", "is_company_account")):
        return {}
    filters = {"company": company_name, "is_company_account": 1}
    if _has_field("Bank Account", "disabled"):
        filters["disabled"] = 0
    candidates = []
    if company.get("default_bank_account") and _has_field("Bank Account", "account"):
        candidates = frappe.get_all("Bank Account", filters=dict(filters, account=company["default_bank_account"]), pluck="name", limit_page_length=2)
    if not candidates and _has_field("Bank Account", "is_default"):
        candidates = frappe.get_all("Bank Account", filters=dict(filters, is_default=1), pluck="name", limit_page_length=2)
    if not candidates:
        candidates = frappe.get_all("Bank Account", filters=filters, pluck="name", limit_page_length=2)
    return _get("Bank Account", candidates[0], ("bank", "bank_account_no", "iban")) if len(candidates) == 1 else {}


def get_invoice_print_context(doc):
    if doc.get("doctype") != "Sales Invoice":
        frappe.throw("This format is for Sales Invoice only.")
    company_name = doc.get("company")
    customer_name = doc.get("customer")
    company = _get("Company", company_name, ("company_name", "company_logo", "tax_id",
        "phone_no", "email", "website", "custom__company_name_in_arabic__",
        "custom_company_name_in_arabic", "custom_company_name_arabic", "company_name_in_arabic",
        "custom_company_name_in_english", "custom_company_name_english", "company_name_in_english", "custom__company_name_in_english__",
        "custom_registration_type", "custom_company_registration", "custom_costcenter",
        "default_bank_account", "default_letter_head", "custom_letterhead", "default_sales_contact",
        "mobile_no", "custom_mobile_no", "custom_mobile"))
    customer = _get("Customer", customer_name, ("customer_name", "tax_id",
        "zatca_customer_name_in_arabic", "custom_customer_name_in_arabic", "custom_customer_name_arabic",
        "customer_name_in_arabic", "customer_primary_address", "custom_b2c",
        "custom_customer_name_in_english", "custom_customer_name_english", "customer_name_in_english",
        "mobile_no", "phone"))
    branch = {}
    if company.get("custom_costcenter") and doc.get("cost_center"):
        branch = _get("Cost Center", doc.get("cost_center"), ("company",
            "custom_zatca_branch_address", "custom_zatca__registration_type", "custom_zatca__registration_number"))
        if branch.get("company") != company_name:
            branch = {}
    branch_address = branch.get("custom_zatca_branch_address")
    company_address, seller_address = _address(branch_address or doc.get("company_address") or
        _linked_address("Company", company_name), "" if branch_address else doc.get("company_address_display"))
    customer_address, buyer_address = _address(doc.get("customer_address") or customer.get("customer_primary_address") or
        _linked_address("Customer", customer_name), doc.get("address_display"))
    seller_en, seller_ar = _bilingual_name(
        company.get("company_name") or company_name or "",
        _first(company, "custom__company_name_in_arabic__", "custom_company_name_in_arabic",
               "custom_company_name_arabic", "company_name_in_arabic"),
        _first(company, "custom_company_name_in_english", "custom_company_name_english",
               "company_name_in_english", "custom__company_name_in_english__"))
    buyer_en, buyer_ar = _bilingual_name(
        doc.get("customer_name") or customer.get("customer_name") or customer_name or "",
        _first(customer, "zatca_customer_name_in_arabic", "custom_customer_name_in_arabic",
               "custom_customer_name_arabic", "customer_name_in_arabic"),
        _first(customer, "custom_customer_name_in_english", "custom_customer_name_english",
               "customer_name_in_english"))
    buyer_phone = (_first(doc, "contact_mobile", "contact_phone") or
                   _first(customer_address, "phone", "mobile_no", "custom_mobile_no", "custom_mobile") or
                   _first(customer, "mobile_no", "phone"))
    # Company contact person is not the buyer contact. Only use the selected company contact.
    seller_contact = _get("Contact", doc.get("company_contact_person") or company.get("default_sales_contact"),
                          ("mobile_no", "phone", "email_id"))
    seller_phone = _first(company, "phone_no") or company_address.get("phone") or seller_contact.get("phone") or ""
    seller_mobile = (_first(company, "mobile_no", "custom_mobile_no", "custom_mobile")
                     or _first(company_address, "mobile_no", "custom_mobile_no", "custom_mobile")
                     or seller_contact.get("mobile_no") or "")
    seller_email = company.get("email") or company_address.get("email_id") or seller_contact.get("email_id") or ""
    if seller_mobile == seller_phone:
        seller_mobile = ""
    currency = str(doc.get("currency") or "")
    taxes = doc.get("taxes") or []
    allocations = _tax_details(doc)
    item_rows = []
    tax_total = _number(doc.get("total_taxes_and_charges"))
    precision = 2
    try:
        precision = max(0, min(8, int(doc.precision("grand_total"))))
    except (AttributeError, ValueError, TypeError):
        pass
    allocations = _fallback_tax_details(doc, allocations, precision)
    for row in doc.get("items") or []:
        entries = allocations.get(row.get("name"), [])
        # Incomplete or ambiguous allocations are not silently fabricated.
        complete = len(entries) == len(taxes) and bool(taxes)
        tax = sum((a for _, a in entries), Decimal(0)) if complete else (Decimal(0) if not taxes and tax_total == 0 else None)
        rates = " / ".join(dict.fromkeys(_fmt(r, 6, trim=True) + "%" for r, _ in entries if r is not None))
        if not taxes and tax_total == 0:
            rates = "0%"
        if not complete and taxes:
            rates = "—"
        net = _number(row.get("net_amount") if row.get("net_amount") is not None else row.get("amount"))
        rate = _number(row.get("net_rate") if any(t.get("included_in_print_rate") for t in taxes) else row.get("rate"))
        item_rows.append({"description": _plain(row.get("description") or row.get("item_name") or row.get("item_code"), True),
            "price": _fmt_line_money(rate, currency), "qty": _fmt(_number(row.get("qty")), 6, trim=True),
            "net": _fmt_line_money(net, currency), "rate": rates or "—", "tax": _fmt(tax, precision),
            "total": _fmt(net + tax if net is not None and tax is not None else None, precision)})
    net = _number(doc.get("net_total"))
    discount = _number(doc.get("discount_amount") or 0)
    before = _number(doc.get("total"))
    included = any(t.get("included_in_print_rate") for t in taxes)
    if included:
        # ERPNext stores the pre-discount tax amount separately from
        # tax_amount_after_discount_amount. Remove embedded tax from total.
        embedded = [_number(t.get("tax_amount")) for t in taxes if t.get("included_in_print_rate")]
        before = before - sum(embedded, Decimal(0)) if before is not None and all(n is not None for n in embedded) else None
    all_vat = all(_vat(t) for t in taxes)
    totals = [
        ("Total Before VAT", "المجموع قبل ضريبة القيمة المضافة", before),
        ("Discount Amount", "قيمة الخصم", discount),
        ("Net Total After Discount", "الصافي بعد الخصم", net),
        ("Total VAT" if all_vat else "Total Taxes and Charges",
         "إجمالي ضريبة القيمة المضافة:" if all_vat else "إجمالي الضرائب والرسوم:", tax_total),
    ]
    grand_total = _number(doc.get("grand_total"))
    rounded = _number(doc.get("rounded_total"))
    adjustment = _number(doc.get("rounding_adjustment"))
    payable = grand_total
    if not doc.get("disable_rounded_total") and adjustment and rounded is not None:
        totals.append(("Rounding Adjustment", "فرق التقريب", adjustment))
        payable = rounded
    totals.append(("Total Amount Due:", "إجمالي المبلغ المستحق:", payable))
    bank = _bank(company, company_name)
    terms = _plain(doc.get("terms"), True)
    # Always use the selected company's Bank Account for the dedicated
    # banking rows, never stale bank details copied into a shared Terms template.
    # Keep all non-bank terms; this only changes display, not doc.terms.
    prefixes = ("bank details:", "name of bank:", "name of bank", "bank name:",
                "account no.", "account number:", "iban:", "iban.-", "اسم البنك:", "رقم الحساب:", "الآيبان:")
    terms = "\n".join(line for line in terms.splitlines()
                      if not line.casefold().strip().startswith(prefixes))
    registration = branch.get("custom_zatca__registration_number") if branch else company.get("custom_company_registration")
    registration_type = branch.get("custom_zatca__registration_type") if branch else company.get("custom_registration_type")
    qr = _local_image(doc.get("ksa_einv_qr"), {"attached_to_doctype": "Sales Invoice",
        "attached_to_name": doc.get("name"), "attached_to_field": "ksa_einv_qr"}) if doc.get("name") else ""
    # Only Company/Address data for seller contact. Never substitute buyer's phone.
    return {
        "header": _asset("images/invoice/header.png", "image/png"),
        "green": _asset("images/invoice/green.png", "image/png"),
        "footer": _asset("images/invoice/footer.png", "image/png"),
        "font": _asset("fonts/Almarai-Regular.ttf", "font/ttf"),
        "font_bold": _asset("fonts/Almarai-Bold.ttf", "font/ttf"),
        "logo": _seller_logo(company, doc),
        "seller_en": seller_en,
        "seller_ar": seller_ar,
        "seller_address": seller_address,
        "seller_tax": doc.get("company_tax_id") or company.get("tax_id") or "",
        "seller_phone": seller_phone or seller_mobile,
        "seller_mobile": seller_mobile if seller_phone else "",
        "seller_email": seller_email,
        "seller_cr": registration or "", "registration_label": "CR." if not registration_type or registration_type == "CRN" else str(registration_type),
        "buyer_en": buyer_en,
        "buyer_ar": buyer_ar,
        "buyer_phone": buyer_phone,
        "buyer_address": buyer_address, "buyer_tax": doc.get("tax_id") or customer.get("tax_id") or "",
        "po": doc.get("po_no") or "", "number": doc.get("name") or "",
        "issue": str(doc.get("posting_date") or ""), "due": str(doc.get("due_date") or ""),
        "items": item_rows, "totals": [(en, ar, _fmt(n, precision, currency)) for en, ar, n in totals],
        "terms": terms,
        "bank": bank, "qr": qr, "is_return": bool(doc.get("is_return")),
        "is_debit": bool(doc.get("is_debit_note")), "status": doc.get("docstatus"),
        "b2c": bool(doc.get("custom_b2c") if doc.get("custom_b2c") is not None else customer.get("custom_b2c")),
        "tax_label": "VAT" if all_vat else "Tax / Charges",
        "tax_label_ar": "الضريبة" if all_vat else "الضرائب والرسوم",
    }


def _format_values():
    return {"doctype": "Print Format", "name": FORMAT, "doc_type": "Sales Invoice",
            "print_format_for": "DocType", "module": "ZK ERP Click", "standard": "No",
            "custom_format": 1, "print_format_type": "Jinja", "disabled": 0,
            "raw_printing": 0, "print_format_builder": 0, "print_format_builder_beta": 0,
            "format_data": None, "classic_format_data": None, "draft_data": None,
            "html": (TEMPLATES / "zatca_tax_invoice.html").read_text(encoding="utf-8"),
            "css": (TEMPLATES / "zatca_tax_invoice.css").read_text(encoding="utf-8"),
            "paper_size": "A4", "margin_top": 10, "margin_bottom": 10, "margin_left": 0,
            "margin_right": 0, "page_number": "Hide"}


def _backup_print_format(existing):
    """Keep the user's original template as a private JSON attached to this Print Format."""
    from frappe.utils.file_manager import save_file
    content = dumps(existing.as_dict(), default=str, ensure_ascii=False, indent=2).encode("utf-8")
    filename = "zatca-tax-invoice-before-r3-" + sha256(content).hexdigest()[:12] + ".json"
    file = save_file(filename, content, "Print Format", FORMAT, is_private=1)
    return file.file_url


def _needs_repair(existing):
    html = existing.get("html") or ""
    previous = PREVIOUS_TEMPLATE_SIGNATURE in html and REVISION not in html
    # Detect dependency from the customer's screenshot without importing that app.
    obsolete = any("Sales Invoice Additional Fields" in str(existing.get(key) or "")
                   for key in ("html", "format_data", "classic_format_data", "draft_data", "css"))
    return previous or obsolete


def install_print_format(make_default=False, force=False):
    """Install or repair our exact named format, preserving every other format and Company setting."""
    if APP not in frappe.get_installed_apps() or not frappe.db.exists("DocType", "Sales Invoice"):
        return
    meta = frappe.get_meta("Print Format")
    values = {k: v for k, v in _format_values().items() if k in ("doctype", "name") or meta.has_field(k)}
    backup = None
    status = "unchanged"
    if not frappe.db.exists("Print Format", FORMAT):
        frappe.get_doc(values).insert(ignore_permissions=True)
        status = "created"
    else:
        existing = frappe.get_doc("Print Format", FORMAT)
        if existing.get("doc_type") != "Sales Invoice":
            frappe.throw("Print Format name is already used for a different document type. No change made.")
        if force or _needs_repair(existing):
            changes = {k: v for k, v in values.items() if k not in ("doctype", "name")
                       and existing.get(k) != v and not (v is None and existing.get(k) == "")}
            if changes:
                backup = _backup_print_format(existing)
                existing.update(changes)
                existing.save(ignore_permissions=True)
                status = "updated"
    current = frappe.get_meta("Sales Invoice").default_print_format
    if current != FORMAT and (make_default or not current or current == "Standard"):
        from frappe.custom.doctype.property_setter.property_setter import make_property_setter
        make_property_setter("Sales Invoice", None, "default_print_format", FORMAT, "Data", for_doctype=True)
    if status != "unchanged":
        frappe.clear_cache(doctype="Print Format")
        frappe.clear_cache(doctype="Sales Invoice")
    return {"print_format": FORMAT, "revision": REVISION, "status": status,
            "backup": backup, "default_print_format": frappe.get_meta("Sales Invoice").default_print_format}


def repair_print_format(make_default=False):
    """Explicit bench command for the site showing a stale/customized template."""
    return install_print_format(make_default=make_default, force=True)


def verify_print_format(letterhead=None):
    """Read-only diagnostic of the stored/resolved template and optional selected Letter Head."""
    if not frappe.db.exists("Print Format", FORMAT):
        return {"print_format": FORMAT, "exists": False}
    pf = frappe.get_doc("Print Format", FORMAT)
    html = pf.get("html") or ""
    resolved = html
    try:
        from frappe.www.printview import get_print_format
    except ImportError:
        get_print_format = None
    if get_print_format:
        resolved = get_print_format("Sales Invoice", pf)
    result = {"print_format": FORMAT, "exists": True, "revision": REVISION,
              "current_template": REVISION in html,
              "resolved_template_current": REVISION in resolved,
              "legacy_dependency": "Sales Invoice Additional Fields" in resolved,
              "custom_format": pf.get("custom_format"), "print_format_type": pf.get("print_format_type")}
    if letterhead:
        head = _get("Letter Head", letterhead, ("name", "content", "footer"))
        result["letterhead_exists"] = bool(head)
        result["letterhead_legacy_dependency"] = any(
            "Sales Invoice Additional Fields" in str(head.get(key) or "") for key in ("content", "footer"))
    return result


def diagnose_invoice(invoice_name):
    """Report missing display values, not the invoice's sensitive contents. No writes."""
    doc = frappe.get_doc("Sales Invoice", invoice_name)
    c = get_invoice_print_context(doc)
    missing = [k for k in ("logo", "seller_en", "seller_ar", "seller_address", "seller_tax",
                           "seller_phone", "seller_mobile", "seller_email", "seller_cr",
                           "buyer_en", "buyer_ar", "buyer_address", "buyer_tax", "buyer_phone", "po",
                           "number", "issue", "due", "qr") if not c.get(k)]
    missing += ["bank." + k for k in ("bank", "bank_account_no", "iban") if not c["bank"].get(k)]
    missing_lines = [{"row": i+1, "fields": [k for k in ("price", "qty", "net", "rate", "tax", "total")
                                            if not row.get(k) or row[k] == "—"]}
                     for i, row in enumerate(c["items"])]
    return {"revision": REVISION, "missing_values": missing,
            "item_rows_with_missing_values": [r for r in missing_lines if r["fields"]],
            "note": "Blank values are not fabricated; no invoice data has been changed."}
