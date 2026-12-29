import { expect, test } from 'vitest'
import { nearest, range, steady, ticks } from './scale'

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
