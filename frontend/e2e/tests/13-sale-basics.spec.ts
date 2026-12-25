import { test, expect } from '../fixtures/pos-fixtures'
import { POSPage } from '../fixtures/pos-page'

const CREATE = '**/api/method/pos_prime.api.invoices.create_pos_invoice'

test.describe('Sale basics', () => {
  let pos: POSPage

  test.beforeEach(async ({ posPage, testData }) => {
    pos = new POSPage(posPage)
    await pos.waitForPOSReady()
    if (await pos.hasOpeningEntry()) {
      await pos.fillOpeningEntry(testData.posProfile, { Cash: 0 })
    }
    await posPage.waitForTimeout(2000)
  })

  test('payment shows the grand total when rounded totals are disabled', async ({ posPage, testData, api }) => {
    await api.setDocValue('Global Defaults', 'Global Defaults', 'disable_rounded_total', 1)
    try {
      await pos.addItemBySearch(testData.items.nonStock)
      await pos.waitForTaxCalculation()
      await pos.clickCheckout()
      await expect.poll(async () => parseFloat((await pos.getPaymentGrandTotal()).replace(/[^0-9.]/g, '')))
        .toBeGreaterThan(0)
      await expect(posPage.getByRole('button', { name: 'Complete Payment' })).toBeEnabled()
    } finally {
      await api.setDocValue('Global Defaults', 'Global Defaults', 'disable_rounded_total', 0)
    }
  })

  test('retry after a lost response does not make a second bill', async ({ posPage, testData }) => {
    const names: string[] = []
    let loseResponse = true
    await posPage.route(CREATE, async (route) => {
      const response = await route.fetch()
      names.push((await response.json()).message.name)
      if (loseResponse) {
        loseResponse = false
        await route.abort('connectionreset')
      } else {
        await route.fulfill({ response })
      }
    })

    await pos.addItemBySearch(testData.items.nonStock)
    await pos.waitForTaxCalculation()
    await pos.clickCheckout()
    await pos.payFullAmount()
    await posPage.getByRole('button', { name: 'Complete Payment' }).click()
    await expect.poll(() => names.length).toBe(2)
    expect(names[1]).toBe(names[0])
  })
})
