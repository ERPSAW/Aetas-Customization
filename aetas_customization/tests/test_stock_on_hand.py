# Copyright (c) 2026, Akhilam Inc and contributors
# For license information, please see license.txt
"""Ledger replay behind the Aetas Current Stock Balance V2 report (no database)."""

import unittest
from datetime import date, datetime

from aetas_customization.aetas_customization.report.aetas_current_stock_balance_v2.stock_on_hand import StockOnHand

IN, OUT = 1, -1


def at(day, hour=10):
	return datetime(2025, 10, day, hour)


class TestStockOnHand(unittest.TestCase):
	def test_sold_serial_is_not_in_stock(self):
		stock = StockOnHand.replay([("S1", at(1), IN, "Bandra"), ("S1", at(5), OUT, "Bandra")])
		self.assertNotIn("S1", stock)

	def test_same_instant_out_and_in_keeps_original_date(self):
		stock = StockOnHand.replay([
			("S1", at(1), IN, "Bandra"),
			("S1", at(9), OUT, "Bandra"),
			("S1", at(9), IN, "Bandra"),
		])
		self.assertEqual(stock["S1"].since, date(2025, 10, 1))

	def test_transfer_moves_warehouse_without_resetting_date(self):
		stock = StockOnHand.replay([
			("S1", at(1), IN, "Bandra"),
			("S1", at(9), OUT, "Bandra"),
			("S1", at(9), IN, "Juhu"),
		])
		self.assertEqual((stock["S1"].warehouse, stock["S1"].since), ("Juhu", date(2025, 10, 1)))

	def test_bought_back_after_sale_restarts_date(self):
		stock = StockOnHand.replay([
			("S1", at(1), IN, "Bandra"),
			("S1", at(5), OUT, "Bandra"),
			("S1", at(12), IN, "Juhu"),
		])
		self.assertEqual((stock["S1"].warehouse, stock["S1"].since), ("Juhu", date(2025, 10, 12)))
