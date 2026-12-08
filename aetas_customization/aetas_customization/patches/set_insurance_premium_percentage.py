import frappe


def execute():
	"""Fill Premium Percentage on existing Sales Invoice Insurance records.

	Worked out from each record's own figures (premium_amount / invoice_amount
	x 100), so a record keeps the percentage it was actually charged at even if
	the setting has changed since. Records with no invoice amount are skipped.
	"""
	frappe.db.sql(
		"""
		UPDATE `tabSales Invoice Insurance`
		SET premium_percentage = ROUND(premium_amount * 100 / invoice_amount, 4)
		WHERE IFNULL(invoice_amount, 0) != 0
			AND IFNULL(premium_percentage, 0) = 0
		"""
	)
