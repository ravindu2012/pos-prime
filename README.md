<div align="center">

# POS Prime

**A modern, fast Point of Sale for ERPNext**

Built for speed, touch screens, and real retail workflows.

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Frappe](https://img.shields.io/badge/Frappe-v14%20|%20v15%20|%20v16-blue)](https://frappeframework.com)
[![Server Tests](https://github.com/ravindu2012/pos-prime/actions/workflows/server-tests.yml/badge.svg)](https://github.com/ravindu2012/pos-prime/actions/workflows/server-tests.yml)
[![Linters](https://github.com/ravindu2012/pos-prime/actions/workflows/linters.yml/badge.svg)](https://github.com/ravindu2012/pos-prime/actions/workflows/linters.yml)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-red)](https://github.com/sponsors/ravindu2012) [![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/ravindu2012)

<br>

![POS Prime on a desktop in light and dark mode, and on a phone](screenshots/hero.png)

</div>

---

## Why POS Prime?

ERPNext's built-in POS is functional but limited. POS Prime is a complete replacement built from the ground up with Vue 3, designed for businesses that need a fast, reliable, and modern point of sale.

- **Fuzzy item search** with barcode scanning — typos, partial matches, and out-of-order words all work
- **Real-time stock validation** so you never sell what you don't have
- **Loyalty points** — redeem points at checkout with live balance deduction
- **Store credit** — automatically detects customer credit from returns/overpayments, apply at checkout with double-spend prevention
- **Partial payments & credit limits** — split pay, pay later, with automatic credit limit enforcement
- **Pricing rule discounts** — promo badges, strikethrough prices, discount labels, coupon codes, and free item rules
- **Light and dark mode** — follows your ERPNext theme
- **Resizable cart panel** — drag to resize the cart column, persisted across sessions
- **Self-checkout kiosk mode** for customer-facing touchscreens
- **Customer pole display** support (screen-based and VFD serial) with discount indicators
- **Keyboard shortcuts** (F1-F10) for lightning-fast checkout
- **Desk mode** — use POS inside Frappe Desk at `/app/pos-terminal` or standalone at `/pos-prime`
- **Quick customer creation** — create customers inline with dynamic form fields, no page navigation
- **Fullscreen toggle** — maximize/minimize POS with one click
- **i18n ready** — all UI strings wrapped for translation, RTL layout support
- **Works with ERPNext's inventory, taxes, and accounting** - no separate system

---

## Your Sales Data Stays in ERPNext

**You can remove POS Prime whenever you want, and keep every sale.** That is the main idea behind it. Many POS apps store sales in their own doctypes and custom fields, so leaving them is hard. POS Prime saves everything in the standard ERPNext doctypes you already use:

- **POS Profile** - your existing POS configuration
- **POS Opening Entry** - standard shift management
- **POS Invoice** - native ERPNext invoices, fully compatible with consolidation and accounting
- **Item, Customer, Item Price, Bin** - reads directly from your existing data
- **Item Tax Template, Sales Taxes and Charges** - uses your existing tax setup

**What this means for you:**
- **No custom doctypes** - every sale is a standard POS Invoice, visible in Desk and reports
- **Remove it any time** - your invoices, payments, customers and stock stay exactly as they are
- **No ERPNext files changed** - there is nothing to merge when you upgrade
- **Works alongside ERPNext's built-in POS** - use both if you want

> **About the one hidden field:** POS Prime adds a single hidden field to POS Invoice, `pos_prime_request_id`. It holds **no sales data**, only a random ID that stops the same sale from being billed twice, for example when the internet is slow and Pay is pressed again. Uninstalling POS Prime removes the field, and no invoice depends on it.

---

## Screenshots

<table>
<tr>
<td width="50%" valign="top"><img src="screenshots/pos-item-grid.png" alt="Item grid"><br><b>Item grid</b><br>Photos, live stock and prices, with categories and fuzzy search</td>
<td width="50%" valign="top"><img src="screenshots/pos-dark-mode.png" alt="Dark mode"><br><b>Dark mode</b><br>Easy on the eyes for evening shifts</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="screenshots/pos-payment.png" alt="Payment"><br><b>Payment</b><br>Split payments, quick cash amounts and change</td>
<td width="50%" valign="top"><img src="screenshots/pos-payment-success.png" alt="Receipt"><br><b>Receipt</b><br>Print, email, or start the next order</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="screenshots/pos-phone.png" alt="On a phone"><br><b>On a phone</b><br>The full POS, with Items and Cart one tap apart</td>
<td width="50%" valign="top"><img src="screenshots/pos-orders.png" alt="Past orders"><br><b>Past orders</b><br>Search, reprint, email, or start a return</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="screenshots/pos-returns.png" alt="Returns"><br><b>Returns</b><br>Full or partial, with the refund worked out for you</td>
<td width="50%" valign="top"><img src="screenshots/pos-customer-360.png" alt="Customer 360"><br><b>Customer 360</b><br>Balance, loyalty points and recent invoices</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="screenshots/customer-pole-display.png" alt="Customer display"><br><b>Customer display</b><br>The customer sees each item as you add it</td>
<td width="50%" valign="top"><img src="screenshots/customer-display-welcome.png" alt="Customer display welcome"><br><b>Customer display welcome</b><br>Customers can enter their mobile number</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="screenshots/pos-close-shift.png" alt="Close shift"><br><b>Close shift</b><br>Expected and counted totals for each payment method</td>
<td width="50%" valign="top"><img src="screenshots/denomination-calculator.png" alt="Cash counter"><br><b>Cash counter</b><br>Count notes and coins, and the total fills itself in</td>
</tr>
</table>

---

## Features

### Point of Sale
- Fuzzy item search powered by Fuse.js — typos, partial matches, and out-of-order words all work
- Virtual scrolling item grid for smooth performance with large catalogs (powered by @tanstack/vue-virtual)
- Item grid with images, categories, and stock indicators
- Barcode scanner support (USB/Bluetooth HID scanners)
- Keyboard shortcuts (F1-F10) for lightning-fast checkout — works even inside input fields
- Cart with inline quantity, discount, and price controls
- Multiple payment methods (Cash, Card, Bank Draft, Cheque)
- Split payments across multiple methods
- Partial payments with confirmation dialog (requires POS Profile `Allow Partial Payment`)
- Credit limit enforcement — displays outstanding, credit limit, and available credit; blocks transactions that would exceed the limit
- Loyalty points redemption — apply points at checkout with live grand total update
- Coupon code support — validates and applies coupon-based pricing rules (Price and Product discounts)
- Invoice-level and item-level discounts
- Pricing rule engine — applies non-coupon and coupon-based rules with smart single-rule selection per item
- Free item rules (Buy X Get Y) — automatically adds free items from Product discount pricing rules
- Tax calculation with Item Tax Templates
- POS returns and refunds
- Order history with search and filters
- Print and reprint invoices
- Email receipts with PDF attachment
- Hold and resume orders (with delete confirmation)
- Auto-fetch serial numbers (FIFO)
- Product Bundle support with computed stock availability
- Cash denomination calculator for opening/closing shifts (21 currencies supported)
- Resizable cart panel — drag the handle between items and cart to adjust width, persisted in localStorage
- Collapsible item categories sidebar — toggle visibility, preference saved across sessions
- Correct rounding support — uses ERPNext's `rounded_total` for payment calculations, change, and display
- Fullscreen toggle — maximize/minimize the POS view with a single click
- Dark/Light mode follows ERPNext user theme preference
- Favicon and app logo from Website Settings

### Desk Mode Integration
- Access POS directly from Frappe Desk at `/app/pos-terminal` — no need to leave the desk
- Standalone mode at `/pos-prime` still works as before
- Auto-detects Frappe version and uses the correct desk URL prefix (`/app/` for v14-v15, `/desk/` for v16+)
- In-memory routing in desk mode — no URL changes, seamless navigation within the desk iframe

### Pricing Rules & Discounts
- Real-time pricing rule preview — promo badge, strikethrough original price, discount percentage/amount badges
- Supports all ERPNext pricing rule types: Discount %, Discount Amount, Fixed Rate
- Coupon code pricing rules — Price discounts and Product discounts (free items) via coupon codes
- Non-coupon pricing rules — automatic item-level and transaction-level rule application
- Free item rules (Buy X Get Y) — with deduplication across ERPNext versions
- Smart rule selection — best single rule per category (coupon preferred, then highest priority)
- Transaction-level promo discounts shown in cart summary
- Customer Pole Display mirrors discount indicators (Promo badge, strikethrough, discount badge)

### Store Credit
- Automatically detects available store credit from customer returns and overpayments
- GL-based credit calculation with unconsolidated POS Invoice tracking for double-spend prevention
- Apply partial or full store credit at checkout with editable amount input
- Server-side re-validation at submit time — caps to actual available credit
- Works across multiple POS terminals and shifts for the same company
- V14: works without any POS Profile setting; V15/V16: requires `Allow Partial Payment` enabled
- Credit consumption tracked via `outstanding_amount` on unconsolidated POS Invoices

### Loyalty Points
- Automatic loyalty point balance display on customer selector and payment dialog
- Redeem points at checkout — checkbox auto-applies full balance, or enter custom amount
- Live grand total update showing original price, redemption deduction, and effective total
- Points × conversion factor calculation shown inline
- Reads from ERPNext's standard Loyalty Program and Loyalty Point Entry doctypes

### Partial Payments & Credit Limits
- Allow zero-payment or partial-payment invoices when `Allow Partial Payment` is enabled on POS Profile
- Confirmation dialog before processing partial payments showing paid vs outstanding
- Customer outstanding balance aggregated from both Sales Invoices and POS Invoices
- Remaining credit limit displayed in payment header
- Credit limit exceeded warning blocks submission when new outstanding would breach the limit
- Invoices created with correct outstanding amount and Unpaid status

### Internationalization (i18n) & RTL
- All UI strings wrapped with `__()` translation function for Frappe's translation system
- RTL-compatible layout using CSS logical properties (`border-e`, `end-0`, etc.)
- RTL auto-detection from Frappe boot language data
- Accessible dialogs with `role="dialog"`, `aria-modal`, `aria-label`, and Escape key handling

### Self-Checkout Kiosk
- Fullscreen kiosk mode for dedicated touchscreens
- Barcode scanning + manual item code entry
- Phone number lookup for customer loyalty
- Card and cash payment flows
- Auto-reset after transaction completes
- Idle timeout returns to welcome screen
- Navigation prevention (no accidental exits)

### Customer Display
- Real-time cart mirroring on a second screen
- Company branding with logo
- Phone number entry for loyalty points
- VFD serial display support
- Multi-session broadcast

### Customer 360
- Slide-in customer detail panel with editable contact fields (email, mobile, loyalty program) — saves on blur
- Quick stats badges: loyalty points, outstanding balance, credit limit, store credit
- Primary address display
- Recent POS invoice history with status badges (last 20 invoices)
- Open full customer form in Desk with one click
- Loyalty points balance and outstanding badges on customer selector
- Quick customer search with phone number normalization — flexible matching with/without country code

### Quick Customer Creation
- Create new customers inline without leaving the POS
- Dynamic form fields rendered from Customer doctype quick_entry metadata
- Collapsible contact and address sections
- Custom field support (e.g., NIC Number)
- Auto-selects newly created customer after creation

### Batch & Serial Number Management
- Batch selection with qty and expiry dates
- Manual serial number entry or scan
- Auto-fetch serial numbers by quantity (FIFO order)
- Batch-filtered serial number selection

### Product Bundles
- Automatic detection of Product Bundle items
- Computed availability based on component stock
- Visual "Bundle" badge on item cards
- Component-level stock validation on invoice submission

### Email Receipts
- Email invoice PDF to customer from receipt screen or order detail
- Pre-fills customer email when available
- Custom message support
- Uses POS Profile print format for PDF attachment

### Theme & Branding
- Automatically follows ERPNext user's Dark/Light/Automatic theme preference
- App logo from Website Settings (falls back to Company logo)
- Favicon from Website Settings
- App name from Website Settings shown in browser tab

### Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| F1 or / | Focus item search |
| F2 | Toggle held orders |
| F3 or F9 | Open payment |
| F4 or Ctrl+S | Hold current order |
| F5 or Ctrl+O | Open past orders |
| F8 or Ctrl+N | New order |
| F10 | Toggle returns |
| Ctrl+Enter | Open payment |
| Escape | Close current dialog |

All F-key shortcuts work globally, even when typing in input fields.

---

## POS Profile Field Coverage

POS Prime reads **38 of 40 meaningful fields** from the standard POS Profile doctype (95% coverage). The following fields are intentionally not used:

| Field | Reason |
|-------|--------|
| `disabled` | Filtered at query level when listing available profiles; not needed at runtime |
| `country` | Read-only field auto-fetched from Company by Frappe; not directly consumed |

All 12 layout fields (Section Break, Column Break) are structural and only relevant to the Desk form UI.

---

## Compatibility

| ERPNext Version | Frappe Version | Status |
|----------------|---------------|--------|
| v14 | v14 | Supported |
| v15 | v15 | Supported |
| v16 | v16 | Supported |

### Version-Specific Notes

| Feature | v14 | v15 | v16 |
|---------|-----|-----|-----|
| Store credit | Works without settings | Requires `Allow Partial Payment` | Requires `Allow Partial Payment` |
| Partial payments | Supported (no field needed) | Requires `Allow Partial Payment` | Requires `Allow Partial Payment` |
| Serial/Batch bundles | Legacy fields | `serial_and_batch_bundle` | `serial_and_batch_bundle` |
| Campaign field | `campaign` | `campaign` | `utm_campaign` |
| POS Closing invoices | `pos_transactions` | `pos_transactions` | `pos_invoices` |
| Desk URL prefix | `/app/` | `/app/` | `/desk/` |

---

## Installation

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/ravindu2012/pos-prime --branch main
bench --site your-site.localhost install-app pos_prime
```

After installation, open the POS at:
- **Standalone**: `/pos-prime` — full-screen SPA with client-side routing
- **Inside Desk**: `/app/pos-terminal` — embedded within Frappe Desk navigation

### Uninstall

```bash
bench --site your-site.localhost uninstall-app pos_prime
```

Your invoices, payments, customers and stock stay in ERPNext. Bench takes a backup first.

### Kiosk Mode

1. Open a POS session in POS Prime
2. Navigate to `/pos-prime/kiosk` on your touchscreen device
3. The kiosk auto-detects the open session

### Customer Display

1. Open a POS session in POS Prime
2. Click the **Customer Display** panel in the sidebar
3. Open the display URL on your second screen

---

## Tech Stack

- **Frontend**: Vue 3 + TypeScript + Pinia + Tailwind CSS
- **UI Framework**: frappe-ui
- **Backend**: Frappe Framework + ERPNext
- **Build**: Vite
- **Search**: Fuse.js (fuzzy matching)
- **Virtualization**: @tanstack/vue-virtual
- **i18n**: Frappe translation system (`__()`) with RTL support

---

## Contributing

This app uses `pre-commit` for code formatting and linting:

```bash
cd apps/pos-prime
pre-commit install
```

Tools used: ruff, eslint, prettier, pyupgrade

---

## License

GPL v3 - see [license.txt](license.txt)

---

<div align="center">

**A [Raveforge](https://github.com/ravindu2012) Product**

[![Sponsor on GitHub](https://img.shields.io/badge/Sponsor-%E2%9D%A4-red?style=for-the-badge)](https://github.com/sponsors/ravindu2012) [![Buy Me A Coffee](https://img.shields.io/badge/Buy_Me_A_Coffee-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/ravindu2012)

</div>
