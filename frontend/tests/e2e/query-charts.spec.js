import { expect, test } from '@playwright/test'

const backend = 'http://127.0.0.1:58108/api'
const chartRegion = (page) => page.getByRole('region', { name: 'Chart preview' })

async function selectCsv(page, baseURL, name, data) {
  const response = await page.request.post(`${backend}/datasets`, {
    headers: { Origin: new URL(baseURL).origin },
    multipart: { file: { name, mimeType: 'text/csv', buffer: Buffer.from(data) } },
  })
  expect(response.status()).toBe(201)
  const { id } = await response.json()
  await page.goto('/#query')
  await page.getByRole('combobox', { name: 'Active dataset' }).selectOption(id)
  return id
}

async function query(page, question = 'Show all rows.') {
  await page.getByLabel('Your question').fill(question)
  await page.getByRole('button', { name: 'Generate Query' }).click()
}

test('numeric CSV strings produce bars, even when category labels repeat or are long on mobile', async ({ page, baseURL }) => {
  const category = 'A very long category label that should fit on a mobile screen'
  await page.setViewportSize({ width: 390, height: 844 })
  await selectCsv(page, baseURL, 'observations.csv', `Label,Weight\n${category},2.5\n${category},3.75\n`)
  await query(page)
  const chart = chartRegion(page)
  await expect(chart.getByLabel('X-axis')).toHaveValue('0')
  await expect(chart.getByLabel('Y-axis')).toHaveValue('1')
  const bars = chart.getByRole('group', { name: 'Bar chart' }).locator('.recharts-bar-rectangle path')
  await expect(bars).toHaveCount(2)
  await expect(chart.locator('svg text').filter({ hasText: /^A very long cat…$/ }).first()).toBeVisible()
  await bars.first().hover()
  await expect(chart.getByText(`Label · ${category}`)).toBeVisible()
  await expect(chart.getByText('Weight · 2.5')).toBeVisible()
  await expect(chart.getByText('Result row 1')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Query result table' }).getByText(category)).toHaveCount(2)
  expect(await page.locator('body').evaluate((body) => body.scrollWidth)).toBeLessThanOrEqual(390)
})

test('distinct ISO timestamps select a chronological line and users can switch to bars', async ({ page, baseURL }) => {
  await selectCsv(page, baseURL, 'readings.csv', 'Recorded At,Temperature\n2026-03-03T12:00:00Z,25\n2026-03-01T08:00:00+05:30,20\n2026-03-03T08:00:00Z,22\n')
  await query(page)
  const chart = chartRegion(page)
  const line = chart.getByRole('group', { name: 'Line chart' })
  await expect(line.locator('.recharts-line-curve')).toHaveCount(1)
  const dots = line.locator('.recharts-line-dot')
  await expect(dots).toHaveCount(3)
  const positions = await dots.evaluateAll((items) => items.map((item) => Number(item.getAttribute('cx'))))
  expect(positions[1] - positions[0]).toBeGreaterThan(positions[2] - positions[1])
  await dots.first().hover()
  await expect(chart.getByText('Temperature · 20')).toBeVisible()
  await chart.getByLabel('Chart type').selectOption('bar')
  await expect(chart.getByRole('group', { name: 'Bar chart' }).locator('.recharts-bar-rectangle path')).toHaveCount(3)
  await expect(line).toHaveCount(0)
})

test('manual axes distinguish duplicate SQL aliases and report missing and invalid values', async ({ page, baseURL }) => {
  await selectCsv(page, baseURL, 'aliases.csv', 'Town,Score\nDelhi,1\n')
  await page.route(`${backend}/query`, (route) => route.fulfill({
    json: {
      status: 'success', sql: 'SELECT col_1 AS Result, col_2 AS Result, col_1 AS Note FROM uploaded_data',
      columns: ['Result', 'Result', 'Note'],
      rows: [['Delhi', '12', 'a'], ['Rome', '1,2', 'b'], ['Paris', null, 'c'], ['Oslo', '  ', 'd'], [' ', '4', 'e'], ['Lima', 2, 'f']],
      row_count: 6, truncated: false,
    },
  }))
  await query(page)
  const chart = chartRegion(page)
  await expect(chart.getByText('Choose an X-axis and a numeric Y-axis')).toBeVisible()
  await chart.getByLabel('X-axis').selectOption({ label: 'Result (column 1)' })
  await chart.getByLabel('Y-axis').selectOption({ label: 'Result (column 2)' })
  const bars = chart.getByRole('group', { name: 'Bar chart' }).locator('.recharts-bar-rectangle path')
  await expect(bars).toHaveCount(2)
  await expect(chart.getByRole('status')).toContainText('3 with missing axis values and 1 with invalid numeric values')
  await expect(chart.getByLabel('Chart type').getByRole('option', { name: 'Line' })).toBeDisabled()
  await expect(page.getByRole('region', { name: 'Query result table' }).getByRole('row')).toHaveCount(7)
})

test('identifier-like columns stay in the table without becoming measures', async ({ page, baseURL }) => {
  await selectCsv(page, baseURL, 'identifiers.csv', 'CustomerID,Reference,Payload\n123,00041,abc12\n456,921,none\n')
  await query(page)
  await expect(chartRegion(page).getByText('A chart needs two columns, including a numeric measure.')).toBeVisible()
  await expect(page.getByRole('cell', { name: '00041' })).toBeVisible()
  await expect(chartRegion(page).locator('.recharts-surface')).toHaveCount(0)
})

test('header-only results show the empty table state without a chart', async ({ page, baseURL }) => {
  await selectCsv(page, baseURL, 'header-only.csv', 'Group,Amount\n')
  await query(page)
  await expect(page.getByText('The query ran successfully, but no rows matched.')).toBeVisible()
  await expect(chartRegion(page)).toHaveCount(0)
})

test('charts use only the returned rows when a real query is truncated', async ({ page, baseURL }) => {
  const records = Array.from({ length: 105 }, (_, index) => `Category ${index + 1},1`).join('\n')
  await selectCsv(page, baseURL, 'many.csv', `Category,Measure\n${records}\n`)
  await query(page)
  const chart = chartRegion(page)
  await expect(chart.getByText('The query results were truncated.')).toBeVisible()
  await expect(chart.locator('.recharts-bar-rectangle path')).toHaveCount(100)
  await expect(page.getByRole('cell', { name: 'Category 101', exact: true })).toHaveCount(0)
})
