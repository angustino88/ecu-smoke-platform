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
export function range(values: number[], limits: (number | null)[]): [number, number] {
  const all = [...values, ...limits.filter((v): v is number => v !== null)]
  const [low, high] = [Math.min(...all), Math.max(...all)]
  const space = (high - low) * 0.12 || Math.abs(high) * 0.1 || 1
  return [low >= 0 && low - space < 0 ? 0 : low - space, high + space]
}

/** Which of the sorted places is the closest one */
export function nearest(places: number[], at: number): number {
  let best = 0
  places.forEach((place, index) => { if (Math.abs(place - at) < Math.abs(places[best]! - at)) best = index })
  return best
}

/** Limits that move from run to run have no single line */
export const steady = (values: (number | null)[]): number | null => (values.every((v) => v === values[0]) ? values[0] ?? null : null)
