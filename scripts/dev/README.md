# Developer scripts

These helpers seed demo data and exercise the pricing API on a **development
site**. They are not part of the installed app and are not whitelisted API
endpoints.

| Script | Purpose |
|--------|---------|
| `create_test_items.py` | Creates one item of every type (stock, serial, batch, variant, bundle, ...) with prices and opening stock. |
| `create_single_item.py` | Creates the variant, bundle, price and stock rows for a single set of test items. |
| `test_all_pricing_rules.py` | Runs pricing rules and coupons through `calculate_taxes` and checks the cart maths. |

Each script has constants at the top (company, warehouse, POS profile,
customer, item codes) that match one specific development site. Edit them to
match your site before running, because the scripts use `ignore_permissions`
and write real documents.

Run one from the bench console of a development site:

```
bench --site <site> console
>>> exec(open("apps/pos_prime/scripts/dev/create_test_items.py").read())
```

Do not run them on a production site.
