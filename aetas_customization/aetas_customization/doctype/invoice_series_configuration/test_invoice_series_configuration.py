# Copyright (c) 2026, Akhilam Inc and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from aetas_customization.aetas_customization import invoice_series_config
from aetas_customization.aetas_customization.invoice_series_config import (
	propagate_warehouse_to_items,
)

HOOK_PATH = "aetas_customization.aetas_customization.invoice_series_config.{}"


def _series_with_warehouse() -> frappe._dict:
	"""A Purchase Invoice series configured with a warehouse."""
	configs = frappe.get_all(
		"Invoice Series Configuration",
		filters={"document_type": "Purchase Invoice", "enabled": 1, "set_warehouse": ("is", "set")},
		fields=["naming_series", "set_warehouse"],
		limit=1,
	)
	return configs[0] if configs else None


def _other_warehouse(than: str) -> str | None:
	return frappe.db.get_value("Warehouse", {"name": ("!=", than), "is_group": 0}, "name")


class TestPropagateWarehouseToItems(FrappeTestCase):
	def setUp(self):
		self.config = _series_with_warehouse()
		if not self.config:
			self.skipTest("No Purchase Invoice series is configured with a warehouse")
		self.other = _other_warehouse(self.config.set_warehouse)
		if not self.other:
			self.skipTest("Need a second warehouse")

	def _invoice(self, **extra):
		pi = frappe.new_doc("Purchase Invoice")
		pi.naming_series = self.config.naming_series
		pi.set_warehouse = self.other
		pi.update(extra)
		pi.append("items", {"item_code": "_any", "warehouse": self.other})
		pi.append("items", {"item_code": "_any", "warehouse": None})
		return pi

	# Success: a hand-picked row warehouse goes back to the series one
	def test_rows_follow_series_warehouse(self):
		pi = self._invoice()
		propagate_warehouse_to_items(pi)
		self.assertEqual([row.warehouse for row in pi.items], [self.config.set_warehouse] * 2)

	# Success: the hook runs after the header is resolved and before serial naming
	def test_hook_order(self):
		hooks = frappe.get_hooks("doc_events")["Purchase Invoice"]["before_validate"]
		position = hooks.index(HOOK_PATH.format("propagate_warehouse_to_items"))
		self.assertGreater(position, hooks.index(HOOK_PATH.format("apply_series_config")))
		self.assertLess(
			position,
			hooks.index("aetas_customization.aetas_customization.overrides.purchase_invoice.before_validate"),
		)

	# Boundary: a debit note keeps the original invoice's warehouse
	def test_return_left_alone(self):
		pi = self._invoice(is_return=1)
		propagate_warehouse_to_items(pi)
		self.assertEqual([row.warehouse for row in pi.items], [self.other, None])

	# Boundary: submitted invoices are never rewritten
	def test_submitted_left_alone(self):
		pi = self._invoice()
		pi.docstatus = 1
		propagate_warehouse_to_items(pi)
		self.assertEqual([row.warehouse for row in pi.items], [self.other, None])

	# Failure: a series with no warehouse (or no entry) changes nothing
	def test_series_without_warehouse_left_alone(self):
		for config in (None, frappe._dict(set_warehouse=None)):
			pi = self._invoice()
			with patch.object(invoice_series_config, "get_config", return_value=config):
				propagate_warehouse_to_items(pi)
			self.assertEqual([row.warehouse for row in pi.items], [self.other, None])
