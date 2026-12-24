import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'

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
  await page.getByRole('button', { name: 'Get answer' }).click()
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
  await page.getByRole('button', { name: 'Get answer' }).click()
  const response = await responsePromise
  expect(response.status()).toBe(200)
  expect(response.headers()['x-querypilot-engine']).toBe('mock')
  await page.getByText('Technical details', { exact: true }).click()
  await expect(page.locator('pre code')).toContainText('SUM(total_amount)')
  const results = page.getByRole('region', { name: 'Query result table' })
  await expect(results.getByRole('cell', { name: '₹2,40,147' })).toBeVisible()
  const download = page.waitForEvent('download')
  const exportResponse = page.waitForResponse(`${baseURL}/api/query/export`)
  await page.getByRole('button', { name: 'Download CSV' }).click()
  expect((await exportResponse).status()).toBe(200)
  const file = await download
  expect(file.suggestedFilename()).toBe('querypilot-results.csv')
  expect(await readFile(await file.path(), 'utf8')).toBe('"total_sales"\r\n"240147"\r\n')
  expect(errors).toEqual([])
})

test('the release serves CSV previews from the same origin', async ({ page, baseURL }) => {
  await page.goto('/#upload')
  const response = page.waitForResponse(`${baseURL}/api/uploads/csv/validate`)
  await page.getByLabel('CSV file', { exact: true }).setInputFiles({
    name: 'release.csv', mimeType: 'text/csv', buffer: Buffer.from('Name\nAda\n'),
  })
  const preview = await response
  expect(preview.status()).toBe(200)
  expect(preview.headers()['cache-control']).toBe('no-store')
  await expect(page.getByRole('region', { name: 'CSV data preview' }).getByRole('cell', { name: 'Ada' })).toBeVisible()
})

test('the single-server release completes the CSV import, dashboard, query, and chart workflow', async ({ page, baseURL }) => {
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  const selector = page.getByLabel('Active dataset')
  const stats = page.getByRole('region', { name: 'Dashboard statistics' })
  const chart = page.getByRole('region', { name: 'Chart preview' })
  const table = page.getByRole('region', { name: 'Query result table' })

  async function previewFile(name, contents) {
    await page.getByRole('link', { name: 'Upload Dataset' }).click()
    await page.getByLabel('CSV file', { exact: true }).setInputFiles({
      name, mimeType: 'text/csv', buffer: Buffer.from(contents),
    })
    await expect(page.getByRole('region', { name: 'CSV data preview' })).toBeVisible()
  }

  async function importPreview(expectedStatus) {
    const response = page.waitForResponse((reply) =>
      reply.url() === `${baseURL}/api/datasets` && reply.request().method() === 'POST')
    await page.getByRole('button', { name: 'Import dataset' }).click()
    const result = await response
    expect(result.status()).toBe(expectedStatus)
    return result
  }

  await page.goto('/')
  await expect(selector).toHaveValue('')
  await expect(stats.locator('dd')).toHaveText(['24', '18', '90', '₹2,40,147'])
  await previewFile('observations.csv', 'Location,Depth\nPune,12\nKochi,20\n')
  await expect(page.getByRole('region', { name: 'CSV data preview' }).getByText('Pune')).toBeVisible()
  const imported = await importPreview(201)
  expect(await imported.headerValue('set-cookie')).toMatch(/__Host-querypilot-dataset=.*;.*HttpOnly.*Secure/i)
  const first = await imported.json()
  await selector.selectOption(first.id)
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('region', { name: 'Dataset overview' }).locator(':scope > dl dd'))
    .toHaveText(['observations.csv', '2', '2', '100%'])
  await expect(page.getByRole('region', { name: 'Missing information' })).toContainText('0 empty cells across 0 columns.')
  const profile = page.getByRole('region', { name: 'Column information' })
  await expect(profile.getByRole('row', { name: /Depth Numbers 2 0/ })).toBeVisible()
  await profile.getByLabel('More details for Depth').click()
  await expect(profile.getByText('Average value')).toBeVisible()
  await expect(profile.getByText('16', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Query workspace' }).click()
  await page.getByLabel('Your question').fill('Show all rows.')
  const query = page.waitForResponse(`${baseURL}/api/query`)
  await page.getByRole('button', { name: 'Get answer' }).click()
  const result = await query
  expect(result.status()).toBe(200)
  expect(result.headers()['x-querypilot-engine']).toBe('mock')
  await page.getByText('Technical details', { exact: true }).click()
  await expect(page.locator('pre code')).toContainText('FROM uploaded_data')
  await expect(table.getByRole('cell', { name: 'Pune' })).toBeVisible()
  await expect(chart.locator('.recharts-bar-rectangle path')).toHaveCount(2)

  await previewFile('other.csv', 'Place,Count\nBhopal,5\n')
  await page.route(`${baseURL}/api/datasets`, (route) => route.fulfill({
    status: 503, json: { detail: 'Temporary dataset storage is unavailable.' },
  }), { times: 1 })
  await importPreview(503)
  await expect(page.getByRole('alert')).toContainText('Temporary dataset storage is unavailable.')
  await expect(selector).toHaveValue(first.id)

  const second = await (await importPreview(201)).json()
  await selector.selectOption(second.id)
  await page.getByRole('link', { name: 'Query workspace' }).click()
  await expect(page.getByText('Using other.csv')).toBeVisible()
  await expect(page.locator('pre code')).toHaveCount(0)
  await expect(table).toHaveCount(0)
  await expect(chart).toHaveCount(0)
  await selector.selectOption('')
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(stats.locator('dd')).toHaveText(['24', '18', '90', '₹2,40,147'])
  await expect(page.getByRole('region', { name: 'Sales analytics' }).locator('svg.recharts-surface')).toHaveCount(3)
  await page.getByRole('link', { name: 'Dataset Management' }).click()
  await page.getByRole('button', { name: 'Delete other.csv' }).click()
  const deletion = page.waitForResponse((response) =>
    response.url() === `${baseURL}/api/datasets/${second.id}` && response.request().method() === 'DELETE')
  await page.getByRole('dialog').getByRole('button', { name: 'Delete dataset' }).click()
  expect((await deletion).status()).toBe(204)
  await expect(page.getByText('Deleted other.csv.')).toBeVisible()
  await expect(selector.getByRole('option', { name: 'other.csv' })).toHaveCount(0)
  expect(errors).toEqual([])
})

test('the query workspace shows the rate limit while the dashboard still loads', async ({ page }) => {
  await page.goto('/#query')
  const responses = await Promise.all(
    Array.from({ length: 60 }, () => page.request.post('/api/query', { data: {} })),
  )
  for (const response of responses) expect([422, 429]).toContain(response.status())

  await page.getByLabel('Your question').fill('Calculate total sales.')
  const responsePromise = page.waitForResponse('**/api/query')
  await page.getByRole('button', { name: 'Get answer' }).click()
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
