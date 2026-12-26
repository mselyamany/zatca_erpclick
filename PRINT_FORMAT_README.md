# ZATCA ERPClick — Tax Invoice repair R3 (app 3.0.1)

This repair is confined to the Sales Invoice print format and its read-only data context. It does not change any existing ZATCA submission, signing, XML, certificates, API, PDF-A3 settings, invoice data, or the theme.

## R3 – approved design

The seller header displays the selected Company's logo and name together, with separate Arabic and English lines when the corresponding names exist. The original reference's navy/green letterhead, balanced seller/buyer rows, compact financial table, right-side QR and footer are retained. Arabic-only or English-only primary names are not duplicated or translated by guesswork. Existing optional English custom name fields are read if present; no database fields are added. For an English Company Name with a separate Arabic name, use the existing ZATCA Arabic Company Name field. Buyer names follow the same policy.

The Address fields take priority over a formatted display that may duplicate phone/email. The client phone is shown in the matching buyer row. Phone/email, registration, VAT and bank details are taken from the applicable invoice/company-related records. Recognized bank details copied into terms are excluded from the print display, even when the selected Company has no unambiguous bank account; non-bank terms are preserved. Item unit prices and taxable amounts show at least two decimal places, preserving up to six decimal places where needed. Longer invoices can span pages, with the item header repeated. No QR is invented.

## Fix the error in the screenshot

The error refers to a DocType named `Sales Invoice Additional Fields`, which belongs to a different integration (KSA Compliance). This application does not need that table. The prior installer created a format only if it did not exist; an older template stored under the same name could have remained. The selected Letter Head can also contain obsolete Jinja, because Frappe renders letterheads separately before rendering custom print formats.

Back up your site and app source. Replace/update the existing `apps/zatca_erpclick` source using this archive (do not uninstall or reinstall the application). Run from the bench directory:

```bash
bench --site YOUR_SITE backup
bench --site YOUR_SITE migrate
bench --site YOUR_SITE execute zatca_erpclick.invoice_print.repair_print_format
bench build --app zatca_erpclick
bench --site YOUR_SITE clear-cache
bench restart
```

The repair updates **only** the Print Format named `ZATCA ERPClick Tax Invoice`. Before replacing modified content, it saves a private backup JSON attached to that Print Format. It resets stale builder/raw-format settings and writes the bundled Jinja and CSS. Running it again with identical data does not create another backup. Migration automatically repairs the previous bundled template or one using the obsolete table; subsequent manual edits to the repaired template are preserved unless the explicit repair command is used. Other print formats, Company print settings and letterheads are not modified.

In the Print view, select **ZATCA ERPClick Tax Invoice** and **No Letterhead / بدون ترويسة** instead of Company Letterhead - Grey. The new template supplies its own header/footer from Company data. Frappe may attempt to evaluate an old Letter Head even if a custom template doesn't display it.

Verify the actual resolved server template and the selected existing letterhead:

```bash
bench --site YOUR_SITE execute zatca_erpclick.invoice_print.verify_print_format --kwargs '{"letterhead":"Company Letterhead - Grey"}'
```

Expected `current_template: true`, `resolved_template_current: true`, `legacy_dependency: false`, revision `ZATCA-ERPCLICK-PRINT-R3`. If `letterhead_legacy_dependency: true`, select No Letterhead (the repair intentionally does not rewrite common letterheads). If the resolved template is still old despite current_template=true, check for a stale filesystem standard Print Format or another app's print hooks. Do not install or create the obsolete DocType. Send the actual traceback if the error persists with No Letterhead.

To explicitly set this format as default when another custom default is selected:

```bash
bench --site YOUR_SITE execute zatca_erpclick.invoice_print.repair_print_format --kwargs '{"make_default": true}'
```

## Missing fields

The seller and buyer use the invoice and linked Company/Customer, addresses, branch, existing ZATCA Arabic names, registrations and tax IDs. Company logo is preferred; a Company-linked Letter Head image is an allowed fallback. Seller phone/mobile/email use Company, linked company address and designated Company contact, never buyer contact. Bank comes from the actual company's Bank Account (prefer the default GL bank account, then the default company Bank Account, then a unique company bank account). It must be assigned to that company. If multiple bank accounts are ambiguous, no account is guessed.

QR comes from the invoice's existing `ksa_einv_qr` local File attachment, and is not generated by this print format. Older attachments not marked with attached_to_field are supported only if the File belongs to that same Sales Invoice. Drafts or ungenerated QR fields display an unavailable message.

Item tax uses persisted ERPNext v15/v16 allocations. If not available, single-item tax uses recorded invoice tax totals; multiple items can be reconstructed only from stored On Net Total effective rates and net values when all allocations reconcile to actual totals. No fixed tax rate or invented amounts; unknown values display a dash. Blank optional fields do not remove the associated labels.

Check the actual invoice for missing data (only field names are returned, not sensitive data):

```bash
bench --site YOUR_SITE execute zatca_erpclick.invoice_print.diagnose_invoice --kwargs '{"invoice_name":"test"}'
```

Fill missing real fields in Company, Customer, Bank Account, the invoice or its related records. This command is read-only. It is normal for PO, mobile, QR or other optional fields to be missing when not configured or not yet submitted. For automatic PDF-A3, use the existing Company Print Format settings if needed; no existing PDF-A3 settings are changed here.

## Validation

Offline tests: `python -m unittest discover -s tests -v` (Jinja2 required). The regression tests verify repairing an existing print format with the exact stale dependency from the screenshot, private backup invocation, idempotence, isolation of other print formats, safe handling of missing optional tables/columns, QR attachment isolation and field/tax mapping. 22 offline regression tests passed, including Jinja rendering and the existing ZATCA-tab regression suite. The actual Jinja HTML/CSS was rendered locally with Qt WebEngine and inspected: Arabic-only and bilingual-logo samples each produced one A4 page; a 38-item sample produced three A4 pages with repeated item headings and the totals/terms/footer retained. The live Frappe site/database and its exact PDF renderer are not available in this workspace; validate the PDF on your site, especially unusually long names/amounts.

The Almarai font is distributed under the SIL Open Font License; see `licenses/Almarai-OFL.txt`.
