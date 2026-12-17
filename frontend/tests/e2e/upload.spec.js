import { expect, test } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const fixture = fileURLToPath(new URL('../fixtures/employees.csv', import.meta.url))
const uploadEndpoint = (url) => url.pathname === '/api/uploads/csv/validate'
const fileInput = (page) => page.getByLabel('CSV file', { exact: true })

function csv(name, content) {
  return { name, mimeType: 'text/csv', buffer: Buffer.from(content) }
}

test('keyboard Browse Files uploads a CSV and shows summary, columns, and ten rows', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Upload Dataset' }).click()
  await expect(page.getByRole('heading', { name: 'Upload Dataset', exact: true })).toBeVisible()
  const browse = page.getByRole('button', { name: 'Browse Files' })
  await expect(browse).toBeEnabled()
  let resumeUpload
  const held = new Promise((resolve) => { resumeUpload = resolve })
  await page.route(uploadEndpoint, async (route) => {
    if (route.request().method() === 'POST') await held
    await route.continue()
  })

  const chooser = page.waitForEvent('filechooser')
  await browse.press('Enter')
  await (await chooser).setFiles(fixture)
  try {
    await expect(page.getByRole('region', { name: 'CSV upload' }).getByRole('status'))
      .toHaveText('Uploading and validating CSV…')
    await expect(browse).toBeDisabled()
  } finally {
    resumeUpload()
  }

  const summary = page.getByRole('region', { name: 'Dataset summary' })
  await expect(summary.getByRole('status')).toHaveText('CSV validated successfully.')
  await expect(summary.locator('dd')).toHaveText(['employees.csv', /\d+ bytes/, '11', '3'])
  const columns = page.getByRole('region', { name: 'CSV column information' })
  await expect(columns.getByRole('cell', { name: 'Department' })).toBeVisible()
  const preview = page.getByRole('region', { name: 'CSV data preview' })
  await expect(preview.getByRole('columnheader')).toHaveText(['Employee', 'Department', 'Salary'])
  await expect(preview.locator('tbody tr')).toHaveCount(10)
  await expect(preview.getByText('Employee 11')).toHaveCount(0)

  await page.getByRole('button', { name: 'Remove preview' }).click()
  await expect(preview).toHaveCount(0)
  await fileInput(page).setInputFiles(csv('second.csv', 'Name\nTess\n'))
  await expect(summary.getByText('second.csv')).toBeVisible()
  await expect(preview.getByRole('cell', { name: 'Tess' })).toBeVisible()
})

test('the file chooser feedback covers wrong extensions, empty files, and oversize files', async ({ page }) => {
  await page.goto('/#upload')
  await fileInput(page).setInputFiles(csv('sample.txt', 'Name\nAda\n'))
  await expect(page.getByRole('alert')).toContainText('Choose a .csv file')
  await fileInput(page).setInputFiles(csv('empty.csv', ''))
  await expect(page.getByRole('alert')).toContainText('The file is empty')
  await fileInput(page).setInputFiles(csv('large.csv', 'x'.repeat(5 * 1024 * 1024 + 1)))
  await expect(page.getByRole('alert')).toContainText('The file exceeds the 5 MB limit')
})

test('backend CSV and encoding errors remain readable', async ({ page }) => {
  await page.goto('/#upload')
  await fileInput(page).setInputFiles(csv('broken.csv', 'Name,City\nAda\n'))
  await expect(page.getByRole('alert')).toContainText('unexpected number of columns')
  await fileInput(page).setInputFiles({
    name: 'encoded.csv', mimeType: 'text/csv', buffer: Buffer.from('Name\nJosé\n', 'latin1'),
  })
  await expect(page.getByRole('alert')).toContainText('Unsupported encoding')
})

test('an invalid success response displays an error and allows a real upload', async ({ page }) => {
  await page.goto('/#upload')
  await page.route(uploadEndpoint, (route) => route.fulfill({
    status: 200,
    headers: { 'Access-Control-Allow-Origin': route.request().headers().origin },
    json: {
      success: true, filename: 'employees.csv', file_size: 12, total_rows: 1, total_columns: 1,
      columns: ['Name'], non_empty_counts: [1], preview: [[{ unexpected: 'object' }]],
    },
  }), { times: 1 })
  await fileInput(page).setInputFiles(fixture)
  await expect(page.getByRole('alert')).toContainText('The server returned an invalid CSV preview')
  await expect(page.getByRole('button', { name: 'Browse Files' })).toBeEnabled()
  await expect(page.getByRole('region', { name: 'Dataset summary' })).toHaveCount(0)
  await fileInput(page).setInputFiles(fixture)
  await expect(page.getByRole('region', { name: 'Dataset summary' })).toBeVisible()
})

test('removing a preview with the keyboard restores focus to Browse Files', async ({ page }) => {
  await page.goto('/#upload')
  await fileInput(page).setInputFiles(fixture)
  await page.getByRole('button', { name: 'Remove preview' }).press('Enter')
  await expect(page.getByRole('button', { name: 'Browse Files' })).toBeFocused()
})

test('a disconnected backend shows an upload-specific error', async ({ page }) => {
  await page.goto('/#upload')
  await page.route(uploadEndpoint, (route) => route.abort('connectionfailed'))
  await fileInput(page).setInputFiles(fixture)
  await expect(page.getByRole('alert')).toContainText('Could not reach the backend')
  await expect(page.getByRole('button', { name: 'Browse Files' })).toBeEnabled()
})

test('a mobile drag-and-drop preview scrolls inside the table without page overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#upload')
  const transfer = await page.evaluateHandle(() => {
    const names = Array.from({ length: 12 }, (_, index) => `header_${index}`).join(',')
    const cells = Array.from({ length: 12 }, () => 'unbroken'.repeat(40)).join(',')
    const data = new DataTransfer()
    data.items.add(new File([`${names}\n${cells}\n`], 'wide.csv', { type: 'text/csv' }))
    return data
  })
  const target = page.getByText('Drag and drop a CSV file here')
  await target.dispatchEvent('dragover', { dataTransfer: transfer })
  await target.dispatchEvent('drop', { dataTransfer: transfer })
  await expect(page.getByText('wide.csv')).toBeVisible()
  const preview = page.getByRole('region', { name: 'CSV data preview' })
  await expect(preview.getByRole('columnheader', { name: 'header_0' })).toBeVisible()
  expect(await preview.evaluate((node) => node.scrollWidth > node.clientWidth)).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
})
