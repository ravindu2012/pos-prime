# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

from unittest import TestCase
from unittest.mock import patch

import frappe

from pos_prime.api import customers, drafts, invoices, orders, pos_session

WRITE_ENDPOINTS = (
	customers.quick_create_customer,
	customers.update_customer_field,
	drafts.save_draft_invoice,
	drafts.delete_draft_invoice,
	drafts.update_and_submit_draft,
	invoices.create_pos_invoice,
	orders.create_return_invoice,
	orders.submit_return_invoice,
	orders.discard_return_invoice,
	orders.email_invoice,
	orders.create_manual_return,
	pos_session.create_opening_entry,
	pos_session.close_shift,
)


class TestWriteEndpointsArePostOnly(TestCase):
	def test_write_endpoints_reject_get_requests(self):
		for endpoint in WRITE_ENDPOINTS:
			with self.subTest(endpoint=endpoint.__name__):
				# v14/v15 store a list, v16 stores a tuple.
				allowed = frappe.allowed_http_methods_for_whitelisted_func.get(endpoint)
				self.assertEqual(list(allowed or ()), ["POST"])


class TestReceiptRecipient(TestCase):
	def test_accepts_single_address(self):
		self.assertEqual(
			orders._clean_receipt_recipient("  buyer@example.com "),
			"buyer@example.com",
		)

	def test_rejects_missing_address(self):
		with self.assertRaises(frappe.ValidationError):
			orders._clean_receipt_recipient("  ")

	def test_rejects_several_addresses(self):
		for value in ("a@example.com, b@example.com", "a@example.com;b@example.com"):
			with self.subTest(value=value), self.assertRaises(frappe.ValidationError):
				orders._clean_receipt_recipient(value)

	def test_rejects_invalid_address(self):
		with self.assertRaises(frappe.ValidationError):
			orders._clean_receipt_recipient("not-an-email")


class TestReceiptMessage(TestCase):
	def test_empty_message_uses_default(self):
		self.assertIn("invoice", orders._clean_receipt_message("").lower())

	def test_message_html_is_escaped(self):
		message = orders._clean_receipt_message('<a href="https://evil.test">Pay here</a>')
		self.assertNotIn("<a", message)
		self.assertIn("&lt;a", message)

	def test_message_keeps_line_breaks(self):
		self.assertEqual(orders._clean_receipt_message("Thanks\nCome again"), "Thanks<br>Come again")

	def test_message_length_is_capped(self):
		with self.assertRaises(frappe.ValidationError):
			orders._clean_receipt_message("x" * (orders.RECEIPT_MESSAGE_MAX_LENGTH + 1))


class TestReceiptEmailRate(TestCase):
	@patch.object(frappe.db, "count", return_value=orders.RECEIPT_EMAILS_PER_USER_PER_HOUR - 1)
	def test_under_limit_is_allowed(self, _count):
		orders._check_receipt_email_rate()

	@patch.object(frappe.db, "count", return_value=orders.RECEIPT_EMAILS_PER_USER_PER_HOUR)
	def test_limit_reached_is_rejected(self, count):
		with self.assertRaises(frappe.RateLimitExceededError):
			orders._check_receipt_email_rate()

		filters = count.call_args.args[1]
		self.assertEqual(filters["owner"], frappe.session.user)
		self.assertEqual(filters["reference_doctype"], "POS Invoice")


class TestEmailInvoice(TestCase):
	def test_sends_escaped_message_to_one_recipient(self):
		invoice = frappe._dict({"name": "POS-INV-0001", "pos_profile": "Main POS"})
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(frappe, "get_doc", return_value=invoice),
			patch.object(orders, "validate_pos_access") as validate_access,
			patch.object(orders, "_check_receipt_email_rate") as check_rate,
			patch.object(frappe.db, "get_value", return_value="Receipt"),
			patch.object(frappe, "attach_print", return_value={"fname": "receipt.pdf"}),
			patch.object(frappe, "sendmail") as sendmail,
		):
			orders.email_invoice("POS-INV-0001", "buyer@example.com", "<b>Thanks</b>")

		validate_access.assert_called_once_with("Main POS")
		check_rate.assert_called_once()
		kwargs = sendmail.call_args.kwargs
		self.assertEqual(kwargs["recipients"], ["buyer@example.com"])
		self.assertEqual(kwargs["message"], "&lt;b&gt;Thanks&lt;/b&gt;")

	def test_user_without_invoice_access_cannot_send(self):
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe, "has_permission", return_value=False),
			patch.object(frappe, "sendmail") as sendmail,
		):
			with self.assertRaises(frappe.PermissionError):
				orders.email_invoice("POS-INV-0001", "buyer@example.com")

		sendmail.assert_not_called()
