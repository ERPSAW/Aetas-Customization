// Copyright (c) 2026, Akhilam Inc and contributors
// For license information, please see license.txt
/* eslint-disable */

frappe.query_reports["Aetas Current Stock Balance V2"] = {
	"filters": [
		{
			"fieldname": "from_date",
			"label": __("Stocked From"),
			"fieldtype": "Date",
			"width": "60px"
		},
		{
			"fieldname": "to_date",
			"label": __("In Stock On"),
			"fieldtype": "Date",
			"default": frappe.datetime.get_today(),
			"width": "60px"
		},
		{
			"fieldname": "serial_no",
			"label": __("Serial No"),
			"fieldtype": "Link",
			"options": "Serial No",
			"width": "80px"
		},
	],

	onload: function(report) {
		report.page.add_inner_button(__("Clear Filter"), function() {
			report.set_filter_value({
				from_date: "",
				to_date: frappe.datetime.get_today(),
				serial_no: ""
			});
		});
	}
};
