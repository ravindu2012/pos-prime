import { test, expect } from '../fixtures/pos-fixtures'
import { POSPage } from '../fixtures/pos-page'

test('a held buy 1 get 1 order keeps one free item after resume', async ({ posPage, testData, api }) => {
  const pos = new POSPage(posPage)
  await api.setDocValue('POS Profile', testData.posProfile, 'ignore_pricing_rule', 0)
  const rule = await api.insert('Pricing Rule', {
    title: 'E2E Buy 1 Get 1',
    apply_on: 'Item Code',
    items: [{ item_code: testData.items.nonStock }],
    selling: 1,
    company: testData.company,
    currency: 'USD',
    price_or_product_discount: 'Product',
    same_item: 1,
    free_qty: 1,
    min_qty: 1,
  })

  try {
    await posPage.reload({ waitUntil: 'domcontentloaded' })
    await pos.waitForPOSReady()
    if (await pos.hasOpeningEntry()) await pos.fillOpeningEntry(testData.posProfile, { Cash: 0 })
    await posPage.waitForTimeout(2000)

    const rows = posPage.locator('[role="listitem"]:has(button[aria-label="Remove item"]), [role="listitem"]:has-text("FREE")')
    await pos.addItemBySearch(testData.items.nonStock)
    await pos.waitForTaxCalculation()
    await expect(rows).toHaveCount(2)
    const total = await pos.getCartTotal()

    await pos.holdOrder()
    await pos.openHeldOrders()
    await pos.resumeHeldOrder(0)
    await pos.waitForTaxCalculation()
    await expect(rows).toHaveCount(2)
    expect(await pos.getCartTotal()).toBe(total)
  } finally {
    await api.setDocValue('Pricing Rule', rule.name, 'disable', 1)
    await api.setDocValue('POS Profile', testData.posProfile, 'ignore_pricing_rule', 1)
  }
})
