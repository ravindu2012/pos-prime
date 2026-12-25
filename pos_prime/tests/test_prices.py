# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

import frappe
from frappe.utils import add_days, nowdate

from pos_prime.api.drafts import load_draft_invoice, save_draft_invoice
from pos_prime.api.items import get_items, search_barcode
from pos_prime.api.taxes import calculate_taxes
from pos_prime.tests.counter import CUSTOMER, ITEM, CounterTestCase, ensure_item, insert, leaf

BOX_ITEM = "COUNTER-TEST-BOX-ITEM"


class TestPrices(CounterTestCase):
	def add_price(self, rate, item_code=ITEM, **values):
		return insert(
			{
				"doctype": "Item Price",
				"item_code": item_code,
				"price_list": "Standard Selling",
				"price_list_rate": rate,
				"selling": 1,
				**values,
			}
		)

	def catalog_rate(self):
		items = get_items(pos_profile=self.profile.name, search_term=ITEM)["items"]
		return next(item["rate"] for item in items if item["item_code"] == ITEM)

	def cart_rate(self, customer=CUSTOMER, **values):
		row = {"item_code": ITEM, "qty": 1, "rate": 100, "uom": "Nos", **values}
		return calculate_taxes(self.profile.name, customer, [row])["grand_total"]

	def test_future_and_ended_prices_are_not_used(self):
		self.add_price(150, valid_from=add_days(nowdate(), 5))
		self.add_price(70, valid_from=add_days(nowdate(), -9), valid_upto=add_days(nowdate(), -2))
		self.assertEqual(self.catalog_rate(), 100)
		self.assertEqual(self.cart_rate(), 100)

	def test_newest_running_price_wins(self):
		self.add_price(120, valid_from=nowdate(), valid_upto=add_days(nowdate(), 5))
		self.assertEqual(self.catalog_rate(), 120)
		self.assertEqual(self.cart_rate(), 120)

	def test_customer_price_is_only_for_that_customer(self):
		other = insert(
			{
				"doctype": "Customer",
				"customer_name": "Counter Other Customer",
				"customer_type": "Individual",
				"customer_group": leaf("Customer Group"),
				"territory": leaf("Territory"),
			}
		).name
		self.add_price(60, customer=other)
		self.assertEqual(self.catalog_rate(), 100)
		self.assertEqual(self.cart_rate(), 100)
		self.assertEqual(self.cart_rate(customer=other), 60)

	def test_typed_rate_is_kept(self):
		self.assertEqual(self.cart_rate(rate=80, manual_rate=True), 80)

	def make_box_item(self):
		return ensure_item(
			BOX_ITEM,
			10,
			uoms=[{"uom": "Nos", "conversion_factor": 1}, {"uom": "Box", "conversion_factor": 12}],
			barcodes=[{"barcode": "BOX-12-TEST", "uom": "Box"}, {"barcode": "PIECE-TEST", "uom": "Nos"}],
		)

	def test_box_barcode_costs_a_full_box(self):
		self.make_box_item()
		scan = search_barcode("BOX-12-TEST", self.profile.name)
		self.assertEqual((scan["barcode_uom"], scan["barcode_conversion_factor"], scan["rate"]), ("Box", 12, 120))
		self.assertEqual(search_barcode("PIECE-TEST", self.profile.name)["rate"], 10)

		self.open_shift()
		row = {"item_code": BOX_ITEM, "qty": 1, "rate": scan["rate"], "uom": "Box", "conversion_factor": 12}
		bill = self.sell(paid=120, items=[row])
		self.assertEqual((bill["grand_total"], bill["items"][0]["stock_qty"]), (120, 12))

	def test_box_price_beats_piece_price(self):
		self.make_box_item()
		self.add_price(99, item_code=BOX_ITEM, uom="Box")
		self.assertEqual(search_barcode("BOX-12-TEST", self.profile.name)["rate"], 99)
		self.assertEqual(search_barcode("PIECE-TEST", self.profile.name)["rate"], 10)

	def test_held_order_marks_its_free_item(self):
		self.open_shift()
		insert(
			{
				"doctype": "Pricing Rule",
				"title": "Counter Test B1G1",
				"apply_on": "Item Code",
				"items": [{"item_code": ITEM}],
				"selling": 1,
				"company": self.company.name,
				"currency": self.company.default_currency,
				"price_or_product_discount": "Product",
				"same_item": 1,
				"free_qty": 1,
				"min_qty": 1,
				"valid_from": nowdate(),
			}
		)
		items = [{"item_code": ITEM, "qty": 1, "rate": 100}]
		draft = save_draft_invoice(customer=CUSTOMER, pos_profile=self.profile.name, items=items)
		loaded = load_draft_invoice(draft["name"])["items"]
		# The cart drops free rows on resume, because pricing rules add them again.
		self.assertEqual([bool(row["is_free_item"]) for row in loaded], [False, True])
		paid = [row for row in loaded if not row["is_free_item"]]
		totals = calculate_taxes(self.profile.name, CUSTOMER, paid)
		self.assertEqual([row["qty"] for row in totals["free_items"]], [1])
