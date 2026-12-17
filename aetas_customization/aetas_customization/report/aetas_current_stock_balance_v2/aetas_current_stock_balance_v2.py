# Copyright (c) 2026, Akhilam Inc and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import getdate, today

from .serial_vouchers import get_serial_entries
from .stock_on_hand import StockOnHand


def execute(filters=None):
	return get_columns(), get_data(filters or {})


def get_data(filters):
	"""One row per serial in stock on To Date (today when empty).

	From Date keeps only serials that came into stock on or after it. A serial that
	was sold or returned by To Date is never listed.
	"""

	to_date = getdate(filters.get("to_date") or today())
	from_date = getdate(filters.get("from_date")) if filters.get("from_date") else None

	if from_date and from_date > to_date:
		frappe.throw("From Date cannot be greater than To Date")

	stock = StockOnHand(to_date, filters.get("serial_no")).get()
	if not stock:
		return []

	serials = frappe.get_all(
		"Serial No",
		filters={"name": ["in", list(stock)]},
		fields=["name", "item_code", "item_name", "company", "purchase_rate", "purchase_document_no", "creation"],
	)
	entries_map = get_serial_entries(serials, to_date)
	items = _get_items({serial.item_code for serial in serials})

	rows = []
	for serial in serials:
		on_hand = stock[serial.name.upper()]
		posting_date = on_hand.since or getdate(serial.creation)

		if from_date and posting_date < from_date:
			continue

		rows.append(_build_row(serial, on_hand, posting_date, to_date, entries_map.get(serial.name, []), items.get(serial.item_code, {})))

	rows.sort(key=lambda row: row["posting_date"], reverse=True)
	return rows


def _get_items(item_codes):
	items = frappe.get_all(
		"Item",
		filters={"item_code": ["in", list(item_codes)]},
		fields=["name", "item_group", "stock_uom", "mrp", "brand"],
	)
	return {item.name: item for item in items}


def _build_row(serial, on_hand, posting_date, to_date, entries, item):
	# Status, value and MRP follow the latest voucher by posting date: a Purchase
	# Invoice makes the serial Paid, but a Debit Note followed by a fresh
	# Consignment receipt hands it back to the supplier's stock.
	latest_entry = entries[-1] if entries else None
	latest_inward = next((entry for entry in reversed(entries) if entry.is_inward), None)
	latest_purchase = next((entry for entry in reversed(entries) if entry.entry_type == "Purchase"), None)

	status = get_status(item.get("brand"), latest_entry)
	rate, mrp = get_rate_and_mrp(serial, status, item, latest_inward, latest_purchase)

	return {
		"posting_date": posting_date,
		"status": status,
		"name": serial.name,
		"item_code": serial.item_code,
		"item_name": serial.item_name,
		"brand": item.get("brand") or "",
		"item_group": item.get("item_group", ""),
		"stock_uom": item.get("stock_uom", ""),
		"warehouse": on_hand.warehouse,
		"available_qty": 1,
		"purchase_rate": rate,
		"mrp": mrp,
		"stock_age": (to_date - posting_date).days,
		"company": serial.company,
	}


def get_status(brand, latest_entry):
	"""MontBlanc is always Paid. Otherwise the latest voucher decides: Purchase
	Invoice or Own Purchase receipt is Paid, Consignment receipt is Consignment,
	a Debit Note leaves no status.
	"""

	if (brand or "").lower() == "montblanc":
		return "Paid"

	if latest_entry and latest_entry.entry_type in ("Purchase", "Own Purchase"):
		return "Paid"

	if latest_entry and latest_entry.entry_type == "Consignment":
		return "Consignment"

	return ""


def get_rate_and_mrp(serial, status, item, latest_inward, latest_purchase):
	rate = mrp = 0

	# 1) The receipt that brought the serial into stock this time. After a return
	# and a fresh receipt, purchase_document_no still points at the first one.
	if latest_inward:
		rate, mrp = latest_inward.rate or 0, latest_inward.mrp or 0

	elif serial.purchase_document_no:
		receipt = frappe.db.get_value(
			"Stock Entry Detail",
			{
				"parent": serial.purchase_document_no,
				"item_code": serial.item_code,
				"serial_no": ["like", f"%{serial.name}%"],
			},
			["basic_rate", "custom_mrp"],
			as_dict=True,
		)
		if receipt:
			rate, mrp = receipt.basic_rate or 0, receipt.custom_mrp or 0

	# 2) Purchase Invoice, only while Paid: a returned invoice no longer prices it
	if not mrp and status == "Paid" and latest_purchase:
		rate, mrp = latest_purchase.rate or 0, latest_purchase.mrp or 0

	# 3) Item master MRP, then the Serial No's own rate
	return rate or serial.purchase_rate or 0, mrp or item.get("mrp") or 0


def get_columns():
	return [
		{"label": "Posting Date", "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
		{"label": "Status", "fieldname": "status", "fieldtype": "Data", "width": 100},
		{"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 100},
		{"label": "Item Name", "fieldname": "item_name", "fieldtype": "Data", "width": 100},
		{"label": "Brand", "fieldname": "brand", "fieldtype": "Link", "options": "Brand", "width": 100},
		{"label": "Item Group", "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 100},
		{"label": "Stock UOM", "fieldname": "stock_uom", "fieldtype": "Link", "options": "UOM", "width": 100},
		{"label": "Warehouse", "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 100},
		{"label": "Available Qty", "fieldname": "available_qty", "fieldtype": "Float", "width": 100},
		{"label": "Value", "fieldname": "purchase_rate", "fieldtype": "Currency", "width": 140},
		{"label": "MRP", "fieldname": "mrp", "fieldtype": "Currency", "width": 140},
		{"label": "Stock Age", "fieldname": "stock_age", "fieldtype": "Int", "width": 140},
		{"label": "Serial No", "fieldname": "name", "fieldtype": "Link", "options": "Serial No", "width": 180},
		{"label": "Company", "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 220},
	]
