import AxeBuilder from '@axe-core/playwright'
import type { Own, ProjectData } from '../src/api'
import { expect, PROJECT, ready, test, type Sent } from './server'

const DATA = `${PROJECT}/data`
const own = (sent: Sent[]) => (sent.at(-1)!.body as { content: Own }).content

test('a value of the customer counts until the project writes another one', async ({ page, sent }) => {
  await page.goto(DATA)
  await expect(page.getByRole('list', { name: 'Layers of this project' }).getByRole('listitem')).toHaveText([/^Platform tests.*Base team/, /^Customer tests OEM A.*Needs platform/, /^This project/])
  const row = page.getByRole('row').filter({ has: page.getByLabel('start_time', { exact: true }) })
  const field = row.getByRole('textbox')
  await expect(field).toHaveValue('')
  await expect(field).toHaveAttribute('placeholder', '800ms')
  await expect(row).toContainText('Customer tests OEM A')
  await field.fill('950')
  await field.press('Tab')
  await expect(field).toHaveAccessibleDescription(/Write a time with its unit/)
  await field.fill('950ms')
  await field.press('Tab')
  await expect(row).toContainText('This projectin place of 800ms (Customer tests OEM A)')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => sent.length).toBe(1)
  expect(own(sent).values.start_time).toBe('950ms')
  expect(own(sent).values).not.toHaveProperty('unknown_did') // the project does not repeat what the customer says
  await row.getByRole('button', { name: 'Use 800ms (Customer tests OEM A) again' }).click()
  await page.keyboard.press('Control+s')
  await expect.poll(() => sent.length).toBe(2)
  expect(own(sent).values).not.toHaveProperty('start_time')
})

test('what is missing, and which test has another value', async ({ page }) => {
  await page.goto(DATA)
  await expect(page.getByRole('row').filter({ has: page.getByLabel('tolerance', { exact: true }) })).toContainText('BASE-006 uses 400ms (This project)')
  await page.getByRole('group', { name: 'From' }).getByRole('button', { name: /^Missing/ }).click()
  await expect(page).toHaveURL(/from=missing/)
  await expect(page.getByLabel('wake_line', { exact: true })).toHaveClass('missing')
  await expect(page.getByLabel('start_time', { exact: true })).toHaveCount(0)
})

test('rows of the customer and of the project are one table', async ({ page, sent, answers }) => {
  const data = answers['/projects/demo/data'] as ProjectData
  data.content.lists.identifiers = [{ name: 'Coding', did: '0x0110', length: 2 }]
  await page.goto(`${DATA}?tab=lists&list=identifiers`)
  const table = page.getByRole('table', { name: 'identifiers' })
  await expect(table.getByRole('row', { name: /^VIN/ })).toContainText('Customer tests OEM A')
  await table.getByRole('button', { name: 'Leave out VIN' }).click()
  const dialog = page.getByRole('dialog', { name: 'Leave out VIN' })
  await dialog.getByLabel('Why does it not fit this project?').fill('This ECU gets no VIN')
  await dialog.getByRole('button', { name: 'Leave out' }).click()
  await expect(table.getByRole('row', { name: /^VIN/ })).toContainText('Left outThis ECU gets no VIN')
  await table.getByLabel('Part number: length').fill('10')
  await page.getByRole('button', { name: 'Add row' }).click()
  await table.getByLabel('Row 5: did').fill('0xF18C')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('alert')).toContainText('identifiers: each row needs a name')
  expect(sent).toEqual([])
  await table.getByLabel('Row 5: name').fill('Serial number')
  await table.getByLabel('Row 5: name').press('Tab')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => sent.length).toBe(1)
  expect(own(sent).lists.identifiers).toEqual([
    { name: 'Coding', did: '0x0110', length: 2 }, { name: 'VIN', leave_out: 'This ECU gets no VIN' }, { name: 'Part number', length: 10 }, { name: 'Serial number', did: '0xF18C' },
  ])
})

test('a list from the bus without one message', async ({ page, sent }) => {
  await page.goto(`${DATA}?tab=lists&list=messages_sent`)
  await page.getByRole('button', { name: 'Leave out a message' }).click()
  await page.getByRole('menuitem', { name: 'LightStatus' }).click()
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => sent.length).toBe(1)
  expect(own(sent).lists.messages_sent).toMatchObject({ from_bus: 'body', direction: 'sent', leave_out: ['LightStatus'] })
})

test('a shared test is adjusted from its own page, with a reason', async ({ page, sent, answers }) => {
  const data = answers['/projects/demo/data'] as ProjectData
  await page.goto(`${PROJECT}/tests/COM-001`)
  await page.getByRole('button', { name: 'Change for this project' }).click()
  const dialog = page.getByRole('dialog', { name: 'Change COM-001 for this project' })
  await expect(dialog.getByRole('button', { name: 'Save' })).toBeDisabled()
  await dialog.getByRole('combobox', { name: /^For/ }).selectOption('Only LightStatus')
  await dialog.getByLabel('Level').selectOption('Full')
  await dialog.getByLabel('Longest time').fill('5min')
  await dialog.getByLabel('More requirements').fill('CB-7, CB-8')
  await dialog.getByLabel('Why?').fill('The light comes with the next release')
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' })
    const { violations } = await new AxeBuilder({ page }).include('[role=dialog]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    expect(violations.map((v) => `${v.id}: ${v.nodes[0]!.html.slice(0, 200)}`)).toEqual([])
  }
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(dialog).toBeHidden()
  expect(sent[0]).toMatchObject({ method: 'PUT', path: '/projects/demo/data', body: { version: data.version } })
  expect(own(sent).adjust['COM-001[LightStatus]']).toEqual({ level: 'full', timeout: '5min', reason: 'The light comes with the next release' })
  expect(own(sent).references['COM-001[LightStatus]']).toEqual(['CB-7', 'CB-8'])
  expect(own(sent).adjust).toHaveProperty('BASE-006') // the others stay
})

test('a test is switched off, and a change is taken back', async ({ page, sent }) => {
  await page.goto(`${DATA}?tab=decisions`)
  await expect(page.getByRole('row', { name: /^COM-009 Replaced/ })).toContainText('OEMA-NM-001 runs instead')
  await page.getByRole('button', { name: 'Take back the change of BASE-006' }).click()
  await page.getByRole('button', { name: 'Change a test' }).click()
  const dialog = page.getByRole('dialog', { name: 'Change a shared test for this project' })
  await dialog.getByRole('combobox', { name: /^Test/ }).fill('diag-*')
  await dialog.getByRole('button', { name: 'Does not run here' }).click()
  await dialog.getByLabel('Why?').fill('No diagnostics in this variant')
  await dialog.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByRole('row', { name: /^DIAG-\* Switched off/ })).toContainText('This project')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => sent.length).toBe(1)
  expect(own(sent).skip).toHaveProperty('DIAG-*', 'No diagnostics in this variant')
  expect(own(sent).adjust).not.toHaveProperty('BASE-006')
})

test('from the requirement to its own tool, and which layer has the test', async ({ page }) => {
  await page.goto(`${PROJECT}/tests`)
  await page.getByLabel('From').selectOption('Customer tests OEM A')
  await expect(page.getByRole('table', { name: 'Tests' }).locator('tbody tr')).toHaveCount(2)
  await page.getByRole('link', { name: 'OEMA-NM-001' }).click()
  await expect(page.getByRole('link', { name: /^OEMA-0305/ })).toHaveAttribute('href', 'https://requirements.example.com/oem-a/0305')
  await expect(page.getByRole('table', { name: 'Project data' })).toContainText('Default')
  await page.goto(`${PROJECT}/tests?only=adjusted`)
  await expect(page.getByRole('row', { name: /^BASE-005/ })).toContainText('Adjusted by Customer tests OEM A')
})

test('which team has to look', async ({ page }) => {
  await page.goto(`${PROJECT}/overview`)
  await page.getByRole('table', { name: 'Who has to look' }).getByRole('link', { name: '3 to review' }).click()
  await expect(page).toHaveURL(/runs\/102\?only=failed&team=Base/)
  await ready(page)
  await expect(page.getByLabel('Owner')).toHaveValue('Base team')
  await expect(page.locator('.tests .test')).not.toHaveCount(0)
  await page.getByLabel('Owner').selectOption('Body team')
  await expect(page.locator('.tests .test b', { hasText: 'COM' })).toHaveCount(0)
})

test('a viewer sees where the data comes from, and cannot change it', async ({ page, answers }) => {
  answers['/auth/me'] = { ...(answers['/auth/me'] as object), role: 'viewer' }
  await page.goto(DATA)
  await expect(page.getByLabel('start_time', { exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: /^(Save|Add value|Remove|Use )/ })).toHaveCount(0)
  await page.getByRole('tab', { name: /^Changes to shared tests/ }).click()
  await expect(page.getByRole('row', { name: /^BASE-005 Adjusted/ })).toHaveText([/This project/, /Customer tests OEM A/])
  await expect(page.getByRole('button', { name: /Change a test|Edit|Take back/ })).toHaveCount(0)
})
