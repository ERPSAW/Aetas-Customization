# Copyright (c) 2025, Akhilam Inc and contributors
# For license information, please see license.txt

import json
import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate

from aetas_customization.aetas_customization.invoice_series_config import apply_series_config, get_config

class AETASMaterialReceiptNote(Document):
    def validate(self):
        if self.mrn_item and len(self.mrn_item) > 0:
            self.total_amount = sum(item.amount for item in self.mrn_item)
        else:
            self.total_amount = 0


@frappe.whitelist()
def get_purchase_orders(warehouse, purchase_order="", cost_center="", select_po_items=0):
    """Get Purchase Orders or PO Items based on warehouse and optional filters"""

    select_po_items = int(select_po_items)

    if select_po_items:
        # Return PO items instead of POs
        return get_po_items_for_selection(warehouse, purchase_order, cost_center)
    else:
        # Return POs as before
        return get_pos_for_selection(warehouse, purchase_order, cost_center)
    



def get_pos_for_selection(warehouse, purchase_order="", cost_center=""):
    """Get Purchase Orders based on warehouse and optional filters"""

    # Base filters
    filters = {
        "set_warehouse": warehouse,
        "docstatus": 1,
        "status": ["in", ["To Receive", "To Receive and Bill"]],
    }

    # Add optional supplier filter
    if purchase_order:
        filters["name"] = purchase_order

    # If cost_center is provided, filter by PO cost_center OR PO items cost_center
    if cost_center:
        # First get POs with matching cost_center at header level
        header_pos = frappe.get_all(
            "Purchase Order",
            filters={**filters, "cost_center": cost_center},
            fields=["name", "supplier", "transaction_date", "status"],
            order_by="transaction_date desc",
        )

        # Then get POs that have items with matching cost_center
        item_pos = frappe.db.sql(
            """
            SELECT DISTINCT po.name, po.supplier, po.transaction_date, po.status
            FROM `tabPurchase Order` po
            INNER JOIN `tabPurchase Order Item` poi ON poi.parent = po.name
            WHERE po.set_warehouse = %(warehouse)s
            AND po.docstatus = 1
            AND po.status IN ('To Receive', 'To Receive and Bill')
            AND poi.cost_center = %(cost_center)s
            {supplier_filter}
            ORDER BY po.transaction_date DESC
        """.format(
                supplier_filter=f"AND po.name = '{purchase_order}'" if purchase_order else ""
            ),
            {"warehouse": warehouse, "cost_center": cost_center},
            as_dict=1,
        )

        # Combine and remove duplicates
        po_names = set([po.name for po in header_pos] + [po.name for po in item_pos])
        pos = [po for po in (header_pos + item_pos) if po.name in po_names]

        # Remove duplicates while maintaining order
        seen = set()
        unique_pos = []
        for po in pos:
            if po.name not in seen:
                seen.add(po.name)
                unique_pos.append(po)

        return unique_pos
    else:
        # No cost_center filter, just return based on warehouse and supplier
        pos = frappe.get_all(
            "Purchase Order",
            filters=filters,
            fields=["name", "supplier", "transaction_date", "status"],
            order_by="transaction_date desc",
        )
        return pos


def get_po_items_for_selection(warehouse, purchase_order="", cost_center=""):
    """Get PO Items for selection based on filters"""

    # Build SQL query dynamically
    conditions = ["po.set_warehouse = %(warehouse)s"]
    conditions.append("po.docstatus = 1")
    conditions.append("po.status IN ('To Receive', 'To Receive and Bill')")

    if purchase_order:
        conditions.append("po.name = %(purchase_order)s")

    if cost_center:
        conditions.append(
            "(po.cost_center = %(cost_center)s OR poi.cost_center = %(cost_center)s)"
        )

    query = f"""
        SELECT 
            po.name as purchase_order,
            po.supplier,
            poi.item_code,
            poi.item_name,
            poi.uom,
            poi.qty,
            poi.rate,
            poi.amount
        FROM `tabPurchase Order` po
        INNER JOIN `tabPurchase Order Item` poi ON poi.parent = po.name
        WHERE {" AND ".join(conditions)}
        ORDER BY po.transaction_date DESC, poi.idx
    """

    items = frappe.db.sql(
        query,
        {"warehouse": warehouse, "purchase_order": purchase_order, "cost_center": cost_center},
        as_dict=1,
    )

    return items


@frappe.whitelist()
def get_mrn_items(purchase_orders, select_po_items=0):
    """Get items from selected Purchase Orders"""
    if isinstance(purchase_orders, str):
        purchase_orders = json.loads(purchase_orders)

    items = []
    for po in purchase_orders:
        po_items = frappe.get_all(
            "Purchase Order Item",
            filters={"parent": po, "docstatus": 1},
            fields=[
                "item_code",
                "item_name",
                "description",
                "uom",
                "qty as quantity",
                "rate",
                "amount",
                "parent as purchase_order",
            ],
        )
        items.extend(po_items)

    return items


# ---------------------------------------------------------------------------
# Create Purchase Invoice from a submitted MRN
# ---------------------------------------------------------------------------

MRN_DOCTYPE = "AETAS Material Receipt Note"
OWN_PURCHASE = "own purchase goods"
_SERIAL_SEPARATORS = re.compile(r"[/,\n]+")


def split_serial_nos(serial_no: str | None) -> str:
    """Turn the MRN's free-text serials into ERPNext's newline-separated form.

    'A1 / A2, A3' -> 'A1\nA2\nA3'
    """
    if not serial_no:
        return ""
    parts = [part.strip() for part in _SERIAL_SEPARATORS.split(serial_no)]
    return "\n".join(part for part in parts if part)


def map_type_of_stock(type_of_stock: str | None) -> str:
    """Map the MRN's Type of Stock to the Purchase Invoice `type_of_stocks` option.

    The two Select fields spell 'Own Purchase Goods' differently, so match the
    option case-insensitively.  Returns "" when nothing matches.
    """
    if not type_of_stock:
        return ""

    field = frappe.get_meta("Purchase Invoice").get_field("type_of_stocks")
    options = (field.options or "").split("\n") if field else []
    wanted = type_of_stock.strip().lower()
    return next((opt for opt in options if opt.strip().lower() == wanted), "")


def _get_submitted_mrn(mrn: str) -> Document:
    doc = frappe.get_doc(MRN_DOCTYPE, mrn)
    doc.check_permission("read")
    if doc.docstatus != 1:
        frappe.throw(
            _("A Purchase Invoice can only be created from a submitted {0}.").format(
                _(MRN_DOCTYPE)
            )
        )
    return doc


def _get_live_purchase_invoice(mrn: str) -> str | None:
    """The draft or submitted Purchase Invoice already raised from this MRN."""
    return frappe.db.get_value(
        "Purchase Invoice",
        {"custom_aetas_mrn": mrn, "docstatus": ["<", 2]},
        "name",
    )


@frappe.whitelist()
def get_purchase_invoice_defaults(mrn: str) -> dict:
    """Values the Create Purchase Invoice dialog opens with."""
    doc = _get_submitted_mrn(mrn)

    item_codes = list({row.item for row in doc.mrn_item if row.item})
    existing_items = set(
        frappe.get_all("Item", filters={"name": ["in", item_codes]}, pluck="name")
        if item_codes
        else []
    )

    purchase_orders = list({row.purchase_order for row in doc.mrn_item if row.purchase_order})
    po_suppliers = dict(
        frappe.get_all(
            "Purchase Order",
            filters={"name": ["in", purchase_orders]},
            fields=["name", "supplier"],
            as_list=True,
        )
        if purchase_orders
        else []
    )

    supplier = next((row.supplier for row in doc.mrn_item if row.supplier), None)
    if not supplier:
        supplier = next(
            (po_suppliers[po] for po in purchase_orders if po_suppliers.get(po)), None
        )
    if supplier and not frappe.db.exists("Supplier", supplier):
        supplier = None

    today = nowdate()
    receipt_date = str(doc.date_of_receipt) if doc.date_of_receipt else today
    due_date = max(getdate(receipt_date), getdate(today))

    items = [
        {
            "item_code": row.item,
            "item_exists": row.item in existing_items,
            "qty": row.qty_received or row.qty_ordered,
            "uom": row.uom,
            "rate": row.rate,
            "serial_no": split_serial_nos(row.serial_no),
            "purchase_order": row.purchase_order if row.purchase_order in po_suppliers else None,
        }
        for row in doc.mrn_item
    ]

    return {
        "supplier": supplier,
        "posting_date": today,
        "bill_date": receipt_date,
        "due_date": str(due_date),
        "type_of_stocks": map_type_of_stock(doc.type_of_stock),
        "items": items,
    }


@frappe.whitelist()
def create_purchase_invoice(mrn: str, values: dict | str) -> str:
    """Create a draft Purchase Invoice from a submitted MRN and link the two.

    `values` are the Create Purchase Invoice dialog's values.  Returns the name
    of the new Purchase Invoice.
    """
    values = frappe._dict(frappe.parse_json(values))
    frappe.has_permission("Purchase Invoice", "create", throw=True)
    doc = _get_submitted_mrn(mrn)

    existing = _get_live_purchase_invoice(doc.name)
    if existing:
        frappe.throw(
            _("Purchase Invoice {0} has already been created from this {1}.").format(
                frappe.bold(existing), _(MRN_DOCTYPE)
            )
        )

    rows = [frappe._dict(row) for row in values.get("items") or []]
    rows = [row for row in rows if row.get("item_code")]
    if not rows:
        frappe.throw(_("Add at least one item to the Purchase Invoice."))

    for row in rows:
        if not row.get("qty") or float(row.qty) <= 0:
            frappe.throw(
                _("Row {0}: Qty must be greater than zero.").format(row.get("idx") or "")
            )

    item_codes = list({row.item_code for row in rows})
    existing_items = set(
        frappe.get_all("Item", filters={"name": ["in", item_codes]}, pluck="name")
    )
    missing = sorted(code for code in item_codes if code not in existing_items)
    if missing:
        frappe.throw(
            _("These Item Codes do not exist: {0}. Correct them before creating the invoice.").format(
                ", ".join(frappe.bold(code) for code in missing)
            ),
            title=_("Invalid Item Code"),
        )

    # Item rows follow the warehouse of the chosen series, as on an invoice made
    # in the form (which copies Set Warehouse into every row).  The MRN location
    # is only the fallback for a series without one.
    series_config = get_config("Purchase Invoice", values.get("naming_series"))
    warehouse = (series_config.get("set_warehouse") if series_config else None) or (
        frappe.db.get_value("Boutique", doc.location, "boutique_warehouse") if doc.location else None
    )
    company = (
        frappe.db.get_value("Warehouse", warehouse, "company") if warehouse else None
    ) or frappe.defaults.get_user_default("Company")

    type_of_stocks = values.get("type_of_stocks") or map_type_of_stock(doc.type_of_stock)
    update_stock = 1 if (type_of_stocks or "").strip().lower() == OWN_PURCHASE else 0

    pi = frappe.new_doc("Purchase Invoice")
    pi.update(
        {
            "company": company,
            "naming_series": values.get("naming_series"),
            "supplier": values.get("supplier"),
            "posting_date": values.get("posting_date"),
            "set_posting_time": 1,
            "due_date": values.get("due_date"),
            "bill_no": values.get("bill_no"),
            "bill_date": values.get("bill_date"),
            "type_of_stocks": type_of_stocks,
            "update_stock": update_stock,
            "custom_aetas_mrn": doc.name,
            "remarks": doc.remarks,
        }
    )

    for row in rows:
        pi.append(
            "items",
            {
                "item_code": row.item_code,
                "qty": row.qty,
                "uom": row.get("uom"),
                "rate": row.get("rate"),
                "warehouse": warehouse,
                "serial_no": split_serial_nos(row.get("serial_no")) if update_stock else None,
                "purchase_order": row.get("purchase_order"),
            },
        )

    # A Purchase Invoice built on the server skips what the form does when a
    # supplier is picked: Apply TDS + Tax Withholding Category and the rows of
    # the GST tax template are only filled by set_missing_values() outside
    # validate.  The series config goes first so the billing address (and so
    # the company GSTIN that decides in-state vs out-of-state GST) is final.
    apply_series_config(pi)
    pi.set_missing_values()
    pi.calculate_taxes_and_totals()
    pi.insert()
    frappe.db.set_value(MRN_DOCTYPE, doc.name, "purchase_invoice", pi.name)
    return pi.name
