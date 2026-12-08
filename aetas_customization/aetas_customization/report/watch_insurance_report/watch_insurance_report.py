# Copyright (c) 2026, Aetas Retail and contributors
# For license information, please see license.txt

"""
Watch Insurance Report: one block per premium Journal Entry.

Premium is funded by Journal Entries made from the "Watch Insurance Policy
Premium" template. Each funding date opens a block, one bold row:

	Store Name = "Journal Entry: <names>", Invoice No. = JE date,
	Invoice Amount = JE amount, Premium = Top Up, Premium Balance = Final amount;
	each amount's name is shown in the cell to its left (report .js formatter)
	  then the invoices dated from this JE's date up to (not including) the next JE's
	  date, each with its premium and the running premium balance

- Top Up = the balance left at the end of the previous block (negative when
  the previous block used more premium than it was funded with). The first
  block's top up is 0.
- Final amount = JE amount + Top Up; it is the opening balance of the block.
- Journal Entries posted on the same date are one block, amounts added.
- Invoices dated before the first Journal Entry are not shown.
- Invoices with a submitted return (credit note) against them are not counted.

Balances are always worked out over every block and invoice, so the From /
To / Store / Brand / Certificate filters only choose which rows are shown;
they never change the top up, final amount or running balance.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

JE_TEMPLATE = "Watch Insurance Policy Premium"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{
			"label": _("Store Name"),
			"fieldname": "store_name",
			"fieldtype": "Data",
			"width": 160,
		},
		{
			"label": _("Invoice No."),
			"fieldname": "invoice_no",
			"fieldtype": "Link",
			"options": "Sales Invoice",
			"width": 140,
		},
		{
			"label": _("Invoice Date"),
			"fieldname": "invoice_date",
			"fieldtype": "Date",
			"width": 100,
		},
		{
			"label": _("Invoice Amount"),
			"fieldname": "invoice_amount",
			"fieldtype": "Currency",
			"width": 130,
		},
		{
			"label": _("Brand"),
			"fieldname": "brand",
			"fieldtype": "Data",
			"width": 120,
		},
		{
			"label": _("Mobile No."),
			"fieldname": "mobile_no",
			"fieldtype": "Data",
			"width": 120,
		},
		{
			"label": _("Email ID"),
			"fieldname": "email_id",
			"fieldtype": "Data",
			"width": 160,
		},
		{
			"label": _("Certificate No."),
			"fieldname": "certificate_no",
			"fieldtype": "Link",
			"options": "Sales Invoice Insurance",
			"width": 160,
		},
		{
			"label": _("Premium"),
			"fieldname": "premium",
			"fieldtype": "Currency",
			"width": 110,
		},
		{
			"label": _("Certificate Sent"),
			"fieldname": "certificate_sent",
			"fieldtype": "Data",
			"width": 120,
		},
		{
			"label": _("Premium Balance"),
			"fieldname": "premium_balance",
			"fieldtype": "Currency",
			"width": 130,
		},
	]


def get_funding_blocks():
	"""Submitted premium Journal Entries grouped by posting date, oldest first:
	[{"date", "amount", "journal_entries": [names]}]."""
	entries = frappe.get_all(
		"Journal Entry",
		filters={"from_template": JE_TEMPLATE, "docstatus": 1},
		fields=["name", "posting_date", "total_credit"],
		order_by="posting_date asc, creation asc",
	)

	blocks = []
	for je in entries:
		if blocks and blocks[-1]["date"] == je.posting_date:
			blocks[-1]["amount"] += flt(je.total_credit)
			blocks[-1]["journal_entries"].append(je.name)
		else:
			blocks.append({
				"date": je.posting_date,
				"amount": flt(je.total_credit),
				"journal_entries": [je.name],
			})
	return blocks


def get_certificates():
	"""Every insurance certificate on a submitted, non-return invoice that has no
	submitted return against it, oldest invoice first."""
	return frappe.db.sql(
		"""
		SELECT
			sii.name AS certificate_no,
			si.custom_boutique AS store_name,
			sii.sales_invoice AS invoice_no,
			sii.invoice_date AS invoice_date,
			sii.invoice_amount AS invoice_amount,
			sii.brand AS brand,
			sii.mobile_no AS mobile_no,
			sii.email_id AS email_id,
			sii.premium_amount AS premium,
			sii.certificate_sent AS certificate_sent
		FROM `tabSales Invoice Insurance` sii
		INNER JOIN `tabSales Invoice` si ON si.name = sii.sales_invoice
		WHERE si.docstatus = 1
			AND si.is_return = 0
			AND NOT EXISTS (
				SELECT 1 FROM `tabSales Invoice` ret
				WHERE ret.return_against = si.name
					AND ret.is_return = 1
					AND ret.docstatus = 1
			)
		ORDER BY sii.invoice_date ASC, sii.name ASC
		""",
		as_dict=True,
	)


def get_data(filters):
	blocks = get_funding_blocks()
	if not blocks:
		return []

	certificates = get_certificates()
	from_date = getdate(filters.from_date) if filters.get("from_date") else None
	to_date = getdate(filters.to_date) if filters.get("to_date") else None

	data = []
	top_up = 0.0
	idx = 0  # next certificate to place

	for i, block in enumerate(blocks):
		start = block["date"]
		end = blocks[i + 1]["date"] if i + 1 < len(blocks) else None  # exclusive

		# Invoices before the first Journal Entry are not shown or counted.
		while idx < len(certificates) and getdate(certificates[idx].invoice_date) < start:
			idx += 1

		final_amount = block["amount"] + top_up
		balance = final_amount
		rows = []
		while idx < len(certificates):
			cert = certificates[idx]
			if end and getdate(cert.invoice_date) >= end:
				break
			balance -= flt(cert.premium)
			cert["premium_balance"] = balance
			if row_matches(cert, filters, from_date, to_date):
				rows.append(cert)
			idx += 1

		if block_in_range(start, end, from_date, to_date):
			data.extend(je_rows(block, top_up, final_amount))
			data.extend(rows)

		# What is left (or overspent) carries into the next block.
		top_up = balance

	return data


def je_rows(block, top_up, final_amount):
	"""The block's header: one row in the report's own columns."""
	return [{
		"is_je_row": 1,
		"store_name": _("Journal Entry: {0}").format(", ".join(block["journal_entries"])),
		"journal_entries": block["journal_entries"],  # shown as links by the .js formatter
		"je_date": block["date"],
		"invoice_amount": block["amount"],
		"premium": top_up,
		"premium_balance": final_amount,
	}]


def block_in_range(start, end, from_date, to_date):
	"""The block's period [start, end) overlaps the From / To filter."""
	if to_date and start > to_date:
		return False
	if from_date and end and end <= from_date:
		return False
	return True


def row_matches(cert, filters, from_date, to_date):
	invoice_date = getdate(cert.invoice_date)
	if from_date and invoice_date < from_date:
		return False
	if to_date and invoice_date > to_date:
		return False
	if filters.get("store") and cert.store_name != filters.store:
		return False
	if filters.get("brand") and cert.brand != filters.brand:
		return False
	if filters.get("certificate_sent") and cert.certificate_sent != filters.certificate_sent:
		return False
	return True
