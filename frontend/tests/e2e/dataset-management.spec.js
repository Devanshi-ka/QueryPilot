import { expect, test } from '@playwright/test'

const api = 'http://127.0.0.1:58108/api/datasets'
const active = (page) => page.getByRole('combobox', { name: 'Active dataset' })
const confirm = (page) => page.getByRole('dialog', { name: 'Delete dataset?' })

async function seed(page, baseURL, name) {
  const response = await page.request.post(api, {
    headers: { Origin: new URL(baseURL).origin },
    multipart: { file: { name, mimeType: 'text/csv', buffer: Buffer.from('City,Amount\nPune,15\nDelhi,20\n') } },
  })
  expect(response.status()).toBe(201)
  return response.json()
}

for (const width of [1440, 820, 390]) {
  test(`dataset details and confirmation fit a ${width}px viewport`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height: 850 })
    const filename = `measurements-${'long-file-name-'.repeat(10)}.csv`
    const dataset = await seed(page, baseURL, filename)
    await page.goto('/#datasets')
    await active(page).selectOption(dataset.id)
    const row = page.getByRole('listitem').filter({ has: page.getByRole('heading', { name: filename }) })
    await expect(row.getByText('2 rows · 2 columns')).toBeVisible()
    await expect(row.getByText('Active', { exact: true })).toBeVisible()
    await expect(row.locator('time')).toHaveAttribute('datetime', dataset.expires_at)
    const trigger = row.getByRole('button', { name: `Delete ${filename}` })
    await trigger.click()
    const dialog = confirm(page)
    await expect(dialog).toContainText(filename)
    await expect(dialog).toContainText('This action cannot be undone.')
    await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused()
    const bounds = await dialog.boundingBox()
    expect(bounds.x).toBeGreaterThanOrEqual(0)
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await dialog.getByRole('button', { name: 'Cancel' }).click()
    await expect(dialog).toHaveCount(0)
    await expect(trigger).toBeFocused()
    const owned = await page.request.get(api)
    expect((await owned.json()).map(({ id }) => id)).toContain(dataset.id)
  })
}

test('deleting an inactive dataset preserves results and deleting the active dataset clears them', async ({ page, baseURL }) => {
  const selected = await seed(page, baseURL, 'active.csv')
  const inactive = await seed(page, baseURL, 'inactive.csv')
  await page.goto('/#query')
  await active(page).selectOption(selected.id)
  await page.getByLabel('Your question').fill('Show all rows.')
  await page.getByRole('button', { name: 'Get answer' }).click()
  const chart = page.getByRole('region', { name: 'Chart preview' })
  await expect(chart.locator('.recharts-bar-rectangle path')).toHaveCount(2)

  async function remove(dataset) {
    await page.getByRole('link', { name: 'Dataset Management' }).click()
    await page.getByRole('button', { name: `Delete ${dataset.filename}` }).click()
    const deleted = page.waitForResponse((response) =>
      response.url() === `${api}/${dataset.id}` && response.request().method() === 'DELETE')
    await confirm(page).getByRole('button', { name: 'Delete dataset' }).click()
    expect((await deleted).status()).toBe(204)
    await expect(page.getByRole('heading', { name: dataset.filename })).toHaveCount(0)
    await expect(active(page).getByRole('option', { name: dataset.filename })).toHaveCount(0)
  }

  await remove(inactive)
  await expect(active(page)).toHaveValue(selected.id)
  await page.getByRole('link', { name: 'Query workspace' }).click()
  await page.getByText('Technical details', { exact: true }).click()
  await expect(page.locator('pre code')).toContainText('FROM uploaded_data')
  await expect(page.getByRole('cell', { name: 'Pune' })).toBeVisible()
  await expect(chart.locator('.recharts-bar-rectangle path')).toHaveCount(2)
  await page.getByRole('link', { name: 'Dashboard' }).click()
  const profile = page.getByRole('region', { name: 'Column information' })
  await expect(profile.getByRole('cell', { name: 'Numbers', exact: true })).toBeVisible()

  await remove(selected)
  await expect(active(page)).toHaveValue('')
  await expect(page.getByText('No datasets to manage.')).toBeVisible()
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('region', { name: 'Dashboard statistics' }).getByText('₹2,40,147')).toBeVisible()
  await expect(profile).toHaveCount(0)
  await expect(page.locator('pre code')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Query result table' })).toHaveCount(0)
  await expect(chart).toHaveCount(0)
})

test('a dataset removed elsewhere shows the unavailable message and refreshes the list', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'gone.csv')
  await page.goto('/#datasets')
  await page.getByRole('button', { name: 'Delete gone.csv' }).click()
  const removed = await page.request.delete(`${api}/${dataset.id}`, { headers: { Origin: new URL(baseURL).origin } })
  expect(removed.status()).toBe(204)
  await confirm(page).getByRole('button', { name: 'Delete dataset' }).click()
  await expect(page.getByRole('alert')).toContainText('This dataset is no longer available.')
  await expect(page.getByText('No datasets to manage.')).toBeVisible()
})

test('deletion failures keep the dataset and allow a retry without duplicate requests', async ({ page, baseURL }) => {
  const dataset = await seed(page, baseURL, 'retry.csv')
  await page.goto('/#datasets')
  const url = `${api}/${dataset.id}`
  const dialog = confirm(page)
  const button = dialog.getByRole('button', { name: 'Delete dataset' })
  let release
  const pending = new Promise((resolve) => { release = resolve })
  let requests = 0
  await page.route(url, async (route) => {
    requests += 1
    await pending
    await route.abort()
  }, { times: 1 })
  await page.getByRole('button', { name: 'Delete retry.csv' }).click()
  try {
    await button.click()
    await expect(button).toBeDisabled()
    await page.keyboard.press('Escape')
    await expect(dialog).toBeVisible()
  } finally {
    release()
  }
  await expect(dialog.getByRole('alert')).toContainText('Could not confirm deletion.')
  expect(requests).toBe(1)

  for (const [status, message] of [[403, 'This session is not allowed'], [503, 'Could not delete the dataset']]) {
    await page.route(url, (route) => route.fulfill({ status, json: { detail: 'Internal details' } }), { times: 1 })
    await button.click()
    await expect(dialog.getByRole('alert')).toContainText(message)
    await expect(dialog).not.toContainText('Internal details')
  }
  await button.click()
  await expect(page.getByText('Deleted retry.csv.')).toBeVisible()
})
