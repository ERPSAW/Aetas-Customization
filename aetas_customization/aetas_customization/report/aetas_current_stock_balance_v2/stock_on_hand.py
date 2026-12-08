import frappe
from frappe.utils import getdate


class StockOnHand:
	"""Serials in stock on a date, replayed from the Stock Ledger.

	Same source as ERPNext's Stock Ledger report; the Serial No master only knows
	where a serial is today, so it cannot answer for a past date.

	A ledger row carries its serials in one of two ways: the legacy serial_no text
	field (posted before Serial and Batch Bundles) or the bundle. Each serial moves
	one unit, in the direction of actual_qty.

	Moves are netted per serial and posting datetime. A Material Transfer, or a
	cancelled and re-posted voucher, writes an outward and an inward row at the same
	instant; they net to zero, so the serial keeps its original stock date and
	takes the warehouse of the inward row.

	Serial keys are upper case: the legacy field is free text and MariaDB matched
	it case-insensitively.
	"""

	def __init__(self, as_on_date, serial_no=None):
		self.as_on_date = as_on_date
		self.serial_no = serial_no

	def get(self):
		"""Return {SERIAL: _dict(warehouse, since)} for serials with qty > 0 on the date.

		since is when the serial last entered stock from zero.
		"""
		return self.replay(self._bundle_moves() + self._legacy_moves())

	@staticmethod
	def replay(moves):
		"""moves: iterable of (serial, posting_datetime, actual_qty, warehouse)."""
		steps = {}
		for serial, moved_at, actual_qty, warehouse in moves:
			step = steps.setdefault(serial, {}).setdefault(moved_at, [0, None])
			step[0] += 1 if actual_qty > 0 else -1
			if actual_qty > 0:
				step[1] = warehouse

		stock = {}
		for serial, by_time in steps.items():
			qty, warehouse, since = 0, None, None
			for moved_at in sorted(by_time):
				net, inward_warehouse = by_time[moved_at]
				before, qty = qty, qty + net
				warehouse = inward_warehouse or warehouse
				if before <= 0 < qty:
					since = getdate(moved_at)
			if qty > 0:
				stock[serial] = frappe._dict(warehouse=warehouse, since=since)

		return stock

	def _bundle_moves(self):
		rows = frappe.db.sql("""
			SELECT
				sbe.serial_no AS serial_no,
				TIMESTAMP(sle.posting_date, sle.posting_time) AS moved_at,
				sle.actual_qty AS actual_qty,
				sle.warehouse AS warehouse
			FROM `tabStock Ledger Entry` sle
			INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sle.serial_and_batch_bundle
			WHERE sle.is_cancelled = 0
			AND sle.posting_date <= %(as_on_date)s
			AND IFNULL(sle.serial_and_batch_bundle, '') != ''
			AND sle.actual_qty != 0
			AND IFNULL(sbe.serial_no, '') != ''
			{serial_condition}
		""".format(serial_condition="AND sbe.serial_no = %(serial_no)s" if self.serial_no else ""),
			{"as_on_date": self.as_on_date, "serial_no": self.serial_no}, as_dict=True)

		return [(row.serial_no.upper(), row.moved_at, row.actual_qty, row.warehouse) for row in rows]

	def _legacy_moves(self):
		rows = frappe.db.sql("""
			SELECT
				serial_no AS serial_nos,
				TIMESTAMP(posting_date, posting_time) AS moved_at,
				actual_qty,
				warehouse
			FROM `tabStock Ledger Entry`
			WHERE is_cancelled = 0
			AND posting_date <= %(as_on_date)s
			AND IFNULL(serial_no, '') != ''
			AND actual_qty != 0
			{serial_condition}
		""".format(serial_condition="AND serial_no LIKE %(serial_like)s" if self.serial_no else ""),
			{"as_on_date": self.as_on_date, "serial_like": f"%{self.serial_no}%"}, as_dict=True)

		moves = []
		for row in rows:
			for serial in row.serial_nos.split("\n"):
				serial = serial.strip().upper()
				if serial and (not self.serial_no or serial == self.serial_no.upper()):
					moves.append((serial, row.moved_at, row.actual_qty, row.warehouse))

		return moves
