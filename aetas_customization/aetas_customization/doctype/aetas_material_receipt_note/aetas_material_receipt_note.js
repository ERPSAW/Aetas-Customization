// Copyright (c) 2025, Akhilam Inc and contributors
// For license information, please see license.txt



frappe.ui.form.on('AETAS Material Receipt Note', {
    refresh(frm) {
        if (frm.doc.location) {
            frm.add_custom_button('Get MRN Items', () => {
                frappe.call({
                    method: 'frappe.client.get_value',
                    args: {
                        doctype: 'Boutique',
                        filters: { name: frm.doc.location },
                        fieldname: 'boutique_warehouse'
                    },
                    callback(r) {
                        if (r.message?.boutique_warehouse) {
                            show_po_dialog(frm, r.message.boutique_warehouse);
                        } else {
                            frappe.msgprint('Warehouse not found for selected location');
                        }
                    }
                });
            });
        }

        if (frm.doc.docstatus === 1 && !frm.doc.purchase_invoice) {
            frm.add_custom_button(__('Create Purchase Invoice'), () => {
                show_purchase_invoice_dialog(frm);
            });
        }
    },

    location: function (frm) {
        frm.add_custom_button('Get MRN Items', () => {
            frappe.call({
                method: 'frappe.client.get_value',
                args: {
                    doctype: 'Boutique',
                    filters: { name: frm.doc.location },
                    fieldname: 'boutique_warehouse'
                },
                callback(r) {
                    if (r.message?.boutique_warehouse) {
                        show_po_dialog(frm, r.message.boutique_warehouse);
                    } else {
                        frappe.msgprint('Location not found for selected location');
                    }
                }
            });
        });
    }
});

frappe.ui.form.on('MRN Item', {
    mrn_item_add(frm, cdt, cdn) {
        calculate_amount(frm, cdt, cdn);
    },
    qty_ordered(frm, cdt, cdn) {
        calculate_amount(frm, cdt, cdn);
    },
    rate(frm, cdt, cdn) {
        calculate_amount(frm, cdt, cdn);
    }
});

function calculate_amount(frm, cdt, cdn) {
    const row = frappe.get_doc(cdt, cdn);

    const qty = flt(row.qty_ordered);
    const rate = flt(row.rate);

    // Only calculate if both have valid data
    if (qty > 0 && rate > 0) {
        row.amount = qty * rate;
    } else {
        // optional: reset amount if one value is missing
        row.amount = 0;
    }

    frm.refresh_field('mrn_item');
}

function show_po_dialog(frm, warehouse) {
    const d = new frappe.ui.Dialog({
        title: 'Select Purchase Order',
        size: 'large',
        fields: [
            {
                label: 'Location',
                fieldname: 'location',
                fieldtype: 'Link',
                options: 'Boutique',
                default: frm.doc.location,
                onchange() {
                    reload_data(d);
                }
            },
            {
                label: 'Purchase Order',
                fieldname: 'purchase_order',
                fieldtype: 'Link',
                options: 'Purchase Order',
                onchange() {
                    reload_data(d);
                }
            },
            {
                fieldtype: 'Column Break'
            },
            {
                label: 'Cost Center',
                fieldname: 'cost_center',
                fieldtype: 'Link',
                options: 'Cost Center',
                onchange() {
                    reload_data(d);
                }
            },
            { fieldtype: 'Section Break' },
            {
                label: 'Select Purchase Order Item',
                fieldname: 'select_po_item',
                fieldtype: 'Check',
                onchange() {
                    toggle_tables(d);
                    reload_data(d);
                }
            },
            { fieldtype: 'Section Break' },

            // ===== PO TABLE =====
            {
                label: 'Purchase Orders',
                fieldname: 'purchase_orders',
                fieldtype: 'Table',
                cannot_add_rows: true,
                cannot_delete_rows: true,
                in_place_edit: false,
                fields: [
                    {
                        fieldname: 'name',
                        fieldtype: 'Link',
                        label: 'Purchase Order',
                        options: 'Purchase Order',
                        in_list_view: 1,
                        columns: 3,
                        read_only: 1
                    },
                    {
                        fieldname: 'supplier',
                        fieldtype: 'Link',
                        label: 'Supplier',
                        options: 'Supplier',
                        in_list_view: 1,
                        columns: 2,
                        read_only: 1
                    }
                ]
            },

            // ===== ITEM TABLE =====
            {
                label: 'Purchase Order Items',
                fieldname: 'purchase_order_items',
                fieldtype: 'Table',
                hidden: 1,
                cannot_add_rows: true,
                cannot_delete_rows: true,
                in_place_edit: false,
                fields: [
                    {
                        fieldname: 'purchase_order',
                        fieldtype: 'Link',
                        label: 'Purchase Order',
                        options: 'Purchase Order',
                        in_list_view: 1,
                        columns: 2,
                        read_only: 1
                    },
                    {
                        fieldname: 'item_code',
                        fieldtype: 'Link',
                        label: 'Item',
                        options: 'Item',
                        in_list_view: 1,
                        columns: 2,
                        read_only: 1
                    },
                    {
                        fieldname: 'qty',
                        fieldtype: 'Float',
                        label: 'Qty',
                        in_list_view: 1,
                        columns: 2,
                        read_only: 1
                    },
                    {
                        fieldname: 'amount',
                        fieldtype: 'Currency',
                        label: 'Amount',
                        in_list_view: 1,
                        columns: 2,
                        read_only: 1
                    }
                ]
            }
        ],
        primary_action_label: 'Get Items',
        primary_action(values) {
            if (values.select_po_item) {
                handle_item_selection(frm, d);
            } else {
                handle_po_selection(frm, d);
            }
        }
    });

    toggle_tables(d);
    reload_data(d);
    d.show();
}

/* ---------------- HELPERS ---------------- */

function toggle_tables(dialog) {
    const select_items = dialog.get_value('select_po_item');

    dialog.set_df_property('purchase_orders', 'hidden', select_items);
    dialog.set_df_property('purchase_order_items', 'hidden', !select_items);
}

function reload_data(dialog) {
    const values = dialog.get_values();
    if (!values.location) return;

    frappe.call({
        method: 'frappe.client.get_value',
        args: {
            doctype: 'Boutique',
            filters: { name: values.location },
            fieldname: 'boutique_warehouse'
        },
        callback(r) {
            if (!r.message?.boutique_warehouse) return;

            frappe.call({
                method: 'aetas_customization.aetas_customization.doctype.aetas_material_receipt_note.aetas_material_receipt_note.get_purchase_orders',
                args: {
                    warehouse: r.message.boutique_warehouse,
                    purchase_order: values.purchase_order || '',
                    cost_center: values.cost_center || '',
                    select_po_items: values.select_po_item ? 1 : 0
                },
                callback(res) {
                    const table = values.select_po_item
                        ? dialog.fields_dict.purchase_order_items
                        : dialog.fields_dict.purchase_orders;

                    table.df.data = res.message || [];
                    table.grid.refresh();
                }
            });
        }
    });
}

function handle_item_selection(frm, dialog) {
    const rows = dialog.fields_dict.purchase_order_items.df.data;
    let selected = [];
    let po = null;
    let supplier = null;

    rows.forEach(r => {
        if (r.__checked) {
            if (!po) {
                po = r.purchase_order;
                supplier = r.supplier;   // must come from backend
            }
            selected.push(r);
        }
    });

    if (!selected.length) {
        frappe.msgprint('Please select at least one item');
        return;
    }

    // ✅ SET DOC LEVEL FIELDS (IMPORTANT)
    frm.set_value('location', dialog.get_value('location'));

    // Clear & add items
    frm.clear_table('mrn_item');

    selected.forEach(i => {
        let row = frm.add_child('mrn_item');
        row.item = i.item_code;
        row.uom = i.uom;
        row.qty_ordered = i.qty;
        row.rate = i.rate;
        row.amount = i.amount;
		row.purchase_order = i.purchase_order;
		row.supplier = supplier;
    });

    frm.refresh_field('mrn_item');
    dialog.hide();
}


function handle_po_selection(frm, dialog) {
    const rows = dialog.fields_dict.purchase_orders.df.data;
    const selected = rows.filter(r => r.__checked);

    if (!selected.length) {
        frappe.msgprint('Please select one Purchase Order');
        return;
    }

    if (selected.length > 1) {
        frappe.msgprint('Select only one Purchase Order');
        return;
    }

    frappe.call({
        method: 'aetas_customization.aetas_customization.doctype.aetas_material_receipt_note.aetas_material_receipt_note.get_mrn_items',
        args: {
            purchase_orders: [selected[0].name],
            select_po_items: 0
        },
        callback(r) {
            frm.clear_table('mrn_item');
            (r.message || []).forEach(i => {
                let row = frm.add_child('mrn_item');
                row.item = i.item_code;
                row.qty_ordered = i.quantity;
                row.rate = i.rate;
                row.uom = i.uom;
                row.amount = i.amount;
				row.purchase_order = i.purchase_order;
				row.supplier = supplier;
            });
            frm.refresh_field('mrn_item');
            frm.set_value('location', dialog.get_value('location'));
            dialog.hide();
        }
    });
}

/* ---------------- CREATE PURCHASE INVOICE ---------------- */

const MRN_API = 'aetas_customization.aetas_customization.doctype.aetas_material_receipt_note.aetas_material_receipt_note';

function show_purchase_invoice_dialog(frm) {
    frappe.model.with_doctype('Purchase Invoice', () => {
        frappe.call({
            method: `${MRN_API}.get_purchase_invoice_defaults`,
            args: { mrn: frm.doc.name },
            freeze: true,
            callback(r) {
                if (r.message) {
                    make_purchase_invoice_dialog(frm, r.message);
                }
            }
        });
    });
}

function make_purchase_invoice_dialog(frm, defaults) {
    const pi_meta = frappe.get_meta('Purchase Invoice');
    const get_options = (fieldname) => {
        const df = pi_meta.fields.find(f => f.fieldname === fieldname);
        return df ? df.options : '';
    };

    const d = new frappe.ui.Dialog({
        title: __('Create Purchase Invoice'),
        size: 'extra-large',
        fields: [
            {
                label: __('Naming Series'),
                fieldname: 'naming_series',
                fieldtype: 'Select',
                options: get_options('naming_series'),
                reqd: 1
            },
            {
                label: __('Supplier'),
                fieldname: 'supplier',
                fieldtype: 'Link',
                options: 'Supplier',
                default: defaults.supplier,
                reqd: 1
            },
            {
                label: __('Type of Stock'),
                fieldname: 'type_of_stocks',
                fieldtype: 'Select',
                options: get_options('type_of_stocks'),
                default: defaults.type_of_stocks,
                reqd: 1
            },
            { fieldtype: 'Column Break' },
            {
                label: __('Posting Date'),
                fieldname: 'posting_date',
                fieldtype: 'Date',
                default: defaults.posting_date,
                reqd: 1
            },
            {
                label: __('Due Date'),
                fieldname: 'due_date',
                fieldtype: 'Date',
                default: defaults.due_date,
                reqd: 1
            },
            { fieldtype: 'Column Break' },
            {
                label: __('Supplier Invoice No'),
                fieldname: 'bill_no',
                fieldtype: 'Data',
                reqd: 1
            },
            {
                label: __('Supplier Invoice Date'),
                fieldname: 'bill_date',
                fieldtype: 'Date',
                default: defaults.bill_date
            },
            { fieldtype: 'Section Break', label: __('Items') },
            {
                fieldname: 'missing_items_html',
                fieldtype: 'HTML'
            },
            {
                fieldname: 'items',
                fieldtype: 'Table',
                cannot_add_rows: false,
                in_place_edit: true,
                data: defaults.items || [],
                fields: [
                    {
                        label: __('Item Code'),
                        fieldname: 'item_code',
                        fieldtype: 'Link',
                        options: 'Item',
                        in_list_view: 1,
                        columns: 3,
                        reqd: 1
                    },
                    {
                        label: __('Qty'),
                        fieldname: 'qty',
                        fieldtype: 'Float',
                        in_list_view: 1,
                        columns: 1,
                        reqd: 1
                    },
                    {
                        label: __('UOM'),
                        fieldname: 'uom',
                        fieldtype: 'Link',
                        options: 'UOM',
                        in_list_view: 1,
                        columns: 1
                    },
                    {
                        label: __('Rate'),
                        fieldname: 'rate',
                        fieldtype: 'Currency',
                        in_list_view: 1,
                        columns: 2,
                        reqd: 1
                    },
                    {
                        label: __('Serial No'),
                        fieldname: 'serial_no',
                        fieldtype: 'Small Text',
                        in_list_view: 1,
                        columns: 2
                    },
                    {
                        label: __('Purchase Order'),
                        fieldname: 'purchase_order',
                        fieldtype: 'Link',
                        options: 'Purchase Order',
                        in_list_view: 1,
                        columns: 1,
                        read_only: 1
                    }
                ]
            }
        ],
        primary_action_label: __('Create'),
        primary_action(values) {
            frappe.call({
                method: `${MRN_API}.create_purchase_invoice`,
                args: { mrn: frm.doc.name, values },
                freeze: true,
                freeze_message: __('Creating Purchase Invoice...'),
                callback(r) {
                    if (!r.message) return;
                    d.hide();
                    frappe.show_alert({
                        message: __('Purchase Invoice {0} created', [r.message]),
                        indicator: 'green'
                    });
                    frm.reload_doc();
                    frappe.set_route('Form', 'Purchase Invoice', r.message);
                }
            });
        }
    });

    const missing = (defaults.items || []).filter(row => !row.item_exists).map(row => row.item_code);
    if (missing.length) {
        d.fields_dict.missing_items_html.$wrapper.html(
            `<div class="alert alert-warning">${__(
                'These Item Codes do not exist: {0}. Pick the correct Item in the table before creating the invoice.',
                [missing.map(code => `<b>${frappe.utils.escape_html(code || '')}</b>`).join(', ')]
            )}</div>`
        );
    }

    d.show();
}
