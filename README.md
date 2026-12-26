# Zatca ERPClick — 3.0.1

A Click Business Solutions distribution of the upstream MIT-licensed Saudi
e-invoicing (ZATCA Phase 2) integration for Frappe ERPNext. This release changes
the app namespace and branding, without changing invoice-processing algorithms,
HTTP integration, signing, QR generation or scheduler behavior.

- Display name: **Zatca ERPClick**
- Frappe app / Python package: `zatca_erpclick`
- Frappe Module: `ZK ERP Click`
- Version: `3.0.1`
- Customized distribution author/maintainer: Mohamed Elyamany / Click Business Solutions — https://click-sys.net

## Sales Invoice: ZATCA tab (layout-only update)

This revision retains version **3.0.1** and the installed app name
`zatca_erpclick`. It is an in-place presentation enhancement for sites
already using this exact namespace; no ERPClick Theme change is required.

- The existing `custom_integrations` tab is labeled **ZATCA**. Its original
  Offline-Integrations data is grouped in an Offline Integrations section.
- All 31 existing ZATCA app-owned Sales Invoice custom-field records (including
  the native Tab/Section/Column Breaks, UUID, status, full response, invoice
  and tax type settings, B2C, credit-note fields, QR/XML, and POS machine)
  keep their internal fieldnames. The fields that were hidden remain hidden.
- Two new Section Breaks organize status/reference data and offline settings.
  One hidden HTML layout marker ensures safe last-tab ordering in Frappe v16.
  All three are metadata-only, non-value field types.
- The original Saudi Arabia condition on integration/offline settings is
  retained. The tab itself is available when the app is installed, so fields
  that were previously unconditional remain accessible.
- No invoice database values, validations, API routes, signing, QR generation,
  submissions, business logic, or POS Invoice fields are changed.
- The tab is a fixture of this application only. The installation guard does
  nothing on sites without `zatca_erpclick`; the theme does not create it.
  Use the normal app uninstall process where appropriate; manually orphaned
  fields from a previous or other installation are not silently deleted.

### Update an existing site already running zatca_erpclick

Back up and test on a staging site. Replace the contents of
`apps/zatca_erpclick/` with this release while keeping the app installed.
For the narrowest update, use this metadata-only command rather than
reimporting all application fixtures:

```bash
cd ~/frappe-16
bench --site YOUR_SITE backup
bench --site YOUR_SITE execute zatca_erpclick.invoice_zatca_tab.apply_sales_invoice_zatca_tab
bench --site YOUR_SITE clear-cache
bench restart
```

Replace YOUR_SITE with the actual site name. Expected result:
`status: ok`, `tab: ZATCA`, `outside_zatca_tab: []`. If the result is
`review_missing_or_conflicting_fields` or `review_custom_layout`, inspect
the returned metadata before deploying. Do not drop or recreate any fields.
Normal fresh installs and subsequent migrations also apply the layout
through fixture sync and the app's hooks. A site's existing field-order
Property Setter is adjusted only where necessary to keep this app's fields
together, retaining the relative order of other fields. No new global
field-order Property Setter is created.

Verification: scoped metadata tests cover app absence, fresh layout,
existing layout, conflicting ownership, idempotence, and preserved custom
ordering. The Frappe version-16 sorting implementation was additionally
tested against ERPNext version-16 Sales Invoice field order. No live site
or production ZATCA endpoint was used.

## Installation

**Fresh install only.** Renaming the app and its branded DocTypes creates new
identifiers. This is not an in-place upgrade of the upstream application or
the earlier presentation-only variant. Do not install both on the same site:
shared custom fields and document hooks could conflict. Back up and test on a
separate site first. Existing installations require a dedicated migration plan.

For an authorized Git repository containing this source, run from your Bench:

```bash
bench get-app zatca_erpclick https://github.com/YOUR_ACCOUNT/YOUR_REPOSITORY.git
bench --site YOUR_SITE install-app zatca_erpclick
bench --site YOUR_SITE migrate
bench build --app zatca_erpclick
bench --site YOUR_SITE clear-cache
bench restart
bench version
bench --site YOUR_SITE list-apps
```

The import prefix for internal and whitelisted Python methods is now
`zatca_erpclick.zk_erp_click`. All references inside this distribution have
been renamed accordingly. Any external caller using the old dotted method paths
must be updated before use. ZATCA authority endpoints are unchanged.

Renamed DocTypes:

- ZK ERP Click Setting
- ZK ERP Click Event Log
- ZK ERP Click Success Log

The upstream version and dependency bounds have been retained. Static checks
do not establish live ZATCA compliance or guarantee installation; validate
reporting, clearance, onboarding and PDF/A-3 in a non-production site before
going live. The original source includes PEM files: verify they are safe to
publish before using a public repository.

## Updating the display name on an existing zatca_erpclick installation

Replace the app's code with this revision, preserving your site and app name.
The existing Workspace and DocType record names remain stable so their routes,
documents and APIs continue to work. Arabic and English display translations,
the header assets, and the after-migrate/after-install branding routine update
visible titles and stored sidebar labels without renaming records.

From the bench folder, after updating the source:

```bash
bench --site YOUR_SITE migrate
bench build --app zatca_erpclick
bench --site YOUR_SITE clear-cache
bench restart
```

If needed, the idempotent display-only repair can also be run explicitly:

```bash
bench --site YOUR_SITE execute zatca_erpclick.branding.apply_display_branding
bench --site YOUR_SITE clear-cache
```

Hard-refresh the Desk. Do not uninstall or reinstall the app just for branding.

## Features

- ZATCA Phase 2 clearance and reporting
- CSR and CSID onboarding, XML, QR codes and digital signatures
- Sales and POS invoice integration
- PDF/A-3 invoice attachment
- Scheduled submission and status reports

## License and attribution

This distribution is licensed under the MIT License. The copyright and
attribution of the original software are retained in LICENSE, license.txt,
source notices, upstream release notes, UPSTREAM_README.md, and UPSTREAM_AUTHORS.md.
Click Business Solutions is credited for this customized distribution and its
branding and namespace modifications.

## Static verification of this rename

- Package identity: `zatca_erpclick`, version 3.0.1.
- All 67 upstream core-module Python files were compared at the AST level;
  they match after the exact branding/namespace substitutions only.
- All Python and JSON files and 27 JavaScript files passed syntax checks.
- The upstream standalone example `java_scripts/test_invhash.js` has a
  pre-existing duplicate `fs` declaration. It was retained byte-for-byte.
- The original Setting DocType script references `production_csid`,
  `create_csid`, and `create_csr` in `sign_invoice`, which are not declared
  or imported there. These existing references were renamed, not functionally
  repaired. The setup wizard's distinct methods were retained.
- Original certificates, XML files, fonts, ICC profile and GIF files remain
  byte-identical.
- No live Frappe/ERPNext installation or ZATCA connection was available for
  an integration test.

### Purchase Invoice R2
See [PURCHASE_INVOICE_README.md](PURCHASE_INVOICE_README.md) for the purchase-only ZATCA layout, separate print format and update instructions.
