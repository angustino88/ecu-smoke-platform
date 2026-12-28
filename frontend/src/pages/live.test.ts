import { expect, test } from 'vitest'
import type { RunEvent } from '../api'
import { add, EMPTY, first, whyWaiting } from './live'

let number = 0
const event = (kind: string, data: Record<string, unknown>): RunEvent => ({ number: ++number, kind, at: '2026-01-01T00:00:00Z', data })
const step = (data: Record<string, unknown>) => event('step', { name: 'wait', text: 'Wait 1s', verdict: 'passed', depth: 0, ...data })

test('events become stages, tests and steps', () => {
  number = 0
  const events = [
    event('stage_started', { stage: 'Smoke', tests: 2 }),
    event('test_started', { stage: 'Smoke', test: 'A-001', title: 'One', component: 'A' }),
    step({ stage: 'Smoke', test: 'A-001' }),
    event('step_started', { stage: 'Smoke', test: 'A-001', text: 'Wait 1min' }),
  ]
  const live = add(EMPTY, events)
  expect(live.now?.text).toBe('Wait 1min')
  expect(first(live)).toBe('Smoke/A-001')
  expect(add(live, events)).toEqual(live) // the same events twice

  const end = add(live, [
    event('test_finished', { stage: 'Smoke', test: 'A-001', title: 'One', component: 'A', verdict: 'passed', duration: 2 }),
    event('test_finished', { stage: 'Smoke', test: 'B-001', title: 'Two', component: 'B', verdict: 'failed', reason: 'too late' }),
    event('stage_finished', { stage: 'Smoke', verdict: 'failed', reason: 'tests: 1 failed' }),
    event('stage_started', { stage: 'Off', tests: 0 }),
    step({ stage: 'Off' }),
  ])
  expect(end.stages.map((s) => [s.id, s.state, s.total, s.steps.length])).toEqual([['Smoke', 'failed', 2, 0], ['Off', 'running', 0, 1]])
  expect(end.tests.get('Smoke/A-001')).toMatchObject({ state: 'passed', duration: 2, title: 'One' })
  expect([end.now, first(end)]).toEqual([null, 'Smoke/B-001'])
  expect(live.tests.get('Smoke/A-001')?.state).toBe('running') // the old state did not change
})

test('why a run waits', () => {
  const bench = { name: 'b1', registered: true, online: true, blocked: '', booked_by: null, capabilities: [], run: null }
  const run = { bench_wanted: null, kind: 'pipeline' as const, created_by: 'An' }
  expect(whyWaiting(run, [bench])).toBe('Starts in a moment.')
  expect(whyWaiting(run, [{ ...bench, run: { id: 3 } }, { ...bench, name: 'b2', online: false }])).toBe('b1 works on run 3. b2 is offline.')
  expect(whyWaiting({ ...run, bench_wanted: 'b1' }, [{ ...bench, blocked: 'Fuse' }])).toBe('b1 is blocked: Fuse.')
  expect(whyWaiting({ ...run, kind: 'check' }, [{ ...bench, blocked: 'Fuse' }])).toBe('Starts in a moment.')
})
