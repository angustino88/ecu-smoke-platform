import AxeBuilder from '@axe-core/playwright'
import { expect, PROJECT, ready, RUN, test } from './server'

const PAGES: Record<string, string> = {
  overview: `${PROJECT}/overview`, runs: `${PROJECT}/runs`, run: RUN, evidence: `${RUN}?test=Smoke%2FCOM-001%5BBodyStatus%5D`, values: `${RUN}?tab=values`, times: `${RUN}?tab=time`,
  history: `${PROJECT}/history`, requirements: `${PROJECT}/coverage`, tests: `${PROJECT}/tests`, test: `${PROJECT}/tests/COM-001`,
  past: `${PROJECT}/tests/COM-001?tab=history`, trends: `${PROJECT}/tests/COM-001?tab=values`, 'new test': `${PROJECT}/tests/new?copy=COM-001`, data: `${PROJECT}/data`, lists: `${PROJECT}/data?tab=lists&list=identifiers`,
  'rows from a bus': `${PROJECT}/data?tab=lists&list=messages_sent`, 'changed tests': `${PROJECT}/data?tab=decisions`, 'adjusted test': `${PROJECT}/tests/BASE-006`, 'missing values': `${PROJECT}/data?from=missing`,
  pipelines: `${PROJECT}/pipelines`, pipeline: `${PROJECT}/pipelines/1`, yaml: `${PROJECT}/data?tab=yaml`, builds: `${PROJECT}/builds`, benches: '/benches', settings: '/settings?tab=people',
}

for (const [name, path] of Object.entries(PAGES)) {
  test(`${name}: accessible in light and dark, and fits on a phone`, async ({ page }) => {
    await page.goto(path)
    await ready(page)
    if (name === 'evidence') await page.getByRole('tab', { name: 'Bench at the failure' }).click()
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' })
      const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
      expect(violations.map((v) => `${colorScheme} ${v.id}: ${v.nodes.slice(0, 3).map((n) => n.html.slice(0, 200)).join('\n')}`)).toEqual([])
    }
    await page.setViewportSize({ width: 390, height: 844 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
  })
}
