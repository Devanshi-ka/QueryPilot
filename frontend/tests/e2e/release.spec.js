import { expect, test } from '@playwright/test'

test('FastAPI serves the built dashboard, live KPIs, and charts', async ({ page }) => {
  const errors = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))

  const response = await page.goto('/')
  expect(response.status(), 'Run npm.cmd run build before testing the release').toBe(200)
  await expect(page.getByRole('heading', { name: 'Dashboard', exact: true })).toBeVisible()
  const stats = page.getByRole('region', { name: 'Dashboard statistics' })
  await expect(stats.locator('dd')).toHaveText(['24', '18', '90', '₹2,40,147'])
  const analytics = page.getByRole('region', { name: 'Sales analytics' })
  await expect(analytics.locator('.recharts-line-dot')).toHaveCount(6)
  await expect(analytics.locator('.recharts-pie-sector path')).toHaveCount(4)
  await expect(analytics.locator('.recharts-bar-rectangle path')).toHaveCount(5)
  expect(errors).toEqual([])
})

test('a release question uses the same origin and shows SQL and results in mock mode', async ({ page, baseURL }) => {
  const errors = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))

  await page.goto('/#query')
  await expect(page.getByRole('heading', { name: 'Query workspace', exact: true })).toBeVisible()
  await page.getByLabel('Your question').fill('Calculate total sales.')
  const responsePromise = page.waitForResponse(`${baseURL}/api/query`)
  await page.getByRole('button', { name: 'Generate Query' }).click()
  const response = await responsePromise
  expect(response.status()).toBe(200)
  expect(response.headers()['x-querypilot-engine']).toBe('mock')
  await expect(page.locator('pre code')).toContainText('SUM(total_amount)')
  const results = page.getByRole('region', { name: 'Query result table' })
  await expect(results.getByRole('cell', { name: '₹2,40,147' })).toBeVisible()
  expect(errors).toEqual([])
})
