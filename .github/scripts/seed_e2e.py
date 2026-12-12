# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

"""Seed a fresh ERPNext site with the data the Playwright suite expects.

The e2e fixtures do not create data. They discover an existing POS Profile,
a stock item with a price and stock, a non-stock item and a customer. A new
CI site has none of these, so this script creates them.

Run it from the bench `sites` directory with the bench virtualenv:

    cd ~/frappe-bench/sites && ../env/bin/python seed_e2e.py test_site

It is safe to run twice.
"""

import sys

import frappe
from frappe.utils import nowdate, now_datetime

STOCK_ITEM = "E2E-STOCK-ITEM"
SERVICE_ITEM = "E2E-SERVICE-ITEM"
CUSTOMER = "E2E Customer"
POS_PROFILE = "E2E POS"
PRICE_LIST = "Standard Selling"


def main(site):
	frappe.init(site=site, sites_path=".")
	frappe.connect()
	frappe.set_user("Administrator")

	complete_setup_wizard()
	use_pos_invoices()
	company = frappe.get_all("Company", fields=["name", "abbr", "default_currency"], limit=1)[0]
	abbr = company.abbr
	warehouse = f"Stores - {abbr}"
	if not frappe.db.exists("Warehouse", warehouse):
		warehouse = frappe.get_all(
			"Warehouse", filters={"company": company.name, "is_group": 0}, pluck="name", limit=1
		)[0]

	ensure_price_list(company.default_currency)
	ensure_item(STOCK_ITEM, "E2E Stock Item", is_stock_item=1)
	ensure_item(SERVICE_ITEM, "E2E Service Item", is_stock_item=0)
	ensure_item_price(STOCK_ITEM, 100)
	ensure_item_price(SERVICE_ITEM, 25)
	ensure_stock(STOCK_ITEM, warehouse, qty=500, rate=50)
	ensure_customer()
	ensure_cash_mode_of_payment(company)
	ensure_pos_profile(company, warehouse)

	frappe.db.commit()
	print(f"Seeded {company.name}: warehouse={warehouse}, profile={POS_PROFILE}")


def complete_setup_wizard():
	"""Create a company the way ERPNext's own test setup does."""
	from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

	if frappe.db.a_row_exists("Company"):
		return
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
	frappe.db.commit()


def use_pos_invoices():
	"""ERPNext v16 creates Sales Invoices from its own POS by default and
	rejects POS Invoices. POS Prime creates POS Invoices, so switch it back."""
	if frappe.get_meta("POS Settings").has_field("invoice_type"):
		frappe.db.set_single_value("POS Settings", "invoice_type", "POS Invoice")


def ensure_price_list(currency):
	if frappe.db.exists("Price List", PRICE_LIST):
		return
	frappe.get_doc(
		{
			"doctype": "Price List",
			"price_list_name": PRICE_LIST,
			"currency": currency,
			"selling": 1,
			"enabled": 1,
		}
	).insert()


def leaf_item_group():
	for name in ("Products", "Raw Material", "All Item Groups"):
		if frappe.db.exists("Item Group", name):
			return name
	return frappe.get_all("Item Group", pluck="name", limit=1)[0]


def ensure_item(item_code, item_name, is_stock_item):
	if frappe.db.exists("Item", item_code):
		return
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_name,
			"item_group": leaf_item_group(),
			"stock_uom": "Nos",
			"is_stock_item": is_stock_item,
			"is_sales_item": 1,
			"maintain_stock": is_stock_item,
			"valuation_rate": 50 if is_stock_item else 0,
		}
	).insert()


def ensure_item_price(item_code, rate):
	if frappe.db.exists("Item Price", {"item_code": item_code, "price_list": PRICE_LIST}):
		return
	frappe.get_doc(
		{
			"doctype": "Item Price",
			"item_code": item_code,
			"price_list": PRICE_LIST,
			"price_list_rate": rate,
			"selling": 1,
		}
	).insert()


def ensure_stock(item_code, warehouse, qty, rate):
	if (frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty") or 0) > 0:
		return
	entry = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"posting_date": nowdate(),
			"items": [
				{
					"item_code": item_code,
					"t_warehouse": warehouse,
					"qty": qty,
					"basic_rate": rate,
				}
			],
		}
	)
	entry.insert()
	entry.submit()


def ensure_customer():
	if frappe.db.exists("Customer", CUSTOMER):
		return
	group = frappe.db.get_single_value("Selling Settings", "customer_group") or frappe.get_all(
		"Customer Group", filters={"is_group": 0}, pluck="name", limit=1
	)[0]
	territory = frappe.db.get_single_value("Selling Settings", "territory") or frappe.get_all(
		"Territory", filters={"is_group": 0}, pluck="name", limit=1
	)[0]
	frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": CUSTOMER,
			"customer_type": "Individual",
			"customer_group": group,
			"territory": territory,
		}
	).insert()


def cash_account(company):
	account = frappe.db.get_value("Company", company.name, "default_cash_account")
	if account:
		return account
	return frappe.db.get_value(
		"Account",
		{"company": company.name, "account_type": "Cash", "is_group": 0},
		"name",
	)


def ensure_cash_mode_of_payment(company):
	if not frappe.db.exists("Mode of Payment", "Cash"):
		frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": "Cash", "type": "Cash"}).insert()
	mode = frappe.get_doc("Mode of Payment", "Cash")
	if any(row.company == company.name for row in mode.accounts):
		return
	mode.append("accounts", {"company": company.name, "default_account": cash_account(company)})
	mode.save()


def ensure_pos_profile(company, warehouse):
	if frappe.db.exists("POS Profile", POS_PROFILE):
		return
	abbr = company.abbr
	frappe.get_doc(
		{
			"doctype": "POS Profile",
			"name": POS_PROFILE,
			"company": company.name,
			"warehouse": warehouse,
			"customer": CUSTOMER,
			"currency": company.default_currency,
			"selling_price_list": PRICE_LIST,
			"write_off_account": frappe.db.get_value(
				"Account", {"company": company.name, "account_name": "Write Off"}, "name"
			)
			or f"Write Off - {abbr}",
			"write_off_cost_center": f"Main - {abbr}",
			"update_stock": 1,
			"allow_rate_change": 1,
			"allow_discount_change": 1,
			"payments": [{"mode_of_payment": "Cash", "default": 1}],
			"applicable_for_users": [{"user": "Administrator", "default": 1}],
		}
	).insert()


if __name__ == "__main__":
	main(sys.argv[1])
