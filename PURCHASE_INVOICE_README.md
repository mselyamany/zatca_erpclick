# Zatca ERPClick — Purchase Invoice R2 (app 3.0.1)

- Purchase Invoice now carries an application-owned native **ZATCA** tab. The ten existing purchase-specific Custom Fields (including the Saudi-company condition and the hidden company country field) keep their fieldnames, data types, options, defaults, business rules and values. Only their layout and section caption change. Two metadata-only layout fields anchor the new tab.
- Existing Sales Invoice and POS integration code and Sales Invoice R3 print format are unchanged. No sales submission events, UUID, signing, QR generation or API are added to Purchase Invoice.
- **ZATCA ERPClick Purchase Invoice** is a separate A4 Jinja print format. It reuses the approved navy/green R3 design. The company is the buyer, the supplier is the seller; Company logo, English/Arabic names, footer and VAT registration come from the selected Company. Supplier invoice number/date, purchase order references and supplier contact data are displayed where available. R2 removes the separate buyer section and the entire terms and conditions/bank section from the printed Purchase Invoice only. Company branding and footer remain unchanged. The underlying invoice data and Sales Invoice template are not modified. No placeholder QR is generated. The purchase invoice is an internal document, not a replacement for the supplier's original invoice.
- Taxes and charges use stored invoice amounts. Valuation-only tax rows are omitted from the payable breakdown; deductions are treated as deductions; item allocations that cannot reconcile are left blank rather than guessed.
- The format is created automatically on migration, selected as default only if there is no customized default. An unmodified bundled R1 template is upgraded automatically, with a private backup of its original content. A customized R1 template is preserved unless the explicit force update below is requested (name conflicts with other document types are never overwritten). This format is independent of ERPClick Theme.

## Update an installed site

Back up the database and existing app directory before replacing the source. Keep the same app name (do not uninstall/reinstall). From the bench directory after updating the app files:

```bash
bench --site YOUR_SITE migrate
bench build --app zatca_erpclick
bench --site YOUR_SITE clear-cache
bench restart
```

For layouts with an existing customized field_order, the install helper repairs only the app-owned block and leaves unrelated field order untouched. To verify the effective layout:

```bash
bench --site YOUR_SITE execute zatca_erpclick.purchase_invoice_zatca_tab.apply_purchase_invoice_zatca_tab
```

Expected status: `ok`. If `review_custom_layout` or `review_missing_or_conflicting_fields` appears, check the site's Customize Form property setters and app conflicts before changing them. The helper does not blindly overwrite other apps' custom metadata.

In the Purchase Invoice print view, select **ZATCA ERPClick Purchase Invoice** and **No Letterhead** (the print format supplies its own header and footer). If you want it as default instead of a currently customized format, explicitly run:

```bash
bench --site YOUR_SITE execute zatca_erpclick.purchase_invoice_print.install_purchase_print_format --kwargs '{"make_default": true}'
```

### Update the print format if R1 is customized

If the old template has site-specific edits and you want to replace its HTML/CSS with the new design, use:

```bash
bench --site YOUR_SITE execute zatca_erpclick.purchase_invoice_print.install_purchase_print_format --kwargs '{"force": true}'
```

The original purchase format is backed up privately before replacement. No sales print format, document data, layout, or integration is changed.

## Verification

Local tests cover data/metadata preservation, bilingual output, company switching, bank-account party filtering, v16 signed/legacy tax allocation, valuation-only charges, deductions, returns, rounding, absent values, Jinja template rendering and migration idempotence. A sample A4 PDF was rendered locally from the actual new template and test data. No authenticated live ERPNext site was available for installation testing. Test the updated app on a staging site first.
