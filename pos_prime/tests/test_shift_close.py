# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

from unittest.mock import patch

import erpnext
import frappe

from pos_prime.api.orders import create_return_invoice, submit_return_invoice
from pos_prime.api.pos_session import check_opening_entry, close_shift
from pos_prime.tests.counter import CASHIER, CUSTOMER, CounterTestCase, insert

MERGE_LOG = "erpnext.accounts.doctype.pos_invoice_merge_log.pos_invoice_merge_log"


class TestShiftClose(CounterTestCase):
	def setUp(self):
		super().setUp()
		self.opening = self.open_shift()

	def close(self, cash=0):
		# ERPNext v14 and v15 commit inside the merge, which would keep the test records.
		with patch.object(frappe.db, "commit"):
			return close_shift(
				self.opening["name"], [{"mode_of_payment": "Cash", "closing_amount": cash}]
			)

	def assert_closed(self, *bills):
		self.assertEqual(
			frappe.db.get_value("POS Opening Entry", self.opening["name"], "status"), "Closed"
		)
		for bill in bills:
			self.assertTrue(frappe.db.get_value("POS Invoice", bill["name"], "consolidated_invoice"))

	def add_store_credit(self, amount):
		company = self.company
		cash = frappe.db.get_value(
			"Mode of Payment Account", {"parent": "Cash", "company": company.name}, "default_account"
		)
		entry = insert(
			{
				"doctype": "Payment Entry",
				"payment_type": "Receive",
				"party_type": "Customer",
				"party": CUSTOMER,
				"company": company.name,
				"paid_from": frappe.get_cached_value("Company", company.name, "default_receivable_account"),
				"paid_to": cash,
				"paid_amount": amount,
				"received_amount": amount,
				"source_exchange_rate": 1,
				"target_exchange_rate": 1,
				"reference_no": "TEST",
				"reference_date": frappe.utils.nowdate(),
			}
		)
		entry.submit()

	def test_store_credit_only_bill_closes(self):
		self.add_store_credit(100)
		bill = self.sell(paid=0, store_credit_amount=100)
		self.close()
		self.assert_closed(bill)

	def test_loyalty_only_bill_closes(self):
		program = insert(
			{
				"doctype": "Loyalty Program",
				"loyalty_program_name": "Counter Test Loyalty",
				"loyalty_program_type": "Single Tier Program",
				"company": self.company.name,
				"from_date": "2020-01-01",
				"conversion_factor": 1,
				"expiry_duration": 365,
				"expense_account": f"Write Off - {self.company.abbr}",
				"cost_center": f"Main - {self.company.abbr}",
				"customer_group": frappe.db.get_value("Customer", CUSTOMER, "customer_group"),
				"customer_territory": frappe.db.get_value("Customer", CUSTOMER, "territory"),
				"collection_rules": [{"tier_name": "Base", "collection_factor": 1, "min_spent": 0}],
			}
		)
		frappe.db.set_value("Customer", CUSTOMER, "loyalty_program", program.name)
		self.sell()  # earns the points
		self.close(100)
		self.opening = self.open_shift()
		bill = self.sell(
			paid=0,
			redeem_loyalty_points=1,
			loyalty_points=100,
			loyalty_program=program.name,
			loyalty_redemption_account=program.expense_account,
			loyalty_redemption_cost_center=program.cost_center,
		)
		self.close()
		self.assert_closed(bill)

	def test_unpaid_bill_and_its_return_close(self):
		if erpnext.__version__.startswith("14."):
			self.skipTest("ERPNext v14 cannot refund less than the returned value")
		self.update_profile(allow_partial_payment=1)
		bill = self.sell(paid=0)
		draft = create_return_invoice(bill["name"])
		returned = submit_return_invoice(
			draft["name"],
			[{"source_row_name": draft["items"][0]["pos_invoice_item"], "qty": -1}],
			[{"mode_of_payment": "Cash"}],
		)
		self.close()
		self.assert_closed(bill, returned)

	def test_no_sale_while_the_close_runs_in_the_background(self):
		for _ in range(10):
			self.sell()
		with patch(f"{MERGE_LOG}.enqueue_job"):
			closing = self.close(1000)
		self.assertEqual(closing["status"], "Queued")

		with self.assertRaisesRegex(frappe.ValidationError, "being closed"):
			self.sell()
		self.assertEqual(check_opening_entry(), [])
		with self.assertRaisesRegex(frappe.ValidationError, "still closing"):
			self.open_shift()

		# A failed close comes back so the cashier can retry it.
		frappe.db.set_value("POS Closing Entry", closing["name"], "status", "Failed")
		self.assertEqual(len(check_opening_entry()), 1)

	def test_another_cashier_cannot_bill_into_this_shift(self):
		if not frappe.db.exists("User", CASHIER):
			insert(
				{
					"doctype": "User",
					"email": CASHIER,
					"first_name": "Counter Cashier",
					"send_welcome_email": 0,
					"roles": [{"role": "Accounts Manager"}, {"role": "Sales Manager"}],
				}
			)
		frappe.set_user(CASHIER)
		with self.assertRaisesRegex(frappe.ValidationError, "belongs to"):
			self.sell()

	def test_sale_needs_an_open_shift(self):
		self.close()
		with self.assertRaisesRegex(frappe.ValidationError, "Open a shift"):
			self.sell()
