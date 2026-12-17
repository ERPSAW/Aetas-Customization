# Copyright (c) 2026, Akhilam Inc and contributors
# For license information, please see license.txt
"""
Integration tests for the Lead Pipeline: the Follow Up branch (attempts gate the
Mark Unqualified transition), the allocation store filter, and webhook source mapping.

Requires the app to be migrated (the "Lead Pipeline" workflow + custom fields must
exist in the test site), so run after `bench migrate`:

    bench --site <site> run-tests --app aetas_customization \
        --module aetas_customization.tests.test_lead_pipeline
"""

from unittest.mock import patch

import frappe
from frappe.model.workflow import apply_workflow, get_transitions
from frappe.tests.utils import FrappeTestCase

from aetas_customization.aetas_customization.api.lead_webhook import DEFAULT_SOURCE, _resolve_source
from aetas_customization.aetas_customization.patches import migrate_lead_source_to_utm_source
from aetas_customization.lead.assignment import get_salespersons_for_store
from aetas_customization.lead.followup import log_attempt
from aetas_customization.lead.pipeline import MAX_CONTACT_ATTEMPTS, _build_customer


def _grant_lead_user(user: str = "Administrator") -> None:
    """apply_workflow checks the Lead User role — ensure the test user holds it."""
    u = frappe.get_doc("User", user)
    if "Lead User" not in [r.role for r in u.roles]:
        u.add_roles("Lead User")


class TestLeadFollowup(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        _grant_lead_user()
        self.lead = frappe.get_doc(
            {"doctype": "Lead", "lead_name": "_TP Followup", "mobile_no": "9995550000"}
        ).insert(ignore_permissions=True)
        # Move Open -> Follow Up (the "Not Contacted" branch).
        apply_workflow(self.lead, "Not Contacted")
        self.lead.reload()

    def tearDown(self):
        frappe.db.rollback()

    def _available_actions(self):
        self.lead.reload()
        return {t["action"] for t in get_transitions(self.lead)}

    def test_not_contacted_moves_to_follow_up(self):
        """Success: the Not Contacted action lands the lead in Follow Up."""
        self.assertEqual(self.lead.workflow_state, "Follow Up")

    def test_log_attempt_increments_and_stays_in_follow_up(self):
        """Boundary: logging attempts increments the count and does not transition."""
        for i in range(MAX_CONTACT_ATTEMPTS - 1):
            result = log_attempt(self.lead.name, "Call")
        self.assertEqual(result["status"], "logged")
        self.assertEqual(result["attempts"], MAX_CONTACT_ATTEMPTS - 1)
        self.assertEqual(
            frappe.db.get_value("Lead", self.lead.name, "workflow_state"), "Follow Up"
        )

    def test_unqualify_gated_until_five_attempts(self):
        """CRITICAL: Mark Unqualified is unavailable until attempts >= 5."""
        for _ in range(MAX_CONTACT_ATTEMPTS - 1):
            log_attempt(self.lead.name, "Call")
        self.assertNotIn("Mark Unqualified", self._available_actions())  # 4 attempts
        log_attempt(self.lead.name, "Call")  # 5th
        self.assertIn("Mark Unqualified", self._available_actions())

    def test_unqualify_after_five_attempts(self):
        """CRITICAL: after 5 attempts the lead can be marked Unqualified."""
        for _ in range(MAX_CONTACT_ATTEMPTS):
            log_attempt(self.lead.name, "Call")
        self.lead.reload()
        apply_workflow(self.lead, "Mark Unqualified")
        self.assertEqual(
            frappe.db.get_value("Lead", self.lead.name, "workflow_state"), "Unqualified"
        )

    def test_follow_up_to_contacted(self):
        """Success: Mark Contacted moves Follow Up -> In Progress."""
        apply_workflow(self.lead, "Mark Contacted")
        self.assertEqual(
            frappe.db.get_value("Lead", self.lead.name, "workflow_state"), "In Progress"
        )

    def test_invalid_contact_type_rejected(self):
        """Failure: an unsupported contact type raises."""
        with self.assertRaises(frappe.ValidationError):
            log_attempt(self.lead.name, "Carrier Pigeon")


class TestAllocationFilter(FrappeTestCase):
    STORE = "_TP Boutique"

    def setUp(self):
        frappe.set_user("Administrator")
        if not frappe.db.exists("Boutique", self.STORE):
            frappe.get_doc(
                {"doctype": "Boutique", "boutique_name": self.STORE}
            ).insert(ignore_permissions=True)
        for name in ("_TP Store SP1", "_TP Store SP2"):
            if not frappe.db.exists("Sales Person", name):
                frappe.get_doc(
                    {
                        "doctype": "Sales Person",
                        "sales_person_name": name,
                        "custom_botique": self.STORE,
                    }
                ).insert(ignore_permissions=True)

    def tearDown(self):
        frappe.db.rollback()

    def test_filter_returns_store_salespersons(self):
        """Success: only salespersons attached to the store are returned."""
        result = get_salespersons_for_store(self.STORE)
        self.assertIn("_TP Store SP1", result)
        self.assertIn("_TP Store SP2", result)

    def test_empty_store_returns_empty(self):
        """Edge Case: no store → empty list, no error."""
        self.assertEqual(get_salespersons_for_store(""), [])


class TestWebhookSourceMapping(FrappeTestCase):
    """_resolve_source only ever returns a UTM Source that exists, or None."""

    def _resolve(self, raw_source, existing):
        with (
            patch.object(frappe.db, "exists", side_effect=lambda doctype, name: name in existing),
            patch.object(frappe, "log_error") as self.log_error,
        ):
            return _resolve_source(raw_source)

    def test_known_source_preserved(self):
        """Happy Path: a payload source matching a UTM Source is kept."""
        self.assertEqual(self._resolve(" Instagram ", {"Instagram", DEFAULT_SOURCE}), "Instagram")
        self.log_error.assert_not_called()

    def test_unknown_source_falls_back(self):
        """Edge Case: an unknown source falls back to the default."""
        self.assertEqual(self._resolve("Not A Source", {DEFAULT_SOURCE}), DEFAULT_SOURCE)

    def test_blank_source_falls_back(self):
        """Edge Case: a blank or None source falls back to the default."""
        for blank in (None, "", "  "):
            self.assertEqual(self._resolve(blank, {DEFAULT_SOURCE}), DEFAULT_SOURCE)

    def test_missing_fallback_returns_none_and_logs(self):
        """CRITICAL: with no default record the lead is kept without a source, not lost."""
        self.assertIsNone(self._resolve("Not A Source", set()))
        self.log_error.assert_called_once()


class TestLeadUtmSource(FrappeTestCase):
    """Lead.source became Lead.utm_source in ERPNext v16."""

    SOURCE = "_TP Source"

    def setUp(self):
        frappe.set_user("Administrator")
        if not frappe.db.exists("UTM Source", self.SOURCE):
            frappe.get_doc({"doctype": "UTM Source", "name": self.SOURCE}).insert(ignore_permissions=True)

    def tearDown(self):
        frappe.db.rollback()

    def test_source_fieldname_exists_on_lead(self):
        """CRITICAL: the field the webhook writes is a real Lead field, so it is saved."""
        self.assertTrue(frappe.get_meta("Lead").has_field("utm_source"))

    def test_customer_built_from_lead_carries_source(self):
        """Happy Path: the lead's source lands on the Customer created from it."""
        lead = frappe.get_doc(
            {"doctype": "Lead", "lead_name": "_TP Utm", "mobile_no": "9995550001", "utm_source": self.SOURCE}
        )
        self.assertEqual(_build_customer(lead).custom_source, self.SOURCE)

    def test_patch_is_safe_without_the_old_column(self):
        """Edge Case: a fresh v16 site has no Lead.source column; the patch is a no-op."""
        migrate_lead_source_to_utm_source.execute()
