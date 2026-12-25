# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

"""Shared utility functions for POS Prime API endpoints."""

import frappe
from frappe import _
from frappe.utils import flt


def _as_permission_list(permissions):
    if not permissions:
        return ("read",)
    if isinstance(permissions, str):
        return (permissions,)
    return tuple(permissions)


def validate_doctype_permissions(doctype, permissions="read", doc=None):
    """Require every requested permission on a doctype or document."""
    for permission_type in _as_permission_list(permissions):
        if not frappe.has_permission(doctype, ptype=permission_type, doc=doc):
            frappe.throw(
                _("You do not have {0} permission for {1}.").format(
                    permission_type, doctype
                ),
                frappe.PermissionError,
            )


def is_pos_manager():
    """Return whether the current user may operate on another user's shift/draft."""
    return frappe.session.user == "Administrator" or "System Manager" in frappe.get_roles(
        frappe.session.user
    )


def validate_document_owner(doc, owner_field="owner"):
    """Keep cashier-scoped records private unless the user is a system manager."""
    owner = doc.get(owner_field)
    if owner and owner != frappe.session.user and not is_pos_manager():
        frappe.throw(
            _("You can only access your own POS records."),
            frappe.PermissionError,
        )


def validate_pos_access(pos_profile=None, permissions="read", doctype="POS Invoice"):
    """Validate that the current user has POS access.

    Checks:
    1. User has read permission on POS Invoice, proving that the user is a POS user.
    2. User has the endpoint-specific permissions requested for ``doctype``.
    3. If pos_profile is provided, user is in the profile's applicable_for_users
       (or the list is empty, meaning all users are allowed).

    Raises frappe.PermissionError if not authorized.
    """
    if not frappe.has_permission("POS Invoice", ptype="read"):
        frappe.throw(
            "You do not have permission to access POS. "
            "Please contact your administrator to grant POS Invoice access.",
            frappe.PermissionError,
        )

    validate_doctype_permissions(doctype, permissions)

    if pos_profile:
        if not frappe.db.exists("POS Profile", pos_profile):
            frappe.throw(
                f"POS Profile '{pos_profile}' does not exist.",
                frappe.DoesNotExistError,
            )
        profile = frappe.get_doc("POS Profile", pos_profile)
        if profile.get("applicable_for_users") and len(profile.applicable_for_users) > 0:
            allowed_users = [u.user for u in profile.applicable_for_users]
            if frappe.session.user not in allowed_users:
                frappe.throw(
                    "You are not allowed to use this POS Profile.",
                    frappe.PermissionError,
                )


def validate_pos_document_access(
    doc,
    permissions="read",
    owner_field=None,
    pos_profile_field="pos_profile",
):
    """Validate POS membership, document permissions, profile scope, and ownership."""
    pos_profile = doc.get(pos_profile_field) if pos_profile_field else None
    validate_pos_access(pos_profile)
    validate_doctype_permissions(doc.doctype, permissions, doc=doc)
    if owner_field:
        validate_document_owner(doc, owner_field)


def validate_pos_invoice_mode():
    """Stop early when ERPNext is set to refuse POS Invoices.

    ERPNext v16 defaults POS Settings > Invoice Type to "Sales Invoice", which
    rejects every POS Prime sale. Older versions do not have the field.
    """
    if not frappe.get_meta("POS Settings").has_field("invoice_type"):
        return
    invoice_type = frappe.db.get_single_value("POS Settings", "invoice_type")
    if invoice_type != "POS Invoice":
        frappe.throw(
            _(
                "POS Prime needs POS Settings > Invoice Type to be 'POS Invoice', but it is '{0}'. "
                "Ask a manager to close any open POS shift, change this setting, and try again."
            ).format(invoice_type or _("not set")),
            title=_("Wrong POS Invoice Type"),
        )


def get_running_close(opening):
    """Return the background POS Closing Entry that owns this shift, if any."""
    closing_name = opening.get("pos_closing_entry")
    if not closing_name:
        return None
    return frappe.db.get_value(
        "POS Closing Entry",
        {"name": closing_name, "docstatus": 1},
        ["name", "status"],
        as_dict=True,
    )


def validate_cashier_shift(pos_profile):
    """Let a cashier bill only into their own open shift on this profile.

    ERPNext puts a bill into a closing by cashier, profile and time. A bill made
    by someone else, or after the closing collected its bills, is never closed.
    The row lock makes a running close and a running sale wait for each other.
    """
    filters = {"pos_profile": pos_profile, "status": "Open", "docstatus": 1}
    name = frappe.db.get_value(
        "POS Opening Entry", {**filters, "user": frappe.session.user}, "name"
    )
    if not name:
        other_user = frappe.db.get_value("POS Opening Entry", filters, "user")
        if other_user:
            frappe.throw(
                _(
                    "The open shift on POS Profile {0} belongs to {1}. "
                    "Use your own POS Profile and open your own shift."
                ).format(pos_profile, other_user),
                title=_("Not Your Shift"),
            )
        frappe.throw(
            _("Open a shift on POS Profile {0} before billing.").format(pos_profile),
            title=_("No Open Shift"),
        )

    opening = lock_opening_entry(name)
    if opening.status != "Open" or opening.docstatus != 1 or opening.pos_closing_entry:
        frappe.throw(
            _("This shift is being closed. Finish closing it and open a new shift before billing."),
            title=_("Shift Is Closing"),
        )


def lock_opening_entry(name):
    """Lock one shift and return its latest committed state."""
    rows = frappe.db.sql(
        """
        SELECT name, user, status, docstatus, pos_closing_entry
        FROM `tabPOS Opening Entry`
        WHERE name = %s
        FOR UPDATE
        """,
        (name,),
        as_dict=True,
    )
    if not rows:
        frappe.throw(_("Opening entry {0} does not exist").format(name))
    return rows[0]


REQUEST_ID_FIELD = "pos_prime_request_id"


def clean_request_id(request_id):
    """Validate the key a client sends so a repeated checkout makes one bill."""
    if not request_id:
        return None
    if not isinstance(request_id, str) or len(request_id) > 140:
        frappe.throw(_("Invalid checkout request ID."))
    return request_id.strip() or None


def get_invoice_for_request(request_id, pos_profile):
    """Return the submitted POS Invoice already made by this checkout, if any."""
    if not request_id:
        return None
    existing = frappe.db.get_value(
        "POS Invoice",
        {REQUEST_ID_FIELD: request_id},
        ["name", "owner", "pos_profile", "docstatus"],
        as_dict=True,
    )
    if not existing:
        return None
    if (
        existing.owner != frappe.session.user
        or existing.pos_profile != pos_profile
        or existing.docstatus != 1
    ):
        frappe.throw(_("This checkout request ID was already used."))
    return frappe.get_doc("POS Invoice", existing.name)


def safe_float(value, default=0):
    """Safely convert a value to float, returning default on failure."""
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def validate_pos_payment_accounts(
    profile,
    payments,
    *,
    company=None,
    currency=None,
    require_profile_membership=True,
    returns_only=False,
    require_enabled=True,
):
    """Validate POS payment modes against their company account mappings.

    ERPNext resolves a Mode of Payment account for the transaction company and
    permits that account in either the company currency or the transaction
    currency. Validate the same boundary before persisting a POS document so a
    bad mapping cannot surface later while the shift is being consolidated.
    """
    if isinstance(profile, str):
        profile = frappe.get_doc("POS Profile", profile)

    profile_company = profile.get("company")
    company = company or profile_company
    if not company or (profile_company and company != profile_company):
        frappe.throw(_("Payment company must match the selected POS Profile."))

    company_currency = frappe.db.get_value("Company", company, "default_currency")
    if not company_currency:
        frappe.throw(_("Company {0} has no default currency.").format(company))

    transaction_currency = currency or profile.get("currency") or company_currency
    allowed_currencies = [company_currency]
    if transaction_currency not in allowed_currencies:
        allowed_currencies.append(transaction_currency)

    profile_modes = {
        row.get("mode_of_payment")
        for row in profile.get("payments") or []
        if row.get("mode_of_payment")
        and (not returns_only or row.get("allow_in_returns"))
    }

    validated = {}
    for payment in payments or []:
        if isinstance(payment, str):
            mode_of_payment = payment
        else:
            amount = payment.get("amount")
            if amount is not None and not flt(amount):
                continue
            mode_of_payment = payment.get("mode_of_payment")

        if not mode_of_payment:
            frappe.throw(_("Every POS payment row must include a Mode of Payment."))

        if require_profile_membership and mode_of_payment not in profile_modes:
            if returns_only:
                frappe.throw(
                    _(
                        "Mode of Payment {0} is not allowed for returns in POS Profile {1}."
                    ).format(mode_of_payment, profile.name)
                )
            frappe.throw(
                _("Mode of Payment {0} is not configured in POS Profile {1}.").format(
                    mode_of_payment, profile.name
                )
            )

        payment_info = validated.get(mode_of_payment)
        if not payment_info:
            mode = frappe.db.get_value(
                "Mode of Payment",
                mode_of_payment,
                ["enabled", "type"],
                as_dict=True,
            )
            if not mode:
                frappe.throw(
                    _("Mode of Payment {0} does not exist.").format(mode_of_payment)
                )
            if require_enabled and not mode.get("enabled"):
                frappe.throw(
                    _("Mode of Payment {0} is disabled.").format(mode_of_payment)
                )

            account = frappe.db.get_value(
                "Mode of Payment Account",
                {"parent": mode_of_payment, "company": company},
                "default_account",
            )
            if not account:
                frappe.throw(
                    _("Mode of Payment {0} has no account for company {1}.").format(
                        mode_of_payment, company
                    )
                )

            account_info = frappe.db.get_value(
                "Account",
                account,
                ["company", "account_currency", "is_group", "disabled"],
                as_dict=True,
            )
            if not account_info:
                frappe.throw(
                    _("Mode of Payment {0} references missing account {1}.").format(
                        mode_of_payment, account
                    )
                )
            if account_info.get("company") != company:
                frappe.throw(
                    _("Account {0} does not belong to company {1}.").format(
                        account, company
                    )
                )
            if account_info.get("is_group"):
                frappe.throw(_("Payment account {0} must be a ledger account.").format(account))
            if account_info.get("disabled"):
                frappe.throw(_("Payment account {0} is disabled.").format(account))
            if account_info.get("account_currency") not in allowed_currencies:
                frappe.throw(
                    _("Account {0} is invalid. Account Currency must be {1}").format(
                        account, (" " + _("or") + " ").join(allowed_currencies)
                    )
                )

            payment_info = frappe._dict(
                {
                    "type": mode.get("type"),
                    "default_account": account,
                    "account_currency": account_info.get("account_currency"),
                }
            )
            validated[mode_of_payment] = payment_info

    return validated


def get_allowed_invoice_discount(profile, percentage=0, amount=0):
    """Validate invoice discounts and ignore client overrides when disabled."""
    if not getattr(profile, "allow_discount_change", 0):
        return 0, 0

    percentage = safe_float(percentage)
    amount = safe_float(amount)
    if not 0 <= percentage <= 100:
        frappe.throw(_("Invoice discount percentage must be between 0 and 100."))
    if amount < 0:
        frappe.throw(_("Invoice discount amount cannot be negative."))
    return percentage, amount


def build_item_dict(item_data, profile):
    """Build a POS Invoice Item dict from request data and POS Profile.

    Supports all POS Invoice Item fields including discount_amount,
    item_tax_template, margin, description, project, etc.
    """
    allow_rate_change = bool(getattr(profile, "allow_rate_change", 0))
    allow_discount_change = bool(getattr(profile, "allow_discount_change", 0))
    submitted_rate = safe_float(item_data.get("rate")) if allow_rate_change else 0
    price_list_rate = (
        safe_float(item_data.get("price_list_rate"), submitted_rate)
        if allow_rate_change
        else 0
    )
    discount_percentage = (
        safe_float(item_data.get("discount_percentage"))
        if allow_discount_change
        else 0
    )
    discount_amount = (
        safe_float(item_data.get("discount_amount"))
        if allow_discount_change
        else 0
    )

    if not 0 <= discount_percentage <= 100:
        frappe.throw(_("Item discount percentage must be between 0 and 100."))
    if discount_amount < 0:
        frappe.throw(_("Item discount amount cannot be negative."))

    effective_rate = submitted_rate
    engine_discount_percentage = discount_percentage
    if allow_rate_change:
        # ERPNext treats ``rate`` as the final per-unit rate; merely attaching a
        # discount field does not reduce totals. POS clients submit the original
        # unit rate, so derive the effective rate and preserve the list rate.
        if discount_percentage:
            effective_rate = price_list_rate * (1 - discount_percentage / 100)
        elif discount_amount:
            effective_rate = price_list_rate - discount_amount

        if effective_rate < -0.000001:
            frappe.throw(_("Item discount cannot exceed the item rate."))

        # ERPNext treats a zero rate as missing during set_missing_values(). A
        # full flat discount needs the equivalent 100% marker to remain zero.
        if (
            not engine_discount_percentage
            and discount_amount
            and price_list_rate > 0
            and abs(effective_rate) <= 0.000001
        ):
            engine_discount_percentage = 100

    item_dict = {
        "item_code": item_data.get("item_code"),
        "qty": item_data.get("qty", 1),
        "warehouse": item_data.get("warehouse") or profile.warehouse,
        "income_account": item_data.get("income_account") or profile.income_account,
        "cost_center": item_data.get("cost_center") or profile.cost_center,
    }

    # When rate changes are disabled, leave pricing to ERPNext instead of
    # trusting a client-supplied rate or list rate.
    if allow_rate_change:
        item_dict["price_list_rate"] = price_list_rate
        item_dict["rate"] = max(effective_rate, 0)
    if allow_discount_change:
        item_dict["discount_percentage"] = engine_discount_percentage

    # Flat discount amount (alternative to percentage)
    if allow_rate_change and allow_discount_change and discount_amount:
        item_dict["discount_amount"] = discount_amount

    # Item tax template
    if item_data.get("item_tax_template"):
        item_dict["item_tax_template"] = item_data["item_tax_template"]

    # Margin
    if allow_rate_change and item_data.get("margin_type"):
        item_dict["margin_type"] = item_data["margin_type"]
        item_dict["margin_rate_or_amount"] = item_data.get("margin_rate_or_amount", 0)

    # Serial/batch
    if item_data.get("serial_no"):
        item_dict["serial_no"] = item_data["serial_no"]
    if item_data.get("batch_no"):
        item_dict["batch_no"] = item_data["batch_no"]
    # serial_and_batch_bundle only exists in v15+ (not in v14)
    if item_data.get("serial_and_batch_bundle"):
        if frappe.get_meta("POS Invoice Item").has_field("serial_and_batch_bundle"):
            item_dict["serial_and_batch_bundle"] = item_data["serial_and_batch_bundle"]
    if item_data.get("use_serial_batch_fields") is not None:
        if frappe.get_meta("POS Invoice Item").has_field("use_serial_batch_fields"):
            item_dict["use_serial_batch_fields"] = item_data["use_serial_batch_fields"]

    # UOM
    if item_data.get("uom"):
        item_dict["uom"] = item_data["uom"]
    if item_data.get("conversion_factor"):
        item_dict["conversion_factor"] = item_data["conversion_factor"]

    # Description
    if item_data.get("description"):
        item_dict["description"] = item_data["description"]

    # Project (item-level)
    if item_data.get("project"):
        item_dict["project"] = item_data["project"]

    # Expense account (with profile fallback)
    expense_account = item_data.get("expense_account") or getattr(profile, "expense_account", None)
    if expense_account:
        item_dict["expense_account"] = expense_account

    # Weight
    if item_data.get("weight_per_unit"):
        item_dict["weight_per_unit"] = item_data["weight_per_unit"]
    if item_data.get("weight_uom"):
        item_dict["weight_uom"] = item_data["weight_uom"]

    return item_dict


def apply_item_discount_policy(invoice, source_items, profile):
    """Apply flat discounts to rate-locked rows using ERPNext-resolved prices."""
    if not getattr(profile, "allow_discount_change", 0) or getattr(
        profile, "allow_rate_change", 0
    ):
        return

    paid_items = [
        item
        for item in (invoice.get("items") or [])
        if not getattr(item, "is_free_item", 0)
    ]
    for index, item_data in enumerate(source_items):
        discount_percentage = safe_float(item_data.get("discount_percentage"))
        discount_amount = safe_float(item_data.get("discount_amount"))
        if discount_percentage or not discount_amount:
            continue
        if index >= len(paid_items):
            frappe.throw(_("Unable to apply the item discount to the priced row."))

        item = paid_items[index]
        price_list_rate = flt(item.get("price_list_rate"))
        if price_list_rate <= 0:
            price_list_rate = flt(item.get("rate"))
        if discount_amount > price_list_rate + 0.000001:
            frappe.throw(_("Item discount cannot exceed the item rate."))

        item.price_list_rate = price_list_rate
        item.rate = max(price_list_rate - discount_amount, 0)
        item.discount_amount = discount_amount
        item.discount_percentage = (
            discount_amount * 100 / price_list_rate if price_list_rate else 0
        )


def set_invoice_optional_fields(invoice, profile, **kwargs):
    """Set optional fields on a POS Invoice doc from keyword arguments.

    Only sets fields that are provided (non-None). Falls back to POS Profile
    values where appropriate.
    """
    # Address & contact
    if kwargs.get("customer_address"):
        invoice.customer_address = kwargs["customer_address"]
    if kwargs.get("shipping_address_name"):
        invoice.shipping_address_name = kwargs["shipping_address_name"]
    if kwargs.get("contact_person"):
        invoice.contact_person = kwargs["contact_person"]

    # Currency conversion
    if kwargs.get("conversion_rate"):
        invoice.conversion_rate = safe_float(kwargs["conversion_rate"])
    if kwargs.get("price_list_currency"):
        invoice.price_list_currency = kwargs["price_list_currency"]
    if kwargs.get("plc_conversion_rate"):
        invoice.plc_conversion_rate = safe_float(kwargs["plc_conversion_rate"])

    # Commission
    if kwargs.get("sales_partner"):
        invoice.sales_partner = kwargs["sales_partner"]
    if kwargs.get("commission_rate") is not None and kwargs.get("sales_partner"):
        invoice.commission_rate = safe_float(kwargs["commission_rate"])

    # Document details
    project = kwargs.get("project") or getattr(profile, "project", None)
    if project:
        invoice.project = project
    if kwargs.get("cost_center"):
        invoice.cost_center = kwargs["cost_center"]
    if kwargs.get("remarks"):
        invoice.remarks = kwargs["remarks"]
    if kwargs.get("po_no"):
        invoice.po_no = kwargs["po_no"]
    if kwargs.get("po_date"):
        invoice.po_date = kwargs["po_date"]

    # Posting date/time override
    if kwargs.get("set_posting_time"):
        invoice.set_posting_time = 1
        if kwargs.get("posting_date"):
            invoice.posting_date = kwargs["posting_date"]
        if kwargs.get("posting_time"):
            invoice.posting_time = kwargs["posting_time"]

    # Naming series
    if kwargs.get("naming_series"):
        invoice.naming_series = kwargs["naming_series"]

    # Shipping & terms
    if kwargs.get("shipping_rule"):
        invoice.shipping_rule = kwargs["shipping_rule"]
    tc = kwargs.get("tc_name") or getattr(profile, "tc_name", None)
    if tc:
        invoice.tc_name = tc
    if kwargs.get("terms"):
        invoice.terms = kwargs["terms"]

    # Printing
    lh = kwargs.get("letter_head") or getattr(profile, "letter_head", None)
    if lh:
        invoice.letter_head = lh
    ph = kwargs.get("select_print_heading") or getattr(profile, "select_print_heading", None)
    if ph:
        invoice.select_print_heading = ph
    if kwargs.get("group_same_items"):
        invoice.group_same_items = 1
    if kwargs.get("language"):
        invoice.language = kwargs["language"]

    # Payment terms & advances
    if kwargs.get("payment_terms_template"):
        invoice.payment_terms_template = kwargs["payment_terms_template"]
    if kwargs.get("allocate_advances_automatically"):
        invoice.allocate_advances_automatically = 1

    # Write-off
    if kwargs.get("write_off_amount"):
        invoice.write_off_amount = safe_float(kwargs["write_off_amount"])
    if kwargs.get("write_off_outstanding_amount_automatically"):
        invoice.write_off_outstanding_amount_automatically = 1

    # Debit account
    if kwargs.get("debit_to"):
        invoice.debit_to = kwargs["debit_to"]

    # Sales team
    if kwargs.get("sales_team"):
        for member in kwargs["sales_team"]:
            invoice.append("sales_team", member)


def set_campaign_from_profile(invoice, profile):
    """Set campaign field on invoice from POS Profile, handling v14/v15/v16 field rename."""
    # v16 renamed 'campaign' to 'utm_campaign' on both POS Profile and POS Invoice
    for field_name in ("utm_campaign", "campaign"):
        value = profile.get(field_name)
        if value:
            if frappe.get_meta("POS Invoice").has_field(field_name):
                setattr(invoice, field_name, value)
            break


def get_product_bundle_items(item_code):
    """Get component items for a Product Bundle. Returns [] if not a bundle."""
    if not frappe.db.exists("Product Bundle", {"new_item_code": item_code, "disabled": 0}):
        return []
    return frappe.get_all(
        "Product Bundle Item",
        filters={"parent": item_code, "parenttype": "Product Bundle"},
        fields=["item_code", "qty", "description"],
        order_by="idx asc",
    )


def validate_bundle_stock(item_code, qty, warehouse):
    """Validate that all components of a Product Bundle have sufficient stock.

    Raises frappe.ValidationError if any component has insufficient stock.
    """
    components = get_product_bundle_items(item_code)
    if not components:
        return  # Not a bundle, nothing to validate

    # Service/non-stock components do not require a Bin row.
    comp_codes = [c.item_code for c in components if flt(c.qty) > 0]
    stock_items = {
        row.name
        for row in frappe.get_all(
            "Item",
            filters={"name": ["in", comp_codes], "is_stock_item": 1},
            fields=["name"],
        )
    }
    if not stock_items:
        return

    bin_data = {
        r.item_code: r.actual_qty
        for r in frappe.get_all(
            "Bin",
            filters={"item_code": ["in", list(stock_items)], "warehouse": warehouse},
            fields=["item_code", "actual_qty"],
        )
    }

    for comp in components:
        if comp.item_code not in stock_items or flt(comp.qty) <= 0:
            continue

        from erpnext.stock.stock_ledger import is_negative_stock_allowed

        if is_negative_stock_allowed(item_code=comp.item_code):
            continue

        required_qty = flt(comp.qty) * flt(qty)
        available_qty = flt(bin_data.get(comp.item_code, 0)) - get_pos_reserved_qty(
            comp.item_code, warehouse
        )
        if required_qty > available_qty:
            frappe.throw(
                "Product Bundle {0}: Component {1} has insufficient stock. "
                "Available: {2}, Required: {3}".format(
                    item_code, comp.item_code, available_qty, required_qty
                )
            )


def get_bundle_availability(item_code, warehouse):
    """Calculate how many complete bundles can be fulfilled from component stock."""
    components = get_product_bundle_items(item_code)
    if not components:
        return 0

    comp_codes = [c.item_code for c in components if c.qty > 0]
    if not comp_codes:
        return 0

    # Batch fetch is_stock_item for all components in one query
    stock_items = {
        r.name
        for r in frappe.get_all(
            "Item",
            filters={"name": ["in", comp_codes], "is_stock_item": 1},
            fields=["name"],
        )
    }

    # Batch fetch actual_qty for all stock components in one query.
    bin_data = {
        r.item_code: r.actual_qty
        for r in frappe.get_all(
            "Bin",
            filters={"item_code": ["in", list(stock_items)], "warehouse": warehouse},
            fields=["item_code", "actual_qty"],
        )
    } if stock_items else {}

    min_bundles = float("inf")
    for comp in components:
        if comp.qty <= 0:
            continue
        if comp.item_code not in stock_items:
            continue
        from erpnext.stock.stock_ledger import is_negative_stock_allowed

        if is_negative_stock_allowed(item_code=comp.item_code):
            continue

        available_qty = flt(bin_data.get(comp.item_code, 0)) - get_pos_reserved_qty(
            comp.item_code, warehouse
        )
        possible = max(available_qty, 0) // flt(comp.qty)
        min_bundles = min(min_bundles, possible)

    # A bundle containing only service items is not stock constrained.
    return int(min_bundles) if min_bundles != float("inf") else 1000000


def get_pos_reserved_qty(item_code, warehouse):
    """Return submitted, unconsolidated POS reservations for an item.

    Product Bundle components live in ``Packed Item`` rather than
    ``POS Invoice Item``; both tables must be counted to prevent overselling.
    """
    if not item_code or not warehouse:
        return 0

    result = frappe.db.sql(
        """
        SELECT COALESCE(SUM(reserved.qty), 0)
        FROM (
            SELECT COALESCE(SUM(item.stock_qty), 0) AS qty
            FROM `tabPOS Invoice Item` item
            INNER JOIN `tabPOS Invoice` invoice ON invoice.name = item.parent
            WHERE item.docstatus = 1
              AND item.item_code = %(item_code)s
              AND item.warehouse = %(warehouse)s
              AND IFNULL(invoice.consolidated_invoice, '') = ''
            UNION ALL
            SELECT COALESCE(SUM(packed.qty), 0) AS qty
            FROM `tabPacked Item` packed
            INNER JOIN `tabPOS Invoice` invoice ON invoice.name = packed.parent
            WHERE packed.docstatus = 1
              AND packed.item_code = %(item_code)s
              AND packed.warehouse = %(warehouse)s
              AND IFNULL(invoice.consolidated_invoice, '') = ''
        ) reserved
        """,
        {"item_code": item_code, "warehouse": warehouse},
    )
    return flt(result[0][0]) if result else 0


def get_invoice_total(invoice):
    """Return the payable total using the document's rounding preference."""
    return flt(invoice.rounded_total or invoice.grand_total)


def set_pos_paid_amount(invoice):
    """Rebuild paid_amount using ERPNext's payment-plus-loyalty semantics."""
    conversion_rate = flt(invoice.get("conversion_rate")) or 1
    paid_amount = sum(flt(row.amount) for row in invoice.get("payments") or [])
    base_paid_amount = sum(
        flt(row.amount) * conversion_rate for row in invoice.get("payments") or []
    )
    if invoice.get("redeem_loyalty_points") and flt(invoice.get("loyalty_amount")):
        base_paid_amount += flt(invoice.loyalty_amount)
        paid_amount += flt(invoice.loyalty_amount) / conversion_rate

    invoice.paid_amount = flt(paid_amount)
    invoice.base_paid_amount = flt(base_paid_amount)


def set_pos_change_amount(invoice):
    """Set change from over-tender after all supplemental settlement is known."""
    if invoice.get("is_return"):
        return
    total = get_invoice_total(invoice)
    settled = (
        flt(invoice.get("paid_amount"))
        + flt(invoice.get("total_advance"))
        + flt(invoice.get("write_off_amount"))
    )
    invoice.change_amount = max(settled - total, 0)
    invoice.base_change_amount = flt(invoice.change_amount) * (
        flt(invoice.get("conversion_rate")) or 1
    )


def get_remaining_invoice_amount(invoice):
    """Return the amount still available for credit/loyalty/write-off settlement."""
    total = get_invoice_total(invoice)
    # ERPNext includes loyalty_amount in paid_amount during totals calculation.
    paid_applied = max(flt(invoice.paid_amount) - flt(invoice.change_amount), 0)
    supplemental = (
        max(flt(invoice.get("total_advance")), 0)
        + max(flt(invoice.get("write_off_amount")), 0)
    )
    return max(total - paid_applied - supplemental, 0)


def validate_supplemental_settlement(invoice):
    """Reject negative or over-applied non-cash settlement amounts."""
    if invoice.get("is_return"):
        return

    store_credit = flt(invoice.get("total_advance"))
    loyalty_amount = flt(invoice.get("loyalty_amount"))
    write_off_amount = flt(invoice.get("write_off_amount"))
    amounts = {
        _("Store credit"): store_credit,
        _("Loyalty redemption"): loyalty_amount,
        _("Write-off"): write_off_amount,
    }
    for label, amount in amounts.items():
        if amount < 0:
            frappe.throw(_("{0} cannot be negative.").format(label))

    # paid_amount already contains loyalty_amount in ERPNext v15.
    supplemental = store_credit + write_off_amount
    if not supplemental:
        return

    total = get_invoice_total(invoice)
    paid_applied = max(flt(invoice.paid_amount) - flt(invoice.change_amount), 0)
    if paid_applied + supplemental > total + 0.005:
        frappe.throw(
            _("Payments, loyalty, store credit, and write-off exceed the invoice total.")
        )


def configure_pos_settlement(invoice):
    """Teach POS full-payment validation about advances and write-offs."""
    supplemental = (
        flt(invoice.get("total_advance"))
        + flt(invoice.get("write_off_amount"))
    )
    has_loyalty = invoice.get("redeem_loyalty_points") and flt(
        invoice.get("loyalty_amount")
    )
    if (not supplemental and not has_loyalty) or invoice.get("is_return"):
        return

    # ERPNext v14 has no full-payment validation to extend.
    if not hasattr(invoice, "validate_full_payment"):
        return

    original_validate_full_payment = invoice.validate_full_payment

    def validate_full_payment():
        # SalesInvoice.before_save rebuilds paid_amount from payment rows. Put
        # loyalty back exactly once before POS validation on insert/submit.
        set_pos_paid_amount(invoice)
        partial_payment_allowed = frappe.db.get_value(
            "POS Profile", invoice.pos_profile, "allow_partial_payment"
        )
        if supplemental and invoice.docstatus == 1 and not partial_payment_allowed:
            effective_paid = (
                flt(invoice.paid_amount)
                - flt(invoice.change_amount)
                + flt(invoice.get("total_advance"))
                + flt(invoice.get("write_off_amount"))
            )
            if effective_paid + 0.005 < get_invoice_total(invoice):
                frappe.throw(_("Partial Payment in POS Invoice is not allowed."))
            return
        original_validate_full_payment()

    invoice.validate_full_payment = validate_full_payment


def format_invoice_response(invoice):
    """Format a POS Invoice doc into a comprehensive API response dict.

    Returns ALL relevant POS Invoice fields so the frontend has complete data.
    """
    return {
        # Identity
        "name": invoice.name,
        "naming_series": invoice.get("naming_series"),
        "status": invoice.status,
        "docstatus": invoice.docstatus,
        "owner": invoice.owner,
        "modified": str(invoice.modified) if invoice.modified else None,

        # Customer
        "customer": invoice.customer,
        "customer_name": invoice.customer_name,
        "tax_id": invoice.get("tax_id"),

        # Address & contact
        "customer_address": invoice.get("customer_address"),
        "address_display": invoice.get("address_display"),
        "contact_person": invoice.get("contact_person"),
        "contact_display": invoice.get("contact_display"),
        "contact_mobile": invoice.get("contact_mobile"),
        "contact_email": invoice.get("contact_email"),
        "territory": invoice.get("territory"),
        "shipping_address_name": invoice.get("shipping_address_name"),
        "shipping_address": invoice.get("shipping_address"),
        "company_address": invoice.get("company_address"),
        "company_address_display": invoice.get("company_address_display"),

        # Company & configuration
        "company": invoice.company,
        "pos_profile": invoice.pos_profile,
        "posting_date": str(invoice.posting_date),
        "posting_time": str(invoice.posting_time),
        "set_posting_time": invoice.get("set_posting_time"),
        "due_date": str(invoice.due_date) if invoice.get("due_date") else None,

        # Currency
        "currency": invoice.currency,
        "conversion_rate": invoice.get("conversion_rate"),
        "selling_price_list": invoice.get("selling_price_list"),
        "price_list_currency": invoice.get("price_list_currency"),
        "plc_conversion_rate": invoice.get("plc_conversion_rate"),

        # Totals
        "total_qty": invoice.get("total_qty"),
        "total": invoice.get("total"),
        "net_total": invoice.net_total,
        "grand_total": invoice.grand_total,
        "rounded_total": invoice.get("rounded_total"),
        "rounding_adjustment": invoice.get("rounding_adjustment"),
        "in_words": invoice.get("in_words"),

        # Base currency totals
        "base_total": invoice.get("base_total"),
        "base_net_total": invoice.get("base_net_total"),
        "base_grand_total": invoice.get("base_grand_total"),
        "base_rounded_total": invoice.get("base_rounded_total"),
        "base_rounding_adjustment": invoice.get("base_rounding_adjustment"),
        "base_in_words": invoice.get("base_in_words"),

        # Payment
        "paid_amount": invoice.paid_amount,
        "base_paid_amount": invoice.get("base_paid_amount"),
        "change_amount": invoice.change_amount,
        "base_change_amount": invoice.get("base_change_amount"),
        "outstanding_amount": invoice.get("outstanding_amount"),
        "total_advance": invoice.get("total_advance"),
        "account_for_change_amount": invoice.get("account_for_change_amount"),

        # Taxes
        "taxes_and_charges": invoice.get("taxes_and_charges"),
        "tax_category": invoice.get("tax_category"),
        "shipping_rule": invoice.get("shipping_rule"),
        "total_taxes_and_charges": invoice.get("total_taxes_and_charges"),
        "base_total_taxes_and_charges": invoice.get("base_total_taxes_and_charges"),

        # Discount
        "apply_discount_on": invoice.get("apply_discount_on"),
        "additional_discount_percentage": invoice.get("additional_discount_percentage"),
        "discount_amount": invoice.get("discount_amount"),
        "base_discount_amount": invoice.get("base_discount_amount"),
        "coupon_code": invoice.get("coupon_code"),

        # Loyalty
        "loyalty_points": invoice.get("loyalty_points"),
        "loyalty_amount": invoice.get("loyalty_amount"),
        "redeem_loyalty_points": invoice.get("redeem_loyalty_points"),
        "loyalty_program": invoice.get("loyalty_program"),
        "loyalty_redemption_account": invoice.get("loyalty_redemption_account"),
        "loyalty_redemption_cost_center": invoice.get("loyalty_redemption_cost_center"),

        # Return
        "is_return": invoice.is_return,
        "return_against": invoice.return_against,

        # Write-off
        "write_off_amount": invoice.get("write_off_amount"),
        "base_write_off_amount": invoice.get("base_write_off_amount"),
        "write_off_account": invoice.get("write_off_account"),
        "write_off_cost_center": invoice.get("write_off_cost_center"),

        # Commission
        "sales_partner": invoice.get("sales_partner"),
        "commission_rate": invoice.get("commission_rate"),
        "total_commission": invoice.get("total_commission"),

        # Document details
        "project": invoice.get("project"),
        "cost_center": invoice.get("cost_center"),
        "po_no": invoice.get("po_no"),
        "po_date": str(invoice.po_date) if invoice.get("po_date") else None,
        "remarks": invoice.get("remarks"),
        "campaign": invoice.get("campaign") or invoice.get("utm_campaign"),

        # Printing
        "letter_head": invoice.get("letter_head"),
        "select_print_heading": invoice.get("select_print_heading"),
        "group_same_items": invoice.get("group_same_items"),
        "language": invoice.get("language"),
        "print_format": invoice.get("print_format"),

        # Payment terms
        "payment_terms_template": invoice.get("payment_terms_template"),
        "allocate_advances_automatically": invoice.get("allocate_advances_automatically"),

        # Consolidated
        "consolidated_invoice": invoice.get("consolidated_invoice"),
        "is_discounted": invoice.get("is_discounted"),

        # Weight
        "total_net_weight": invoice.get("total_net_weight"),

        # Child tables
        "items": [format_invoice_item(item) for item in invoice.items],
        "payments": [
            {"mode_of_payment": p.mode_of_payment, "amount": p.amount}
            for p in invoice.payments
        ],
        "taxes": [
            {
                "charge_type": tax.charge_type,
                "account_head": tax.account_head,
                "description": tax.description,
                "rate": tax.rate,
                "tax_amount": tax.tax_amount,
                "total": tax.total,
                "base_tax_amount": tax.get("base_tax_amount"),
                "base_total": tax.get("base_total"),
            }
            for tax in invoice.taxes
        ],
    }


def format_invoice_item(item):
    """Format a single POS Invoice Item for API response."""
    return {
        "item_code": item.item_code,
        "item_name": item.item_name,
        "description": item.get("description"),
        "item_group": item.get("item_group"),
        "brand": item.get("brand"),
        "qty": item.qty,
        "stock_qty": item.get("stock_qty"),
        "rate": item.rate,
        "amount": item.amount,
        "price_list_rate": item.get("price_list_rate"),
        "pricing_rules": item.get("pricing_rules"),
        "base_rate": item.get("base_rate"),
        "base_amount": item.get("base_amount"),
        "net_rate": item.get("net_rate"),
        "net_amount": item.get("net_amount"),
        "uom": item.uom,
        "stock_uom": item.get("stock_uom"),
        "conversion_factor": item.get("conversion_factor"),
        "discount_percentage": item.discount_percentage,
        "discount_amount": item.get("discount_amount"),
        "margin_type": item.get("margin_type"),
        "margin_rate_or_amount": item.get("margin_rate_or_amount"),
        "rate_with_margin": item.get("rate_with_margin"),
        "item_tax_template": item.get("item_tax_template"),
        "item_tax_rate": item.get("item_tax_rate"),
        "is_free_item": item.get("is_free_item"),
        "serial_no": item.serial_no,
        "batch_no": item.batch_no,
        "serial_and_batch_bundle": item.get("serial_and_batch_bundle") if frappe.get_meta("POS Invoice Item").has_field("serial_and_batch_bundle") else None,
        "actual_qty": item.get("actual_qty"),
        "warehouse": item.get("warehouse"),
        "income_account": item.get("income_account"),
        "expense_account": item.get("expense_account"),
        "cost_center": item.get("cost_center"),
        "project": item.get("project"),
        "weight_per_unit": item.get("weight_per_unit"),
        "total_weight": item.get("total_weight"),
        "weight_uom": item.get("weight_uom"),
    }
