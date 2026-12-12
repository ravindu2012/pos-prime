# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

from unittest import TestCase
from unittest.mock import patch

import frappe

from pos_prime.api import taxes


class TestCouponCodeAccess(TestCase):
	def test_non_pos_user_cannot_probe_coupon_codes(self):
		with (
			patch.object(taxes, "validate_pos_access", side_effect=frappe.PermissionError),
			patch.object(frappe.db, "get_value") as get_value,
		):
			with self.assertRaises(frappe.PermissionError):
				taxes.validate_coupon_code("SAVE10")

		get_value.assert_not_called()

	def test_pos_profile_is_checked(self):
		with (
			patch.object(taxes, "validate_pos_access") as validate_access,
			patch.object(frappe.db, "get_value", return_value=None),
		):
			with self.assertRaises(frappe.ValidationError):
				taxes.validate_coupon_code("UNKNOWN", pos_profile="Main POS")

		validate_access.assert_called_once_with("Main POS")
