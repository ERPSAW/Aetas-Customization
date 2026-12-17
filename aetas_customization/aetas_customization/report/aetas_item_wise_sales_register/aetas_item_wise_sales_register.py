# Copyright (c) 2023, Akhilam Inc and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.meta import get_field_precision
from frappe.utils import cstr, flt
from frappe.utils.xlsxutils import handle_html

from erpnext.accounts.report.sales_register.sales_register import get_mode_of_payments
from erpnext.selling.report.item_wise_sales_history.item_wise_sales_history import (
	get_customer_details,
	get_item_details,
)
import re

def execute(filters=None):
	return _execute(filters)


def _execute(filters=None, additional_table_columns=None, additional_query_columns=None):
	if not filters:
		filters = {}
	columns = get_columns(additional_table_columns, filters)

	company_currency = frappe.get_cached_value("Company", filters.get("company"), "default_currency")

	item_list = get_items(filters, additional_query_columns)
	itemised_tax, tax_columns = {}, []
	if item_list:
		itemised_tax, tax_columns = get_tax_accounts(item_list, columns, company_currency)

	# Tax columns that are "other charges" (freight, rounding, …) rather than
	# real taxes. Collected while the rows are built and handed to
	# split_rows_by_serial so it can rebuild Total Tax / Total Other Charges
	# after dividing a line across its serials.
	other_charge_fields = set()

	mode_of_payments = get_mode_of_payments(set(d.parent for d in item_list))
	so_dn_map = get_delivery_notes_against_sales_order(item_list)

	data = []
	total_row_map = {}
	skip_total_row = 0
	prev_group_by_value = ""

	if filters.get("group_by"):
		grand_total = get_grand_total(filters, "Sales Invoice")

	customer_details = get_customer_details()
	item_details = get_item_details()

	for d in item_list:
		customer_record = customer_details.get(d.customer)
		item_record = item_details.get(d.item_code)

		delivery_note = None
		if d.delivery_note:
			delivery_note = d.delivery_note
		elif d.so_detail:
			delivery_note = ", ".join(so_dn_map.get(d.so_detail, []))

		if not delivery_note and d.update_stock:
			delivery_note = d.parent

		row = {
			# Sales Invoice Item row name — used to look up this exact line's COGS
			# from the Stock Ledger Entry (see get_purchase_rate).
			"si_item_name": d.name,
			"item_code": d.item_code,
			"item_name": item_record.item_name if item_record else d.item_name,
			"item_group": item_record.item_group if item_record else d.item_group,
			"description": d.description,
			"invoice": d.parent,
			"posting_date": d.posting_date,
			"customer": d.customer,
			"customer_name": customer_record.customer_name,
			"customer_group": customer_record.customer_group,
			"mrp":d.mrp,
			"sales_person":d.sales_person,
			"serial_no":d.serial_no
		}
		# Convert mrp to float safely
		try:
			mrp_value = float(d.mrp)
		except (TypeError, ValueError):
			mrp_value = None  # if not convertible (e.g. empty or invalid)

		# Now check safely
		if mrp_value is not None and mrp_value >= 0:
			row["mrp"] = mrp_value
		else:
			# Fetch from Item master if MRP < 0 or invalid
			item_mrp = frappe.db.get_value("Item", d.item_code, "mrp") or 0
			row["mrp"] = item_mrp


		if additional_query_columns:
			for col in additional_query_columns:
				row.update({col: d.get(col)})

		row.update(
			{
				"debit_to": d.debit_to,
				"mode_of_payment": ", ".join(mode_of_payments.get(d.parent, [])),
				"territory": d.territory,
				"project": d.project,
				"company": d.company,
				"sales_order": d.sales_order,
				"delivery_note": d.delivery_note,
				"income_account": d.unrealized_profit_loss_account
				if d.is_internal_customer == 1
				else d.income_account,
				"cost_center": d.cost_center,
				"stock_qty": d.stock_qty,
				"stock_uom": d.stock_uom,
			}
		)

		if d.stock_uom != d.uom and d.stock_qty:
			row.update({"rate": (d.base_net_rate * d.qty) / d.stock_qty, "amount": d.base_net_amount})
		else:
			row.update({"rate": d.base_net_rate, "amount": d.base_net_amount})

		total_tax = 0
		total_other_charges = 0
		for tax in tax_columns:
			item_tax = itemised_tax.get(d.name, {}).get(tax, {})
			row.update(
				{
					frappe.scrub(tax + " Rate"): item_tax.get("tax_rate", 0),
					frappe.scrub(tax + " Amount"): item_tax.get("tax_amount", 0),
				}
			)
			if item_tax.get("is_other_charges"):
				other_charge_fields.add(frappe.scrub(tax + " Amount"))
				total_other_charges += flt(item_tax.get("tax_amount"))
			else:
				total_tax += flt(item_tax.get("tax_amount"))

		row.update(
			{
				"total_tax": total_tax,
				"total_other_charges": total_other_charges,
				"total": d.base_net_amount + total_tax,
				"currency": company_currency,
			}
		)

		if filters.get("group_by"):
			row.update({"percent_gt": flt(row["total"] / grand_total) * 100})
			group_by_field, subtotal_display_field = get_group_by_and_display_fields(filters)
			data, prev_group_by_value = add_total_row(
				data,
				filters,
				prev_group_by_value,
				d,
				total_row_map,
				group_by_field,
				subtotal_display_field,
				grand_total,
				tax_columns,
			)
			add_sub_total_row(row, total_row_map, d.get(group_by_field, ""), tax_columns)

		data.append(row)

	if filters.get("group_by") and item_list:
		total_row = total_row_map.get(prev_group_by_value or d.get("item_name"))
		total_row["percent_gt"] = flt(total_row["total"] / grand_total * 100)
		data.append(total_row)
		data.append({})
		add_sub_total_row(total_row, total_row_map, "total_row", tax_columns)
		data.append(total_row_map.get("total_row"))
		skip_total_row = 1
	
	# Item-wise COGS + serial rate maps.
	purchase_maps = get_purchase_rate(data)
	# OPTION B — split multi-serial lines into one row per serial (serial-wise COGS).
	data = split_rows_by_serial(data, purchase_maps, tax_columns, other_charge_fields)
	get_customer_type(data)
	# data = merge_duplicate_items(data)

	customer_type_filter = filters.get("customer_type")
	if customer_type_filter:
		data = [d for d in data if d.get("customer_type") == customer_type_filter]

	return columns, data, None, None, None, skip_total_row

def get_purchase_rate(data):
	if not data:
		return data
	
	# ============================================================
	# COLLECT UNIQUE ITEM CODES & CLEANED SERIAL NOS
	# ============================================================
	item_codes = list({d.get("item_code") for d in data if d.get("item_code")})

	serial_nos = []
	for d in data:
		sn = d.get("serial_no")
		if sn:
			# Handle \n , comma, mixed
			parts = [x.strip() for x in sn.replace("\n", ",").split(",") if x.strip()]
			serial_nos.extend(parts)

	serial_nos = list(set(serial_nos))

	if not item_codes:
		return data

	serial_rate_map = {}
	serial_mrp_map = {}

	# ============================================================
	# FETCH RAW SERIAL DATA IN BULK (NO FIND_IN_SET)
	# ============================================================

	# ---------- 1) STOCK ENTRY DETAIL ----------
	sed_rows = frappe.db.sql("""
		SELECT
			item_code,
			serial_no,
			basic_rate,
			custom_mrp
		FROM `tabStock Entry Detail`
		WHERE item_code IN %(items)s
	""", {"items": item_codes}, as_dict=True)

	# Pre-process serial_no lists
	for row in sed_rows:
		serial_list = []
		if row.serial_no:
			serial_list = [x.strip() for x in row.serial_no.replace("\n", ",").split(",") if x.strip()]

		for sn in serial_list:
			key = (row.item_code, sn)
			if key not in serial_rate_map:
				serial_rate_map[key] = row.basic_rate or row.custom_mrp or 0
			if key not in serial_mrp_map and row.custom_mrp:
				serial_mrp_map[key] = row.custom_mrp

	# ---------- 2) PURCHASE INVOICE ITEM ----------
	pii_rows = frappe.db.sql("""
		SELECT
			item_code,
			serial_no,
			net_rate,
			mrp
		FROM `tabPurchase Invoice Item`
		WHERE item_code IN %(items)s
	""", {"items": item_codes}, as_dict=True)

	for row in pii_rows:
		serial_list = []
		if row.serial_no:
			serial_list = [x.strip() for x in row.serial_no.replace("\n", ",").split(",") if x.strip()]

		for sn in serial_list:
			key = (row.item_code, sn)
			if key not in serial_rate_map:
				serial_rate_map[key] = row.net_rate or row.mrp or 0
			if key not in serial_mrp_map and row.mrp:
				serial_mrp_map[key] = row.mrp

	# ---------- 3) ITEM MASTER FALLBACK ----------
	item_mrp_cache = {
		ic: frappe.db.get_value("Item", ic, "mrp") or 0
		for ic in item_codes
	}

	# ============================================================
	# NON-SERIAL ITEMS: SLE LOOKUP
	# ============================================================
	invoice_item_pairs = [
		(d.get("invoice"), d.get("item_code"))
		for d in data if d.get("invoice") and d.get("item_code")
	]
	invoices = list({inv for inv, _ in invoice_item_pairs})

	sle_rate_map = {}
	# COGS (Cost of Goods Sold) amount, GST excluded, keyed by the Sales Invoice
	# Item row (`voucher_detail_no`) — NOT by (invoice, item_code).
	#
	# When the same item is sold on two separate invoice lines (one per serial),
	# an (invoice, item_code) key hands the whole invoice's COGS to BOTH lines
	# and doubles the reported cost. Keying on the line keeps each line's own
	# COGS with that line.
	#
	# `stock_value_difference` is the value of stock that moved (valuation_rate *
	# qty): negative on a sale (stock leaves), positive on a return (stock comes
	# back). We negate it so a sale reports positive COGS and a credit note /
	# return reports negative COGS — matching the negative Qty and Amount already
	# shown on those rows.
	# Stock valuation never includes GST, so this is already tax-free.
	sle_cogs_map = {}

	if invoices:
		sle_data = frappe.db.sql("""
			SELECT
				item_code,
				voucher_no,
				voucher_detail_no,
				CASE
					WHEN valuation_rate > 0 THEN valuation_rate
					WHEN incoming_rate > 0 THEN incoming_rate
					ELSE 0
				END AS rate,
				stock_value_difference
			FROM `tabStock Ledger Entry`
			WHERE voucher_type = 'Sales Invoice'
				AND voucher_no IN %(invoices)s
				AND item_code IN %(items)s
			ORDER BY posting_date DESC, posting_time DESC
		""", {"invoices": invoices, "items": item_codes}, as_dict=True)

		for row in sle_data:
			key = (row.voucher_no, row.item_code)
			if key not in sle_rate_map:
				sle_rate_map[key] = row.rate
			# Sum COGS per invoice LINE — a single line can still produce several
			# ledger entries (multiple warehouses / batches), so they add up.
			if row.voucher_detail_no:
				sle_cogs_map[row.voucher_detail_no] = (
					sle_cogs_map.get(row.voucher_detail_no, 0)
					- flt(row.stock_value_difference)
				)

	# ============================================================
	# ASSIGN BACK VALUES
	# ============================================================
	for d in data:
		item_code = d.get("item_code")
		if not item_code:
			continue

		invoice = d.get("invoice")
		serial_no = d.get("serial_no")

		# Always clean serial
		sn = None
		if serial_no:
			sn = serial_no.replace("\n", ",").split(",")[0].strip()

		# ---------------- PURCHASE RATE (COGS, GST excluded) ----------------
		# Cost of Goods Sold for THIS invoice line, taken from the Stock Ledger
		# Entry (valuation_rate * qty). Stock valuation never includes GST, so
		# this amount is already tax-free.
		#
		# Looked up by the invoice line (si_item_name), so two lines of the same
		# item on one invoice each get their own cost instead of both getting the
		# invoice total.
		#
		# `is not None` (not a truthiness check) so a genuine zero-cost line is
		# reported as 0 rather than falling through to the MRP fallback.
		# Fallback: old per-unit rate logic, then Item master MRP.
		cogs = sle_cogs_map.get(d.get("si_item_name"))
		if cogs is not None:
			# Already carries the right sign: positive on a sale, negative on a
			# return (see how sle_cogs_map is built).
			d["purchase_rate"] = cogs
		else:
			# Fallback rates are always stored positive, so mirror the sign of the
			# sold qty — a return line (negative qty) must report negative COGS.
			if sn:
				fallback = serial_rate_map.get((item_code, sn), item_mrp_cache.get(item_code))
			else:
				fallback = sle_rate_map.get((invoice, item_code), item_mrp_cache.get(item_code))

			if flt(d.get("stock_qty")) < 0:
				fallback = -abs(flt(fallback))

			d["purchase_rate"] = fallback

		# ---------------- MRP LOGIC ----------------
		if sn:
			d["mrp"] = serial_mrp_map.get((item_code, sn), item_mrp_cache.get(item_code))
		else:
			d["mrp"] = item_mrp_cache.get(item_code)

	# Return the maps so rows can later be split serial-wise (Option B).
	return {
		"serial_rate_map": serial_rate_map,
		"serial_mrp_map": serial_mrp_map,
		"item_mrp_cache": item_mrp_cache,
	}


def split_rows_by_serial(data, maps, tax_columns=None, other_charge_fields=None):
	"""
	OPTION B — Serial-wise rows.

	If a sold line has more than one serial number, break it into one row per
	serial. Each serial row gets:
		- serial_no  -> that single serial
		- qty/stock_qty -> 1
		- purchase_rate (COGS) -> that serial's own buy rate (serial_rate_map),
		  GST excluded. Falls back to a per-serial share of the line COGS, then
		  Item master MRP.
		- rate -> unchanged, it is already a per-unit figure.
		- amount and every tax amount -> the line values split equally across
		  the serials, because they are whole-line figures.
		- total_tax / total_other_charges / total / percent_gt -> rebuilt from
		  this row's own split values, never copied from the line.

	Splitting the amount but not the taxes was the old bug: a qty-3 line showed
	one third of the amount on each row alongside the FULL line tax and total,
	so tax and total came out 3x too high (9x in the column total).

	Rows with 0 or 1 serial are kept as-is. Total rows and sub-total rows
	(dicts without item_code / bold markers) are passed through untouched.
	"""
	if not data:
		return data

	serial_rate_map = maps.get("serial_rate_map", {})
	serial_mrp_map = maps.get("serial_mrp_map", {})
	item_mrp_cache = maps.get("item_mrp_cache", {})

	# Fieldnames of the per-tax "Amount" columns, and which of them are other
	# charges rather than tax — mirrors how the main loop builds the row.
	tax_amount_fields = [frappe.scrub(tax + " Amount") for tax in (tax_columns or [])]
	other_charge_fields = other_charge_fields or set()

	new_data = []

	for d in data:
		# Skip total / sub-total / blank rows — leave them exactly as they are.
		if not isinstance(d, dict) or not d.get("item_code") or d.get("bold"):
			new_data.append(d)
			continue

		item_code = d.get("item_code")
		raw_serial = d.get("serial_no")

		serials = []
		if raw_serial:
			serials = [x.strip() for x in raw_serial.replace("\n", ",").split(",") if x.strip()]

		# 0 or 1 serial -> nothing to split, keep the row as-is.
		if len(serials) <= 1:
			new_data.append(d)
			continue

		count = len(serials)
		# Line-level values to split equally across the serials.
		line_amount = flt(d.get("amount"))
		line_rate = flt(d.get("rate"))
		line_qty = flt(d.get("stock_qty"))
		line_cogs = flt(d.get("purchase_rate"))  # total line COGS from item-wise step
		cogs_share = line_cogs / count if count else 0

		for sn in serials:
			row = dict(d)  # copy all other columns (customer, invoice, etc.)
			row["serial_no"] = sn
			row["stock_qty"] = line_qty / count if count else line_qty
			row["amount"] = line_amount / count if count else line_amount
			row["rate"] = line_rate  # per-unit rate stays the same

			# Serial's own COGS (GST excluded): exact buy rate for this serial,
			# else an equal share of the line COGS, else Item master MRP.
			# `is not None` rather than `or`, so a genuine zero rate is kept
			# instead of silently falling through to the next fallback.
			serial_cogs = serial_rate_map.get((item_code, sn))
			if serial_cogs is not None:
				# Stored positive; mirror the line's sign so a return stays negative.
				serial_cogs = flt(serial_cogs)
				if line_cogs < 0:
					serial_cogs = -abs(serial_cogs)
			elif cogs_share:
				serial_cogs = cogs_share
			else:
				serial_cogs = flt(item_mrp_cache.get(item_code, 0))
				if line_cogs < 0:
					serial_cogs = -abs(serial_cogs)

			row["purchase_rate"] = serial_cogs
			# Serial's own MRP where available.
			row["mrp"] = serial_mrp_map.get((item_code, sn), d.get("mrp"))

			# Taxes are charged on the whole line, so each serial carries its own
			# share — same treatment as `amount` above. Total Tax and Total Other
			# Charges are then re-summed from those shares so the row stays
			# internally consistent and each column still adds up to the invoice.
			row_total_tax = 0.0
			row_other_charges = 0.0
			for field in tax_amount_fields:
				share = flt(d.get(field)) / count
				row[field] = share
				if field in other_charge_fields:
					row_other_charges += share
				else:
					row_total_tax += share

			row["total_tax"] = row_total_tax
			row["total_other_charges"] = row_other_charges
			# Same formula the main loop uses: net amount + tax, other charges excluded.
			row["total"] = flt(row["amount"]) + row_total_tax
			if "percent_gt" in d:
				row["percent_gt"] = flt(d.get("percent_gt")) / count

			new_data.append(row)

	return new_data


def get_customer_type(data):
	if not data:
		return data

	customers = list({d['customer'] for d in data if d.get('customer')})
	if not customers:
		return data

	# Get invoice counts for all customers at once
	invoice_counts = frappe.db.get_all(
		"Sales Invoice",
		filters={"customer": ["in", customers], "docstatus": 1},
		fields=["customer", {"COUNT": "name", "as": "invoice_count"}],
		group_by="customer"
	)

	# Convert list of dicts into {customer: count}
	invoice_count_map = {d["customer"]: d["invoice_count"] for d in invoice_counts}

	# Add customer_type to each record
	for d in data:
		customer = d.get("customer")
		if not customer:
			continue
		count = invoice_count_map.get(customer, 0)
		d["customer_type"] = "Repeated" if count > 1 else "New"

	return data

def merge_duplicate_items(data):
	if not data:
		return data

	merged = {}
	result = []

	for row in data:
		# Define what "duplicate row" means
		key = (
			row.get("invoice"),
			row.get("item_code"),
			row.get("so_detail"),
			row.get("delivery_note")
		)

		if key not in merged:
			merged[key] = row
			merged[key]["_serials"] = []
			result.append(merged[key])

		serial_no = row.get("serial_no")
		if serial_no:
			serials = [s.strip() for s in serial_no.replace("\n", ",").split(",") if s.strip()]
			for s in serials:
				if s not in merged[key]["_serials"]:
					merged[key]["_serials"].append(s)

	# Finalize serial_no field
	for row in result:
		if row.get("_serials"):
			row["serial_no"] = ", ".join(row["_serials"])
		else:
			row["serial_no"] = ""
		row.pop("_serials", None)

	return result



def get_columns(additional_table_columns, filters):
	columns = []

	if filters.get("group_by") != ("Item"):
		columns.extend(
			[
				{
					"label": _("Item Code"),
					"fieldname": "item_code",
					"fieldtype": "Link",
					"options": "Item",
					"width": 120,
				},
				{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 120},
			]
		)

	if filters.get("group_by") not in ("Item", "Item Group"):
		columns.extend(
			[
				{
					"label": _("Item Group"),
					"fieldname": "item_group",
					"fieldtype": "Link",
					"options": "Item Group",
					"width": 120,
				}
			]
		)

	columns.extend(
		[
			{"label": _("Description"), "fieldname": "description", "fieldtype": "Data", "width": 150},
			{
				"label": _("Invoice"),
				"fieldname": "invoice",
				"fieldtype": "Link",
				"options": "Sales Invoice",
				"width": 120,
			},
			{"label": _("Posting Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 120},
		]
	)

	if filters.get("group_by") != "Customer":
		columns.extend(
			[
				{
					"label": _("Customer Group"),
					"fieldname": "customer_group",
					"fieldtype": "Link",
					"options": "Customer Group",
					"width": 120,
				}
			]
		)

	if filters.get("group_by") not in ("Customer", "Customer Group"):
		columns.extend(
			[
				{
					"label": _("Customer"),
					"fieldname": "customer",
					"fieldtype": "Link",
					"options": "Customer",
					"width": 120,
				},
				{"label": _("Customer Name"), "fieldname": "customer_name", "fieldtype": "Data", "width": 120},
			]
		)

	if additional_table_columns:
		columns += additional_table_columns

	columns += [
		{
			"label": _("Receivable Account"),
			"fieldname": "debit_to",
			"fieldtype": "Link",
			"options": "Account",
			"width": 80,
		},
		{
			"label": _("Mode Of Payment"),
			"fieldname": "mode_of_payment",
			"fieldtype": "Data",
			"width": 120,
		},
	]

	if filters.get("group_by") != "Territory":
		columns.extend(
			[
				{
					"label": _("Territory"),
					"fieldname": "territory",
					"fieldtype": "Link",
					"options": "Territory",
					"width": 80,
				}
			]
		)

	columns += [
		{
			"label": _("Project"),
			"fieldname": "project",
			"fieldtype": "Link",
			"options": "Project",
			"width": 80,
		},
		{
			"label": _("Company"),
			"fieldname": "company",
			"fieldtype": "Link",
			"options": "Company",
			"width": 80,
		},
		{
			"label": _("Sales Order"),
			"fieldname": "sales_order",
			"fieldtype": "Link",
			"options": "Sales Order",
			"width": 100,
		},
		{
			"label": _("Delivery Note"),
			"fieldname": "delivery_note",
			"fieldtype": "Link",
			"options": "Delivery Note",
			"width": 100,
		},
		{
			"label": _("Income Account"),
			"fieldname": "income_account",
			"fieldtype": "Link",
			"options": "Account",
			"width": 100,
		},
		{
			"label": _("Cost Center"),
			"fieldname": "cost_center",
			"fieldtype": "Link",
			"options": "Cost Center",
			"width": 100,
		},
		{"label": _("Stock Qty"), "fieldname": "stock_qty", "fieldtype": "Float", "width": 100},
		{
			"label": _("Stock UOM"),
			"fieldname": "stock_uom",
			"fieldtype": "Link",
			"options": "UOM",
			"width": 100,
		},
		{
			"label": _("Customer Type"),
			"fieldname": "customer_type",
			"fieldtype": "Data",
			"width": 100,
		},
		{
			"label": _("Purchase Rate"),
			"fieldname": "purchase_rate",
			"fieldtype": "Float",
			"options": "currency",
			"width": 100,
		},
		{
			"label": _("Rate"),
			"fieldname": "rate",
			"fieldtype": "Float",
			"options": "currency",
			"width": 100,
		},
		{
			"label": _("Amount"),
			"fieldname": "amount",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 100,
		},
		{
			"fieldname": "mrp",
			"label": _("MRP"),
			"fieldtype": "Currency",
			"width": 80,
		},
		{
			"fieldname": "sales_person",
			"label": _("Sales Person"),
			"fieldtype": "Data",
			"width": 80,
		},
		{
			"fieldname": "serial_no",
			"label": _("Serial No"),
			"fieldtype": "Data",
			"width": 80,
		},
	]

	if filters.get("group_by"):
		columns.append(
			{"label": _("% Of Grand Total"), "fieldname": "percent_gt", "fieldtype": "Float", "width": 80}
		)

	return columns


def get_conditions(filters):
	conditions = ""

	for opts in (
		("company", " and company=%(company)s"),
		("customer", " and `tabSales Invoice`.customer = %(customer)s"),
		("item_code", " and `tabSales Invoice Item`.item_code = %(item_code)s"),
		("from_date", " and `tabSales Invoice`.posting_date>=%(from_date)s"),
		("to_date", " and `tabSales Invoice`.posting_date<=%(to_date)s"),
	):
		if filters.get(opts[0]):
			conditions += opts[1]

	if filters.get("mode_of_payment"):
		conditions += """ and exists(select name from `tabSales Invoice Payment`
			where parent=`tabSales Invoice`.name
				and ifnull(`tabSales Invoice Payment`.mode_of_payment, '') = %(mode_of_payment)s)"""

	if filters.get("warehouse"):
		conditions += """and ifnull(`tabSales Invoice Item`.warehouse, '') = %(warehouse)s"""

	if filters.get("brand"):
		conditions += """and ifnull(`tabSales Invoice Item`.brand, '') = %(brand)s"""

	if filters.get("item_group"):
		conditions += """and ifnull(`tabSales Invoice Item`.item_group, '') = %(item_group)s"""

	if not filters.get("group_by"):
		conditions += (
			"ORDER BY `tabSales Invoice`.posting_date desc, `tabSales Invoice Item`.item_group desc"
		)
	else:
		conditions += get_group_by_conditions(filters, "Sales Invoice")

	return conditions


def get_group_by_conditions(filters, doctype):
	if filters.get("group_by") == "Invoice":
		return "ORDER BY `tab{0} Item`.parent desc".format(doctype)
	elif filters.get("group_by") == "Item":
		return "ORDER BY `tab{0} Item`.`item_code`".format(doctype)
	elif filters.get("group_by") == "Item Group":
		return "ORDER BY `tab{0} Item`.{1}".format(doctype, frappe.scrub(filters.get("group_by")))
	elif filters.get("group_by") in ("Customer", "Customer Group", "Territory", "Supplier"):
		return "ORDER BY `tab{0}`.{1}".format(doctype, frappe.scrub(filters.get("group_by")))


def get_items(filters, additional_query_columns):
	conditions = get_conditions(filters)

	if additional_query_columns:
		additional_query_columns = ", " + ", ".join(additional_query_columns)
	else:
		additional_query_columns = ""

	return frappe.db.sql(
		"""
		select
			`tabSales Invoice Item`.name,
			`tabSales Invoice Item`.parent,
			`tabSales Invoice`.posting_date,
			`tabSales Invoice`.debit_to,
			`tabSales Invoice`.unrealized_profit_loss_account,
			`tabSales Invoice`.is_internal_customer,
			`tabSales Invoice`.project,
			`tabSales Invoice`.customer,
			`tabSales Invoice`.remarks,
			`tabSales Invoice`.territory,
			`tabSales Invoice`.company,
			`tabSales Invoice`.base_net_total,
			`tabSales Invoice Item`.item_code,
			`tabSales Invoice Item`.description,
			`tabSales Invoice Item`.`item_name`,
			`tabSales Invoice Item`.`item_group`,
			`tabSales Invoice Item`.sales_order,
			`tabSales Invoice Item`.delivery_note,
			`tabSales Invoice Item`.income_account,
			`tabSales Invoice Item`.cost_center,
			`tabSales Invoice Item`.stock_qty,
			`tabSales Invoice Item`.stock_uom,
			`tabSales Invoice Item`.base_net_rate,
			`tabSales Invoice Item`.base_net_amount,
			`tabSales Invoice`.customer_name,
			`tabSales Invoice`.customer_group,
			`tabSales Invoice Item`.so_detail,
			`tabSales Invoice`.update_stock,
			`tabSales Invoice Item`.uom,
			`tabSales Invoice Item`.qty,
			`tabSales Invoice Item`.mrp,
			`tabSales Invoice Item`.sales_person,

			-- ✅ FIXED serial_no
			COALESCE(NULLIF(`tabSales Invoice Item`.serial_no, ''), sbe.serial_no) AS serial_no

			{0}

		from `tabSales Invoice`
		join `tabSales Invoice Item`
			on `tabSales Invoice`.name = `tabSales Invoice Item`.parent

		-- ✅ Aggregate serials first
		left join (
			select 
				parent,
				GROUP_CONCAT(serial_no SEPARATOR ',') as serial_no
			from `tabSerial and Batch Entry`
			group by parent
		) sbe on sbe.parent = `tabSales Invoice Item`.serial_and_batch_bundle

		where `tabSales Invoice`.docstatus = 1 {1}
		""".format(
			additional_query_columns or "", conditions
		),
		filters,
		as_dict=1,
	)




def get_delivery_notes_against_sales_order(item_list):
	so_dn_map = frappe._dict()
	so_item_rows = list(set([d.so_detail for d in item_list]))

	if so_item_rows:
		delivery_notes = frappe.db.sql(
			"""
			select parent, so_detail
			from `tabDelivery Note Item`
			where docstatus=1 and so_detail in (%s)
			group by so_detail, parent
		"""
			% (", ".join(["%s"] * len(so_item_rows))),
			tuple(so_item_rows),
			as_dict=1,
		)

		for dn in delivery_notes:
			so_dn_map.setdefault(dn.so_detail, []).append(dn.parent)

	return so_dn_map


def get_grand_total(filters, doctype):

	return frappe.db.sql(
		""" SELECT
		SUM(`tab{0}`.base_grand_total)
		FROM `tab{0}`
		WHERE `tab{0}`.docstatus = 1
		and posting_date between %s and %s
	""".format(
			doctype
		),
		(filters.get("from_date"), filters.get("to_date")),
	)[0][
		0
	]  # nosec


def get_tax_accounts(
	item_list,
	columns,
	company_currency,
	doctype="Sales Invoice",
	tax_doctype="Sales Taxes and Charges",
):
	import json

	item_row_map = {}
	tax_columns = []
	invoice_item_row = {}
	itemised_tax = {}
	add_deduct_tax = "charge_type"

	tax_amount_precision = (
		get_field_precision(
			frappe.get_meta(tax_doctype).get_field("tax_amount"), currency=company_currency
		)
		or 2
	)

	for d in item_list:
		invoice_item_row.setdefault(d.parent, []).append(d)
		item_row_map.setdefault(d.parent, {}).setdefault(d.item_code or d.item_name, []).append(d)

	conditions = ""
	if doctype == "Purchase Invoice":
		conditions = " and category in ('Total', 'Valuation and Total') and base_tax_amount_after_discount_amount != 0"
		add_deduct_tax = "add_deduct_tax"

	tax_details = frappe.db.sql(
		"""
		select
			name, parent, description, item_wise_tax_detail, account_head,
			charge_type, {add_deduct_tax}, base_tax_amount_after_discount_amount
		from `tab%s`
		where
			parenttype = %s and docstatus = 1
			and (description is not null and description != '')
			and parent in (%s)
			%s
		order by description
	""".format(
			add_deduct_tax=add_deduct_tax
		)
		% (tax_doctype, "%s", ", ".join(["%s"] * len(invoice_item_row)), conditions),
		tuple([doctype] + list(invoice_item_row)),
	)

	account_doctype = frappe.qb.DocType("Account")

	query = (
		frappe.qb.from_(account_doctype)
		.select(account_doctype.name)
		.where((account_doctype.account_type == "Tax"))
	)

	tax_accounts = query.run()

	for (
		name,
		parent,
		description,
		item_wise_tax_detail,
		account_head,
		charge_type,
		add_deduct_tax,
		tax_amount,
	) in tax_details:
		description = handle_html(description)
		if description not in tax_columns and tax_amount:
			# as description is text editor earlier and markup can break the column convention in reports
			tax_columns.append(description)

		if item_wise_tax_detail:
			try:
				item_wise_tax_detail = json.loads(item_wise_tax_detail)

				for item_code, tax_data in item_wise_tax_detail.items():
					itemised_tax.setdefault(item_code, frappe._dict())

					if isinstance(tax_data, list):
						tax_rate, tax_amount = tax_data
					else:
						tax_rate = tax_data
						tax_amount = 0

					if charge_type == "Actual" and not tax_rate:
						tax_rate = "NA"

					item_net_amount = sum(
						[flt(d.base_net_amount) for d in item_row_map.get(parent, {}).get(item_code, [])]
					)

					for d in item_row_map.get(parent, {}).get(item_code, []):
						item_tax_amount = (
							flt((tax_amount * d.base_net_amount) / item_net_amount) if item_net_amount else 0
						)
						if item_tax_amount:
							tax_value = flt(item_tax_amount, tax_amount_precision)
							tax_value = (
								tax_value * -1
								if (doctype == "Purchase Invoice" and add_deduct_tax == "Deduct")
								else tax_value
							)

							itemised_tax.setdefault(d.name, {})[description] = frappe._dict(
								{
									"tax_rate": tax_rate,
									"tax_amount": tax_value,
									"is_other_charges": 0 if tuple([account_head]) in tax_accounts else 1,
								}
							)

			except ValueError:
				continue
		elif charge_type == "Actual" and tax_amount:
			for d in invoice_item_row.get(parent, []):
				itemised_tax.setdefault(d.name, {})[description] = frappe._dict(
					{
						"tax_rate": "NA",
						"tax_amount": flt((tax_amount * d.base_net_amount) / d.base_net_total, tax_amount_precision),
					}
				)

	tax_columns.sort()
	for desc in tax_columns:
		columns.append(
			{
				"label": _(desc + " Rate"),
				"fieldname": frappe.scrub(desc + " Rate"),
				"fieldtype": "Float",
				"width": 100,
			}
		)

		columns.append(
			{
				"label": _(desc + " Amount"),
				"fieldname": frappe.scrub(desc + " Amount"),
				"fieldtype": "Currency",
				"options": "currency",
				"width": 100,
			}
		)

	columns += [
		{
			"label": _("Total Tax"),
			"fieldname": "total_tax",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 100,
		},
		{
			"label": _("Total Other Charges"),
			"fieldname": "total_other_charges",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 100,
		},
		{
			"label": _("Total"),
			"fieldname": "total",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 100,
		},
		{
			"fieldname": "currency",
			"label": _("Currency"),
			"fieldtype": "Currency",
			"width": 80,
			"hidden": 1,
		},
	]

	return itemised_tax, tax_columns


def add_total_row(
	data,
	filters,
	prev_group_by_value,
	item,
	total_row_map,
	group_by_field,
	subtotal_display_field,
	grand_total,
	tax_columns,
):
	if prev_group_by_value != item.get(group_by_field, ""):
		if prev_group_by_value:
			total_row = total_row_map.get(prev_group_by_value)
			data.append(total_row)
			data.append({})
			add_sub_total_row(total_row, total_row_map, "total_row", tax_columns)

		prev_group_by_value = item.get(group_by_field, "")

		total_row_map.setdefault(
			item.get(group_by_field, ""),
			{
				subtotal_display_field: get_display_value(filters, group_by_field, item),
				"stock_qty": 0.0,
				"amount": 0.0,
				"bold": 1,
				"total_tax": 0.0,
				"total": 0.0,
				"percent_gt": 0.0,
			},
		)

		total_row_map.setdefault(
			"total_row",
			{
				subtotal_display_field: "Total",
				"stock_qty": 0.0,
				"amount": 0.0,
				"bold": 1,
				"total_tax": 0.0,
				"total": 0.0,
				"percent_gt": 0.0,
			},
		)

	return data, prev_group_by_value


def get_display_value(filters, group_by_field, item):
	if filters.get("group_by") == "Item":
		if item.get("item_code") != item.get("item_name"):
			value = (
				cstr(item.get("item_code"))
				+ "<br><br>"
				+ "<span style='font-weight: normal'>"
				+ cstr(item.get("item_name"))
				+ "</span>"
			)
		else:
			value = item.get("item_code", "")
	elif filters.get("group_by") in ("Customer", "Supplier"):
		party = frappe.scrub(filters.get("group_by"))
		if item.get(party) != item.get(party + "_name"):
			value = (
				item.get(party)
				+ "<br><br>"
				+ "<span style='font-weight: normal'>"
				+ item.get(party + "_name")
				+ "</span>"
			)
		else:
			value = item.get(party)
	else:
		value = item.get(group_by_field)

	return value


def get_group_by_and_display_fields(filters):
	if filters.get("group_by") == "Item":
		group_by_field = "item_code"
		subtotal_display_field = "invoice"
	elif filters.get("group_by") == "Invoice":
		group_by_field = "parent"
		subtotal_display_field = "item_code"
	else:
		group_by_field = frappe.scrub(filters.get("group_by"))
		subtotal_display_field = "item_code"

	return group_by_field, subtotal_display_field


def add_sub_total_row(item, total_row_map, group_by_value, tax_columns):
	total_row = total_row_map.get(group_by_value)
	total_row["stock_qty"] += item["stock_qty"]
	total_row["amount"] += item["amount"]
	total_row["total_tax"] += item["total_tax"]
	total_row["total"] += item["total"]
	total_row["percent_gt"] += item["percent_gt"]

	for tax in tax_columns:
		total_row.setdefault(frappe.scrub(tax + " Amount"), 0.0)
		total_row[frappe.scrub(tax + " Amount")] += flt(item[frappe.scrub(tax + " Amount")])
