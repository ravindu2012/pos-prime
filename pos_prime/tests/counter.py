# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

"""Real ERPNext records for tests that sell, return and close like a counter."""

import frappe
from frappe.utils import now_datetime, nowdate

try:
	from frappe.tests import IntegrationTestCase
except ImportError:  # v14 and v15
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

PROFILE = "Counter Test POS"
CUSTOMER = "Counter Test Customer"
ITEM = "COUNTER-TEST-ITEM"
CASHIER = "counter.cashier@example.com"


def has_field(doctype, fieldname):
	return bool(frappe.get_meta(doctype).has_field(fieldname))


def set_invoice_type(value):
	"""Write the ERPNext v16 setting directly; older versions do not have it."""
	if has_field("POS Settings", "invoice_type"):
		frappe.db.set_single_value("POS Settings", "invoice_type", value)


def insert(values):
	return frappe.get_doc(values).insert(ignore_permissions=True)


def leaf(doctype):
	return frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", limit=1)[0]


def ensure_company():
	if not frappe.db.a_row_exists("Company"):
		from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

		year = now_datetime().year
		setup_complete(
			{
				"currency": "USD",
				"full_name": "Test User",
				"company_name": "Wind Power LLC",
				"timezone": "America/New_York",
				"company_abbr": "WP",
				"industry": "Manufacturing",
				"country": "United States",
				"fy_start_date": f"{year}-01-01",
				"fy_end_date": f"{year}-12-31",
				"language": "english",
				"company_tagline": "Testing",
				"email": "test@erpnext.com",
				"password": "test",
				"chart_of_accounts": "Standard",
			}
		)
	return frappe.get_all(
		"Company", fields=["name", "abbr", "default_currency", "default_cash_account"], limit=1
	)[0]


def ensure_price_list(currency):
	if not frappe.db.exists("Price List", "Standard Selling"):
		insert(
			{
				"doctype": "Price List",
				"price_list_name": "Standard Selling",
				"currency": currency,
				"selling": 1,
				"enabled": 1,
			}
		)


def ensure_item(item_code, rate, **values):
	if not frappe.db.exists("Item", item_code):
		insert(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_name": item_code,
				"item_group": leaf("Item Group"),
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				**values,
			}
		)
		insert(
			{
				"doctype": "Item Price",
				"item_code": item_code,
				"price_list": "Standard Selling",
				"price_list_rate": rate,
				"selling": 1,
				"valid_from": "2020-01-01",
			}
		)
	return item_code


class CounterTestCase(IntegrationTestCase):
	"""Every test starts with an open shift and is rolled back afterwards."""

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.company = ensure_company()
		self.set_company_defaults()
		set_invoice_type("POS Invoice")
		# Shifts left open by other suites would block a new one.
		frappe.db.set_value("POS Opening Entry", {"status": "Open"}, "status", "Cancelled")
		ensure_price_list(self.company.default_currency)
		ensure_item(ITEM, 100)
		if not frappe.db.exists("Customer", CUSTOMER):
			insert(
				{
					"doctype": "Customer",
					"customer_name": CUSTOMER,
					"customer_type": "Individual",
					"customer_group": leaf("Customer Group"),
					"territory": leaf("Territory"),
				}
			)
		self.ensure_cash_account()
		self.profile = self.make_profile()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def ensure_cash_account(self):
		mode = frappe.get_doc("Mode of Payment", "Cash")
		if not any(row.company == self.company.name for row in mode.accounts):
			account = self.company.default_cash_account or frappe.db.get_value(
				"Account", {"company": self.company.name, "account_type": "Cash", "is_group": 0}
			)
			mode.append("accounts", {"company": self.company.name, "default_account": account})
			mode.save(ignore_permissions=True)

	def account(self, account_name):
		return frappe.db.get_value(
			"Account", {"company": self.company.name, "account_name": account_name, "is_group": 0}
		)

	def set_company_defaults(self):
		"""A company made inside a test run has no default accounts."""
		defaults = {
			"default_income_account": self.account("Sales"),
			"default_expense_account": self.account("Cost of Goods Sold"),
			"default_cash_account": self.account("Cash"),
			"default_receivable_account": self.account("Debtors"),
			"round_off_account": self.account("Round Off"),
			"round_off_cost_center": f"Main - {self.company.abbr}",
		}
		company = frappe.get_doc("Company", self.company.name)
		for fieldname, value in defaults.items():
			if not company.get(fieldname):
				frappe.db.set_value("Company", company.name, fieldname, value)
		self.company.default_cash_account = company.default_cash_account or defaults["default_cash_account"]

	def make_profile(self, name=PROFILE, **values):
		abbr = self.company.abbr
		return insert(
			{
				"doctype": "POS Profile",
				"name": name,
				"company": self.company.name,
				"warehouse": f"Stores - {abbr}",
				"customer": CUSTOMER,
				"currency": self.company.default_currency,
				"selling_price_list": "Standard Selling",
				"write_off_account": f"Write Off - {abbr}",
				"write_off_cost_center": f"Main - {abbr}",
				"update_stock": 1,
				"allow_rate_change": 1,
				"allow_discount_change": 1,
				"payments": [{"mode_of_payment": "Cash", "default": 1, "allow_in_returns": 1}],
				**values,
			}
		)

	def update_profile(self, **values):
		self.profile.update(values)
		self.profile.save(ignore_permissions=True)

	def open_shift(self, profile=None):
		from pos_prime.api.pos_session import create_opening_entry

		return create_opening_entry(
			(profile or self.profile).name,
			self.company.name,
			[{"mode_of_payment": "Cash", "opening_amount": 0}],
		)

	def sell(self, paid=100, items=None, **kwargs):
		from pos_prime.api.invoices import create_pos_invoice

		kwargs.setdefault("customer", CUSTOMER)
		kwargs.setdefault("pos_profile", self.profile.name)
		return create_pos_invoice(
			items=items or [{"item_code": ITEM, "qty": 1, "rate": 100}],
			payments=[{"mode_of_payment": "Cash", "amount": paid}] if paid else [],
			**kwargs,
		)
