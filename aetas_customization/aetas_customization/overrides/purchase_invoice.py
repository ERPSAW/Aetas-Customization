import frappe
from frappe.contacts.doctype.address.address import render_address
# ERPNext v15
from erpnext.stock.doctype.serial_no.serial_no import get_available_serial_nos as get_serial_nos

def before_validate(self, method):
    try:
        if self.items:
            for item in self.items:

                dynamic_sn_mapping = frappe.db.get_value(
                    "Item", item.item_code, "custom_enable_dynamic_sn_naming"
                )

                # Only create SN if required and missing
                if dynamic_sn_mapping == 1 and not item.serial_no:

                    # Fetch attributes
                    store_code = frappe.db.get_value("Warehouse", item.warehouse, "custom_store_code")
                    attribute_code2 = frappe.db.get_value("Item Group", item.item_group, "custom_attribute_2")
                    unique_code = frappe.db.get_value("Item Group", item.item_group, "custom_unique_code")

                    # Validate
                    if not all([store_code, attribute_code2, unique_code]):
                        missing = []

                        if not store_code:
                            missing.append(
                                f"Store Code (Please set <b>Store Code</b> in Warehouse <b>'{item.warehouse}'</b>)"
                            )
                        if not attribute_code2:
                            missing.append(
                                f"Attribute 2 (Please set <b>Attribute 2</b> in Item Group <b>'{item.item_group}'</b>)"
                            )
                        if not unique_code:
                            missing.append(
                                f"Unique Code (Please set <b>Unique Code</b> in Item Group <b>'{item.item_group}'</b>)"
                            )

                        frappe.throw(
                            f"Missing required attributes for serial number generation for Item: {item.item_code}. "
                            f"Missing: {', '.join(missing)}"
                        )

                    # Serial pattern (v15 compatible)
                    serial_no_series = f"{store_code}{attribute_code2}{unique_code}.###"

                    # v15 → ALWAYS RETURNS LIST
                    try:
                        created_serial_nos = get_serial_nos(serial_no_series, int(item.qty))
                    except TypeError:
                        created_serial_nos = get_serial_nos(
                            item_code=item.item_code,
                            qty=int(item.qty)
                        )

                    if created_serial_nos:

                        # created_serial_nos IS ALWAYS A LIST IN v15
                        clean_serial_nos = [
                            sn.replace("-", "") for sn in created_serial_nos
                        ]

                        # Set as newline-separated format (required by ERPNext)
                        item.serial_no = "\n".join(clean_serial_nos)

    except Exception:
        frappe.log_error(frappe.get_traceback(), "Dynamic Serial No Creation Error")
        raise

          
def get_serial_nos_for_item(item):
    """Serial nos of a Purchase Invoice Item, from the bundle (v15) or the plain field."""
    serial_numbers = []

    if item.get("serial_and_batch_bundle"):
        serial_numbers = frappe.get_all(
            "Serial and Batch Entry",
            filters={"parent": item.serial_and_batch_bundle},
            pluck="serial_no",
        )

    if not serial_numbers and item.get("serial_no"):
        serial_numbers = item.serial_no.split("\n")

    return [sn.strip() for sn in serial_numbers if sn and sn.strip()]


def on_submit(self, method):
    for item in self.items:
        serial_numbers = get_serial_nos_for_item(item)
        if not serial_numbers:
            continue

        frappe.db.sql("""
            UPDATE `tabSerial No`
            SET mrp = %(mrp)s
            WHERE name IN %(serial_numbers)s
            AND item_code = %(item_code)s
            AND warehouse = %(warehouse)s
        """, {
            'mrp': item.mrp,
            'serial_numbers': serial_numbers,
            'item_code': item.item_code,
            'warehouse':item.warehouse
        })

        # Serial nos received through a Stock Entry keep that Stock Entry in
        # purchase_document_no, so store the Purchase Invoice raised against
        # them separately. A return is also a Purchase Invoice, but stamping it
        # would wipe out the original invoice.
        if self.is_return:
            continue

        frappe.db.sql("""
            UPDATE `tabSerial No`
            SET custom_purchase_invoice_no = %(purchase_invoice)s
            WHERE name IN %(serial_numbers)s
            AND item_code = %(item_code)s
        """, {
            'purchase_invoice': self.name,
            'serial_numbers': serial_numbers,
            'item_code': item.item_code,
        })


def on_cancel(self, method):
    if self.is_return:
        return

    for item in self.items:
        serial_numbers = get_serial_nos_for_item(item)
        if not serial_numbers:
            continue

        frappe.db.sql("""
            UPDATE `tabSerial No`
            SET custom_purchase_invoice_no = NULL
            WHERE name IN %(serial_numbers)s
            AND custom_purchase_invoice_no = %(purchase_invoice)s
        """, {
            'purchase_invoice': self.name,
            'serial_numbers': serial_numbers,
        })


def stash_shipping_address(self, method=None):
    """Remember the Shipping Address the invoice arrived with.

    ERPNext's set_missing_values copies billing_address into an empty
    shipping_address (erpnext/accounts/party.py, set_address_details).  AOT
    picks the receiving boutique by hand, so the incoming value is stashed here
    — before validate runs — and put back by restore_shipping_address.

    No docstatus guard: frappe runs before_validate and validate on save *and*
    on submit, and set_missing_values derives the address on both.  Editing a
    submitted invoice goes through before_update_after_submit instead, which
    runs neither hook, so a post-submit correction is left alone.
    """
    self.flags.stashed_shipping_address = self.get("shipping_address") or ""


def restore_shipping_address(self, method=None):
    """Undo a Shipping Address that ERPNext derived during validate.

    Hooked on `validate`, which runs after the controller's own validate, so
    this gets the last word.  A value the user entered, or one carried over from
    a mapped Purchase Order, matches what was stashed and survives untouched;
    only a derived value is reverted.
    """
    if "stashed_shipping_address" not in self.flags:
        return

    stashed = self.flags.stashed_shipping_address
    if (self.get("shipping_address") or "") == stashed:
        return

    self.shipping_address = stashed
    # set_supplier_address only renders a display for an address that is set, so
    # the stale one it left behind has to be cleared here.
    self.shipping_address_display = (
        render_address(stashed, check_permissions=False) if stashed else ""
    )


def unlink_mrn(self, method=None):
    """Clear the AETAS Material Receipt Note's link to this invoice.

    Hooked on `on_cancel` and `on_trash`, so a cancelled or deleted invoice
    frees its MRN and a fresh Purchase Invoice can be raised from it.  The MRN
    is only touched while it still points at this invoice.
    """
    mrn = self.get("custom_aetas_mrn")
    if not mrn:
        return

    if frappe.db.get_value("AETAS Material Receipt Note", mrn, "purchase_invoice") == self.name:
        frappe.db.set_value("AETAS Material Receipt Note", mrn, "purchase_invoice", None)
