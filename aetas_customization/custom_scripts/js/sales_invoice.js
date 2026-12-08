const PRORATE_TO_LINES = true;

function get_existing_advance_keys(frm) {
	return new Set((frm.doc.advances || [])
		.filter(row => row.reference_type && row.reference_name)
		.map(row => `${row.reference_type}::${row.reference_name}`));
}

function apply_customer_advances_to_form(frm, rows, targetAmount) {
	let remaining = frappe.utils.flt(targetAmount || 0);
	if (remaining <= 0) {
		return 0;
	}

	const existingKeys = get_existing_advance_keys(frm);
	let applied = 0;

	(rows || []).forEach(row => {
		if (remaining <= 0) return;
		const paymentEntry = row.payment_entry;
		const amount = frappe.utils.flt(row.amount || 0);
		if (!paymentEntry || amount <= 0) return;

		const key = `Payment Entry::${paymentEntry}`;
		if (existingKeys.has(key)) return;

		const allocate = Math.min(amount, remaining);
		frm.add_child("advances", {
			reference_type: "Payment Entry",
			reference_name: paymentEntry,
			advance_amount: amount,
			allocated_amount: allocate,
		});

		existingKeys.add(key);
		applied += allocate;
		remaining -= allocate;
	});

	if (applied > 0) {
		frm.refresh_field("advances");
		rebuild_payment_split(frm);
	}

	return applied;
}

// Pull Cost Center / Warehouse / Address from Invoice Series Configuration as
// soon as the series is picked.  The same values are applied server side on
// save; doing it here just means the user sees them before saving.
function apply_series_defaults(frm) {
	if (frm.doc.docstatus !== 0 || !frm.doc.naming_series) return;

	frappe.call({
		method: "aetas_customization.aetas_customization.invoice_series_config.get_series_defaults",
		args: {
			document_type: frm.doc.doctype,
			naming_series: frm.doc.naming_series,
		},
		callback: function (r) {
			// Unconfigured series returns {} — leave the fields alone and let
			// the save-time validation be the thing that reports it.
			Object.entries(r.message || {}).forEach(([fieldname, value]) => {
				frm.set_value(fieldname, value);
			});
		},
	});
}

// Keep item rows on the invoice's Cost Center, without burying an override.  The
// server does the same on before_validate and stays the authority; this just
// means the grid doesn't sit showing the company default (Main - AOT) until the
// user saves.
//
// A row carrying the header value follows it when the header moves; a row set to
// a different Cost Center by hand is left alone.  frm.__cost_center_on_rows is
// the header value the rows were last aligned to — on the first pass after a
// reload there is none, so only blank rows are filled and every stored override
// survives.
function propagate_cost_center_to_items(frm) {
	if (frm.doc.docstatus !== 0 || !frm.doc.cost_center) return;

	const was_following = frm.__cost_center_on_rows;
	let changed = false;

	(frm.doc.items || []).forEach(row => {
		if (row.cost_center && row.cost_center !== was_following) return;
		if (row.cost_center === frm.doc.cost_center) return;

		frappe.model.set_value(row.doctype, row.name, "cost_center", frm.doc.cost_center);
		changed = true;
	});

	frm.__cost_center_on_rows = frm.doc.cost_center;

	if (changed) {
		frm.refresh_field("items");
	}
}

frappe.ui.form.on('Sales Invoice', {
	// redeem_loyalty_points: function (frm) { rebuild_payment_split(frm); },
	redeem_loyalty_points: async function (frm) {
		if (!frm.doc.redeem_loyalty_points) {
			// Unticked: clear old values so re-ticking starts fresh.
			await frm.set_value("loyalty_points", 0);
			await frm.set_value("loyalty_amount", 0);
		}
		rebuild_payment_split(frm);
	},
	loyalty_amount: function (frm) { rebuild_payment_split(frm); },
	advances_add: function (frm) { rebuild_payment_split(frm); },
	advances_remove: function (frm) { rebuild_payment_split(frm); },
	naming_series: function (frm) {
		apply_series_defaults(frm);
	},

	cost_center: function (frm) {
		propagate_cost_center_to_items(frm);
	},

	customer: function (frm) {
		check_restricted_brand_contact(frm);
	},

	items_add: function (frm, cdt, cdn) {
		// A fresh row starts blank; fill it straight away.
		const row = locals[cdt][cdn];
		if (frm.doc.cost_center && row.cost_center !== frm.doc.cost_center) {
			frappe.model.set_value(cdt, cdn, "cost_center", frm.doc.cost_center);
		}
		check_restricted_brand_contact(frm);  //new

	},

	//NEW
	items_remove: function (frm) {
		check_restricted_brand_contact(frm);
	},

	//NEW
	item_code: function (frm, cdt, cdn) {
		check_restricted_brand_contact(frm);
	},

	// Insurance workflow: ask for confirmation on Submit, matching the
	// "Apply Insurance?" checkbox state. Yes -> continue submit,
	// No -> abort and stay in Draft. Returning a Promise here is what lets
	// us block the submit until the user answers.
	before_submit: function (frm) {
		return new Promise((resolve, reject) => {
			const applyingInsurance = !!frm.doc.custom_apply_insurance;

			if (applyingInsurance && !frm.doc.custom_boutique) {
				frappe.msgprint({
					title: __("Missing Boutique"),
					message: __("Please set 'Boutique' before applying insurance on this Sales Invoice."),
					indicator: "red",
				});
				reject();
				return;
			}

			const message = applyingInsurance
				? __("Are you sure you want to apply insurance for these products?")
				: __("Are you sure you don't want to apply insurance for these products?");

			frappe.confirm(
				message,
				() => resolve(),
				() => reject()
			);
		});
	},

	refresh: function (frm) {
// Rebuild the split after ERPNext's "Get Advances Received" has filled the table.
		if (frm.cscript.get_advances && !frm.cscript.__get_advances_wrapped) {
			const original_get_advances = frm.cscript.get_advances;
			frm.cscript.get_advances = function (...args) {
				const result = original_get_advances.apply(this, args);
				Promise.resolve(result).then(() => rebuild_payment_split(frm));
				return result;
			};
			frm.cscript.__get_advances_wrapped = true;
		}
		propagate_cost_center_to_items(frm);

		frm.set_query('custom_aetas_coupon_code', function () {
			return {
				filters: {
					status: 'Active'
				}
			};
		});
		frappe.call({
			method: "aetas_customization.overrides.sales_invoice.check_user_has_naming_series",
			args: {
				"user": frappe.session.user
			},
			callback: function (r) {

				if (r.message > 0) {
					frappe.call({
						method: 'aetas_customization.overrides.sales_invoice.get_user_naming_series',
						args: {
							"user": frappe.session.user
						},
						freeze: true,
						callback: (r) => {
							if (r.message && r.message.length > 0) {
								let final_options = r.message.map(series => series.naming_series).join("\n");

								frm.set_df_property('naming_series', 'options', final_options);
							}
						},
					});

				}
			}

		});

		// Phase 5 Sub-flow A: Advance adjustment prompt on SI creation.
		if (frm.is_new() && frm.doc.customer && !frm.__advance_prompt_done) {
			frm.__advance_prompt_done = true;
			frappe.call({
				method: "aetas_customization.aetas_customization.overrides.sales_invoice.get_customer_advance_balance",
				args: {
					customer: frm.doc.customer
				},
				callback: function (r) {
					if (r.message && r.message.balance > 0) {
						const advance_balance = frappe.utils.flt(r.message.balance || 0);
						const invoiceTotal = frappe.utils.flt(frm.doc.grand_total || frm.doc.rounded_total || 0);
						const maxFullAdjust = invoiceTotal > 0 ? Math.min(advance_balance, invoiceTotal) : advance_balance;
						frappe.prompt(
							[{
								fieldname: "adjustment_option",
								fieldtype: "Select",
								label: __("Advance Adjustment"),
								options: "Skip\nFull Adjust\nPartial Adjust",
								default: "Skip",
								reqd: 1,
							}],
							function (values) {
								let adjustment_amount = 0;

								if (values.adjustment_option === "Full Adjust") {
									adjustment_amount = maxFullAdjust;
									frappe.call({
										method: "aetas_customization.aetas_customization.overrides.sales_invoice.get_unlinked_customer_advances",
										args: {
											customer: frm.doc.customer
										},
										callback: function (r) {
											const applied = apply_customer_advances_to_form(frm, r.message || [], adjustment_amount);
											if (applied > 0) {
												frappe.msgprint(__("Advance of {0} applied", [format_currency(applied, "INR")]));
											}
										}
									});
								} else if (values.adjustment_option === "Partial Adjust") {
									frappe.prompt(
										[{
											fieldname: "amount",
											fieldtype: "Currency",
											label: __("Adjustment Amount"),
											description: __("Available advance: {0}", [format_currency(advance_balance, "INR")]),
											reqd: 1,
										}],
										function (partial_values) {
											const partialAmount = frappe.utils.flt(partial_values.amount || 0);
											if (partialAmount <= 0) {
												frappe.msgprint(__("Amount must be greater than zero"));
												return;
											}
											if (partialAmount > advance_balance) {
												frappe.msgprint(__("Amount exceeds available advance"));
												return;
											}
											if (invoiceTotal > 0 && partialAmount > invoiceTotal) {
												frappe.msgprint(__("Amount exceeds invoice total"));
												return;
											}
											frappe.call({
												method: "aetas_customization.aetas_customization.overrides.sales_invoice.get_unlinked_customer_advances",
												args: {
													customer: frm.doc.customer
												},
												callback: function (r) {
													const applied = apply_customer_advances_to_form(frm, r.message || [], partialAmount);
													if (applied > 0) {
														frappe.msgprint(__("Advance of {0} applied", [format_currency(applied, "INR")]));
													}
												}
											});
										},
										__("Enter Adjustment Amount"),
										__("Apply")
									);
								}
								// else: Skip — do nothing
							},
							__("Advance Adjustment Available"),
							__("Continue")
						);
					}
				}
			});
		}

		// Phase 5 Sub-flow B: auto-populate SI advances when opening existing SI.
		if (!frm.is_new() && frm.doc.docstatus === 0 && frm.doc.customer && !frm.__si_advances_autofill_done) {
			frm.__si_advances_autofill_done = true;
			frappe.call({
				method: "aetas_customization.aetas_customization.overrides.sales_invoice.get_advances_received_for_si",
				args: {
					si_name: frm.doc.name
				},
				callback: function (r) {
					if (r.message && r.message.length > 0) {
						const existingKeys = get_existing_advance_keys(frm);
						let added = 0;

						r.message.forEach(adv_row => {
							const key = `Payment Entry::${adv_row.payment_entry}`;
							if (existingKeys.has(key)) return;
							frm.add_child("advances", {
								reference_type: "Payment Entry",
								reference_name: adv_row.payment_entry,
								advance_amount: adv_row.amount,
								allocated_amount: 0,
							});
							existingKeys.add(key);
							added += 1;
						});

						if (added > 0) {
							frm.refresh_field("advances");
							frappe.msgprint(__("Advances populated from customer payment history"));
						}
					}
				}
			});
		}
		//Old: Without fetch the outstanding amount
		// if (!frm.is_new() && frm.doc.docstatus === 1 && frm.doc.outstanding_amount > 0 && !is_payment_split_complete(frm)) {
		// 	frm.add_custom_button(__("Generate Payment Link"), function () {
		// 		frappe.prompt(
		// 			[{
		// 				fieldname: "amount",
		// 				fieldtype: "Currency",
		// 				label: __("Amount (INR)"),
		// 				reqd: 1,
		// 			}],
		// 			function (values) {
		// 				frappe.call({
		// 					method: "aetas_customization.aetas_customization.overrides.sales_invoice.generate_payment_link_for_invoice",
		// 					args: {
		// 						si_name: frm.doc.name,
		// 						amount: values.amount,
		// 					},
		// 					freeze: true,
		// 					freeze_message: __("Generating payment link…"),
		// 					callback: function (r) {
		// 						if (r.message && r.message.link_url) {
		// 							frappe.msgprint({
		// 								title: __("Payment Link Generated"),
		// 								message: __(
		// 									"<b>Link:</b> <a href='{0}' target='_blank'>{0}</a><br>"
		// 									+ "<b>Amount:</b> {1}<br>"
		// 									+ "<b>Expires:</b> {2}",
		// 									[
		// 										r.message.link_url,
		// 										format_currency(r.message.amount, "INR"),
		// 										r.message.expire_by || "—",
		// 									]
		// 								),
		// 								indicator: "green",
		// 							});
		// 						}
		// 					},
		// 				});
		// 			},
		// 			__("Generate Payment Link"),
		// 			__("Generate")
		// 		);
		// 	}, __("Razorpay"));
		// }
		if (!frm.is_new() && frm.doc.docstatus === 1 && frm.doc.outstanding_amount > 0 && !is_payment_split_complete(frm)) {
			frm.add_custom_button(__("Generate Payment Link"), function () {
				// NEW: unpaid amount from the blank split row (fallback: invoice outstanding)
				const remaining_row = (frm.doc[PAYMENT_SPLIT_FIELD] || []).find(r => !r.mode_of_payment);
				const outstanding = remaining_row ? flt(remaining_row.amount) : flt(frm.doc.outstanding_amount);

				frappe.prompt(
					[{
						fieldname: "amount",
						fieldtype: "Currency",
						label: __("Amount (INR)"),
						reqd: 1,
						default: outstanding, // NEW
					}],
					function (values) {
						// NEW: block amounts above the outstanding
						if (flt(values.amount) > outstanding) {
							frappe.msgprint({
								title: __("Amount Too High"),
								indicator: "red",
								message: __("Amount {0} cannot be more than the outstanding amount {1}.",
									[format_currency(values.amount, "INR"), format_currency(outstanding, "INR")]),
							});
							return;
						}

						frappe.call({
							method: "aetas_customization.aetas_customization.overrides.sales_invoice.generate_payment_link_for_invoice",
							args: {
								si_name: frm.doc.name,
								amount: values.amount,
							},
							freeze: true,
							freeze_message: __("Generating payment link…"),
							callback: function (r) {
								if (r.message && r.message.link_url) {
									frappe.msgprint({
										title: __("Payment Link Generated"),
										message: __(
											"<b>Link:</b> <a href='{0}' target='_blank'>{0}</a><br>"
											+ "<b>Amount:</b> {1}<br>"
											+ "<b>Expires:</b> {2}",
											[
												r.message.link_url,
												format_currency(r.message.amount, "INR"),
												r.message.expire_by || "—",
											]
										),
										indicator: "green",
									});
								}
							},
						});
					},
					__("Generate Payment Link"),
					__("Generate")
				);
			}, __("Razorpay"));
		}
	},
	custom_aetas_coupon_code: function (frm) {
		frm.trigger("apply_coupon_code");
	},
	apply_coupon_code: function (frm) {
		if (!frm.doc.custom_aetas_coupon_code) {
			frm.set_value("discount_amount", 0);
			frm.refresh_field("discount_amount");
			return;
		}

		if (frm.doc.items.length == 0) {
			frappe.msgprint("Please add items to the invoice before applying the coupon code.");
			frm.set_value("custom_aetas_coupon_code", "");
			return;
		}


		if (frm.doc.items.filter(i => !i.item_code).length >= 1) {
			frappe.msgprint("One or more items do not have an item code. Please correct this before applying the coupon code.");
			frm.set_value("custom_aetas_coupon_code", "");
			return;
		}

		if (frm.doc.items.filter(i => i.base_amount == 0.0).length >= 1) {
			frappe.msgprint("One or more items having 0 amount. Please correct this before applying the coupon code.");
			frm.set_value("custom_aetas_coupon_code", "");
			return;
		}

		if (frm.doc.custom_aetas_coupon_code && frm.doc.items.length > 0) {
			frappe.call({
				method: "aetas_customization.aetas_customization.overrides.sales_invoice.validate_coupon_code",
				args: {
					"coupon_code": frm.doc.custom_aetas_coupon_code,
					"items": JSON.stringify(frm.doc.items.filter(i => i.base_amount > 0.0).map(i => ({
						item_code: i.item_code,
						base_amount: i.base_amount,
					}))),
					"grand_total": frm.doc.disable_rounded_total == 1 ? frm.doc.grand_total : frm.doc.rounded_total
				},
				freeze: true,
				freeze_message: "Validating coupon, please wait...",
				callback: function (res) {
					if (!res || !res.message) {
						// frappe.msgprint(__("No response from server"));
						return;
					}

					const data = res.message;
					// Log for debugging
					console.log("coupon validation result:", data);

					// Handle different statuses from server
					if (data.status === "Invalid") {
						frm.set_value("discount_amount", 0);
						// frappe.msgprint({ title: __('Coupon'), message: data.message, indicator: 'red' });
						// optionally clear coupon_code
						// frm.set_value("coupon_code", null);
						return;
					}

					if (data.status === "Inactive") {
						frm.set_value("discount_amount", 0);
						// frappe.msgprint({ title: __('Coupon'), message: data.message, indicator: 'orange' });
						return;
					}

					if (data.status === "Not Applicable") {
						frm.set_value("discount_amount", 0);
						// frappe.msgprint({ title: __('Coupon'), message: data.message, indicator: 'orange' });
						// you may still want to show breakdown:
						console.log("breakdown:", data.breakdown);
						return;
					}

					if (data.status === "Valid") {
						const totalDiscount = Number(data.total_discount) || 0;
						// 1) Save total discount to parent field (as requested)
						frm.set_value("discount_amount", totalDiscount);
						frm.refresh_field("discount_amount");
						// Visual confirmation
						// frappe.msgprint({ title: __('Coupon'), message: __("Coupon applied. Discount: {0}", [format_currency(frm.doc.discount_amount || 0)]), indicator: 'green' });

					} else {
						// unknown status -> show message and dump response
						frm.set_value("discount_amount", 0);
						// frappe.msgprint({ title: __('Coupon'), message: __("Unhandled response: {0}", [JSON.stringify(data)]), indicator: 'orange' });
					}

				}
			})
		}
	}
});

frappe.ui.form.on('Sales Invoice Item', {
	item_code: function (frm, cdt, cdn) {
		// Picking an item pulls Item Defaults, which re-stamp the row's cost
		// center with the company default — put the invoice's back.
		const row = locals[cdt][cdn];
		if (frm.doc.cost_center && row.cost_center !== frm.doc.cost_center) {
			frappe.model.set_value(cdt, cdn, "cost_center", frm.doc.cost_center);
		}
	},
	sales_person: function (frm) {
		check_restricted_brand_contact(frm);
	},
});

// frappe.ui.form.on('Sales Invoice Item', {
//     item_code: function (frm, cdt, cdn) {
//         const row = locals[cdt][cdn];
//         if (row.item_code && frm.doc.custom_aetas_coupon_code) {
//             frm.trigger("apply_coupon_code");
//         }
//     }
// });

//old
// function rebuild_payment_split(frm) {
// 	frappe.call({
// 		method: "aetas_customization.aetas_customization.overrides.sales_invoice.build_payment_split_rows",
// 		args: {
// 			advances: (frm.doc.advances || []).map(a => ({
// 				reference_name: a.reference_name,
// 				allocated_amount: a.allocated_amount
// 			})),
// 			grand_total: frm.doc.grand_total,
// 			loyalty_amount: frm.doc.loyalty_amount,
// 			redeem_loyalty_points: frm.doc.redeem_loyalty_points
// 		},
// 		callback: function (r) {
// 			if (!r.message) return;
// 			frm.clear_table("custom_custom_payment_split");
// 			r.message.forEach(row => {
// 				const child = frm.add_child("custom_custom_payment_split");
// 				child.mode_of_payment = row.mode_of_payment;
// 				child.amount = row.amount;
// 			});
// 			frm.refresh_field("custom_custom_payment_split");
// 		}
// 	});
// }

//new with rebuild only redeem and advance 

function rebuild_payment_split(frm) {
	const advance_total = (frm.doc.advances || [])
		.reduce((sum, a) => sum + flt(a.allocated_amount), 0);
	const loyalty_amount = frm.doc.redeem_loyalty_points ? flt(frm.doc.loyalty_amount) : 0;

	// Keep rows the user entered by hand (Cash, Bank Draft, ...).
	// Advance, Redemption and the blank Remaining row are rebuilt below.
	const manual_rows = (frm.doc[PAYMENT_SPLIT_FIELD] || [])
		.filter(r => r.mode_of_payment && !["Advance", "Redemption"].includes(r.mode_of_payment))
		.map(r => ({
			mode_of_payment: r.mode_of_payment,
			amount: r.amount,
			payment_entry: r.payment_entry,
		}));

	frm.clear_table(PAYMENT_SPLIT_FIELD);

	if (advance_total > 0) {
		frm.add_child(PAYMENT_SPLIT_FIELD, { mode_of_payment: "Advance", amount: advance_total });
	}
	if (loyalty_amount > 0) {
		frm.add_child(PAYMENT_SPLIT_FIELD, { mode_of_payment: "Redemption", amount: loyalty_amount });
	}
	manual_rows.forEach(r => frm.add_child(PAYMENT_SPLIT_FIELD, r));

	const collected = advance_total + loyalty_amount
		+ manual_rows.reduce((sum, r) => sum + flt(r.amount), 0);
	const remaining = flt(frm.doc.grand_total) - collected;

	if (remaining > 0.005) {
		frm.add_child(PAYMENT_SPLIT_FIELD, { mode_of_payment: null, amount: remaining });
	} else if (remaining < -0.005) {
		frappe.msgprint({
			title: __("Payment Split exceeds Grand Total"),
			indicator: "orange",
			message: __("Split rows total {0} more than the Grand Total. Please reduce one of the rows.",
				[format_currency(-remaining, "INR")]),
		});
	}

	frm.refresh_field(PAYMENT_SPLIT_FIELD);
}

function is_payment_split_complete(frm) {
	// True when rows with a Mode of Payment already cover the Grand Total
	// (i.e. no blank "Remaining" amount is left).
	const assigned = (frm.doc[PAYMENT_SPLIT_FIELD] || [])
		.filter(r => r.mode_of_payment)
		.reduce((sum, r) => sum + flt(r.amount), 0);
	return assigned >= flt(frm.doc.grand_total) - 0.01;
}

frappe.ui.form.on('Sales Invoice Advance', {
	allocated_amount: function (frm) { rebuild_payment_split(frm); },
});

// function sync_pending_payment_row(frm) {
// 	const rows = frm.doc[PAYMENT_SPLIT_FIELD] || [];

// 	let collected = 0;
// 	let pending_row = null;
// 	rows.forEach(r => {
// 		if (r.mode_of_payment) {
// 			collected += flt(r.amount);
// 		} else if (!pending_row) {
// 			pending_row = r; // first blank-mode row = the placeholder
// 		}
// 	});

// 	const remaining = flt(frm.doc.grand_total) - collected;

// 	if (remaining > 0.005) {
// 		if (pending_row) {
// 			frappe.model.set_value(pending_row.doctype, pending_row.name, "amount", remaining);
// 		} else {
// 			const child = frm.add_child(PAYMENT_SPLIT_FIELD);
// 			child.amount = remaining;
// 		}
// 	} else if (pending_row) {
// 		// Fully covered — drop the leftover blank row.
// 		frm.get_field(PAYMENT_SPLIT_FIELD).grid.grid_rows_by_docname[pending_row.name].remove();
// 	}

// 	frm.refresh_field(PAYMENT_SPLIT_FIELD);
// }

const PAYMENT_SPLIT_FIELD = "custom_custom_payment_split";

function sync_pending_payment_row(frm) {
    const rows = frm.doc[PAYMENT_SPLIT_FIELD] || [];

    let collected = 0;
    let pending_row = null;
    rows.forEach(r => {
        if (r.mode_of_payment) {
            collected += flt(r.amount);
        } else if (!pending_row) {
            pending_row = r; // first blank-mode row = the placeholder
        }
    });

    const remaining = flt(frm.doc.grand_total) - collected;

    if (remaining > 0.005) {
        if (pending_row) {
            frappe.model.set_value(pending_row.doctype, pending_row.name, "amount", remaining);
        } else {
            const child = frm.add_child(PAYMENT_SPLIT_FIELD);
            child.amount = remaining;
        }
    } else if (pending_row) {
        // Fully covered — drop the leftover blank row.
        frm.get_field(PAYMENT_SPLIT_FIELD).grid.grid_rows_by_docname[pending_row.name].remove();
    }

    frm.refresh_field(PAYMENT_SPLIT_FIELD);
	    // Split fully covered: hide the Razorpay button straight away (before Update).
    if (is_payment_split_complete(frm)) {
        frm.remove_custom_button(__("Generate Payment Link"), __("Razorpay"));
    }
}

frappe.ui.form.on('Sales Invoice Payment Split', {
    amount: function(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (row.mode_of_payment) {
            sync_pending_payment_row(frm);
        }
    },
    mode_of_payment: function(frm, cdt, cdn) {
        sync_pending_payment_row(frm);
    },
    custom_custom_payment_split_remove: function(frm) {
        sync_pending_payment_row(frm);
    }
});

function check_restricted_brand_contact(frm) {
	if (!frm.doc.customer || !frm.doc.items || !frm.doc.items.length) return;

	frappe.call({
		method: "frappe.client.get",
		args: { doctype: "Aetas Custom Setting", name: "Aetas Custom Setting" },
		callback: function (r) {
			let restricted_brands = (r.message.item_brand_setting || []).map(row => row.item_brand);
			if (!restricted_brands.length) return;

			// Skip entirely if any item row's Sales Person is exempt —
			// mirrors the server-side bypass in validate_restricted_brand_contact.
			let exempt_sales_persons = (r.message.exempt_sales_person || []).map(row => row.sales_person);
			let has_exempt_item_sales_person = exempt_sales_persons.length &&
				(frm.doc.items || []).some(i => i.sales_person && exempt_sales_persons.includes(i.sales_person));
			if (has_exempt_item_sales_person) return;


			let item_codes = frm.doc.items.map(i => i.item_code).filter(Boolean);
			if (!item_codes.length) return;

			frappe.call({
				method: "frappe.client.get_list",
				args: {
					doctype: "Item",
					filters: { name: ["in", item_codes] },
					fields: ["name", "brand"]
				},
				callback: function (res) {
					let matched = res.message.find(i => restricted_brands.includes(i.brand));
					if (matched) {
						frappe.db.get_value("Customer", frm.doc.customer, "custom_contact").then((c) => {
							if (!c.message.custom_contact) {
								frappe.msgprint({
									title: __("Contact Required"),
									indicator: "orange",
									message: __("This invoice contains an item from brand '<b>{0}</b>'. Customer Contact is mandatory.", [matched.brand])
								});
							}
						});
					}
				}
			});
		}
	});
}
