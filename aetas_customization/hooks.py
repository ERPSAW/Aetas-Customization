app_name = "aetas_customization"
app_title = "Aetas Customization"
app_publisher = "Akhilam Inc"
app_description = "Customization for Aetas"
app_email = "tailorraj111@gmail.com"
app_license = "MIT"


fixtures = [
    {
        "dt": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                [
                    "Purchase Invoice Item-margin_custom",
                    "Serial No-mrp",
                    "Sales Invoice-custom_source",
                    "Payment Reconciliation Invoice-custom_bill_no",
                    "Stock Entry-custom_delivery_note",
                    "Stock Entry Detail-custom_mrp",
                    "Payment Entry-custom_advance_payment_receipt",
                    "Cost Center-custom_letter_head",
                    "Item Group-custom_unique_code",
                    "Item Group-custom_attribute_2",
                    "Item-custom_enable_dynamic_sn_naming",
                    "Item-custom_attribute_3",
                    "Warehouse-custom_store_code",
                    "Sales Invoice-custom_aetas_coupon_code",
                    "Lead-custom_itemservice",
                    "Lead-custom_brand",
                    "Lead-custom_model",
                    "Lead-custom_preferred_store",
                    "Lead-custom_date",
                    "Lead-custom_proppsed_bids",
                    "Lead-custom_bids",
                    "Lead-custom_sales_person",
                    "Sales Invoice-custom_lead_ref",
                    "Lead-custom_si_ref",
                    "Lead-custom_cold_description",
                    "Customer-custom_customer_without_sales",
                    "Lead-custom_unqualified_reason",
                    "Customer-custom_journey",
                    "Customer-custom_customer_journey",
                    "Sales Invoice-custom_boutique",
                    "Lead-custom_product_title", "Lead-custom_model_reference", "Lead-custom_product_price", "Lead-custom_page_url",
                    "Lead-custom_webhook_idempotency", "Lead-custom_column_break_6dqz1", "Lead-custom_section_break_7yt77",
                    "Brand-custom_sales_persons",
                    "Brand-custom_last_assigned_sales_person",
                    "Lead-custom_probability",
                    "Lead-custom_campaign_id",
                    "Lead-custom_lost_reason",
                    "Lead-custom_contact_attempts",
                    "Lead-custom_allocated_store",
                    "Customer-custom_contact",
                    "Customer-custom_email",
                    "Lead-custom_customer_history_tab",
                    "Lead-custom_purchase_history_html",
                    "Lead-custom_lead_history_html",
                    "Lead-custom_won_details_section",
                    "Lead-custom_won_invoice_html",
                    "Customer-custom_hobbies",
                    "Customer-custom_interests",
                    "Sales Invoice-custom_custom_payment_split",
                    "Sales Invoice-custom_apply_insurance",
                    "Purchase Invoice-custom_aetas_mrn",
                    "Supplier-custom_cin_number",
                    "Supplier-custom_udmy_no",
                    "Supplier-custom_bank_details",
                    "Supplier-custom_bank_name",
                    "Supplier-custom_bank_account_holder_name",
                    "Supplier-custom_bank_account_number",
                    "Supplier-custom_ifsc_code",
                    "Sales Invoice-custom_mkt_settlement",
                    "Supplier-custom_column_break_lreze"
                ],
            ]
        ],
    },
    # NOTE: masters (Role / Workflow State / Workflow Action Master) must import
    # BEFORE the Workflow that references them.
    {
        "dt": "Role",
        "filters": [["name", "in", ["Lead User", "Store Sales Person", "Lead Admin", "Boutique Manager", "Client relations", "Insurance Policy Manager", "insurance Report Manager"]]],
    },
    {
        "dt": "Workflow State",
        "filters": [
            [
                "name",
                "in",
                [
                    "Open",
                    "Follow Up",
                    "In Progress",
                    "Qualified",
                    "Prospecting",
                    "Visit Planned",
                    "Lead Allocation",
                    "Closed Won",
                    "Closed Lost",
                    "Unqualified",
                ],
            ]
        ],
    },
    {
        "dt": "Workflow Action Master",
        "filters": [
            [
                "name",
                "in",
                [
                    "Mark Contacted",
                    "Not Contacted",
                    "Qualify",
                    "Start Prospecting",
                    "Plan Visit",
                    "Allocate",
                    "Close Won",
                    "Close Lost",
                    "Mark Unqualified",
                ],
            ]
        ],
    },
    {"dt": "Workflow", "filters": [["name", "in", ["Lead Pipeline"]]]},
    {
        "dt": "Property Setter",
        "filters": [
            [
                "name",
                "in",
                [
                    "Customer-mobile_no-in_standard_filter",
                    "Purchase Invoice Item-margin_custom",
                    "Serial No-mrp",
                    "Payment Reconciliation Invoice-custom_bill_no",
                    "Lead-type-options",
                    "Lead-status-options",
                    "Lead-status-default",
                    "Lead-status-hidden",
                    "Lead-workflow_state-read_only",
                    "Lead-customer-depends_on",
                    "Lead-contact_info_tab-hidden",
                    "Lead-organization_section-hidden",
                    "Lead-main-field_order",
                    "Lead Journey-by_user-read_only",
                    "Lead Journey-to_customer-read_only",
                    "Lead Journey-initiated_at-default",
                    "Lead-first_name-reqd",
                    "Lead-mobile_no-reqd",
                    "Lead-source-reqd",
                    "Lead-last_name-reqd"
                ],
            ]
        ],
    },
    {
        "dt": "Custom HTML Block",
        "filters": [
            [
                "name",
                "in",
                [
                    "Boutique Day Status"
                ]
            ]
        ]
    }
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/aetas_customization/css/aetas_customization.css"
# app_include_js = "/assets/aetas_customization/js/aetas_customization.js"


# include js, css files in header of web template
# web_include_css = "/assets/aetas_customization/css/aetas_customization.css"
# web_include_js = "/assets/aetas_customization/js/aetas_customization.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "aetas_customization/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
page_js = {"page" : "public/js/dayentry.bundle.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
doctype_js = {
    "Purchase Invoice": "custom_scripts/js/purchase_invoice.js",
    "Payment Reconciliation": "custom_scripts/js/payment_reconciliation.js",
    "Payment Entry": "custom_scripts/js/payment_entry.js",
    "Sales Invoice": "custom_scripts/js/sales_invoice.js",
    "Purchase Order": "custom_scripts/js/purchase_order.js",
    "Lead": "custom_scripts/js/lead.js",
    "Customer": "custom_scripts/js/customer.js",
    "Journal Entry": "custom_scripts/js/journal_entry.js",
    "Razorpay Settings": "custom_scripts/js/razorpay_settings.js",
}
doctype_list_js = {"Lead": "custom_scripts/js/lead_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# "Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# "methods": "aetas_customization.utils.jinja_methods",
# "filters": "aetas_customization.utils.jinja_filters"
# }

jinja = {
    "methods": [
        "aetas_customization.aetas_customization.api.insurance_certificate.get_insurance_print_data",
    ],
}

# Installation
# ------------

# before_install = "aetas_customization.install.before_install"
# after_install = "aetas_customization.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "aetas_customization.uninstall.before_uninstall"
# after_uninstall = "aetas_customization.uninstall.after_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "aetas_customization.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# "Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# "Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

override_doctype_class = {
    "Payment Reconciliation": "aetas_customization.overrides.payment_reconciliation.CustomPaymentReconciliation",
    "Customer": "aetas_customization.overrides.customer.CustomCustomer",
    "Lead": "aetas_customization.overrides.lead.CustomLead",
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
    "Purchase Invoice": {
        "before_validate": [
            # Addresses must land before india_compliance derives company_gstin
            # and place of supply from billing_address.
            "aetas_customization.aetas_customization.invoice_series_config.apply_series_config",
            # Straight after it, so the rows are filled before ERPNext's
            # set_missing_values can stamp the company default on the blanks.
            "aetas_customization.aetas_customization.invoice_series_config.propagate_cost_center_to_items",
            # Rows on the series warehouse before the serial naming below reads
            # each row's store code, and before ERPNext picks the expense account.
            "aetas_customization.aetas_customization.invoice_series_config.propagate_warehouse_to_items",
            "aetas_customization.aetas_customization.overrides.purchase_invoice.before_validate",
            # Shipping Address is entered by hand; remember it before ERPNext
            # gets a chance to derive one.
            "aetas_customization.aetas_customization.overrides.purchase_invoice.stash_shipping_address",
        ],
        "validate": [
            # After ERPNext's set_missing_values, which is what derives the address.
            "aetas_customization.aetas_customization.overrides.purchase_invoice.restore_shipping_address",
        ],
        "on_submit": "aetas_customization.aetas_customization.overrides.purchase_invoice.on_submit",
        # Free the AETAS Material Receipt Note so a new invoice can be raised.
        "on_cancel": "aetas_customization.aetas_customization.overrides.purchase_invoice.unlink_mrn",
        "on_trash": "aetas_customization.aetas_customization.overrides.purchase_invoice.unlink_mrn",
    },
    "Sales Invoice": {
        "before_validate": [
            # Addresses must land before india_compliance's validate derives
            # company_gstin and place of supply from company_address.
            "aetas_customization.aetas_customization.invoice_series_config.apply_series_config",
            # Straight after it, so the rows are filled before ERPNext's
            # set_missing_values can stamp the company default on the blanks.
            "aetas_customization.aetas_customization.invoice_series_config.propagate_cost_center_to_items"
        ],
        "validate": "aetas_customization.aetas_customization.overrides.sales_invoice.validate",
        "before_update_after_submit": "aetas_customization.aetas_customization.overrides.sales_invoice.validate_payment_split",
        "before_submit": "aetas_customization.aetas_customization.overrides.sales_invoice.before_submit",
        "on_submit": [
            "aetas_customization.aetas_customization.overrides.sales_invoice.on_submit",
            "aetas_customization.lead.sales_invoice_hooks.on_invoice_submit",
        ],
        "on_cancel": "aetas_customization.aetas_customization.overrides.sales_invoice.on_cancel",
    },
    "Payment Entry": {
        "on_submit": "aetas_customization.aetas_customization.overrides.payment_entry.on_submit",
        "on_update_after_submit": "aetas_customization.aetas_customization.overrides.payment_entry.on_update_after_submit",
        "on_cancel": "aetas_customization.aetas_customization.overrides.payment_entry.on_cancel",
    },
    "Stock Entry": {
        "before_validate": "aetas_customization.aetas_customization.overrides.stock_entry.before_validate",
    },
    "Item": {
        "validate": "aetas_customization.aetas_customization.overrides.item.validate",
    },
    "Item Group": {
        "validate": "aetas_customization.aetas_customization.overrides.item_group.validate",
    },
    "Warehouse": {
        "validate": "aetas_customization.aetas_customization.overrides.warehouse.validate",
    },
    "Lead": {
        "after_insert": "aetas_customization.overrides.lead.after_insert",
        "on_update": "aetas_customization.overrides.lead.on_update",
        "validate": "aetas_customization.overrides.lead.validate",
    },
    "Customer": {
        "after_insert": "aetas_customization.aetas_customization.overrides.customer.after_insert",
        "validate": "aetas_customization.aetas_customization.overrides.customer.validate",

    },
    "Razorpay Settings": {
        "on_update": "aetas_customization.aetas_customization.api.webhook_registration.on_update",
    },
}

# hooks.py

# Scheduled Tasks
# ---------------

# scheduler_events = {
# "all": [
# "aetas_customization.tasks.all"
# ],
# "daily": [
# "aetas_customization.tasks.daily"
# ],
# "hourly": [
# "aetas_customization.tasks.hourly"
# ],
# "weekly": [
# "aetas_customization.tasks.weekly"
# ],
# "monthly": [
# "aetas_customization.tasks.monthly"
# ],
# }

scheduler_events = {
    "daily": [
        "aetas_customization.aetas_customization.api.razorpay_activity_log.cleanup_old_activity_logs"
    ],
    "hourly": [
        "aetas_customization.aetas_customization.aot_data.check_and_send_dashboard_email",
        "aetas_customization.aetas_customization.api.customer_info_mis.check_and_send_customer_info_mis"
    ]
}


# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# "frappe.desk.doctype.event.event.get_events": "aetas_customization.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# "Task": "aetas_customization.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]


# User Data Protection
# --------------------

# user_data_fields = [
# {
# "doctype": "{doctype_1}",
# "filter_by": "{filter_by}",
# "redact_fields": ["{field_1}", "{field_2}"],
# "partial": 1,
# },
# {
# "doctype": "{doctype_2}",
# "filter_by": "{filter_by}",
# "partial": 1,
# },
# {
# "doctype": "{doctype_3}",
# "strict": False,
# },
# {
# "doctype": "{doctype_4}"
# }
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# "aetas_customization.auth.validate"
# ]
