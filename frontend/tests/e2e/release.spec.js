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

test('the query workspace shows the public body limit response', async ({ page }) => {
  await page.route('**/api/query', (route) => route.continue({
    postData: JSON.stringify({ question: 'x'.repeat(8500) }),
  }))
  await page.goto('/#query')
  await page.getByLabel('Your question').fill('Calculate total sales.')
  const responsePromise = page.waitForResponse('**/api/query')
  await page.getByRole('button', { name: 'Generate Query' }).click()
  expect((await responsePromise).status()).toBe(413)
  await expect(page.getByText('The query request is too large.')).toBeVisible()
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

test('the release serves CSV previews from the same origin', async ({ page, baseURL }) => {
  await page.goto('/#upload')
  const response = page.waitForResponse(`${baseURL}/api/uploads/csv/validate`)
  await page.getByLabel('CSV file', { exact: true }).setInputFiles({
    name: 'release.csv', mimeType: 'text/csv', buffer: Buffer.from('Name\nAda\n'),
  })
  expect((await response).status()).toBe(200)
  await expect(page.getByRole('region', { name: 'CSV data preview' }).getByRole('cell', { name: 'Ada' })).toBeVisible()
})

test('the query workspace shows the rate limit while the dashboard still loads', async ({ page }) => {
  await page.goto('/#query')
  const responses = await Promise.all(
    Array.from({ length: 60 }, () => page.request.post('/api/query', { data: {} })),
  )
  for (const response of responses) expect([422, 429]).toContain(response.status())

  await page.getByLabel('Your question').fill('Calculate total sales.')
  const responsePromise = page.waitForResponse('**/api/query')
  await page.getByRole('button', { name: 'Generate Query' }).click()
  const limited = await responsePromise
  expect(limited.status()).toBe(429)
  expect(Number(limited.headers()['retry-after'])).toBeGreaterThan(0)
  await expect(page.getByText('The public demo is busy. Please wait and try again.')).toBeVisible()

  await page.goto('/')
  await expect(page.getByRole('region', { name: 'Dashboard statistics' }).locator('dd'))
    .toHaveText(['24', '18', '90', '₹2,40,147'])
  const analytics = page.getByRole('region', { name: 'Sales analytics' })
  await expect(analytics.locator('.recharts-line-dot')).toHaveCount(6)
  await expect(analytics.locator('.recharts-pie-sector path')).toHaveCount(4)
  await expect(analytics.locator('.recharts-bar-rectangle path')).toHaveCount(5)
})
