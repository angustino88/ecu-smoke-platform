import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import type { Measurement, Overview, TrendPoint } from '../api'
import { go, runPath } from '../router'
import { duration, LABEL, number, StateIcon, Time } from '../ui'
import { nearest, range, steady, ticks } from './scale'

/** A chart is drawn at its real width, so that the text keeps its size */
export function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry!.contentRect.width)))
    observer.observe(ref.current!)
    return () => observer.disconnect()
  }, [])
  return [ref, width]
}

function Tip({ x, width, children }: { x: number; width: number; children: ReactNode }) {
  return <div className="chart-tip" style={x > width / 2 ? { right: width - x + 12, top: 4 } : { left: x + 12, top: 4 }}>{children}</div>
}

/** The pointer or the arrow keys choose one of the places */
function useChosen(places: number[], onOpen?: (index: number) => void) {
  const [chosen, setChosen] = useState<number | null>(null)
  const move = (by: number) => setChosen((now) => Math.max(0, Math.min(places.length - 1, (now ?? (by > 0 ? -1 : places.length)) + by)))
  return {
    chosen: chosen !== null && chosen < places.length ? chosen : null,
    events: {
      onPointerMove: (event: PointerEvent<SVGSVGElement>) => setChosen(nearest(places, event.clientX - event.currentTarget.getBoundingClientRect().left)),
      onPointerLeave: () => setChosen(null),
      onBlur: () => setChosen(null),
      onClick: () => { if (chosen !== null) onOpen?.(chosen) },
      onKeyDown: (event: KeyboardEvent) => {
        if (event.key === 'ArrowRight') move(1)
        else if (event.key === 'ArrowLeft') move(-1)
        else if (event.key === 'Enter' && chosen !== null) onOpen?.(chosen)
        else return
        event.preventDefault()
      },
      tabIndex: 0,
    },
  }
}

// ---- Results of many runs

const PARTS = [
  { key: 'bad', title: 'Failed', of: (c: Overview['runs'][number]['counts']) => c.failed ?? 0 },
  { key: 'warn', title: 'Error', of: (c: Overview['runs'][number]['counts']) => c.error ?? 0 },
  { key: 'good', title: 'Passed', of: (c: Overview['runs'][number]['counts']) => c.passed ?? 0 },
] as const

/** One column for each run. Failures stand on the base line, so that their size can be compared. */
export function RunColumns({ runs }: { runs: Overview['runs'] }) {
  const [ref, width] = useWidth()
  const height = 220, left = 34, right = 6, top = 10, bottom = 26
  const total = (r: Overview['runs'][number]) => PARTS.reduce((sum, p) => sum + p.of(r.counts), 0)
  const largest = Math.max(4, ...runs.map(total))
  const step = ticks(0, largest, 4)[1]!
  const most = Math.ceil(largest / step) * step // the axis ends at a round number
  const steps = ticks(0, most, most / step)
  const y = (value: number) => top + (1 - value / most) * (height - top - bottom)
  const band = Math.max(0, width - left - right) / Math.max(runs.length, 8)
  const thick = Math.min(24, Math.max(3, band - 4))
  const centers = runs.map((_, index) => left + band * (index + 0.5))
  const { chosen, events } = useChosen(centers, (index) => void go(runPath(runs[index]!.id)))
  const run = chosen === null ? null : runs[chosen]!
  const every = Math.ceil(46 / Math.max(band, 1))
  return <>
    <p className="legend">{PARTS.map((p) => <span key={p.key}><i className={p.key} />{p.title}</span>)}</p>
    <div className="chart" ref={ref}>
      {width > 0 && <svg height={height} role="group" aria-label={`Results of the last ${runs.length} runs. Arrow keys choose a run, Enter opens it.`} {...events} style={{ cursor: 'pointer' }}>
        {steps.map((value) => <g key={value}><path className={value ? 'gridline' : 'base'} d={`M${left} ${y(value)}H${width - right}`} /><text x={left - 7} y={y(value) + 4} textAnchor="end">{value}</text></g>)}
        {runs.map((r, index) => {
          let base = 0
          const x = centers[index]! - thick / 2
          return <g key={r.id}>
            <rect className={`target ${chosen === index ? 'on' : ''}`} x={centers[index]! - band / 2} y={top} width={band} height={height - top - bottom} />
            {PARTS.filter((p) => p.of(r.counts)).map((p, at, all) => {
              const from = y(base), to = y(base += p.of(r.counts))
              const last = at === all.length - 1
              return <path key={p.key} className={`mark ${p.key}`} d={column(x, to, thick, Math.max(1, from - to - (at ? 2 : 0)), last ? Math.min(4, thick / 2) : 0)} />
            })}
            {(runs.length - 1 - index) % every === 0 && <text x={centers[index]} y={height - 8} textAnchor="middle">#{r.id}</text>}
          </g>
        })}
      </svg>}
      {run && <Tip x={centers[chosen!]!} width={width}>
        <b>Run {run.id}, {run.build || 'without a build'}</b><small>{run.title}, {run.bench}, <Time at={run.at} /></small>
        {PARTS.toReversed().map((p) => <div key={p.key}><i className={p.key} />{p.title}<span>{p.of(run.counts)}</span></div>)}
        <div>Time<span>{duration(run.duration)}</span></div>
      </Tip>}
    </div>
  </>
}

/** Round at the end of the value, square at the base */
const column = (x: number, y: number, w: number, h: number, r: number) => {
  const round = Math.min(r, h)
  return `M${x} ${y + h}V${y + round}q0 ${-round} ${round} ${-round}h${w - 2 * round}q${round} 0 ${round} ${round}V${y + h}z`
}

// ---- One measured value

interface Limit { name: string; value: number | null }

/** The band of good values, its limits and the axis, the same for both charts below */
function Frame({ low, high, x0, x1, y, top, base, unit }: { low: number | null; high: number | null; x0: number; x1: number; y: (v: number) => number; top: number; base: number; unit: string }) {
  const limits: Limit[] = [{ name: 'highest', value: high }, { name: 'lowest', value: low }]
  const [from, to] = [high === null ? top : y(high), low === null ? base : y(low)]
  return <>
    {(low !== null || high !== null) && <rect className="band" x={x0} y={from} width={Math.max(0, x1 - x0)} height={Math.max(2, to - from)} />}
    {limits.map((l) => l.value !== null && <g key={l.name}>
      <path className="limit" d={`M${x0} ${y(l.value)}H${x1}`} />
      <text x={x1} y={l.name === 'highest' ? y(l.value) - 5 : y(l.value) + 14} textAnchor="end">{l.name} {number(l.value)} {unit}</text>
    </g>)}
  </>
}

/** A value over the last runs. `close` leaves the limits out, so that small changes can be seen. */
export function TrendChart({ name, unit, points, close, most }: { name: string; unit: string; points: TrendPoint[]; close?: boolean; most?: number }) {
  const [ref, width] = useWidth()
  const height = 190, left = 52, right = 14, top = 14, bottom = 26
  const low = close ? null : steady(points.map((p) => p.low)), high = close ? null : steady(points.map((p) => p.high))
  const [min, max] = range(points.map((p) => p.value), close ? [] : points.flatMap((p) => [p.low, p.high]), most)
  const y = (value: number) => top + ((max - value) / (max - min)) * (height - top - bottom)
  const gap = Math.max(0, width - left - right - 16) / Math.max(points.length - 1, 1)
  const xs = points.map((_, index) => (points.length === 1 ? (left + width - right) / 2 : left + 8 + gap * index))
  const { chosen, events } = useChosen(xs, (index) => void go(runPath(points[index]!.run)))
  const point = chosen === null ? null : points[chosen]!
  const every = Math.ceil(46 / Math.max(gap, 1))
  return <div className="chart" ref={ref}>
    {width > 0 && <svg height={height} role="group" aria-label={`${name} in the last ${points.length} runs. Arrow keys choose a run, Enter opens it.`} {...events} style={{ cursor: 'pointer' }}>
      {ticks(min, max).map((value) => <g key={value}><path className="gridline" d={`M${left} ${y(value)}H${width - right}`} /><text x={left - 7} y={y(value) + 4} textAnchor="end">{number(value)}</text></g>)}
      <Frame {...{ low, high, unit, y, top }} x0={left} x1={width - right} base={height - bottom} />
      {chosen !== null && <path className="cross" d={`M${xs[chosen]} ${top}V${height - bottom}`} />}
      <path className="curve" d={points.map((p, index) => `${index ? 'L' : 'M'}${xs[index]} ${y(p.value)}`).join('')} />
      {points.map((p, index) => (points.length < 40 || p.verdict === 'failed' || index === chosen) && <circle key={p.run} className={`point ${p.verdict === 'failed' ? 'bad' : ''}`} cx={xs[index]} cy={y(p.value)} r={index === chosen ? 6 : p.verdict === 'failed' ? 5 : 4} />)}
      {points.map((p, index) => (points.length - 1 - index) % every === 0 && <text key={p.run} x={xs[index]} y={height - 7} textAnchor="middle">#{p.run}</text>)}
    </svg>}
    {point && <Tip x={xs[chosen!]!} width={width}>
      <b>{number(point.value)} {unit}</b><small>Run {point.run}, {point.build || 'without a build'}, {point.bench}</small>
      {point.verdict !== 'info' && <div><StateIcon state={point.verdict} quiet />{LABEL[point.verdict]}</div>}
      {limits(point) && <small>{limits(point)} {unit}</small>}
    </Tip>}
  </div>
}

/** The curve of one measurement during the test */
export function CurveChart({ measurement: m }: { measurement: Measurement }) {
  const [ref, width] = useWidth()
  const samples = m.samples!
  const height = 150, left = 52, right = 14, top = 14, bottom = 24
  const end = Math.max(samples.at(-1)![0], 1e-3)
  const [min, max] = range(samples.map((s) => s[1]), [m.low, m.high])
  const y = (value: number) => top + ((max - value) / (max - min)) * (height - top - bottom)
  const x = (time: number) => left + (time / end) * (width - left - right)
  const { chosen, events } = useChosen(samples.map((s) => x(s[0])))
  const [factor, unit] = end >= 1 ? [1, 's'] : [1000, 'ms']
  const sample = chosen === null ? null : samples[chosen]!
  return <div className="chart" ref={ref}>
    {width > 0 && <svg height={height} role="group" aria-label={`Curve of ${m.name}, ${samples.length} values. Arrow keys choose a value.`} {...events}>
      {ticks(min, max, 3).map((value) => <g key={value}><path className="gridline" d={`M${left} ${y(value)}H${width - right}`} /><text x={left - 7} y={y(value) + 4} textAnchor="end">{number(value)}</text></g>)}
      {ticks(0, end * factor, Math.max(2, Math.floor(width / 120))).map((time) => <text key={time} x={x(time / factor)} y={height - 6} textAnchor={x(time / factor) > width - 40 ? 'end' : 'middle'}>{number(time)} {unit}</text>)}
      <Frame low={m.low} high={m.high} unit={m.unit} {...{ y, top }} x0={left} x1={width - right} base={height - bottom} />
      {/* A value stays until the next one was read, so the line has steps. */}
      <path className="curve" d={samples.map(([time, value], index) => (index ? `H${x(time)}V${y(value)}` : `M${x(time)} ${y(value)}`)).join('')} />
      {sample && <><path className="cross" d={`M${x(sample[0])} ${top}V${height - bottom}`} /><circle className="point" cx={x(sample[0])} cy={y(sample[1])} r={5} /></>}
    </svg>}
    {sample && <Tip x={x(sample[0])} width={width}><b>{number(sample[1])} {m.unit}</b><small>at {number(sample[0] * factor)} {unit}</small></Tip>}
  </div>
}

/** `4.75 to 5.25`, `at most 100`, or nothing without a limit */
export const limits = ({ low, high }: { low: number | null; high: number | null }) =>
  low !== null && high !== null ? (low === high ? number(low) : `${number(low)} to ${number(high)}`) : high !== null ? `at most ${number(high)}` : low !== null ? `at least ${number(low)}` : ''

/** Where a value lies between its limits */
export function Gauge({ measurement: m }: { measurement: Pick<Measurement, 'value' | 'low' | 'high' | 'verdict'> }) {
  if (m.low === null && m.high === null) return null
  const [min, max] = range([m.value], [m.low, m.high])
  const place = (value: number) => ((value - min) / (max - min)) * 100
  const from = m.low === null ? 0 : place(m.low), to = m.high === null ? 100 : place(m.high)
  return <span className="gauge" aria-hidden><i style={{ left: `${from}%`, width: `${Math.max(1, to - from)}%` }} /><b className={m.verdict === 'failed' ? 'bad' : ''} style={{ left: `${place(m.value)}%` }} /></span>
}
