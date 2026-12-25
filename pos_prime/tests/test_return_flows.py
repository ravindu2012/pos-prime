# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

import erpnext
import frappe

from pos_prime.api.orders import create_return_invoice, preview_return, submit_return_invoice
from pos_prime.tests.counter import ITEM, CounterTestCase


class TestReturnFlows(CounterTestCase):
	def setUp(self):
		super().setUp()
		self.v14 = erpnext.__version__.startswith("14.")
		self.update_profile(allow_partial_payment=1)
		self.open_shift()

	def skip_on_v14(self):
		if self.v14:
			self.skipTest("ERPNext v14 cannot refund less than the returned value")

	def test_v14_explains_an_underpaid_return(self):
		if not self.v14:
			self.skipTest("ERPNext v14 only")
		bill = self.sell(paid=20)
		with self.assertRaisesRegex(frappe.ValidationError, "cannot refund less"):
			create_return_invoice(bill["name"])

	def give_back(self, bill, qty):
		draft = create_return_invoice(bill["name"])
		done = submit_return_invoice(
			draft["name"],
			[{"source_row_name": draft["items"][0]["pos_invoice_item"], "qty": -qty}],
			[{"mode_of_payment": "Cash"}],
		)
		return frappe.get_doc("POS Invoice", done["name"])

	def refund(self, doc):
		return sum(row.amount for row in doc.payments)

	def sell_qty(self, qty, paid, **kwargs):
		return self.sell(paid=paid, items=[{"item_code": ITEM, "qty": qty, "rate": 100}], **kwargs)

	def test_refund_is_capped_at_the_amount_paid(self):
		self.skip_on_v14()
		bill = self.sell(paid=20)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -20)

	def test_part_returns_never_refund_more_than_paid(self):
		self.skip_on_v14()
		bill = self.sell_qty(2, paid=120)
		# 120 of 200 was paid. The item they keep is worth 100, so 20 goes back first.
		self.assertEqual(self.refund(self.give_back(bill, 1)), -20)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -100)

	def test_change_is_not_refunded(self):
		bill = self.sell(paid=150)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -100)

	def test_unpaid_bill_refunds_nothing(self):
		self.skip_on_v14()
		bill = self.sell(paid=0)
		self.assertEqual(self.refund(self.give_back(bill, 1)), 0)

	def test_second_part_return_works(self):
		bill = self.sell_qty(3, paid=300)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -100)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -100)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -100)

	def test_flat_discount_is_shared_between_part_returns(self):
		bill = self.sell_qty(4, paid=360, discount_amount=40)
		refunds = [self.refund(self.give_back(bill, 1)) for _ in range(4)]
		self.assertEqual(refunds, [-90, -90, -90, -90])

	def test_uneven_flat_discount_adds_up(self):
		bill = self.sell_qty(3, paid=290, discount_amount=10)
		refunds = [self.refund(self.give_back(bill, 1)) for _ in range(3)]
		self.assertAlmostEqual(sum(refunds), -290, places=2)

	def test_second_return_skips_rows_that_are_already_back(self):
		items = [
			{"item_code": ITEM, "qty": 1, "rate": 100},
			{"item_code": ITEM, "qty": 1, "rate": 50},
		]
		bill = self.sell(paid=150, items=items)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -100)
		self.assertEqual(self.refund(self.give_back(bill, 1)), -50)
		with self.assertRaisesRegex(frappe.ValidationError, "already returned"):
			create_return_invoice(bill["name"])

	def test_preview_matches_the_submitted_refund(self):
		self.skip_on_v14()
		bill = self.sell_qty(2, paid=120)
		full = preview_return(bill["name"])
		self.assertEqual(full["refund_amount"], 120)
		source_row = next(iter(full["remaining"]))
		self.assertEqual(full["remaining"][source_row], 2)
		part = preview_return(bill["name"], [{"source_row_name": source_row, "qty": 1}])
		self.assertEqual((part["return_total"], part["refund_amount"]), (100, 20))
		self.assertEqual(self.refund(self.give_back(bill, 1)), -20)
