# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

from unittest.mock import patch

import frappe

from pos_prime.api import invoices
from pos_prime.api._utils import REQUEST_ID_FIELD
from pos_prime.api.drafts import save_draft_invoice, update_and_submit_draft
from pos_prime.api.taxes import calculate_taxes
from pos_prime.tests.counter import CUSTOMER, ITEM, CounterTestCase, has_field, set_invoice_type


class TestSaleBasics(CounterTestCase):
	def count_bills(self):
		return frappe.db.count("POS Invoice", {"pos_profile": self.profile.name, "docstatus": 1})

	def test_shift_and_sale_explain_wrong_invoice_type(self):
		if not has_field("POS Settings", "invoice_type"):
			self.skipTest("ERPNext v16 setting")
		self.open_shift()
		set_invoice_type("Sales Invoice")
		with self.assertRaisesRegex(frappe.ValidationError, "Invoice Type"):
			self.sell()
		frappe.db.set_value("POS Opening Entry", {"status": "Open"}, "status", "Cancelled")
		with self.assertRaisesRegex(frappe.ValidationError, "Invoice Type"):
			self.open_shift()

	def test_disabled_rounded_total_is_sent_as_zero(self):
		# The cart falls back to grand_total when ERPNext sends a zero rounded total.
		frappe.db.set_single_value("Global Defaults", "disable_rounded_total", 1)
		totals = calculate_taxes(
			self.profile.name, CUSTOMER, [{"item_code": ITEM, "qty": 1, "rate": 99.6, "manual_rate": True}]
		)
		self.assertEqual(totals["rounded_total"], 0)
		self.assertEqual(totals["grand_total"], 99.6)

	def test_repeated_request_returns_the_first_bill(self):
		self.open_shift()
		first = self.sell(request_id="checkout-1")
		second = self.sell(request_id="checkout-1")
		self.assertEqual(first["name"], second["name"])
		self.assertEqual(self.count_bills(), 1)
		self.assertNotEqual(self.sell(request_id="checkout-2")["name"], first["name"])

	def test_sales_without_request_id_stay_separate(self):
		self.open_shift()
		self.assertNotEqual(self.sell()["name"], self.sell()["name"])

	def test_simultaneous_request_returns_the_winning_bill(self):
		self.open_shift()
		first = self.sell(request_id="checkout-race")
		winner = frappe.get_doc("POS Invoice", first["name"])
		# The early lookup misses the other request, then the unique key catches it.
		with (
			patch.object(invoices, "get_invoice_for_request", side_effect=[None, winner]),
			patch.object(frappe.db, "rollback"),
		):
			second = self.sell(request_id="checkout-race")
		self.assertEqual(first["name"], second["name"])

	def test_request_id_of_another_profile_is_rejected(self):
		self.open_shift()
		bill = self.sell(request_id="checkout-other")
		frappe.db.set_value("POS Invoice", bill["name"], "owner", "Guest")
		with self.assertRaisesRegex(frappe.ValidationError, "already used"):
			self.sell(request_id="checkout-other")

	def test_repeated_draft_checkout_returns_the_same_bill(self):
		self.open_shift()
		items = [{"item_code": ITEM, "qty": 1, "rate": 100}]
		draft = save_draft_invoice(customer=CUSTOMER, pos_profile=self.profile.name, items=items)
		args = {
			"invoice_name": draft["name"],
			"customer": CUSTOMER,
			"items": items,
			"payments": [{"mode_of_payment": "Cash", "amount": 100}],
			"request_id": "checkout-draft",
		}
		first = update_and_submit_draft(**args)
		self.assertEqual(frappe.db.get_value("POS Invoice", first["name"], REQUEST_ID_FIELD), "checkout-draft")
		with patch.object(frappe.db, "rollback"):
			second = update_and_submit_draft(**args)
		self.assertEqual(first["name"], second["name"])
