import { test, expect } from '../fixtures/pos-fixtures'

test('the checkout button is not covered on a phone', async ({ posPage: page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.locator('button.pos-card').first().click()
  await page.getByTestId('pos-mobile-tabs').getByRole('button').last().click()

  const checkout = page.locator('.checkout-btn')
  await expect(checkout).toBeVisible()
  // elementFromPoint finds whatever is on top at the middle of the button.
  await expect.poll(() => checkout.evaluate((button) => {
    const box = button.getBoundingClientRect()
    const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
    return button.contains(top)
  })).toBe(true)
})

test('the customer display keypad can be read', async ({ posPage: page, baseURL }) => {
  await page.goto(`${baseURL}/pos-prime/display`)
  const key = page.getByRole('button', { name: '5', exact: true })
  await expect(key).toBeVisible()
  const { color, background } = await key.evaluate((el) => {
    const style = getComputedStyle(el)
    return { color: style.color, background: style.backgroundColor }
  })
  expect(background).toBe('rgb(255, 255, 255)')
  expect(color).toBe('rgb(30, 41, 59)')
})
