# Copyright (c) 2026, Ravindu Gajanayaka
# Licensed under GPLv3. See license.txt

app_name = "pos_prime"
app_title = "POS Prime"
app_publisher = "Ravindu Gajanayaka"
app_description = "Modern Point of Sale for ERPNext"
app_email = "ravindu2012@users.noreply.github.com"
app_license = "GNU General Public License (v3)"

required_apps = ["erpnext"]

override_doctype_class = {
	"POS Invoice Merge Log": "pos_prime.overrides.pos_invoice_merge_log.POSPrimePOSInvoiceMergeLog",
}

after_install = "pos_prime.install.after_install"
before_uninstall = "pos_prime.install.before_uninstall"

app_include_js = "/assets/pos_prime/js/pos_prime.js"

add_to_apps_screen = [
	{
		"name": "pos_prime",
		"logo": "/assets/pos_prime/manifest/pos-prime-logo.png",
		"title": "POS Prime",
		"route": "/app/pos-terminal",  # Frappe resolves this; v16 uses /desk/ automatically
	}
]

# SPA routing — serve the Vue 3 frontend for /pos-prime/* routes
website_route_rules = [
	{"from_route": "/pos-prime/<path:app_path>", "to_route": "pos_prime"},
	{"from_route": "/pos-prime", "to_route": "pos_prime"},
]

# Web page served at /pos-prime
website_redirects = []

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True
