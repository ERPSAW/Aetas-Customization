"""Move legacy Mode of Payment 1-3 fields into the Payment Split child table."""

import frappe
from frappe.utils import flt, now

SPLIT_DOCTYPE = "Sales Invoice Payment Split"
SPLIT_FIELD = "custom_custom_payment_split"

# (mode field, amount field) on Sales Invoice
LEGACY_PAIRS = [
    ("custom_mode_of_payment_1", "amount_of_payment_1_"),
    ("mode_of_payment_2_", "amount_of_payment_2"),
    ("mode_of_payment_3", "amount_of_payment_3"),
]

INSERT_FIELDS = [
    "name",
    "creation",
    "modified",
    "owner",
    "modified_by",
    "docstatus",
    "parent",
    "parenttype",
    "parentfield",
    "idx",
    "mode_of_payment",
    "amount",
]


def execute(invoice_name: str | None = None):
    """
    Copy legacy payment fields into the child table for every draft or
    submitted Sales Invoice that has no Payment Split rows yet.

    Rows are bulk-inserted directly, so no Sales Invoice hooks run and no
    submitted invoice is re-saved. Safe to run more than once: invoices
    that already have split rows are skipped. Return invoices (Credit
    Notes) are skipped, matching validate_payment_split.

    Args:
        invoice_name: migrate only this Sales Invoice; all invoices if None.
    """
    pairs = [
        (mode, amount)
        for mode, amount in LEGACY_PAIRS
        if frappe.db.has_column("Sales Invoice", mode)
        and frappe.db.has_column("Sales Invoice", amount)
    ]
    if not pairs:
        return

    filters = {"docstatus": ["!=", 2]}
    if invoice_name:
        filters["name"] = invoice_name

    invoices = frappe.get_all(
        "Sales Invoice",
        filters=filters,
        or_filters={mode: ["is", "set"] for mode, _ in pairs},
        fields=["name", "docstatus", *[f for pair in pairs for f in pair]],
    )
    if not invoices:
        return

    already_split = set(
        frappe.get_all(
            SPLIT_DOCTYPE,
            filters={"parenttype": "Sales Invoice", "parentfield": SPLIT_FIELD},
            pluck="parent",
            distinct=True,
        )
    )

    timestamp = now()
    values = []
    for invoice in invoices:
        if invoice.name in already_split:
            continue

        idx = 0
        for mode_field, amount_field in pairs:
            mode = invoice.get(mode_field)
            if not mode:
                continue
            idx += 1
            values.append(
                (
                    frappe.generate_hash(length=10),
                    timestamp,
                    timestamp,
                    "Administrator",
                    "Administrator",
                    invoice.docstatus,
                    invoice.name,
                    "Sales Invoice",
                    SPLIT_FIELD,
                    idx,
                    mode,
                    flt(invoice.get(amount_field)),
                )
            )

    if values:
        frappe.db.bulk_insert(SPLIT_DOCTYPE, INSERT_FIELDS, values)