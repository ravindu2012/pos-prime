# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

import erpnext
import frappe
from frappe import _
from frappe.utils import add_to_date, escape_html, flt, now_datetime, validate_email_address
import json

from pos_prime.api._utils import (
    build_item_dict,
    format_invoice_response,
    get_invoice_total,
    validate_cashier_shift,
    validate_pos_access,
    validate_pos_document_access,
    validate_pos_payment_accounts,
    set_campaign_from_profile,
)


def _format_order_response(invoice):
    """Add stable source-row and tracking metadata to an invoice response."""
    response = format_invoice_response(invoice)
    tracking_by_item = {}

    for item, item_response in zip(invoice.items, response.get("items", []), strict=False):
        if item.item_code not in tracking_by_item:
            tracking_by_item[item.item_code] = frappe.get_cached_value(
                "Item",
                item.item_code,
                ["has_serial_no", "has_batch_no"],
                as_dict=True,
            ) or {}

        tracking = tracking_by_item[item.item_code]
        item_response.update(
            {
                "name": item.name,
                "source_row_name": item.get("pos_invoice_item") or item.name,
                "pos_invoice_item": item.get("pos_invoice_item"),
                "use_serial_batch_fields": item.get("use_serial_batch_fields") or 0,
                "has_serial_no": item.get("has_serial_no")
                or tracking.get("has_serial_no")
                or 0,
                "has_batch_no": item.get("has_batch_no")
                or tracking.get("has_batch_no")
                or 0,
            }
        )

    return response


def _parse_list(value, label):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            frappe.throw(_("{0} must be valid JSON.").format(label))

    if not isinstance(value, list):
        frappe.throw(_("{0} must be a list.").format(label))

    return value


def _normalise_serial_nos(value):
    if not value:
        return []
    if isinstance(value, list | tuple):
        serial_nos = value
    else:
        serial_nos = str(value).replace(",", "\n").splitlines()
    return [str(serial_no).strip() for serial_no in serial_nos if str(serial_no).strip()]


def _get_source_tracking(source_row_name):
    item_meta = frappe.get_meta("POS Invoice Item")
    fields = [
        fieldname
        for fieldname in (
            "serial_and_batch_bundle",
            "use_serial_batch_fields",
            "serial_no",
            "batch_no",
        )
        if item_meta.has_field(fieldname)
    ]
    if not fields:
        return {}
    return frappe.db.get_value(
        "POS Invoice Item", source_row_name, fields, as_dict=True
    ) or {}


def _validate_serial_selection(invoice_item, requested_item, requested_qty):
    """Validate legacy serial fields without overriding v15 bundle returns."""
    available_serials = _normalise_serial_nos(invoice_item.get("serial_no"))
    if not available_serials:
        if requested_item.get("serial_no"):
            frappe.throw(
                _("Serial numbers cannot be changed for item {0}.").format(
                    invoice_item.item_code
                )
            )
        return

    requested_serials = _normalise_serial_nos(requested_item.get("serial_no"))
    if not requested_serials:
        requested_serials = available_serials

    if len(requested_serials) != len(set(requested_serials)):
        frappe.throw(
            _("Duplicate serial numbers were selected for item {0}.").format(
                invoice_item.item_code
            )
        )

    unknown_serials = set(requested_serials) - set(available_serials)
    if unknown_serials:
        frappe.throw(
            _("Serial number {0} was not sold on this invoice row.").format(
                sorted(unknown_serials)[0]
            )
        )

    stock_qty = abs(flt(requested_qty) * flt(invoice_item.conversion_factor or 1))
    expected_count = round(stock_qty)
    if abs(stock_qty - expected_count) > 0.000001:
        frappe.throw(
            _("Return quantity for serialized item {0} must resolve to a whole number.").format(
                invoice_item.item_code
            )
        )
    if len(requested_serials) != expected_count:
        frappe.throw(
            _("Select {0} serial number(s) for item {1}.").format(
                expected_count, invoice_item.item_code
            )
        )

    invoice_item.serial_no = "\n".join(requested_serials)


def _apply_return_item_selection(invoice, requested_items):
    """Apply return quantities by original child-row identity."""
    requested_by_source_row = {}
    for requested_item in requested_items:
        if not isinstance(requested_item, dict):
            frappe.throw(_("Each return item must be an object."))

        source_row_name = requested_item.get("source_row_name") or requested_item.get(
            "pos_invoice_item"
        )
        if not source_row_name:
            frappe.throw(_("Every return item must include its original invoice row."))
        if source_row_name in requested_by_source_row:
            frappe.throw(
                _("Invoice row {0} was included more than once.").format(source_row_name)
            )
        requested_by_source_row[source_row_name] = requested_item

    invoice_rows = {}
    for invoice_item in invoice.items:
        source_row_name = invoice_item.get("pos_invoice_item")
        if not source_row_name:
            frappe.throw(
                _("Return invoice row {0} is not linked to its source invoice.").format(
                    invoice_item.idx
                )
            )
        invoice_rows[source_row_name] = invoice_item

    unknown_rows = set(requested_by_source_row) - set(invoice_rows)
    if unknown_rows:
        frappe.throw(
            _("Invoice row {0} is not available for return.").format(
                sorted(unknown_rows)[0]
            )
        )

    selected_rows = []
    for source_row_name, invoice_item in invoice_rows.items():
        requested_item = requested_by_source_row.get(source_row_name)
        if not requested_item:
            continue

        requested_qty = flt(requested_item.get("qty"))
        if requested_qty > 0:
            frappe.throw(
                _("Return quantity for item {0} must be zero or negative.").format(
                    invoice_item.item_code
                )
            )
        if requested_qty == 0:
            continue

        maximum_qty = abs(flt(invoice_item.qty))
        if abs(requested_qty) > maximum_qty + 0.000001:
            frappe.throw(
                _("Return quantity for item {0} cannot exceed {1}.").format(
                    invoice_item.item_code, maximum_qty
                )
            )

        source_tracking = _get_source_tracking(source_row_name)
        bundle_only = bool(
            source_tracking.get("serial_and_batch_bundle")
            and not source_tracking.get("use_serial_batch_fields")
        )
        if bundle_only and abs(abs(requested_qty) - maximum_qty) > 0.000001:
            frappe.throw(
                _(
                    "Item {0} uses a Serial and Batch Bundle and must be returned as a full invoice row."
                ).format(invoice_item.item_code)
            )
        if bundle_only and (
            requested_item.get("serial_no") or requested_item.get("batch_no")
        ):
            frappe.throw(
                _("Serial or batch allocation cannot be changed for item {0}.").format(
                    invoice_item.item_code
                )
            )

        requested_batch = requested_item.get("batch_no")
        if invoice_item.get("batch_no") and requested_batch not in (
            None,
            "",
            invoice_item.batch_no,
        ):
            frappe.throw(
                _("Batch number cannot be changed for item {0}.").format(
                    invoice_item.item_code
                )
            )
        _validate_serial_selection(invoice_item, requested_item, requested_qty)
        invoice_item.qty = requested_qty
        selected_rows.append(invoice_item)

    if not selected_rows:
        frappe.throw(_("At least one item with a non-zero quantity is required."))

    invoice.set("items", selected_rows)


def _get_submitted_returns(source):
    names = frappe.get_all(
        "POS Invoice",
        filters={"return_against": source.name, "is_return": 1, "docstatus": 1},
        pluck="name",
    )
    return [frappe.get_doc("POS Invoice", name) for name in names]


def _share_flat_discount(invoice, source, previous_returns):
    """Give each part return its own share of a flat invoice discount.

    ERPNext copies the whole discount to every return. The return that
    completes the bill takes what is left, so rounding never loses a cent.
    """
    if not flt(source.discount_amount) or flt(source.additional_discount_percentage):
        return

    returned_qty = {}
    for document in [*previous_returns, invoice]:
        for item in document.items:
            row = item.get("pos_invoice_item")
            returned_qty[row] = returned_qty.get(row, 0) + abs(flt(item.qty))

    source_rows = {item.name: item for item in source.items}
    if all(
        abs(flt(item.qty)) - returned_qty.get(name, 0) <= 0.000001
        for name, item in source_rows.items()
    ):
        used = sum(abs(flt(document.discount_amount)) for document in previous_returns)
        share = flt(source.discount_amount) - used
    else:
        source_amount = sum(flt(item.amount) for item in source.items)
        selected_amount = 0
        for item in invoice.items:
            source_item = source_rows.get(item.get("pos_invoice_item"))
            if source_item and flt(source_item.qty):
                selected_amount += (
                    flt(source_item.amount) * abs(flt(item.qty)) / flt(source_item.qty)
                )
        share = (
            flt(source.discount_amount) * selected_amount / source_amount
            if source_amount
            else 0
        )

    invoice.additional_discount_percentage = 0
    invoice.discount_amount = -flt(share, invoice.precision("discount_amount"))


def _supports_partial_refund():
    """ERPNext v14 rejects a POS return that pays back less than its total."""
    return int(erpnext.__version__.split(".")[0]) >= 15


def _get_return_refund(invoice, source, previous_returns):
    """Return the money to hand back, as a negative amount.

    The return first reduces what the customer still owes. Only the money paid
    beyond the value of the goods they keep goes back, and never more than the
    cash, card or bank amount taken on this bill.
    """
    received = sum(flt(row.amount) for row in source.payments) - flt(source.change_amount)
    settled = (
        received
        + flt(source.get("total_advance"))
        + flt(source.get("write_off_amount"))
    )
    if source.get("redeem_loyalty_points"):
        settled += flt(source.get("loyalty_amount")) / (flt(source.conversion_rate) or 1)

    refunded = sum(
        abs(flt(row.amount)) for document in previous_returns for row in document.payments
    )
    return_total = abs(get_invoice_total(invoice))
    kept_value = (
        get_invoice_total(source)
        - sum(abs(get_invoice_total(document)) for document in previous_returns)
        - return_total
    )
    refund = min(
        return_total,
        received - refunded,
        settled - refunded - max(kept_value, 0),
    )
    refund = flt(max(refund, 0), invoice.precision("grand_total"))
    if refund < return_total and not _supports_partial_refund():
        frappe.throw(
            _(
                "Only {0} of this {1} return was paid, and this ERPNext version cannot refund less than "
                "the returned value. Close the shift and return the Sales Invoice in ERPNext instead."
            ).format(refund, return_total)
        )
    return -refund


def _fit_draft_payments(invoice, refund):
    """Shrink the payment rows ERPNext copied from the bill to the real refund."""
    remaining = abs(refund)
    conversion_rate = flt(invoice.conversion_rate) or 1
    for row in invoice.payments:
        amount = min(abs(flt(row.amount)), remaining)
        remaining -= amount
        row.amount = -amount
        row.base_amount = -flt(amount * conversion_rate)
    invoice.paid_amount = refund
    invoice.base_paid_amount = flt(refund * conversion_rate)


def _make_return_draft(source):
    """Map the rows that are still left to return, with a safe discount and refund."""
    try:
        from erpnext.accounts.doctype.pos_invoice.pos_invoice import make_sales_return
    except ImportError:
        frappe.throw(_("Return invoice creation is not supported in this ERPNext version."))

    invoice = make_sales_return(source.name)
    rows = [item for item in invoice.items if flt(item.qty)]
    if not rows:
        frappe.throw(_("All items of invoice {0} are already returned.").format(source.name))
    invoice.set("items", rows)

    previous_returns = _get_submitted_returns(source)
    _share_flat_discount(invoice, source, previous_returns)
    invoice.calculate_taxes_and_totals()
    if not invoice.payments:
        profile = frappe.get_doc("POS Profile", source.pos_profile)
        mode = next(
            (row.mode_of_payment for row in profile.payments if row.get("allow_in_returns")),
            profile.payments[0].mode_of_payment,
        )
        invoice.append("payments", {"mode_of_payment": mode, "amount": 0})
    _fit_draft_payments(invoice, _get_return_refund(invoice, source, previous_returns))
    return invoice


def _get_allowed_return_payment(profile, mode_of_payment):
    if not mode_of_payment:
        frappe.throw(_("Select a refund method."))

    allowed_modes = {
        row.mode_of_payment
        for row in profile.get("payments") or []
        if row.get("allow_in_returns")
    }
    if mode_of_payment not in allowed_modes:
        frappe.throw(
            _("Mode of Payment {0} is not allowed for returns in POS Profile {1}.").format(
                mode_of_payment, profile.name
            )
        )

    return mode_of_payment


def _get_requested_payment_mode(payments):
    payments = _parse_list(payments, _("Payments"))
    if len(payments) != 1 or not isinstance(payments[0], dict):
        frappe.throw(_("Select exactly one refund method."))
    return payments[0].get("mode_of_payment")


def _set_return_payment(invoice, mode_of_payment, profile=None, get_refund=None):
    """Set the refund from ERPNext's calculated total, never client arithmetic.

    ``get_refund`` limits a linked return to the money the customer paid.
    """
    invoice.calculate_taxes_and_totals()
    invoice_total = flt(invoice.rounded_total) or flt(invoice.grand_total)
    if invoice_total > 0:
        frappe.throw(_("A return invoice cannot have a positive total."))
    if get_refund:
        invoice_total = get_refund(invoice)

    profile = profile or frappe.get_doc("POS Profile", invoice.pos_profile)
    if invoice_total:
        payment_info = validate_pos_payment_accounts(
            profile,
            [{"mode_of_payment": mode_of_payment, "amount": invoice_total}],
            company=invoice.company,
            currency=invoice.currency,
            returns_only=True,
        )[mode_of_payment]
    else:
        # A zero-total return needs ERPNext's placeholder row but posts no
        # payment GL. Resolve the current mapping without applying a currency
        # rule to an account that will not be used.
        from erpnext.accounts.doctype.sales_invoice.sales_invoice import (
            get_mode_of_payment_info,
        )

        payment_rows = get_mode_of_payment_info(mode_of_payment, invoice.company)
        if not payment_rows:
            frappe.throw(
                _("Mode of Payment {0} has no account for company {1}.").format(
                    mode_of_payment, invoice.company
                )
            )
        payment_info = payment_rows[0]
    base_amount = flt(invoice_total * flt(invoice.conversion_rate or 1))
    invoice.set("payments", [])
    invoice.append(
        "payments",
        {
            "mode_of_payment": mode_of_payment,
            "type": payment_info.get("type"),
            "account": payment_info.get("default_account")
            or payment_info.get("account"),
            "default": payment_info.get("default") or 0,
            "amount": invoice_total,
            "base_amount": base_amount,
        },
    )
    invoice.paid_amount = invoice_total
    invoice.base_paid_amount = base_amount
    invoice.change_amount = 0
    invoice.base_change_amount = 0


def _resync_return_payment(invoice, mode_of_payment, profile=None, get_refund=None):
    expected_total = (
        get_refund(invoice)
        if get_refund
        else flt(invoice.rounded_total) or flt(invoice.grand_total)
    )
    current_amount = flt(invoice.payments[0].amount) if len(invoice.payments) == 1 else 0
    if flt(invoice.paid_amount) != expected_total or current_amount != expected_total:
        _set_return_payment(invoice, mode_of_payment, profile, get_refund)
        invoice.save()


def _validate_manual_return_item(item_data):
    if not isinstance(item_data, dict):
        frappe.throw(_("Each return item must be an object."))

    item_code = item_data.get("item_code")
    qty = flt(item_data.get("qty"))
    rate = flt(item_data.get("rate"))
    if not item_code:
        frappe.throw(_("Item code is required for every return row."))
    if qty <= 0:
        frappe.throw(
            _("Quantity for item {0} must be greater than zero.").format(item_code)
        )
    if rate < 0:
        frappe.throw(_("Rate for item {0} cannot be negative.").format(item_code))

    tracking = frappe.get_cached_value(
        "Item",
        item_code,
        ["has_serial_no", "has_batch_no"],
        as_dict=True,
    )
    if not tracking:
        frappe.throw(_("Item {0} does not exist.").format(item_code))
    if tracking.has_serial_no:
        frappe.throw(
            _(
                "Serialized item {0} must be returned from Past Orders so its original serial numbers can be verified."
            ).format(item_code)
        )
    if tracking.has_batch_no:
        batch_no = item_data.get("batch_no")
        if not batch_no:
            frappe.throw(_("Batch number is required for item {0}.").format(item_code))
        if not frappe.db.exists("Batch", {"name": batch_no, "item": item_code}):
            frappe.throw(
                _("Batch {0} does not belong to item {1}.").format(
                    batch_no, item_code
                )
            )
        item_data["use_serial_batch_fields"] = 1

    return qty, rate


@frappe.whitelist()
def get_past_orders(pos_profile, search_term="", status="", limit=20, start=0):
    """Get paginated list of past POS Invoices with search/filter."""
    validate_pos_access(pos_profile)

    try:
        filters = {
            "pos_profile": pos_profile,
        }

        if status == "Paid":
            filters["docstatus"] = 1
            filters["is_return"] = 0
            filters["outstanding_amount"] = ["<=", 0]
        elif status == "Return":
            filters["docstatus"] = 1
            filters["is_return"] = 1
        elif status == "Draft":
            filters["docstatus"] = 0
        elif status == "Consolidated":
            filters["docstatus"] = 1
            filters["status"] = "Consolidated"
        else:
            # All -- no extra filter
            pass

        or_filters = {}
        if search_term:
            search = f"%{search_term}%"
            or_filters = {
                "name": ["like", search],
                "customer_name": ["like", search],
                "customer": ["like", search],
            }

        orders = frappe.get_list(
            "POS Invoice",
            filters=filters,
            or_filters=or_filters if or_filters else None,
            fields=[
                "name",
                "customer",
                "customer_name",
                "grand_total",
                "net_total",
                "paid_amount",
                "posting_date",
                "posting_time",
                "status",
                "docstatus",
                "is_return",
                "return_against",
                "owner",
                "modified",
                "currency",
                "total_qty",
                "rounded_total",
                "change_amount",
                "outstanding_amount",
                "total_taxes_and_charges",
                "discount_amount",
                "additional_discount_percentage",
                "write_off_amount",
                "loyalty_points",
                "loyalty_amount",
                "coupon_code",
                "sales_partner",
                "po_no",
                "project",
                "remarks",
                "consolidated_invoice",
            ],
            order_by="creation desc",
            start=int(start),
            page_length=int(limit),
        )

        return orders
    except frappe.PermissionError:
        raise
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "POS Prime: get_past_orders failed")
        frappe.throw(_("Failed to fetch past orders: {0}").format(str(e)))


@frappe.whitelist()
def get_order_detail(invoice_name):
    """Get full details of a POS Invoice with ALL fields."""
    try:
        if not invoice_name:
            frappe.throw(_("Invoice name is required."))

        if not frappe.has_permission("POS Invoice", "read", invoice_name):
            frappe.throw(
                _("You do not have permission to view this invoice."),
                frappe.PermissionError,
            )

        invoice = frappe.get_doc("POS Invoice", invoice_name)
        validate_pos_access(invoice.pos_profile)
        return _format_order_response(invoice)
    except frappe.PermissionError:
        raise
    except frappe.DoesNotExistError:
        frappe.throw(_("Invoice {0} does not exist").format(invoice_name))
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "POS Prime: get_order_detail failed")
        frappe.throw(_("Failed to fetch order detail: {0}").format(str(e)))


@frappe.whitelist()
def preview_return(source_invoice, items=None):
    """Tell the cashier what is left to return and how much money goes back."""
    source = frappe.get_doc("POS Invoice", source_invoice)
    source.check_permission("read")
    validate_pos_access(source.pos_profile, permissions="read")
    if source.docstatus != 1 or source.is_return:
        frappe.throw(_("Invoice {0} cannot be returned.").format(source_invoice))

    invoice = _make_return_draft(source)
    remaining = {item.pos_invoice_item: abs(flt(item.qty)) for item in invoice.items}

    if items is not None:
        requested = {
            row.get("source_row_name"): abs(flt(row.get("qty")))
            for row in _parse_list(items, _("Items"))
            if isinstance(row, dict)
        }
        selected = []
        for item in invoice.items:
            qty = min(requested.get(item.pos_invoice_item, 0), remaining[item.pos_invoice_item])
            if qty:
                item.qty = -qty
                selected.append(item)
        if not selected:
            return {"remaining": remaining, "return_total": 0, "refund_amount": 0}
        invoice.set("items", selected)

    previous_returns = _get_submitted_returns(source)
    _share_flat_discount(invoice, source, previous_returns)
    invoice.calculate_taxes_and_totals()
    return {
        "remaining": remaining,
        "return_total": abs(get_invoice_total(invoice)),
        "refund_amount": abs(_get_return_refund(invoice, source, previous_returns)),
    }


@frappe.whitelist(methods=["POST"])
def create_return_invoice(source_invoice):
    """Create a return POS Invoice from an existing one using ERPNext's built-in method."""
    try:
        if not source_invoice:
            frappe.throw(_("Source invoice is required."))
        if not frappe.db.exists("POS Invoice", source_invoice):
            frappe.throw(_("Source invoice {0} does not exist").format(source_invoice))

        source_doc = frappe.get_doc("POS Invoice", source_invoice)
        source_doc.check_permission("read")
        validate_pos_access(
            source_doc.pos_profile,
            permissions=("read", "create"),
        )
        if source_doc.docstatus != 1:
            frappe.throw(_("Source invoice {0} must be submitted before creating a return").format(source_invoice))
        if source_doc.is_return:
            frappe.throw(_("A return cannot be created against another return invoice."))

        return_doc = _make_return_draft(source_doc)
        return_doc.insert()
        return _format_order_response(return_doc)
    except frappe.PermissionError:
        raise
    except frappe.ValidationError:
        raise
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "POS Prime: create_return_invoice failed")
        frappe.throw(_("Failed to create return invoice: {0}").format(str(e)))


@frappe.whitelist(methods=["POST"])
def submit_return_invoice(invoice_name, items, payments):
    """Adjust return items and submit."""
    try:
        if not isinstance(invoice_name, str) or not invoice_name.strip():
            frappe.throw(_("Return invoice name is required."))

        items = _parse_list(items, _("Items"))

        if not frappe.db.exists("POS Invoice", invoice_name):
            frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

        invoice = frappe.get_doc("POS Invoice", invoice_name)
        validate_pos_access(
            invoice.pos_profile,
            permissions=("write", "submit"),
        )
        validate_pos_document_access(
            invoice,
            permissions=("write", "submit"),
            owner_field="owner",
        )
        invoice.check_permission("write")
        invoice.check_permission("submit")

        if invoice.docstatus != 0:
            frappe.throw(_("Invoice {0} is not a draft").format(invoice_name))
        if not invoice.is_return or not invoice.return_against:
            frappe.throw(_("Invoice {0} is not a linked return draft.").format(invoice_name))

        validate_cashier_shift(invoice.pos_profile)
        profile = frappe.get_doc("POS Profile", invoice.pos_profile)
        mode_of_payment = _get_allowed_return_payment(
            profile, _get_requested_payment_mode(payments)
        )

        # Two returns of one bill must not both refund the same money.
        source = frappe.get_doc("POS Invoice", invoice.return_against, for_update=True)
        previous_returns = _get_submitted_returns(source)

        def get_refund(document):
            return _get_return_refund(document, source, previous_returns)

        _apply_return_item_selection(invoice, items)
        _share_flat_discount(invoice, source, previous_returns)
        _set_return_payment(invoice, mode_of_payment, profile, get_refund)
        invoice.save()
        _resync_return_payment(invoice, mode_of_payment, profile, get_refund)
        invoice.submit()

        return _format_order_response(invoice)
    except frappe.PermissionError:
        raise
    except frappe.ValidationError:
        raise
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "POS Prime: submit_return_invoice failed")
        frappe.throw(_("Failed to submit return invoice: {0}").format(str(e)))


@frappe.whitelist(methods=["POST"])
def discard_return_invoice(invoice_name):
    """Delete an unsubmitted linked-return draft when its dialog is abandoned."""
    if not isinstance(invoice_name, str) or not invoice_name.strip():
        frappe.throw(_("Return invoice name is required."))

    if not frappe.db.exists("POS Invoice", invoice_name):
        return {"discarded": False}

    invoice = frappe.get_doc("POS Invoice", invoice_name)
    validate_pos_document_access(
        invoice,
        permissions="delete",
        owner_field="owner",
    )
    invoice.check_permission("delete")
    if invoice.docstatus != 0 or not invoice.is_return or not invoice.return_against:
        frappe.throw(_("Only an unsubmitted linked-return draft can be discarded."))

    invoice.delete()
    return {"discarded": True}


RECEIPT_EMAILS_PER_USER_PER_HOUR = 60
RECEIPT_MESSAGE_MAX_LENGTH = 1000


def _clean_receipt_recipient(recipient):
    """Return a single valid recipient address or raise."""
    recipient = (recipient or "").strip()
    if not recipient:
        frappe.throw(_("Recipient email is required"))
    if any(separator in recipient for separator in (",", ";", "\n", "\r")):
        frappe.throw(_("Send the receipt to one email address at a time."))
    if not validate_email_address(recipient):
        frappe.throw(_("{0} is not a valid email address.").format(escape_html(recipient)))
    return recipient


def _clean_receipt_message(content):
    """Return the cashier's note as escaped HTML, or the default message."""
    content = (content or "").strip()
    if not content:
        return _("Please find your invoice attached.")
    if len(content) > RECEIPT_MESSAGE_MAX_LENGTH:
        frappe.throw(
            _("The message can be at most {0} characters.").format(RECEIPT_MESSAGE_MAX_LENGTH)
        )
    return escape_html(content).replace("\r\n", "\n").replace("\n", "<br>")


def _check_receipt_email_rate():
    """Limit how many receipts one user can email per hour.

    Counted from the Email Queue so the limit works the same on every
    supported Frappe version and is per user, not per shop IP address.
    """
    sent_last_hour = frappe.db.count(
        "Email Queue",
        {
            "owner": frappe.session.user,
            "reference_doctype": "POS Invoice",
            "creation": (">", add_to_date(now_datetime(), hours=-1)),
        },
    )
    if sent_last_hour >= RECEIPT_EMAILS_PER_USER_PER_HOUR:
        frappe.throw(
            _("Too many receipt emails in the last hour. Please try again later."),
            frappe.RateLimitExceededError,
        )


@frappe.whitelist(methods=["POST"])
def email_invoice(invoice_name, recipient, content=""):
    """Email a POS Invoice receipt as PDF to the given recipient."""
    if not invoice_name or not frappe.db.exists("POS Invoice", invoice_name):
        frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

    if not frappe.has_permission("POS Invoice", "read", invoice_name):
        frappe.throw(
            _("You do not have permission to view this invoice."),
            frappe.PermissionError,
        )

    invoice = frappe.get_doc("POS Invoice", invoice_name)
    validate_pos_access(invoice.pos_profile)

    recipient = _clean_receipt_recipient(recipient)
    message = _clean_receipt_message(content)
    _check_receipt_email_rate()

    # Determine print format from POS Profile or fallback
    print_format = None
    if invoice.pos_profile:
        print_format = frappe.db.get_value("POS Profile", invoice.pos_profile, "print_format")
    if not print_format:
        print_format = frappe.db.get_single_value("Print Settings", "print_format") or "Standard"

    subject = _("Invoice {0}").format(invoice.name)

    attachments = [frappe.attach_print("POS Invoice", invoice.name, print_format=print_format)]

    frappe.sendmail(
        recipients=[recipient],
        subject=subject,
        message=message,
        reference_doctype="POS Invoice",
        reference_name=invoice.name,
        attachments=attachments,
    )

    return {"success": True, "message": _("Email sent to {0}").format(recipient)}


@frappe.whitelist(methods=["POST"])
def create_manual_return(customer, pos_profile, items, mode_of_payment):
    """Create and submit a return POS Invoice from manually entered items.

    Items should have positive qty/rate — they will be negated automatically.
    """
    try:
        validate_pos_access(
            pos_profile,
            permissions=("create", "submit"),
        )
        items = _parse_list(items, _("Items"))
        if not items:
            frappe.throw(_("At least one item is required for a return"))

        validate_cashier_shift(pos_profile)
        profile = frappe.get_doc("POS Profile", pos_profile)
        mode_of_payment = _get_allowed_return_payment(profile, mode_of_payment)

        invoice = frappe.get_doc({
            "doctype": "POS Invoice",
            "customer": customer,
            "company": profile.company,
            "pos_profile": pos_profile,
            "is_pos": 1,
            "is_return": 1,
            "selling_price_list": profile.selling_price_list or "Standard Selling",
            "currency": profile.currency
            or frappe.defaults.get_defaults().get("currency", "USD"),
            "set_warehouse": profile.warehouse,
            "account_for_change_amount": profile.account_for_change_amount,
            "write_off_account": profile.write_off_account,
            "write_off_cost_center": profile.write_off_cost_center,
            "apply_discount_on": profile.apply_discount_on or "Grand Total",
            "ignore_pricing_rule": 1 if profile.ignore_pricing_rule else 0,
        })

        if profile.company_address:
            invoice.company_address = profile.company_address

        if profile.taxes_and_charges:
            invoice.taxes_and_charges = profile.taxes_and_charges
        if profile.tax_category:
            invoice.tax_category = profile.tax_category

        # Campaign from profile (v14/v15: campaign, v16: utm_campaign)
        set_campaign_from_profile(invoice, profile)

        # Add items with negative qty
        for item_data in items:
            qty, rate = _validate_manual_return_item(item_data)

            item_dict = build_item_dict(item_data, profile)
            item_dict["qty"] = -qty
            item_dict["rate"] = rate
            item_dict["price_list_rate"] = rate
            invoice.append("items", item_dict)

        invoice.set_missing_values()
        _set_return_payment(invoice, mode_of_payment, profile)
        invoice.insert()
        _resync_return_payment(invoice, mode_of_payment, profile)
        invoice.submit()

        return _format_order_response(invoice)
    except frappe.PermissionError:
        raise
    except frappe.ValidationError:
        raise
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "POS Prime: create_manual_return failed")
        frappe.throw(_("Failed to process return: {0}").format(str(e)))
