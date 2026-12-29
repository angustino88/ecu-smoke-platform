import { readFileSync } from 'node:fs'
import { expect, test as base, type Page } from '@playwright/test'

/**
 * Real answers of the server for one failed run on the simulated bench, cut to a few tests.
 * The tests of the backend check the server itself, so the browser tests need no database.
 */
const ANSWERS = JSON.parse(readFileSync(new URL('./answers.json', import.meta.url), 'utf8')) as Record<string, unknown>

export interface Sent { method: string; path: string; body: unknown }

/** The page with a server, and the list of everything that the page has sent */
export const test = base.extend<{ sent: Sent[]; answers: Record<string, unknown>; quiet: void }>({
  // oxlint-disable-next-line no-empty-pattern -- Playwright asks for this form
  answers: async ({}, use) => use(structuredClone(ANSWERS)),
  sent: [async ({ page, answers }, use) => {
    const sent: Sent[] = []
    await page.clock.setFixedTime('2026-12-29T02:30:00Z')
    await page.route('**/api/v1/**', async (route) => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname.replace('/api/v1', '')
      if (request.method() !== 'GET') {
        sent.push({ method: request.method(), path, body: request.postDataJSON() })
        const answer = answers[`${request.method()} ${path}`]
        return answer === undefined ? route.fulfill({ status: 204 }) : route.fulfill({ json: answer })
      }
      if (path === '/runs' && url.searchParams.has('state')) return route.fulfill({ json: answers.others })
      const answer = answers[path]
      return answer === undefined ? route.fulfill({ status: 404, json: { detail: `${path} does not exist` } }) : route.fulfill({ json: answer })
    })
    await use(sent)
  }, { auto: true }],
  // A mistake in the console is a mistake of the page, also when everything looks good.
  quiet: [async ({ page }, use) => {
    const problems: string[] = []
    page.on('pageerror', (error) => problems.push(String(error)))
    page.on('console', (message) => { if (['error', 'warning'].includes(message.type())) problems.push(message.text()) })
    await use()
    expect(problems).toEqual([])
  }, { auto: true }],
})

export const RUN = '/runs/102'
export const PROJECT = '/projects/demo'
export async function ready(page: Page) {
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('.skeleton')).toHaveCount(0)
}
export { expect }
