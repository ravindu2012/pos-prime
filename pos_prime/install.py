# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from pos_prime.api._utils import REQUEST_ID_FIELD


def after_install():
    create_request_id_field()


def before_uninstall():
    frappe.delete_doc_if_exists("Custom Field", f"POS Invoice-{REQUEST_ID_FIELD}")


def create_request_id_field():
    """Unique key that stops one checkout from making two POS Invoices."""
    create_custom_fields(
        {
            "POS Invoice": [
                {
                    "fieldname": REQUEST_ID_FIELD,
                    "label": "POS Prime Request ID",
                    "fieldtype": "Data",
                    "insert_after": "pos_profile",
                    "unique": 1,
                    "hidden": 1,
                    "read_only": 1,
                    "no_copy": 1,
                    "print_hide": 1,
                }
            ]
        }
    )
