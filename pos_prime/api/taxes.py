# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

import frappe
from frappe import _
import json

from pos_prime.api._pricing import get_cart_rates
from pos_prime.api._utils import (
    apply_item_discount_policy,
    build_item_dict,
    get_allowed_invoice_discount,
    safe_float,
    validate_pos_access,
)


@frappe.whitelist()
def calculate_taxes(
    pos_profile,
    customer,
    items,
    additional_discount_percentage=0,
    discount_amount=0,
    apply_discount_on="Grand Total",
    coupon_code=None,
):
    """Calculate taxes using ERPNext's built-in tax engine.

    Creates a temporary POS Invoice in memory, sets missing values,
    and runs calculate_taxes_and_totals() without saving.
    """
    validate_pos_access(pos_profile, permissions="read", doctype="POS Invoice")

    try:
        if isinstance(items, str):
            items = json.loads(items)

        profile = frappe.get_doc("POS Profile", pos_profile)
        additional_discount_percentage, discount_amount = get_allowed_invoice_discount(
            profile, additional_discount_percentage, discount_amount
        )

        invoice = frappe.get_doc(
            {
                "doctype": "POS Invoice",
                "customer": customer,
                "company": profile.company,
                "pos_profile": pos_profile,
                "is_pos": 1,
                "selling_price_list": profile.selling_price_list or "Standard Selling",
                "currency": profile.currency
                or frappe.defaults.get_defaults().get("currency", "USD"),
                "set_warehouse": profile.warehouse,
                "update_stock": 0,  # Don't affect stock for calculation
                "taxes_and_charges": profile.taxes_and_charges or "",
                "apply_discount_on": apply_discount_on,
                "ignore_pricing_rule": 1 if profile.ignore_pricing_rule else 0,
            }
        )

        if additional_discount_percentage:
            invoice.additional_discount_percentage = safe_float(additional_discount_percentage)

        if discount_amount:
            invoice.discount_amount = safe_float(discount_amount)

        if coupon_code:
            # ERPNext's coupon_code field is a Link to Coupon Code doctype (expects
            # document name, e.g. "Save 20 Percent").  The frontend sends the
            # user-facing code (e.g. "SAVE20").  Resolve to the document name.
            coupon_name = frappe.db.get_value(
                "Coupon Code", {"coupon_code": coupon_code}, "name"
            )
            invoice.coupon_code = coupon_name or coupon_code

        # Tax category from profile
        if profile.tax_category:
            invoice.tax_category = profile.tax_category

        # Price rows by today's date, customer and unit. Rates typed by the
        # cashier and rates of held orders stay as they are.
        item_rates = []
        for index, (item_data, rate) in enumerate(
            zip(items, get_cart_rates(items, invoice.selling_price_list, customer), strict=True)
        ):
            if item_data.get("manual_rate") or rate is None:
                continue
            item_data["rate"] = item_data["price_list_rate"] = rate
            item_rates.append(
                {"item_index": index, "item_code": item_data.get("item_code"), "rate": rate}
            )

        # Add items with full field support
        for item_data in items:
            invoice.append("items", build_item_dict(item_data, profile))

        # Use ERPNext's built-in tax calculation
        invoice.set_missing_values()
        apply_item_discount_policy(invoice, items, profile)

        invoice.calculate_taxes_and_totals()

        # Apply transaction-level pricing rules (e.g. "Apply On: Transaction")
        if not profile.ignore_pricing_rule:
            from erpnext.accounts.doctype.pricing_rule.utils import (
                apply_pricing_rule_on_transaction,
            )

            apply_pricing_rule_on_transaction(invoice)

            # ERPNext bug: apply_pricing_rule_on_transaction doesn't check
            # coupon_code_based for product discounts (free items). Remove
            # free items added by coupon-code-based rules when no coupon is provided.
            if not coupon_code:
                to_remove = []
                for item in invoice.items:
                    if getattr(item, "is_free_item", 0) and getattr(item, "pricing_rules", None):
                        try:
                            rule_names = json.loads(item.pricing_rules)
                        except (TypeError, ValueError):
                            rule_names = [str(item.pricing_rules).strip('"')]
                        if isinstance(rule_names, str):
                            rule_names = [rule_names]
                        if any(
                            frappe.db.get_value(
                                "Pricing Rule", rule_name, "coupon_code_based"
                            )
                            for rule_name in rule_names
                        ):
                            to_remove.append(item)
                for item in to_remove:
                    invoice.remove(item)
                if to_remove:
                    invoice.calculate_taxes_and_totals()

        # Build tax rows
        taxes = []
        for tax in invoice.taxes:
            taxes.append(
                {
                    "charge_type": tax.charge_type,
                    "account_head": tax.account_head,
                    "description": tax.description,
                    "rate": tax.rate,
                    "tax_amount": tax.tax_amount,
                    "total": tax.total,
                }
            )

        # Extract pricing rule data from items
        pricing_rules = []
        free_items = []
        paid_item_index = 0
        for item in invoice.items:
            pr = getattr(item, "pricing_rules", None)
            is_free = getattr(item, "is_free_item", 0)
            if is_free:
                free_items.append({
                    "item_code": item.item_code,
                    "item_name": item.item_name,
                    "qty": item.qty,
                    "rate": item.rate,
                    "amount": item.amount,
                    "uom": item.uom or item.stock_uom,
                    "stock_uom": item.stock_uom,
                    "pricing_rules": pr or "",
                    "is_free_item": 1,
                })
            elif pr and pr not in ("[]", "[\n]", "null", ""):
                pricing_rules.append({
                    "item_index": paid_item_index,
                    "item_code": item.item_code,
                    "pricing_rules": pr,
                    "rate": item.rate,
                    "price_list_rate": item.price_list_rate,
                    "discount_percentage": item.discount_percentage or 0,
                    "discount_amount": item.discount_amount or 0,
                    "margin_type": item.margin_type or "",
                    "margin_rate_or_amount": item.margin_rate_or_amount or 0,
                    "rate_with_margin": item.rate_with_margin or 0,
                })
            if not is_free:
                paid_item_index += 1

        return {
            "net_total": invoice.net_total,
            "taxes": taxes,
            "total_taxes_and_charges": invoice.total_taxes_and_charges,
            "grand_total": invoice.grand_total,
            "rounded_total": invoice.rounded_total,
            "rounding_adjustment": invoice.rounding_adjustment,
            "discount_amount": invoice.discount_amount,
            "additional_discount_percentage": invoice.additional_discount_percentage,
            "apply_discount_on": invoice.apply_discount_on,
            "item_rates": item_rates,
            "pricing_rules": pricing_rules,
            "free_items": free_items,
        }
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "POS Prime: calculate_taxes failed")
        frappe.throw(_("Failed to calculate taxes: {0}").format(str(e)))


@frappe.whitelist()
def validate_coupon_code(coupon_code, customer=None, pos_profile=None):
    """Validate a coupon code and return its details if valid.

    Matches against the `coupon_code` field (the code the user enters),
    not the document `name` (which is based on `coupon_name`).
    """
    validate_pos_access(pos_profile or None)

    if not coupon_code:
        frappe.throw(_("Coupon code is required"))

    coupon = frappe.db.get_value(
        "Coupon Code",
        {"coupon_code": coupon_code},
        [
            "name",
            "coupon_name",
            "coupon_code",
            "coupon_type",
            "pricing_rule",
            "valid_from",
            "valid_upto",
            "used",
            "maximum_use",
            "customer",
        ],
        as_dict=True,
    )

    if not coupon:
        frappe.throw(_("Invalid coupon code"))

    today = frappe.utils.today()
    if coupon.valid_from and frappe.utils.getdate(coupon.valid_from) > frappe.utils.getdate(today):
        frappe.throw(_("Coupon code is not yet valid"))

    if coupon.valid_upto and frappe.utils.getdate(coupon.valid_upto) < frappe.utils.getdate(today):
        frappe.throw(_("Coupon code has expired"))

    if coupon.maximum_use and coupon.used >= coupon.maximum_use:
        frappe.throw(_("Coupon code usage limit exceeded"))

    if coupon.customer and customer and coupon.customer != customer:
        frappe.throw(_("This coupon is not valid for the selected customer"))

    # Check that the linked pricing rule exists and is active
    if coupon.pricing_rule:
        pr_disabled = frappe.db.get_value("Pricing Rule", coupon.pricing_rule, "disable")
        if pr_disabled:
            frappe.throw(_("The pricing rule linked to this coupon is disabled"))

    return {
        "name": coupon.name,
        "coupon_code": coupon.coupon_code,
        "coupon_name": coupon.coupon_name,
        "coupon_type": coupon.coupon_type,
        "pricing_rule": coupon.pricing_rule,
    }
