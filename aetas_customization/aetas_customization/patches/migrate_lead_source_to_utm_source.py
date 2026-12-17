# Copyright (c) 2026, Akhilam Inc and contributors
# For license information, please see license.txt
"""
Carry Lead.source over to Lead.utm_source.

ERPNext v16 replaced the Lead Source doctype with UTM Source and Lead.source with
Lead.utm_source. Its own patch copies the Lead Source records but not the value each
Lead held. Frappe keeps the old column, so the values can still be read from there.

Only blank targets are filled, so a re-run changes nothing. No-op on a site that never
had the v15 column.
"""

import frappe


def execute():
    # The fixture is now Lead-utm_source-reqd; fixtures never delete the old record.
    frappe.db.delete("Property Setter", {"name": "Lead-source-reqd"})

    if not frappe.db.has_column("Lead", "source"):
        return

    lead = frappe.qb.DocType("Lead")
    (
        frappe.qb.update(lead)
        .set(lead.utm_source, lead.source)
        .where((lead.utm_source.isnull()) | (lead.utm_source == ""))
        .where((lead.source.isnotnull()) & (lead.source != ""))
    ).run()
