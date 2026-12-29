import { expect, test } from 'vitest'
import { busy, hours, nearest, range, steady, ticks } from './scale'

test('round numbers on an axis', () => {
  expect(ticks(0, 93)).toEqual([0, 25, 50, 75])
  expect(ticks(17.3, 22.4)).toEqual([18, 20, 22])
  expect(ticks(-0.02, 0.05, 3)).toEqual([0, 0.025, 0.05])
  expect(ticks(5, 5)).toEqual([5])
})

test('values and limits fit into the picture', () => {
  const [low, high] = range([32], [18, 22])
  expect(low).toBeGreaterThan(0)
  expect(low).toBeLessThan(18)
  expect(high).toBeGreaterThan(32)
  expect(range([110, 114], [null, 800])[0]).toBeGreaterThanOrEqual(0) // a time is never below zero
  expect(range([0, 0], [null, null])).toEqual([0, 1])
  expect(range([0.21, 0.21], [])[1]).toBeCloseTo(0.231)
})

test('the closest point, and limits that have changed', () => {
  expect(nearest([10, 20, 30], 26)).toBe(2)
  expect([steady([5, 5]), steady([5, 6]), steady([null, null]), steady([])]).toEqual([5, null, null, null])
})

test('an axis never goes over 100 %, but a value may', () => {
  expect(range([90, 100], [], 100)[1]).toBe(100)
  expect(range([90, 104], [], 100)[1]).toBe(104)
})

test('round hours between two times', () => {
  const at = (day: number, hour: number, minute = 0) => new Date(2026, 5, day, hour, minute).getTime()
  expect(hours(at(1, 7, 20), at(2, 7, 20), 8)).toEqual([at(1, 9), at(1, 12), at(1, 15), at(1, 18), at(1, 21), at(2, 0), at(2, 3), at(2, 6)])
  expect(hours(at(1, 7), at(8, 7), 7)).toEqual([2, 3, 4, 5, 6, 7, 8].map((day) => at(day, 0)))
})

test('how much of the time a bench has worked', () => {
  const run = (from: number, to: number | null) => ({ started_at: new Date(from).toISOString(), finished_at: to === null ? null : new Date(to).toISOString() })
  expect(busy([run(500, 1500), run(1800, null)], 1000, 2000)).toBeCloseTo(0.7) // cut at the start, and still going on
  expect(busy([], 1000, 2000)).toBe(0)
})
