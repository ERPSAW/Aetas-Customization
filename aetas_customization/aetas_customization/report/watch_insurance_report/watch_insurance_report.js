// Copyright (c) 2026, Aetas Retail and contributors
// For license information, please see license.txt

frappe.query_reports["Watch Insurance Report"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
		},
		{
			fieldname: "store",
			label: __("Store"),
			fieldtype: "Data",
			// TODO: change to "Link" with the correct options (link doctype)
			// once we confirm what custom_boutique on Sales Invoice points to.
		},
		{
			fieldname: "brand",
			label: __("Brand"),
			fieldtype: "Data",
		},
		{
			fieldname: "certificate_sent",
			label: __("Certificate Sent"),
			fieldtype: "Select",
			options: ["", "Yes", "No", "Pending"],
		},
	],
	    formatter: function (value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);

        // Journal Entry block header row, in bold. Each amount's name sits in
        // the cell to its left:
        //   Invoice No. = JE date (date only, so it fits the column)
        //   Invoice Date = "JE Amount" -> Invoice Amount
        //   Certificate No. = "Top Up Amount" -> Premium
        //   Certificate Sent = "Final Amount" -> Premium Balance
        if (data && data.is_je_row) {
            const labels = {
                invoice_no: frappe.datetime.str_to_user(data.je_date),
                invoice_date: __("JV Amount"),
                certificate_no: __("Top Up Amount"),
                certificate_sent: __("Final Amount"),
            };
            if (labels[column.fieldname]) {
                value = labels[column.fieldname];
            }
            // Each Journal Entry number opens that Journal Entry
            if (column.fieldname === "store_name" && data.journal_entries) {
                const links = data.journal_entries
                    .map((name) => {
                        const safe = frappe.utils.escape_html(name);
                        return `<a href="/desk/journal-entry/${encodeURIComponent(name)}">${safe}</a>`;
                    })
                    .join(", ");
                value = `${__("Journal Entry")}: ${links}`;
            }
            value = `<b>${value}</b>`;
        }

        return value;
    },
};