import AxeBuilder from '@axe-core/playwright'
import { expect, PROJECT, ready, RUN, test } from './server'

test('a failed run shows the first failure, and the keys go to the next one', async ({ page }) => {
  await page.goto(RUN)
  const detail = page.locator('.detail')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('COM-001[BodyStatus]')
  await expect(detail.locator('.reason')).toContainText('Expected a mean of 18 to 22 ms')
  await expect(detail.getByRole('group', { name: /Curve of BodyStatus: cycle time/ })).toBeVisible()
  await page.keyboard.press('f')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('COM-001[LightStatus]')
  await expect(page).toHaveURL(/test=Smoke%2FCOM-001%5BLightStatus%5D/) // so the link can be sent to somebody
  await page.goBack()
  await expect(page).not.toHaveURL(/runs\/102\?test/)
})

test('review of several failures with the same cause', async ({ page, sent }) => {
  await page.goto(RUN)
  await page.getByRole('button', { name: 'Review', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Why has COM-001[BodyStatus] failed?' })
  await dialog.getByRole('radio', { name: /Software of the ECU/ }).check()
  await dialog.getByLabel('What did you find?').fill('Timer of the CAN stack')
  await dialog.getByRole('checkbox', { name: /COM-001\[LightStatus\]/ }).check()
  await dialog.getByRole('button', { name: 'Save for 2 tests' }).click()
  await expect(dialog).toBeHidden()
  const [review] = sent
  expect(review).toMatchObject({ method: 'POST', path: '/runs/102/reviews', body: { cause: 'software', comment: 'Timer of the CAN stack', ticket: '' } })
  expect((review!.body as { tests: number[] }).tests).toHaveLength(2)
})

test('the bench at the failure has the last messages with hexadecimal IDs', async ({ page }) => {
  await page.goto(`${RUN}?test=Smoke%2FCOM-001%5BBodyStatus%5D`)
  await page.getByRole('tab', { name: 'Bench at the failure' }).click()
  const row = page.getByRole('region', { name: 'Messages on the bus' }).getByRole('row', { name: /BodyCmd/ }).first()
  await expect(row).toContainText('210')
})

test('only the new failures', async ({ page }) => {
  await page.goto(RUN)
  await page.getByRole('button', { name: /new failure/ }).click()
  await expect(page).toHaveURL(/only=new/)
  for (const row of await page.locator('.tests .test').all()) await expect(row).toContainText('New')
})

test('the failed tests again', async ({ page, sent, answers }) => {
  answers['POST /runs/102/again'] = { ...(answers[RUN] as object), id: 103 }
  await page.goto(RUN)
  await page.getByRole('button', { name: 'Run again' }).click()
  await page.getByRole('menuitem', { name: /Only the .* failed tests/ }).click()
  await expect.poll(() => sent).toEqual([{ method: 'POST', path: '/runs/102/again', body: { only_failed: true } }])
})

test('filters live in the address and go to the server', async ({ page }) => {
  await page.goto(`${PROJECT}/runs`)
  const asked = page.waitForRequest((r) => r.url().includes('verdict=failed&verdict=error') && r.url().includes('q=1.4'))
  await page.getByRole('button', { name: 'Failed', exact: true }).click()
  await page.getByPlaceholder('Search build, person, number').fill('1.4')
  await asked
  await expect(page).toHaveURL(/show=failed/)
  await page.reload()
  await expect(page.getByRole('button', { name: 'Failed', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await expect(page).toHaveURL(/\/runs$/)
})

test('search from everywhere with the keyboard', async ({ page }) => {
  await page.goto(`${PROJECT}/overview`)
  await ready(page)
  await page.keyboard.press('Control+k')
  await page.keyboard.type('cycle time')
  await expect(page.getByRole('option', { name: /cycle time/ })).toBeVisible() // the tests are loaded when the search opens
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('A sent message is on the bus with the correct cycle time and length')
  await page.keyboard.press('/')
  await page.keyboard.type('102')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/runs\/102$/)
})

test('a new test from a copy: form, YAML, a mistake, save', async ({ page, sent }) => {
  await page.goto(`${PROJECT}/tests/new?copy=COM-001`)
  await page.getByRole('textbox', { name: /^ID/ }).fill('com-lamp-001')
  await page.getByLabel('Tags').fill('nightly, power')
  await page.getByRole('tab', { name: 'YAML' }).click()
  const box = page.getByRole('textbox', { name: 'Test as YAML' })
  await expect(box).toContainText('id: COM-LAMP-001')
  await box.press('Control+End')
  await page.keyboard.type('owner: Body: team')
  await expect(page.getByRole('alert')).toContainText('The last correct text is used')
  await page.keyboard.press('Shift+Home')
  await page.keyboard.type('owner: Body team')
  await expect(page.getByRole('alert')).toBeHidden()
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => sent.at(-1)?.path).toBe('/projects/demo/tests/COM-LAMP-001')
  expect((sent.at(-1)!.body as { content: object }).content).toMatchObject({ id: 'COM-LAMP-001', tags: ['nightly', 'power'], owner: 'Body team' })
})

test('unsaved changes are not lost by a click', async ({ page }) => {
  await page.goto(`${PROJECT}/pipelines/1`)
  await page.getByLabel('Description').fill('Another text')
  await page.getByRole('link', { name: 'Builds' }).click()
  const question = page.getByRole('alertdialog', { name: 'Leave this page?' })
  await question.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByLabel('Description')).toHaveValue('Another text')
  await page.getByRole('link', { name: 'Builds' }).click()
  await question.getByRole('button', { name: 'Leave without saving' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Builds')
})

test('steps can be added, moved and copied', async ({ page, sent }) => {
  await page.goto(`${PROJECT}/pipelines/1`)
  await page.getByRole('button', { name: 'Add step' }).click()
  await page.getByPlaceholder('Search steps').evaluate((field: HTMLInputElement) => { // faster than any person
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, 'power.set')
    field.dispatchEvent(new Event('input', { bubbles: true }))
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
  })
  await page.getByRole('button', { name: 'Move up' }).last().click()
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => sent.length).toBe(1)
  const { stages } = (sent[0]!.body as { content: { stages: { steps: object[] }[] } }).content
  expect(stages[0]!.steps.map((s) => Object.keys(s)[0])).toEqual(['power.set', 'suite.run'])
})

test('Ctrl S saves the value that is just being typed', async ({ page, sent }) => {
  await page.goto(`${PROJECT}/data`)
  await page.getByLabel('start_time', { exact: true }).fill('950ms')
  await page.keyboard.press('Control+s')
  await expect.poll(() => sent.length).toBe(1)
  expect(JSON.stringify(sent[0]!.body)).toContain('"start_time":"950ms"')
})

test('start a run', async ({ page, sent, answers }) => {
  answers['POST /runs'] = answers[RUN]
  await page.goto(`${PROJECT}/overview`)
  await page.getByRole('button', { name: 'Start a run' }).click()
  await page.getByRole('dialog', { name: 'Start a run' }).getByRole('button', { name: 'Start' }).click()
  await expect(page).toHaveURL(RUN)
  expect(sent[0]).toMatchObject({ path: '/runs', body: { pipeline_id: 1, bench: null } })
  await expect(page.getByRole('status').getByText('Run 102 has started')).toBeVisible()
})

test('the dark theme stays after loading the page again', async ({ page }) => {
  await page.goto('/benches')
  await page.getByRole('button', { name: /Demo Admin/ }).click()
  await page.getByRole('menuitem', { name: 'Dark' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})

test('a viewer cannot change anything', async ({ page, answers }) => {
  answers['/auth/me'] = { ...(answers['/auth/me'] as object), role: 'viewer' }
  await page.goto(RUN)
  await expect(page.getByRole('button', { name: 'Files' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Run again|Review/ })).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Settings' })).toHaveCount(0)
})

test('the picture of the tests opens a test, also with the keyboard', async ({ page }) => {
  await page.goto(RUN)
  const heading = page.locator('.detail').getByRole('heading', { level: 2 })
  await expect(heading).toHaveText('COM-001[BodyStatus]')
  const map = page.getByRole('group', { name: /^Tests of Smoke/ })
  await map.locator('i').first().hover()
  await expect(page.locator('.chart-tip')).toContainText('BASE-001')
  await map.locator('i').first().click()
  await expect(heading).toHaveText('BASE-001')
  await page.mouse.move(0, 0)
  await map.focus()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Enter')
  await expect(heading).toHaveText('BASE-003')
})

test('the time of a run shows the slowest test first', async ({ page }) => {
  await page.goto(`${RUN}?tab=time`)
  await page.getByRole('button', { name: 'Slowest first' }).click()
  const rows = page.locator('.waterfall button')
  const name = await rows.first().locator('code').innerText()
  await rows.first().click()
  await expect(page.locator('.detail').getByRole('heading', { level: 2 })).toHaveText(name)
})

test('the benches: who works, how long, what waits and why', async ({ page, answers }) => {
  const [first, second] = answers['/benches'] as Record<string, unknown>[]
  Object.assign(first!, { registered: true, online: true, blocked: 'New relay card (Tim)' })
  Object.assign(second!, { run: { id: 102, title: 'Nightly', started_at: '2026-12-29T02:29:00Z', usual: 240 } })
  await page.goto('/benches')
  await expect(page.getByText('About 3 min left')).toBeVisible()
  await expect(page.getByRole('listitem').filter({ hasText: 'Run 103, Nightly' })).toContainText('bench-01 is blocked: New relay card (Tim)')
  await page.getByRole('button', { name: /^Working/ }).click()
  await expect(page).toHaveURL(/show=busy/)
  await expect(page.locator('.bench')).toHaveCount(1)
  const { violations } = await new AxeBuilder({ page }).analyze()
  expect(violations.map((v) => v.id)).toEqual([])
  await page.getByRole('group', { name: /^simulation: / }).focus()
  await page.keyboard.press('ArrowLeft')
  await expect(page.locator('.chart-tip')).toContainText('Run 102, Nightly')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(RUN)
})

test('from a red field of the overview to the failed tests', async ({ page }) => {
  await page.goto(`${PROJECT}/overview`)
  await page.getByRole('row', { name: /^COM/ }).getByRole('link', { name: /^Run 102: [1-9]/ }).click()
  await expect(page).toHaveURL(/runs\/102\?q=COM$/)
  await page.goBack()
  await page.getByRole('button', { name: 'Share that passes' }).click()
  await expect(page.getByRole('group', { name: /^Share of tests that pass in the last/ })).toBeVisible()
})

test('the menu: what each bench does, and from there to its card', async ({ page, answers }) => {
  const benches = answers['/benches'] as Record<string, unknown>[]
  const [first, second] = benches
  Object.assign(first!, { registered: true, online: true, blocked: 'New relay card (Tim)' })
  Object.assign(second!, { run: { id: 102, title: 'Nightly', started_at: '2026-12-29T02:29:00Z', usual: 240 } })
  const past = (answers['/benches/activity'] as { benches: Record<string, Record<string, unknown>[]> }).benches
  past['hil-05'] = past.simulation!.map((r) => ({ ...r, verdict: 'failed' }))
  for (let n = 3; n < 9; n++) benches.push({ ...first, name: `hil-0${n}`, blocked: '', booked_by: n === 3 ? 'Tim' : null, booked_until: n === 3 ? '2026-12-29T09:00:00Z' : null })
  await page.goto(`${PROJECT}/tests`)
  const lab = page.getByRole('navigation', { name: 'Benches' })
  await expect(lab.getByRole('link', { name: 'Benches 6 of 8 free' })).toBeVisible()
  await expect(lab.getByRole('link', { name: 'simulation Run 102, 3 min left' })).toHaveAttribute('href', RUN)
  await expect(lab.getByRole('link', { name: 'hil-03 Booked by Tim' })).toBeVisible()
  await expect(lab.getByRole('link', { name: 'more benches' })).toBeVisible()
  await lab.getByRole('link', { name: /^hil-05 .*The last 3 runs failed$/ }).hover()
  await expect(page.getByRole('tooltip')).toContainText('0 of 3 passed in 24 hours')
  await expect(page.getByRole('tooltip')).toContainText('Run 102, Nightly')
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  expect(violations.map((v) => v.id)).toEqual([])
  await page.mouse.move(900, 20)
  await lab.getByRole('link', { name: '1 run waits' }).focus()
  await expect(page.getByRole('tooltip')).toContainText('bench-01 is blocked: New relay card (Tim)')
  await lab.getByRole('link', { name: /^hil-06/ }).click()
  await expect(page).toHaveURL('/benches?bench=hil-06')
  await expect(page.locator('.bench.chosen')).toBeInViewport()
  await expect(page.locator('.bench.chosen')).toContainText('hil-06')
})

test('a narrow menu stays narrow, and everything keeps its name', async ({ page }) => {
  await page.goto(`${PROJECT}/tests`)
  await page.getByRole('button', { name: 'Narrow menu' }).click()
  await page.reload()
  await ready(page)
  expect((await page.locator('.side').boundingBox())!.width).toBeLessThan(70)
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' })
    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    expect(violations.map((v) => `${v.id}: ${v.nodes[0]!.html.slice(0, 200)}`)).toEqual([])
  }
  await page.getByRole('link', { name: 'Builds' }).hover()
  await expect(page.getByRole('tooltip')).toHaveText('Builds')
  await page.getByRole('link', { name: 'Builds' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Builds')
  await page.keyboard.press('m')
  await expect(page.getByRole('button', { name: 'Narrow menu' })).toBeVisible()
})

test('all of the menu fits on a low screen, and on a phone it closes after a choice', async ({ page, answers }) => {
  Object.assign((answers['/benches'] as Record<string, unknown>[])[1]!, { online: false, blocked: 'Repair (Tim)' })
  await page.setViewportSize({ width: 1366, height: 720 })
  await page.goto('/benches')
  await ready(page)
  await expect(page.getByRole('button', { name: /^Demo Admin/ })).toBeInViewport({ ratio: 1 })
  await expect(page.getByRole('link', { name: 'Builds' })).toBeInViewport({ ratio: 1 })
  await page.getByRole('navigation', { name: 'Benches' }).getByRole('link', { name: 'simulation offline' }).hover()
  await expect(page.getByRole('tooltip')).toContainText('Last seen 7 min agoBlocked: Repair (Tim)')
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Menu', exact: true }).click()
  await expect(page.locator('.side.open')).toBeVisible()
  await page.getByRole('navigation', { name: 'Benches' }).getByRole('link', { name: /^bench-01/ }).click()
  await expect(page.locator('.side.open')).toHaveCount(0)
  await expect(page.locator('.bench.chosen')).toBeInViewport()
})

test('what is still open before a release', async ({ page }) => {
  await page.goto(RUN)
  await expect(page.getByRole('heading', { name: 'The release criteria are not met: 1 of 2 open' })).toBeVisible()
  await page.getByText('1 accepted with a deviation').click()
  await expect(page.getByText('RES-002: not set up. The stacks come with the next release')).toBeVisible()
  await page.goto(`${PROJECT}/coverage?show=none`)
  await expect(page.getByText('DEMO-SWR-018')).toBeVisible()
  await expect(page.getByText('ASIL B')).toBeVisible()
  await expect(page.getByText('No test', { exact: true })).toBeVisible()
})

test('the method of a test is a choice and not a text', async ({ page, sent }) => {
  await page.goto(`${PROJECT}/tests/new?copy=COM-001`)
  await page.getByRole('textbox', { name: /^ID / }).fill('OWN-001')
  await page.getByLabel('Fault injection').check()
  await page.getByLabel('Boundary values').check()
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => sent.find((s) => s.method === 'PUT')?.body).toMatchObject({ content: { methods: ['fault-injection'], design: ['boundary-values'] } })
})
