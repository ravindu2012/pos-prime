# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

import frappe
from frappe.utils import flt, getdate, nowdate


def get_item_prices(item_codes, price_list, customer=None):
    """Return the prices usable today, best first, grouped by item.

    Prices that have not started, have ended, or belong to another customer, a
    supplier or one batch are left out. The customer's own price comes first,
    then the price that started last.
    """
    item_codes = list(set(item_codes))
    if not item_codes:
        return {}

    today = getdate(nowdate())
    prices = {}
    for row in frappe.get_all(
        "Item Price",
        filters={"item_code": ["in", item_codes], "price_list": price_list, "selling": 1},
        fields=[
            "item_code",
            "uom",
            "price_list_rate",
            "customer",
            "supplier",
            "batch_no",
            "packing_unit",
            "valid_from",
            "valid_upto",
            "creation",
        ],
    ):
        if (
            row.supplier
            or row.batch_no
            or flt(row.packing_unit) > 1
            or (row.customer and row.customer != customer)
            or (row.valid_from and getdate(row.valid_from) > today)
            or (row.valid_upto and getdate(row.valid_upto) < today)
        ):
            continue
        prices.setdefault(row.item_code, []).append(row)

    for rows in prices.values():
        rows.sort(
            key=lambda row: (
                bool(row.customer),
                getdate(row.valid_from or "1900-01-01"),
                row.creation,
            ),
            reverse=True,
        )
    return prices


def pick_rate(prices, uom, stock_uom, conversion_factor=1):
    """Return the rate for one ``uom``, or None when the item has no price.

    A price set for that unit wins. Otherwise the stock unit price is multiplied
    by the number of stock units inside. A customer's own price beats a general
    price in either unit, as in ERPNext.
    """
    uom = uom or stock_uom
    usable = [row for row in prices or [] if (row.uom or stock_uom) in (uom, stock_uom)]
    if not usable:
        return None
    own = [row for row in usable if row.customer]
    candidates = own or usable
    row = next((row for row in candidates if (row.uom or stock_uom) == uom), candidates[0])
    if (row.uom or stock_uom) == uom:
        return flt(row.price_list_rate)
    return flt(row.price_list_rate) * (flt(conversion_factor) or 1)


def get_cart_rates(items, price_list, customer=None):
    """Return today's price for each cart row, or None where nothing is priced."""
    item_codes = [item.get("item_code") for item in items]
    prices = get_item_prices(item_codes, price_list, customer)
    stock_uoms = dict(
        frappe.get_all(
            "Item",
            filters={"item_code": ["in", list(set(item_codes))]},
            fields=["item_code", "stock_uom"],
            as_list=True,
        )
    )
    return [
        pick_rate(
            prices.get(item.get("item_code")),
            item.get("uom"),
            stock_uoms.get(item.get("item_code")),
            item.get("conversion_factor"),
        )
        for item in items
    ]
