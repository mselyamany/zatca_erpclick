// Copyright (c) 2024, ERPGulf and contributors
// For license information, please see license.txt

frappe.ui.form.on("ZK ERP Click Setting", {
	refresh(frm) {
       
    },
    production_csid: function (frm) {
        frappe.call({
            method: "zatca_erpclick.zk_erp_click.sign_invoice.production_csid",
            args: {
              
            },
            callback: function (r) {
                if (!r.exc) {
                    frm.save();
                }
            },
        });
    },
    csid_attach: function (frm) {
            frappe.call({
                method: "zatca_erpclick.zk_erp_click.sign_invoice.create_csid",
                args: {
                  
                },
                callback: function (r) {
                    if (!r.exc) {
                        frm.save();
                    }
                },
            });
        },
    create_csr: function (frm) {
        frappe.call({
            method: "zatca_erpclick.zk_erp_click.sign_invoice.create_csr",
            args: {
                "portal_type":  frm.doc.select
            },
            callback: function (r) {
                if (!r.exc) {
                    frm.save();
                }
            },
        });
    },
    check_compliance: function (frm) {
         
            frappe.call({
            method: "zatca_erpclick.zk_erp_click.sign_invoice.zatca_call_compliance",
            args: {
                "invoice_number": frm.doc.sample_invoice_to_test,
                "compliance_type": "1"
            },
            callback: function (r) {
                if (!r.exc) {
                    frm.save();
                  
                }
            },
            
        });
    }
    
});


