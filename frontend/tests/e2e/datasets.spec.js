import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const api = 'http://127.0.0.1:58108/api/datasets'
const query = 'http://127.0.0.1:58108/api/query'
const exportQuery = `${query}/export`
const activeDataset = (page) => page.getByRole('combobox', { name: 'Active dataset' })
const sampleStats = (page) => page.getByRole('region', { name: 'Dashboard statistics' })
const summary = (page) => page.getByRole('region', { name: 'Dataset overview' })

async function seed(page, baseURL, name, csv = 'Name,City\nAda,Delhi\nSam,\n') {
  const response = await page.request.post(api, {
    headers: { Origin: new URL(baseURL).origin },
    multipart: { file: { name, mimeType: 'text/csv', buffer: Buffer.from(csv) } },
  })
  expect(response.status()).toBe(201)
  return response.json()
}

async function ask(page, question) {
  await page.getByLabel('Your question').fill(question)
  await page.getByRole('button', { name: 'Get answer' }).click()
}

test('selector shows loading and an empty list while keeping the Sample Database available', async ({ page }) => {
  let release
  const pending = new Promise((resolve) => { release = resolve })
  await page.route(api, async (route) => {
    await pending
    await route.continue()
  })
  await page.goto('/')
  const selector = activeDataset(page)
  await expect(selector).toHaveValue('')
  await expect(selector.getByRole('option', { name: 'Sample Database' })).toBeAttached()
  try {
    await expect(page.getByText('Loading datasets…')).toBeVisible()
    await expect(sampleStats(page).getByText('Total customers')).toBeVisible()
  } finally {
    release()
  }
  await expect(page.getByText('No uploaded datasets yet.')).toBeVisible()
  await expect(sampleStats(page).getByText('₹2,40,147')).toBeVisible()
})

test('import refreshes the selector and switching datasets updates the dashboard and survives navigation', async ({ page }) => {
  await page.goto('/#upload')
  await expect(page.getByText('No uploaded datasets yet.')).toBeVisible()
  await page.getByLabel('CSV file').setInputFiles({
    name: 'people.csv', mimeType: 'text/csv', buffer: Buffer.from('Name,City\nAda,Delhi\nSam,\n'),
  })
  await page.getByRole('button', { name: 'Import dataset' }).click()
  await expect(page.getByText('Dataset imported.')).toBeVisible()
  await expect(activeDataset(page).getByRole('option', { name: 'people.csv' })).toBeAttached()
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await activeDataset(page).selectOption({ label: 'people.csv' })
  await expect(summary(page).locator(':scope > dl dd')).toHaveText(['people.csv', '2', '2', '75%'])
  await expect(summary(page).getByRole('row', { name: /City Text 1 1/ })).toBeVisible()
  await expect(sampleStats(page)).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Sales analytics' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Products' }).click()
  await expect(page.getByText('This page uses the Sample Database.')).toBeVisible()
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(summary(page).getByText('people.csv')).toBeVisible()
  await activeDataset(page).selectOption({ label: 'Sample Database' })
  await expect(sampleStats(page).getByText('₹2,40,147')).toBeVisible()
  await expect(summary(page)).toHaveCount(0)
})

test('View summary opens the imported profile on mobile with no extra summary request for details', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  let requests = 0
  await page.route(`${api}/*/summary`, (route) => {
    requests += 1
    return route.continue()
  })
  await page.goto('/#upload')
  const header = `Department ${'long column name '.repeat(8).trim()}`
  await page.getByLabel('CSV file').setInputFiles({
    name: 'measurements.csv', mimeType: 'text/csv',
    buffer: Buffer.from(`${header},Measurement,Recorded\nSales,10,2026-01-10\nSales,20,2026-01-12\nSupport,,\n`),
  })
  await page.getByRole('button', { name: 'Import dataset' }).click()
  await page.getByRole('button', { name: 'View summary' }).click()
  await expect(page).toHaveURL(/#dashboard$/)
  await expect(activeDataset(page).locator('option:checked')).toHaveText('measurements.csv')
  const profile = summary(page).getByRole('region', { name: 'Column information' })
  await expect(profile.getByRole('row', { name: /Measurement Numbers 2 1/ })).toBeVisible()
  await expect(profile.getByRole('row', { name: /Recorded Dates 2 1/ })).toBeVisible()
  await expect(profile.getByRole('row', { name: /Department.*Text 3 0/ })).toBeVisible()
  await expect(profile.getByText('Average value')).toBeHidden()
  await profile.getByLabel('More details for Measurement').click()
  await expect(profile.getByText('Average value')).toBeVisible()
  await expect(profile.getByText('15', { exact: true })).toBeVisible()
  await profile.getByLabel('More details for Recorded').click()
  await expect(profile.getByText('2026-01-10', { exact: true })).toBeVisible()
  await profile.getByLabel(`More details for ${header}`).click()
  await expect(profile.getByText('Sales · 2 times', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  expect(await profile.evaluate((element) => element.scrollWidth > element.clientWidth)).toBeTruthy()
  expect(requests).toBe(1)
  await activeDataset(page).selectOption('')
  await expect(profile).toHaveCount(0)
  await expect(sampleStats(page)).toBeVisible()
})

test('basic column counts stay visible when the profile is unavailable', async ({ page, baseURL }) => {
  const owned = await seed(page, baseURL, 'basic.csv')
  await page.route(`${api}/${owned.id}/summary`, (route) => route.fulfill({
    json: {
      filename: 'basic.csv', row_count: 2, column_count: 1, completeness_percent: 50,
      columns: [{ label: 'Original name', non_empty_count: 1, data_type: null }],
    },
  }))
  await page.goto('/')
  await activeDataset(page).selectOption(owned.id)
  const profile = summary(page).getByRole('region', { name: 'Column information' })
  await expect(profile.getByRole('row', { name: /Original name Unknown 1 1/ })).toBeVisible()
  await expect(profile.getByText('Import the file again to see more details.')).toBeVisible()
})

test('the uploaded dashboard leads from an everyday overview to answers and optional SQL', async ({ page, baseURL }) => {
  const owned = await seed(page, baseURL, 'staff.csv',
    'Department,Score,Start date,Note,Unfilled\nSales,10,2026-01-10,42,\nSales,20,2026-01-12,text,\nSupport,,,text,\n')
  await page.goto('/')
  await activeDataset(page).selectOption(owned.id)

  const view = summary(page)
  await expect(view.locator(':scope > dl dd')).toHaveText(['staff.csv', '3', '5', '66.7%'])
  await expect(view.getByText('A record is one row in your uploaded file.')).toBeVisible()
  const missing = view.getByRole('region', { name: 'Missing information' })
  await expect(missing.getByText('5 empty cells across 3 columns.')).toBeVisible()
  await expect(missing.getByText('Most empty cells: Unfilled · 3 empty cells.')).toBeVisible()

  const profile = view.getByRole('region', { name: 'Column information' })
  for (const [label, type] of [['Department', 'Text'], ['Score', 'Numbers'], ['Start date', 'Dates'], ['Note', 'Mixed values'], ['Unfilled', 'No values']]) {
    await expect(profile.getByRole('row', { name: new RegExp(`${label} ${type}`) })).toBeVisible()
  }
  await expect(profile.getByText('Average value')).toBeHidden()
  await profile.getByLabel('More details for Score').press('Enter')
  await expect(profile.getByText('Average value')).toBeVisible()
  await expect(profile.getByText('Lowest value')).toBeVisible()
  await expect(profile.getByText('Highest value')).toBeVisible()

  const button = page.getByRole('button', { name: 'Get answer' })
  const results = page.getByRole('region', { name: 'Query result table' })
  await page.getByRole('button', { name: 'How many records are there?' }).click()
  await expect(page.getByLabel('Your question')).toBeFocused()
  await button.click()
  await expect(results.getByRole('columnheader', { name: 'Total records' })).toBeVisible()
  await expect(results.getByRole('cell', { name: '3', exact: true })).toBeVisible()

  await page.getByRole('button', { name: 'Show the first 10 records.' }).click()
  await button.click()
  await expect(results.getByRole('cell', { name: 'Support' })).toBeVisible()

  await page.getByRole('button', { name: 'Count records by Department', exact: true }).click()
  await button.click()
  await expect(results.getByRole('columnheader', { name: 'Records', exact: true })).toBeVisible()
  await expect(results.getByRole('row', { name: 'Sales 2' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Chart preview' }).getByRole('group', { name: 'Bar chart' })).toBeVisible()
  await expect(page.locator('pre code')).toBeHidden()
  await page.getByText('Technical details', { exact: true }).press('Enter')
  await expect(page.locator('pre code')).toBeVisible()
  await expect(page.locator('pre code')).toContainText('GROUP BY col_1')
  await page.getByText('Technical details', { exact: true }).press('Enter')
  await expect(page.locator('pre code')).toBeHidden()
})

for (const width of [820, 390]) {
  test(`friendly sections stay readable at ${width}px without suggesting a missing column`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height: 850 })
    const owned = await seed(page, baseURL, 'reading.csv', 'Name,Score\nAda,7\n')
    await page.goto('/')
    await activeDataset(page).selectOption(owned.id)
    await expect(summary(page).getByRole('region', { name: 'Missing information' })).toContainText('0 empty cells across 0 columns.')
    await expect(summary(page).getByText('Most empty cells:', { exact: false })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'How many records are there?' })).toBeVisible()
    await expect(page.getByRole('button', { name: /Count records by/ })).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  })
}

test('an unavailable dataset stays selected, clears its summary, and refreshes the list', async ({ page, baseURL }) => {
  const expired = await seed(page, baseURL, 'expired.csv')
  await page.goto('/')
  await activeDataset(page).selectOption(expired.id)
  await expect(summary(page).getByText('expired.csv')).toBeVisible()
  const removed = await page.request.delete(`${api}/${expired.id}`, { headers: { Origin: new URL(baseURL).origin } })
  expect(removed.status()).toBe(204)
  await page.getByRole('link', { name: 'Products' }).click()
  const refreshed = page.waitForResponse((response) => response.url() === api && response.request().method() === 'GET')
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(summary(page).getByRole('alert')).toContainText('This dataset is no longer available.')
  expect(await (await refreshed).json()).toEqual([])
  await expect(activeDataset(page)).toHaveValue(expired.id)
  await expect(summary(page).locator('dd')).toHaveCount(0)
  await expect(sampleStats(page)).toHaveCount(0)
  await activeDataset(page).selectOption('')
  await expect(sampleStats(page)).toBeVisible()
})

test('dataset list and summary failures offer independent retries', async ({ page, baseURL }) => {
  const owned = await seed(page, baseURL, 'retry.csv')
  await page.route(api, (route) => route.abort('failed'), { times: 1 })
  await page.goto('/')
  const listError = page.getByRole('alert').filter({ hasText: 'Could not connect to QueryPilot' })
  await listError.getByRole('button', { name: 'Try again' }).click()
  await page.route(`${api}/${owned.id}/summary`, (route) => route.abort('failed'), { times: 1 })
  await activeDataset(page).selectOption(owned.id)
  await expect(summary(page).getByRole('alert')).toContainText('Could not connect to QueryPilot')
  await summary(page).getByRole('button', { name: 'Try again' }).click()
  await expect(summary(page).getByText('retry.csv')).toBeVisible()
  await expect(summary(page).getByRole('row', { name: /Name Text 2 0/ })).toBeVisible()
})

test('malformed successful API responses show recoverable errors for datasets and queries', async ({ page, baseURL }) => {
  const owned = await seed(page, baseURL, 'retry.csv')
  await page.route(api, (route) => route.fulfill({ json: { unexpected: [] } }), { times: 1 })
  await page.goto('/')
  const listError = page.getByRole('alert').filter({ hasText: 'Could not load dataset information' })
  await expect(sampleStats(page).getByText('₹2,40,147')).toBeVisible()
  await listError.getByRole('button', { name: 'Try again' }).click()

  await page.route(`${api}/${owned.id}/summary`, (route) => route.fulfill({ json: { filename: 'retry.csv' } }), { times: 1 })
  await activeDataset(page).selectOption(owned.id)
  const dashboardError = summary(page).getByRole('alert')
  await expect(dashboardError).toContainText('Could not load dataset information')
  await dashboardError.getByRole('button', { name: 'Try again' }).click()
  await expect(summary(page).getByText('retry.csv')).toBeVisible()

  await page.getByRole('link', { name: 'Query workspace' }).click()
  await page.route(query, (route) => route.fulfill({
    json: { status: 'success', sql: 'SELECT 1', columns: ['value'], rows: [{}], row_count: 1, truncated: false },
  }), { times: 1 })
  await ask(page, 'Show all rows.')
  await expect(page.getByRole('alert')).toContainText('Something went wrong. Please try again.')
  await expect(page.locator('pre code')).toHaveCount(0)
  await ask(page, 'Show all rows.')
  await expect(page.getByRole('cell', { name: 'Ada' })).toBeVisible()
})

test('a delayed summary cannot overwrite the dashboard after switching datasets', async ({ page, baseURL }) => {
  const old = await seed(page, baseURL, 'old.csv', 'Old label\nAda\n')
  const current = await seed(page, baseURL, 'current.csv', 'Current date\n2024-02-29\n')
  let release
  let completed
  const pending = new Promise((resolve) => { release = resolve })
  const finished = new Promise((resolve) => { completed = resolve })
  await page.route(`${api}/${old.id}/summary`, async (route) => {
    try {
      const response = await route.fetch()
      await pending
      await route.fulfill({ response })
    } catch (error) {
      if (!/canceled|closed|target/i.test(error.message)) throw error
    } finally {
      completed()
    }
  })
  await page.goto('/')
  const started = page.waitForRequest(`${api}/${old.id}/summary`)
  await activeDataset(page).selectOption(old.id)
  await started
  try {
    await expect(summary(page).getByText('Preparing your dataset summary…')).toBeVisible()
    await expect(summary(page).getByRole('region', { name: 'Column information' })).toHaveCount(0)
    await activeDataset(page).selectOption(current.id)
    await expect(summary(page).getByText('current.csv')).toBeVisible()
  } finally {
    release()
  }
  await finished
  await expect(summary(page).getByText('current.csv')).toBeVisible()
  await expect(summary(page).getByText('old.csv')).toHaveCount(0)
  await expect(summary(page).getByRole('row', { name: /Current date Dates 1 0/ })).toBeVisible()
  await expect(summary(page).getByText('Old label', { exact: true })).toHaveCount(0)
})

test('a separate visitor cannot see an uploaded dataset in the selector', async ({ page, browser, baseURL }) => {
  const owned = await seed(page, baseURL, 'private.csv')
  await page.goto('/')
  await expect(activeDataset(page).getByRole('option', { name: 'private.csv' })).toBeAttached()
  const other = await browser.newContext()
  try {
    const guest = await other.newPage()
    await guest.goto(baseURL)
    await expect(guest.getByText('No uploaded datasets yet.')).toBeVisible()
    await expect(activeDataset(guest).getByRole('option')).toHaveCount(1)
    const forbidden = await other.request.get(`${api}/${owned.id}/summary`)
    expect(forbidden.status()).toBe(404)
  } finally {
    await other.close()
  }
})

test('the query workspace sends the selected ID, shows CSV results, and omits the ID for sample queries', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'offices.csv', 'Employee 名,City\n00123,Tokyo\n456,Delhi\n')
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  await expect(page.getByText('Using offices.csv')).toBeVisible()
  const csvRequest = page.waitForRequest(query)
  await ask(page, 'Find entries in Tokyo.')
  expect((await csvRequest).postDataJSON()).toEqual({ question: 'Find entries in Tokyo.', dataset_id: dataset.id })
  await page.getByText('Technical details', { exact: true }).click()
  await expect(page.getByText('Generated by Ollama')).toBeVisible()
  await expect(page.locator('pre code')).toContainText('FROM uploaded_data')
  const results = page.getByRole('region', { name: 'Query result table' })
  await expect(results.getByRole('columnheader', { name: 'Employee 名' })).toBeVisible()
  await expect(results.getByRole('cell', { name: '00123' })).toBeVisible()
  await expect(page.getByText(/Showing records where|Counted records where/)).toHaveCount(0)

  await activeDataset(page).selectOption('')
  await expect(results).toHaveCount(0)
  await expect(page.locator('pre code')).toHaveCount(0)
  await expect(page.getByText('Using Sample Database')).toBeVisible()
  const sampleRequest = page.waitForRequest(query)
  await ask(page, 'Calculate total sales.')
  expect((await sampleRequest).postDataJSON()).toEqual({ question: 'Calculate total sales.' })
  await expect(results.getByRole('cell', { name: '₹2,40,147' })).toBeVisible()
  await expect(page.getByText(/Showing records where|Counted records where/)).toHaveCount(0)
})

test('exact-match listing and count show the applied filter and the number of matches', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'tickets.csv', 'Ticket ID,Ticket Status\n00123,Open\n00124,open\n00125,Open\n')
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  const results = page.getByRole('region', { name: 'Results', exact: true })
  await ask(page, 'Show records where ticket-status is Open.')
  await expect(results.getByText('Showing records where Ticket Status is “Open”.')).toBeVisible()
  await expect(results.getByText('2 records found')).toBeVisible()
  await expect(results.getByRole('cell', { name: '00123' })).toBeVisible()
  await expect(results.getByRole('cell', { name: '00124' })).toHaveCount(0)

  await ask(page, 'Count records where Ticket Status is Open.')
  await expect(results.getByText('Counted records where Ticket Status is “Open”.')).toBeVisible()
  await expect(results.getByText('2 records found')).toBeVisible()
  await expect(results.getByRole('cell', { name: '2', exact: true })).toBeVisible()
})

test('zero exact matches show a helpful empty state and preserve the count result', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'tickets.csv', 'Status\nOpen\n')
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  const results = page.getByRole('region', { name: 'Results', exact: true })
  const empty = results.getByText('No records found where Status is “Closed”. Check the spelling or try another value.')
  await ask(page, 'Show records where Status is Closed.')
  await expect(results.getByText('Showing records where Status is “Closed”.')).toBeVisible()
  await expect(empty).toBeVisible()
  await expect(results.getByRole('table')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)

  await ask(page, 'Count records where Status is Closed.')
  await expect(results.getByText('Counted records where Status is “Closed”.')).toBeVisible()
  await expect(empty).toBeVisible()
  await expect(results.getByText('0 records found')).toBeVisible()
  await expect(results.getByRole('cell', { name: '0', exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('column clarification waits for a choice and resubmits the original question', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'cities.csv', 'Name,Home City,Home_City\nFirst,Ahmedabad.,Surat\nSecond,Surat,Ahmedabad.\n')
  const question = 'Show records where home-city is "Ahmedabad."'
  const requests = []
  page.on('request', (request) => {
    if (request.url() === query && request.method() === 'POST') requests.push(request.postDataJSON())
  })
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  await ask(page, question)

  const choices = page.getByRole('region', { name: 'Which column did you mean?' })
  await expect(choices.getByText('More than one column matches your question.', { exact: false })).toBeVisible()
  await expect(choices.getByRole('button', { name: 'Home City', exact: true })).toBeFocused()
  await expect(page.getByRole('table')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Download CSV' })).toBeDisabled()
  expect(requests).toEqual([{ question, dataset_id: dataset.id }])

  await choices.getByRole('button', { name: 'Home_City', exact: true }).click()
  await expect(page.getByText('Showing records where Home_City is “Ahmedabad.”')).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Second' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'First' })).toHaveCount(0)
  await expect(choices).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Download CSV' })).toBeEnabled()
  expect(requests).toEqual([
    { question, dataset_id: dataset.id },
    { question, dataset_id: dataset.id, clarification_index: 1 },
  ])
})

test('CSV download includes all matching uploaded records and editing invalidates the result', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'tickets.csv', `Ticket ID,Status\n${'00123,Open\n'.repeat(105)}`)
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  await ask(page, 'Show records where Status is Open.')
  await expect(page.getByText('Showing the first 100 records.')).toBeVisible()
  const button = page.getByRole('button', { name: 'Download CSV' })
  const pending = page.waitForEvent('download')
  await button.click()
  const file = await pending
  expect(file.suggestedFilename()).toBe('querypilot-results.csv')
  expect(await readFile(await file.path(), 'utf8')).toBe(
    `"Ticket ID","Status"\r\n${'"00123","Open"\r\n'.repeat(105)}`,
  )
  await page.getByLabel('Your question').fill('Count records where Status is Open.')
  await expect(button).toBeDisabled()
  await page.getByLabel('Your question').fill('Show records where Status is Open.')
  await expect(button).toBeDisabled()
})

test('switching datasets cancels a delayed CSV download', async ({ page, baseURL }) => {
  const old = await seed(page, baseURL, 'old.csv', 'Name\nAda\n')
  const current = await seed(page, baseURL, 'current.csv', 'Name\nSam\n')
  const downloads = []
  page.on('download', (file) => downloads.push(file))
  let release
  let completed
  const pending = new Promise((resolve) => { release = resolve })
  const finished = new Promise((resolve) => { completed = resolve })
  await page.route(exportQuery, async (route) => {
    try {
      const response = await route.fetch()
      await pending
      await route.fulfill({ response })
    } catch (error) {
      if (!/canceled|closed|target/i.test(error.message)) throw error
    } finally {
      completed()
    }
  }, { times: 1 })
  await page.goto('/#query')
  await activeDataset(page).selectOption(old.id)
  await ask(page, 'Show all rows.')
  try {
    await page.getByRole('button', { name: 'Download CSV' }).click()
    await expect(page.getByRole('button', { name: 'Downloading CSV…' })).toBeDisabled()
    await activeDataset(page).selectOption(current.id)
    await expect(page.getByRole('button', { name: 'Download CSV' })).toBeDisabled()
  } finally {
    release()
  }
  await finished
  await ask(page, 'Show all rows.')
  await expect(page.getByRole('cell', { name: 'Sam' })).toBeVisible()
  expect(downloads).toHaveLength(0)
})

test('a failed CSV export explains the limit and keeps the query result', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'tickets.csv', 'Status\nOpen\n')
  await page.route(exportQuery, (route) => route.fulfill({
    status: 413,
    json: { detail: 'This export exceeds 5 MiB. Ask for fewer records or columns.' },
    headers: { 'access-control-allow-origin': baseURL, 'access-control-allow-credentials': 'true' },
  }))
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  await ask(page, 'Show all rows.')
  const download = page.getByRole('button', { name: 'Download CSV' })
  await download.click()
  await expect(page.getByRole('alert')).toContainText('This export exceeds 5 MiB.')
  await expect(page.getByRole('cell', { name: 'Open' })).toBeVisible()
  await expect(download).toBeEnabled()
})

test('editing the question clears old clarification choices', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'cities.csv', 'Home City,Home_City\nAhmedabad,Surat\n')
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  await ask(page, 'Show records where home-city is Ahmedabad.')
  const choices = page.getByRole('region', { name: 'Which column did you mean?' })
  await expect(choices).toBeVisible()
  const later = 'Count records where Home City is Ahmedabad.'
  await page.getByLabel('Your question').fill(later)
  await expect(choices).toHaveCount(0)
  const request = page.waitForRequest(query)
  await page.getByRole('button', { name: 'Get answer' }).click()
  expect((await request).postDataJSON()).toEqual({ question: later, dataset_id: dataset.id })
  await expect(page.getByText('Counted records where Home City is “Ahmedabad”.')).toBeVisible()
})

test('a failed clarification shows feedback and lets the user retry their choice', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'cities.csv', 'Home City,Home_City\nAhmedabad,Surat\n')
  let failed = false
  await page.route(query, async (route) => {
    if (!failed && route.request().method() === 'POST'
      && route.request().postDataJSON().clarification_index !== undefined) {
      failed = true
      await route.abort()
    } else {
      await route.continue()
    }
  })
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  await ask(page, 'Show records where home-city is Ahmedabad.')
  const choice = page.getByRole('button', { name: 'Home City', exact: true })
  await choice.click()
  await expect(page.getByRole('alert')).toContainText('Could not reach the backend')
  await expect(choice).toBeEnabled()
  await choice.click()
  await expect(page.getByRole('cell', { name: 'Ahmedabad' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('switching datasets during a query prevents delayed SQL and rows from appearing', async ({ page, baseURL }) => {
  const old = await seed(page, baseURL, 'old.csv', 'Name,Score\nAda,1\n')
  const current = await seed(page, baseURL, 'current.csv', 'Person,Amount\nCurrent,2\n')
  const chart = page.getByRole('region', { name: 'Chart preview' })
  let release
  let completed
  const pending = new Promise((resolve) => { release = resolve })
  const finished = new Promise((resolve) => { completed = resolve })
  await page.route(query, async (route) => {
    try {
      const response = await route.fetch()
      await pending
      await route.fulfill({ response })
    } catch (error) {
      if (!/canceled|closed|target/i.test(error.message)) throw error
    } finally {
      completed()
    }
  }, { times: 1 })
  await page.goto('/#query')
  await activeDataset(page).selectOption(old.id)
  try {
    await ask(page, 'Show all rows.')
    await expect(page.getByText('Finding your answer…')).toBeVisible()
    await activeDataset(page).selectOption(current.id)
    await expect(page.getByText('Finding your answer…')).toHaveCount(0)
    await expect(page.locator('pre code')).toHaveCount(0)
    await expect(chart).toHaveCount(0)
    await ask(page, 'Show all rows.')
    await expect(page.getByRole('cell', { name: 'Current' })).toBeVisible()
  } finally {
    release()
  }
  await finished
  await expect(page.getByRole('cell', { name: 'Current' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Ada' })).toHaveCount(0)
  await expect(chart.getByLabel('Y-axis').locator('option:checked')).toHaveText('Amount')
  await expect(chart.getByRole('group', { name: 'Bar chart' })).toBeVisible()
  await activeDataset(page).selectOption(old.id)
  await expect(chart).toHaveCount(0)
})

test('an unavailable CSV query keeps the selection and shows an actionable error', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'gone.csv')
  await page.goto('/#query')
  await activeDataset(page).selectOption(dataset.id)
  await ask(page, 'Calculate total sales.')
  await expect(page.getByRole('alert')).toContainText('Try a CSV template')

  const deleted = await page.request.delete(`${api}/${dataset.id}`, { headers: { Origin: new URL(baseURL).origin } })
  expect(deleted.status()).toBe(204)
  await ask(page, 'Show all rows.')
  await expect(page.getByRole('alert')).toContainText('expired or is unavailable')
  await expect(activeDataset(page)).toHaveValue(dataset.id)
  await expect(page.locator('pre code')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Get answer' })).toBeEnabled()
})
