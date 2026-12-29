import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { e, get, type PastResult, type Trend } from '../api'
import { TrendChart } from '../charts'
import { Cells } from '../charts/marks'
import { go, runPath } from '../router'
import { Badge, Choice, duration, Empty, Failure, Loading, percent, Table, Tag, Time } from '../ui'
import { CAUSE } from './logic'

/** The last results of one test, as a strip and as a list */
export function TestHistory({ project, test, row, here }: { project: string; test: string; row?: string; here?: number }) {
  const { data, error } = useQuery({ queryKey: ['past', project, test], queryFn: () => get<PastResult[]>(`/projects/${e(project)}/tests/${e(test)}/history?limit=200`) })
  if (!data) return error ? <Failure error={error} /> : <Loading rows={4} />
  const mine = row === undefined ? data : data.filter((r) => r.row === row)
  if (!mine.length) return <Empty title="No result yet">Only runs of pipelines count here. A try of one test does not.</Empty>
  const ran = mine.filter((r) => ['passed', 'failed', 'error'].includes(r.verdict))
  const passed = ran.filter((r) => r.verdict === 'passed').length
  return <div className="stack">
    <div className="row">
      <Cells label="Last results" onOpen={(key) => void go(runPath(Number(key.split('/')[0])))} cells={mine.slice(0, 40).toReversed().map((r) => ({ key: `${r.run}/${r.row}`, state: r.verdict, title: `Run ${r.run}${r.row && `, ${r.row}`}`, about: <>{r.build || 'Without a build'}, <Time at={r.at} /></> }))} />
      {ran.length > 0 && <span className="soft">{passed} of {ran.length} passed ({percent(passed / ran.length)}), newest at the right</span>}
    </div>
    <Table label="Results in earlier runs" rows={mine} rowKey={(r) => `${r.run}/${r.row}`} href={(r) => runPath(r.run)} page={15} columns={[
      { key: 'verdict', title: 'Result', kind: 'tight', cell: (r) => <Badge state={r.verdict} /> },
      { key: 'run', title: 'Run', kind: 'tight', cell: (r) => <><a href={runPath(r.run)}>#{r.run}</a>{r.run === here && <span className="soft"> (this one)</span>}</> },
      ...(row === undefined && data.some((r) => r.row) ? [{ key: 'row', title: 'Row', cell: (r: PastResult) => <code>{r.row}</code> }] : []),
      { key: 'build', title: 'Build', cell: (r) => <code>{r.build}</code> },
      { key: 'reason', title: 'Reason', kind: 'wide', cell: (r) => <span className="clip" title={r.reason}>{r.reason}</span> },
      { key: 'cause', title: 'Cause', kind: 'tight', cell: (r) => r.cause && <Tag>{CAUSE[r.cause].name}</Tag> },
      { key: 'time', title: 'Time', kind: 'number', cell: (r) => duration(r.duration) },
      { key: 'at', title: 'When', kind: 'tight', cell: (r) => <Time at={r.at} /> },
    ]} />
  </div>
}

/** How the measured values of a test move from run to run */
export function TestTrends({ project, test, rows }: { project: string; test: string; rows: string[] }) {
  const [row, setRow] = useState(rows[0] ?? '')
  const [close, setClose] = useState(false)
  const { data, error } = useQuery({ queryKey: ['trends', project, test, row], queryFn: () => get<Trend[]>(`/projects/${e(project)}/tests/${e(test)}/trends?row=${e(row)}`), placeholderData: (before) => before })
  return <div className="stack">
    <div className="filters">
      {rows.length > 1 && <select aria-label="Row" value={row} onChange={(event) => setRow(event.target.value)}>{rows.map((r) => <option key={r} value={r}>{r}</option>)}</select>}
      <Choice label="Scale" value={close ? 'close' : 'all'} onChange={(value) => setClose(value === 'close')} options={[{ key: 'all', title: 'With the limits' }, { key: 'close', title: 'Only the values' }]} />
    </div>
    <Failure error={error} />
    {!data ? !error && <Loading /> : !data.length ? <Empty title="No measured value yet">After runs with this test, each value has its own chart here. So you see a slow drift before it breaks a limit.</Empty>
      : <div className="halves">{data.map((t) => <section key={t.name} className="panel"><header><div><h2>{t.name}</h2><p>{t.unit ? `In ${t.unit}, ` : ''}{t.points.length} {t.points.length === 1 ? 'run' : 'runs'}</p></div></header><div className="inside"><TrendChart {...t} close={close} /></div></section>)}</div>}
  </div>
}
