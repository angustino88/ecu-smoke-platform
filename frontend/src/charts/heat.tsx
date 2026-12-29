import { useState, type FocusEvent, type PointerEvent } from 'react'
import type { Overview } from '../api'
import { e } from '../api'
import { runPath } from '../router'
import { Time } from '../ui'
import { FloatTip } from './marks'

/** How much of a component has failed: a few tests, many, or most of them */
export const heat = (passed: number, bad: number) => (!bad ? 'none' : bad / (passed + bad) <= 0.1 ? 'few' : bad / (passed + bad) <= 0.34 ? 'many' : 'most')

/** Components down, runs across: a red column is a bad build, a red row is a weak component */
export function ComponentHeat({ rows, runs, names }: { rows: Overview['components']; runs: Overview['runs']; names: Record<string, string> }) {
  const [tip, setTip] = useState<{ box: DOMRect; row: string; run: Overview['runs'][number]; passed: number; bad: number } | null>(null)
  return <div className="scroll" tabIndex={0} role="region" aria-label="Failed tests of each component in each run" onScroll={() => setTip(null)}
    ref={(box) => { if (box && !box.dataset.shown) { box.dataset.shown = 'yes'; box.scrollLeft = box.scrollWidth } }}>
    <table className="heat">
      <tbody>{rows.map((row) => <tr key={row.name}>
        <th scope="row"><b>{row.name}</b> <span>{names[row.name]}</span></th>
        {runs.map((run) => {
          const [passed, bad] = row.runs[run.id] ?? [0, 0]
          if (!passed && !bad) return <td key={run.id}><i title="Did not run" /></td>
          const show = (event: PointerEvent<HTMLElement> | FocusEvent<HTMLElement>) => setTip({ box: event.currentTarget.getBoundingClientRect(), row: row.name, run, passed, bad })
          return <td key={run.id}><a href={`${runPath(run.id)}?q=${e(row.name)}`} tabIndex={bad ? 0 : -1} className={heat(passed, bad)} aria-label={`Run ${run.id}: ${bad} of ${passed + bad} failed`}
            onPointerEnter={show} onFocus={show} onPointerLeave={() => setTip(null)} onBlur={() => setTip(null)}>{bad || ''}</a></td>
        })}
      </tr>)}</tbody>
      <tfoot><tr><th scope="row">Run</th>{runs.map((run) => <td key={run.id}><small>{run.id}</small></td>)}</tr></tfoot>
    </table>
    {tip && <FloatTip box={tip.box}><b>{names[tip.row] ?? tip.row}</b><small>Run {tip.run.id}, {tip.run.build || 'without a build'}, <Time at={tip.run.at} /></small>
      <div><i className="bad" />Failed<span>{tip.bad}</span></div><div><i className="good" />Passed<span>{tip.passed}</span></div></FloatTip>}
  </div>
}
