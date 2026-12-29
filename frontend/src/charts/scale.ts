/** Numbers of a chart, without React, so that they are easy to test */

/** Round numbers between two values */
export function ticks(low: number, high: number, wanted = 4): number[] {
  const span = high - low
  if (!(span > 0)) return [low]
  const raw = span / wanted
  const size = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((f) => f * size).find((s) => s >= raw * 0.999)!
  const result: number[] = []
  for (let n = Math.ceil(low / step - 1e-9); n * step <= high + step * 1e-9; n++) result.push(Number((n * step).toPrecision(12)))
  return result
}

/** Values and limits with some space around them, so that nothing touches the frame */
export function range(values: number[], limits: (number | null)[], most = Infinity): [number, number] {
  const all = [...values, ...limits.filter((v): v is number => v !== null)]
  const [low, high] = [Math.min(...all), Math.max(...all)]
  const space = (high - low) * 0.12 || Math.abs(high) * 0.1 || 1
  return [low >= 0 && low - space < 0 ? 0 : low - space, Math.min(high + space, Math.max(most, high))]
}

/** Which of the sorted places is the closest one */
export function nearest(places: number[], at: number): number {
  let best = 0
  places.forEach((place, index) => { if (Math.abs(place - at) < Math.abs(places[best]! - at)) best = index })
  return best
}

/** Limits that move from run to run have no single line */
export const steady = (values: (number | null)[]): number | null => (values.every((v) => v === values[0]) ? values[0] ?? null : null)

const HOUR = 3_600_000

/** Round times between two others, at most so many: each hour, each 3, 6 or 12 hours, or each day */
export function hours(from: number, until: number, most: number): number[] {
  const step = [1, 2, 3, 6, 12, 24, 48, 72, 168].find((h) => (until - from) / (h * HOUR) <= most) ?? 336
  const day = new Date(from)
  day.setHours(0, 0, 0, 0)
  const result: number[] = []
  // By the calendar and not by adding hours, because two days of a year do not have 24 of them
  for (let n = 0; ; n++) {
    const time = new Date(day.getFullYear(), day.getMonth(), day.getDate(), n * step).getTime()
    if (time > until) return result
    if (time >= from) result.push(time)
  }
}

/** `14:00` within a few days, and the day at midnight or in a longer time */
export const clock = (time: number, span: number) => {
  const date = new Date(time)
  return date.getHours() === 0 || span > 80 * HOUR ? date.toLocaleDateString([], { day: 'numeric', month: 'short' }) : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

/** Share of the time with a run. A bench has one run at a time, so nothing counts twice. */
export const busy = (runs: { started_at: string; finished_at: string | null }[], from: number, until: number) =>
  Math.min(1, runs.reduce((sum, r) => sum + Math.max(0, (r.finished_at ? Date.parse(r.finished_at) : until) - Math.max(from, Date.parse(r.started_at))), 0) / Math.max(1, until - from))
