import frappe


def get_serial_entries(serials, as_on_date):
	"""Return {serial_no: [entry, ...]} oldest first, for every Purchase Invoice,
	Debit Note and Material Receipt (Consignment / Own Purchase) the serial sits on.

	serials: Serial No rows with name and item_code. Vouchers after as_on_date are
	left out. Entries are ordered by the voucher's own posting date and time, so a
	backdated document sits where it happened; creation breaks ties.

	A serial sits on a voucher row through the plain serial_no field (older rows,
	and Purchase Invoices that do not update stock) or through a bundle.
	"""

	# Upper case: the serial_no text field is free text, matched case-insensitively
	serials_by_key = {serial.name.upper(): serial for serial in serials}
	bundle_serials = _get_bundle_serials([serial.name for serial in serials])
	entries = {}

	for row in _get_purchase_rows(as_on_date) + _get_receipt_rows(as_on_date):
		keys = {sn.strip().upper() for sn in (row.serial_no or "").split("\n") if sn.strip()}
		keys.update(sn.upper() for sn in bundle_serials.get(row.bundle, []))

		for key in keys:
			serial = serials_by_key.get(key)
			if serial and serial.item_code == row.item_code:
				entries.setdefault(serial.name, []).append(row)

	for serial_entries in entries.values():
		serial_entries.sort(key=lambda entry: (entry.posting_datetime, entry.creation))

	return entries


def _get_bundle_serials(serial_names):
	bundle_serials = {}
	for row in frappe.db.sql("""
		SELECT parent, serial_no
		FROM `tabSerial and Batch Entry`
		WHERE serial_no IN %(serial_names)s
	""", {"serial_names": serial_names}, as_dict=True):
		bundle_serials.setdefault(row.parent, []).append(row.serial_no)

	return bundle_serials


def _get_purchase_rows(as_on_date):
	return frappe.db.sql("""
		SELECT
			IF(pi.is_return = 1, 'Return', 'Purchase') AS entry_type,
			IF(pi.is_return = 1, 0, pi.update_stock) AS is_inward,
			TIMESTAMP(pi.posting_date, pi.posting_time) AS posting_datetime,
			pi.creation AS creation,
			pii.item_code AS item_code,
			pii.serial_no AS serial_no,
			pii.serial_and_batch_bundle AS bundle,
			pii.net_rate AS rate,
			pii.mrp AS mrp
		FROM `tabPurchase Invoice Item` pii
		INNER JOIN `tabPurchase Invoice` pi ON pi.name = pii.parent
		WHERE pi.docstatus = 1
		AND pi.posting_date <= %(as_on_date)s
		AND (IFNULL(pii.serial_no, '') != '' OR IFNULL(pii.serial_and_batch_bundle, '') != '')
	""", {"as_on_date": as_on_date}, as_dict=True)


def _get_receipt_rows(as_on_date):
	return frappe.db.sql("""
		SELECT
			IF(se.type_of_stocks = 'Consignment', 'Consignment', 'Own Purchase') AS entry_type,
			1 AS is_inward,
			TIMESTAMP(se.posting_date, se.posting_time) AS posting_datetime,
			se.creation AS creation,
			sed.item_code AS item_code,
			sed.serial_no AS serial_no,
			sed.serial_and_batch_bundle AS bundle,
			sed.basic_rate AS rate,
			sed.custom_mrp AS mrp
		FROM `tabStock Entry Detail` sed
		INNER JOIN `tabStock Entry` se ON se.name = sed.parent
		WHERE se.docstatus = 1
		AND se.stock_entry_type = 'Material Receipt'
		AND se.type_of_stocks IN ('Consignment', 'Own Purchase goods')
		AND se.posting_date <= %(as_on_date)s
		AND (IFNULL(sed.serial_no, '') != '' OR IFNULL(sed.serial_and_batch_bundle, '') != '')
	""", {"as_on_date": as_on_date}, as_dict=True)
