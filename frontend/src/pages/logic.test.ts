import { expect, test } from 'vitest'
import type { Bench, Past, Verdict } from '../api'
import { benchLine, changes, compare, csv, failedInARow, kinds, mostActive, passedShare, perDay, progress, runQuery, wires, words } from './logic'

test('names of build files', () => {
  expect(kinds(['app.ELF', 'boot.hex', 'app.hex', 'cal.s19', 'README', 'x.7z'])).toEqual(['elf', 'hex', 'hex2', 'srec', 'file', 'file2'])
})

test('only changes with the same build are unstable', () => {
  const runs = [1, 2, 3, 4].map((id) => ({ id, build: id < 3 ? 'a' : 'b', verdict: 'passed' as Verdict, at: '' }))
  const of = (...verdicts: Verdict[]) => changes({ key: '', title: '', component: '', verdicts: Object.fromEntries(verdicts.map((v, i) => [i + 1, v])) }, runs)
  expect(of('passed', 'passed', 'failed', 'failed')).toBe(0)
  expect(of('passed', 'failed', 'passed', 'not run')).toBe(1)
})

test('the address of the page becomes a question to the server', () => {
  const ask = (address: string) => runQuery(new URLSearchParams(address), 'demo', 25)
  expect(ask('')).toBe('project=demo&size=25')
  expect(ask('show=failed&q=1.4&page=2')).toBe('project=demo&size=25&q=1.4&page=2&verdict=failed&verdict=error')
  expect(ask('show=going&bench=b1')).toBe('project=demo&size=25&bench=b1&state=running')
})

test('a spreadsheet does not run a text as a formula', () => {
  expect(csv([['a', 1.5, null], ['=1+1', 'say "hi", you', -3]])).toBe('a,1.5,\r\n\'=1+1,"say ""hi"", you",-3')
})

test('what a version has changed', () => {
  const lines = (before: string, after: string) => compare(before, after).map((l) => ({ same: ' ', new: '+', old: '-' })[l.kind] + l.text)
  expect(lines('a\nb\nc\n', 'a\nx\nc\nd\n')).toEqual([' a', '-b', '+x', ' c', '+d'])
  expect(lines('a\n', 'a\n')).toEqual([' a'])
})

test('how far a run is', () => {
  const start = '2026-12-29T02:00:00Z', after = (seconds: number) => progress(start, 200, Date.parse(start) + seconds * 1000)
  expect(after(50)).toEqual({ share: 0.25, text: 'About 3 min left' })
  expect(after(165).text).toBe('About 40 s left')
  expect(after(900)).toEqual({ share: 0.98, text: 'Takes longer than usual' })
})

test('what is between the PC and the ECU', () => {
  expect(wires(['bus:body', 'debugger', 'line:LAMP', 'line:WAKEUP', 'power', 'rail:KL30', 'something'])).toEqual([
    { kind: 'power', name: 'Supply', items: ['KL30'] }, { kind: 'bus', name: 'CAN', items: ['body'] }, { kind: 'debugger', name: 'Debugger', items: [] }, { kind: 'line', name: 'Lines', items: ['LAMP', 'WAKEUP'] },
  ])
})

test('numbers of the tiles', () => {
  expect(passedShare({ counts: { passed: 3, error: 1, 'not set up': 9 } })).toBe(0.75)
  expect(passedShare({ counts: { 'not set up': 9 } })).toBeNull()
  const now = Date.parse('2026-12-29T12:00:00Z')
  expect(perDay([{ at: '2026-12-29T11:00:00Z' }, { at: '2026-12-29T01:00:00Z' }, { at: '2026-12-27T11:30:00Z' }, { at: '2026-12-01T00:00:00Z' }], 3, now)).toEqual([1, 0, 2])
})

const bench = (name: string, more: Partial<Bench> = {}): Bench => ({
  name, title: '', simulated: false, capabilities: [], registered: true, online: true, last_seen: null, info: {}, devices: {}, checked_at: null, blocked: '', booked_by: null, booked_until: null, run: null, ...more,
})
const run = { id: 7, title: 'Nightly', started_at: '2026-12-29T02:00:00Z', usual: 200 }

test('a bench in one line of the menu', () => {
  const line = (more: Partial<Bench>, after = 50) => { const { short, text } = benchLine(bench('b', more), Date.parse(run.started_at) + after * 1000, 'Ann'); return [short, text] }
  expect(line({})).toEqual(['free', 'Free'])
  expect(line({ run })).toEqual(['run 7', 'Run 7, 3 min left'])
  expect(line({ run }, 900)).toEqual(['run 7', 'Run 7, longer than usual'])
  expect(line({ run: { ...run, usual: null } })).toEqual(['run 7', 'Run 7'])
  expect(line({ run, online: false })).toEqual(['offline', 'Run 7, no contact'])
  expect(line({ online: false, last_seen: '2026-12-29T01:50:50Z' })).toEqual(['offline', 'Last seen 10 min ago'])
  expect(line({ blocked: 'New relay card', booked_by: 'Tim' })).toEqual(['blocked', 'New relay card'])
  expect(line({ booked_by: 'Tim' })).toEqual(['booked', 'Booked by Tim'])
  expect(line({ booked_by: 'Ann' })).toEqual(['booked', 'Booked by you'])
  expect(line({ registered: false, online: false })).toEqual(['no agent', 'No agent yet'])
})

test('with many benches the menu keeps those where something goes on', () => {
  const all = [bench('a', { online: false }), bench('b'), bench('c', { run }), bench('d', { blocked: 'x' })]
  expect(mostActive(all, 3).map((b) => b.name)).toEqual(['b', 'c', 'd'])
  expect(mostActive(all, 9)).toEqual(all)
})

test('failures in a row', () => {
  const row = (...verdicts: (Verdict | null)[]) => failedInARow(verdicts.map((verdict, id) => ({ id, verdict, state: verdict ? 'finished' : 'running' }) as Past))
  expect(row()).toBe(0)
  expect(row('failed', 'passed')).toBe(0)
  expect(row('failed', 'passed', 'failed', 'error', null)).toBe(2)
  expect(row('failed', 'canceled', 'failed')).toBe(2)
})

test('times in words', () => {
  expect([words('0 22 * * 1-5'), words('5 6 * * 0'), words('0 */4 * * *')]).toEqual(['22:00, Monday to Friday', '06:05, Sunday', '0 */4 * * *'])
})
