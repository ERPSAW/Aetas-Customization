# Copyright (c) 2026, Akhilam Inc and contributors
# For license information, please see license.txt
"""Aetas GSTR-1 on v16: imports resolve and the JSON builders keep their output (nothing is written)."""

import unittest
from pathlib import Path

try:
	import india_compliance

	HAS_INDIA_COMPLIANCE = True
except ImportError:
	HAS_INDIA_COMPLIANCE = False

REPORT = "aetas_customization.aetas_customization.report.aetas_gstr_1.aetas_gstr_1"
REPORT_DIR = Path(__file__).parents[1] / "aetas_customization" / "report" / "aetas_gstr_1"


class TestAetasGSTR1Script(unittest.TestCase):
	def test_downloads_call_this_apps_module(self):
		"""CRITICAL: India Compliance v16 no longer ships the module the buttons used to call."""
		script = (REPORT_DIR / "aetas_gstr_1.js").read_text()
		self.assertIn(f'const url = "{REPORT}";', script)
		self.assertNotIn("show_gstr_1_beta_alert", script)


@unittest.skipUnless(HAS_INDIA_COMPLIANCE, "India Compliance is not installed on this bench")
class TestAetasGSTR1Json(unittest.TestCase):
	def test_section_14_splits_by_supply_type(self):
		"""CRITICAL: both e-commerce supply types land under their own GST portal key."""
		from india_compliance.gst_india.utils.gstr_1 import SubCategory

		from aetas_customization.aetas_customization.report.aetas_gstr_1.aetas_gstr_1 import get_json

		amounts = {
			"ecommerce_gstin": "27AAAAA0000A1Z5",
			"total_taxable_value": 100,
			"total_igst_amount": 18,
			"total_cgst_amount": 0,
			"total_sgst_amount": 0,
			"total_cess_amount": 0,
		}
		data = [
			{**amounts, "ecommerce_supply_type": SubCategory.SUPECOM_52.value},
			{**amounts, "ecommerce_supply_type": SubCategory.SUPECOM_9_5.value},
		]
		result = get_json("Section 14", "27AAAAA0000A1Z5", data, {})
		self.assertEqual(sorted(result), ["clttx", "paytx"])
		self.assertEqual(result["clttx"][0]["suppval"], 100)

	def test_b2cs_intra_state_splits_tax(self):
		"""Happy Path: same-state B2C tax is halved into CGST and SGST."""
		from aetas_customization.aetas_customization.report.aetas_gstr_1.aetas_gstr_1 import get_json

		row = {"place_of_supply": "27-Maharashtra", "rate": 18, "taxable_value": 1000, "type": "OE"}
		result = get_json("B2C Small", "27AAAAA0000A1Z5", [row], {})[0]
		self.assertEqual(
			(result["sply_ty"], result["camt"], result["samt"], result["iamt"]), ("INTRA", 90, 90, 0)
		)
