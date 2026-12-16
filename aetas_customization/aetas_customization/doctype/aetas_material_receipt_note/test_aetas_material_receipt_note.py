# Copyright (c) 2025, Akhilam Inc and Contributors
# See license.txt
"""
Tests for creating a Purchase Invoice from an AETAS Material Receipt Note.

Run:
    bench --site <site> run-tests --app aetas_customization \
        --module aetas_customization.aetas_customization.doctype.aetas_material_receipt_note.test_aetas_material_receipt_note
"""

from unittest.mock import patch

import frappe
from frappe.model.document import Document
from frappe.tests.utils import FrappeTestCase

from aetas_customization.aetas_customization.doctype.aetas_material_receipt_note import (
	aetas_material_receipt_note as mrn_module,
)
from aetas_customization.aetas_customization.overrides.purchase_invoice import unlink_mrn

BOUTIQUE = "_Test MRN Boutique"
MISSING_ITEM = "_Test MRN Item That Does Not Exist"


def _ensure_boutique() -> str:
	if not frappe.db.exists("Boutique", BOUTIQUE):
		frappe.get_doc(
			{"doctype": "Boutique", "boutique_name": BOUTIQUE, "boutique_abr": "TMB"}
		).insert(ignore_permissions=True)
	return BOUTIQUE


def _any_item() -> str:
	return frappe.db.get_value("Item", {"disabled": 0}, "name")


def _make_mrn(submit: bool = True, item: str | None = None) -> Document:
	# MRN Item.item is a Link to Item, so the row needs a real item.
	item = item or _any_item()
	doc = frappe.get_doc(
		{
			"doctype": "AETAS Material Receipt Note",
			"location": _ensure_boutique(),
			"type_of_stock": "Own Purchase Goods",
			"mrn_item": [
				{"item": item, "qty_ordered": 2, "qty_received": 2, "rate": 100, "amount": 200, "serial_no": "A1 / A2"}
			],
		}
	).insert(ignore_permissions=True)
	if submit:
		doc.submit()
	return doc


class TestAETASMaterialReceiptNote(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_split_serial_nos(self):
		"""Success: '/', ',' and newlines all separate serials; blanks are dropped."""
		self.assertEqual(mrn_module.split_serial_nos("A1 / A2, A3\n\nA4"), "A1\nA2\nA3\nA4")

	def test_split_serial_nos_empty(self):
		"""Boundary: no serials gives an empty string."""
		self.assertEqual(mrn_module.split_serial_nos(None), "")
		self.assertEqual(mrn_module.split_serial_nos(" / "), "")

	def test_map_type_of_stock_ignores_case(self):
		"""Success: MRN 'Own Purchase Goods' maps to the invoice's 'Own Purchase goods'."""
		self.assertEqual(mrn_module.map_type_of_stock("Own Purchase Goods"), "Own Purchase goods")
		self.assertEqual(mrn_module.map_type_of_stock("Consignment"), "Consignment")

	def test_map_type_of_stock_unknown(self):
		"""Boundary: an unknown or empty type maps to nothing."""
		self.assertEqual(mrn_module.map_type_of_stock("Something Else"), "")
		self.assertEqual(mrn_module.map_type_of_stock(None), "")

	def test_defaults_flag_missing_items(self):
		"""Success: dialog defaults carry the rows and flag unknown item codes."""
		mrn = _make_mrn()
		# Older MRNs hold free-text item codes from before `item` became a Link.
		frappe.db.set_value("MRN Item", mrn.mrn_item[0].name, "item", MISSING_ITEM)
		defaults = mrn_module.get_purchase_invoice_defaults(mrn.name)

		self.assertEqual(defaults["type_of_stocks"], "Own Purchase goods")
		self.assertEqual(len(defaults["items"]), 1)
		row = defaults["items"][0]
		self.assertFalse(row["item_exists"])
		self.assertEqual(row["qty"], 2)
		self.assertEqual(row["serial_no"], "A1\nA2")

	def test_create_from_draft_mrn_fails(self):
		"""Failure: a draft MRN cannot produce a Purchase Invoice."""
		mrn = _make_mrn(submit=False)
		with self.assertRaises(frappe.ValidationError):
			mrn_module.create_purchase_invoice(mrn.name, {"items": []})

	def test_create_with_unknown_item_fails(self):
		"""Failure: unknown item codes are refused before anything is created."""
		mrn = _make_mrn()
		values = {"items": [{"item_code": MISSING_ITEM, "qty": 1, "rate": 10}]}
		with self.assertRaises(frappe.ValidationError) as ctx:
			mrn_module.create_purchase_invoice(mrn.name, values)
		self.assertIn(MISSING_ITEM, str(ctx.exception))

	def test_create_twice_fails(self):
		"""Failure: an MRN with a live Purchase Invoice cannot raise another."""
		mrn = _make_mrn()
		with patch.object(mrn_module, "_get_live_purchase_invoice", return_value="PI-EXISTING"):
			with self.assertRaises(frappe.ValidationError):
				mrn_module.create_purchase_invoice(mrn.name, {"items": []})

	def test_unlink_mrn_clears_own_link(self):
		"""Success: cancelling/deleting the invoice clears the MRN's link to it."""
		mrn = _make_mrn()
		frappe.db.set_value(mrn.doctype, mrn.name, "purchase_invoice", "PI-TEST-1")

		unlink_mrn(frappe._dict(name="PI-TEST-1", custom_aetas_mrn=mrn.name))

		self.assertIsNone(frappe.db.get_value(mrn.doctype, mrn.name, "purchase_invoice"))

	def test_unlink_mrn_keeps_other_link(self):
		"""Boundary: an MRN pointing at a different invoice is left alone."""
		mrn = _make_mrn()
		frappe.db.set_value(mrn.doctype, mrn.name, "purchase_invoice", "PI-TEST-2")

		unlink_mrn(frappe._dict(name="PI-TEST-1", custom_aetas_mrn=mrn.name))

		self.assertEqual(frappe.db.get_value(mrn.doctype, mrn.name, "purchase_invoice"), "PI-TEST-2")

	def test_create_fills_taxes_and_tds(self):
		"""Success: the invoice gets the supplier's TDS and the GST template's tax rows."""
		config = frappe.db.get_value(
			"Invoice Series Configuration",
			{"document_type": "Purchase Invoice", "enabled": 1, "set_warehouse": ["is", "set"]},
			["naming_series", "set_warehouse"],
			as_dict=True,
		)
		boutique = config and frappe.db.get_value("Boutique", {"boutique_warehouse": config.set_warehouse})
		supplier = frappe.db.get_value(
			"Supplier",
			{"tax_withholding_category": ["is", "set"], "gstin": ["is", "set"], "disabled": 0},
		)
		item = frappe.db.get_value("Item", {"has_serial_no": 0, "is_stock_item": 1, "disabled": 0})
		if not (boutique and supplier and item):
			self.skipTest("Needs a configured series, a TDS supplier and a stock item on this site")

		mrn = frappe.get_doc(
			{
				"doctype": "AETAS Material Receipt Note",
				"location": boutique,
				"type_of_stock": "Own Purchase Goods",
				"mrn_item": [{"item": item, "qty_ordered": 1, "qty_received": 1, "rate": 1000, "amount": 1000}],
			}
		).insert(ignore_permissions=True)
		mrn.submit()

		values = mrn_module.get_purchase_invoice_defaults(mrn.name)
		values.update(naming_series=config.naming_series, supplier=supplier, bill_no="_TEST-MRN-TAX")
		pi = frappe.get_doc("Purchase Invoice", mrn_module.create_purchase_invoice(mrn.name, values))

		self.assertEqual(pi.apply_tds, 1)
		self.assertEqual(
			pi.tax_withholding_category,
			frappe.db.get_value("Supplier", supplier, "tax_withholding_category"),
		)
		if pi.taxes_and_charges:
			self.assertTrue(pi.taxes, "Tax template is set but its tax rows were not loaded")
		self.assertEqual(frappe.db.get_value(mrn.doctype, mrn.name, "purchase_invoice"), pi.name)

	def test_item_warehouse_follows_series(self):
		"""Success: item rows take the chosen series' warehouse, not the MRN location's."""
		configs = frappe.get_all(
			"Invoice Series Configuration",
			filters={"document_type": "Purchase Invoice", "enabled": 1, "set_warehouse": ["is", "set"]},
			fields=["naming_series", "set_warehouse"],
		)
		boutiques = dict(
			frappe.get_all(
				"Boutique", filters={"boutique_warehouse": ["is", "set"]}, fields=["name", "boutique_warehouse"], as_list=True
			)
		)
		# A series and a boutique that point at different warehouses.
		pair = next(
			((c, b) for c in configs for b, wh in boutiques.items() if wh != c.set_warehouse),
			None,
		)
		supplier = frappe.db.get_value("Supplier", {"disabled": 0, "gstin": ["is", "set"]})
		item = frappe.db.get_value("Item", {"has_serial_no": 0, "is_stock_item": 1, "disabled": 0})
		if not (pair and supplier and item):
			self.skipTest("Needs a series and a boutique on different warehouses, a supplier and a stock item")
		config, boutique = pair

		mrn = frappe.get_doc(
			{
				"doctype": "AETAS Material Receipt Note",
				"location": boutique,
				"type_of_stock": "Own Purchase Goods",
				"mrn_item": [{"item": item, "qty_ordered": 1, "qty_received": 1, "rate": 1000, "amount": 1000}],
			}
		).insert(ignore_permissions=True)
		mrn.submit()

		values = mrn_module.get_purchase_invoice_defaults(mrn.name)
		values.update(naming_series=config.naming_series, supplier=supplier, bill_no="_TEST-MRN-WH")
		pi = frappe.get_doc("Purchase Invoice", mrn_module.create_purchase_invoice(mrn.name, values))

		self.assertEqual(pi.set_warehouse, config.set_warehouse)
		self.assertEqual({row.warehouse for row in pi.items}, {config.set_warehouse})
