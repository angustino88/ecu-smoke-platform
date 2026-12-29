import { Play } from 'lucide-react'
import { useState } from 'react'
import { type Run, type RunList } from '../api'
import { useApp, useBenches, useCanEdit, usePipelines, useRuns } from '../data'
import { runPath, useQueryState } from '../router'
import { Badge, Choice, CountBar, duration, Empty, Failure, inOrder, Loading, LABEL, Page, Pager, Panel, SearchBox, Table, Tag, Time, useNow } from '../ui'
import { runQuery } from './logic'
import { StartRun } from './StartRun'

const TRIGGER = { person: '', time: 'Schedule', build: 'New build' }
const SIZE = 25

export const stateOf = (run: Pick<Run, 'state' | 'verdict'>) => (run.state === 'finished' ? run.verdict ?? 'error' : run.state)
export const secondsOf = (run: Run, now: number) => (run.started_at ? Math.max(0, ((run.finished_at ? Date.parse(run.finished_at) : now) - Date.parse(run.started_at)) / 1000) : null)

export function RunsPage() {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const [query, setQuery] = useQueryState()
  const [starting, setStarting] = useState(false)
  const pipelines = usePipelines(project).data
  const benches = useBenches().data
  const { data, error } = useRuns(runQuery(query, project, SIZE))
  const set = (key: string) => (value: string) => setQuery({ [key]: value, page: null })
  const filtered = ['q', 'show', 'pipeline', 'bench', 'trigger'].some((key) => query.get(key))
  return <Page title="Runs" about="Each run is one pass of a pipeline on one bench" actions={canEdit && <button className="button main" onClick={() => setStarting(true)}><Play />Start a run</button>}>
    <Failure error={error} />
    <div className="filters">
      <SearchBox value={query.get('q') ?? ''} onChange={set('q')} placeholder="Search build, person, number" />
      <Choice label="Result" value={query.get('show') ?? ''} onChange={set('show')} options={[
        { key: '', title: 'All' }, { key: 'going', title: 'Running' }, { key: 'waiting', title: 'Waiting' }, { key: 'failed', title: 'Failed' }, { key: 'passed', title: 'Passed' },
      ]} />
      <select aria-label="Pipeline" value={query.get('pipeline') ?? ''} onChange={(event) => set('pipeline')(event.target.value)}><option value="">All pipelines</option>{pipelines?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      <select aria-label="Bench" value={query.get('bench') ?? ''} onChange={(event) => set('bench')(event.target.value)}><option value="">All benches</option>{benches?.map((b) => <option key={b.name}>{b.name}</option>)}</select>
      <select aria-label="Started by" value={query.get('trigger') ?? ''} onChange={(event) => set('trigger')(event.target.value)}><option value="">Started by anybody</option><option value="person">A person</option><option value="time">A schedule</option><option value="build">A new build</option></select>
      {filtered && <button className="button quiet" onClick={() => setQuery({ q: null, show: null, pipeline: null, bench: null, trigger: null, page: null })}>Clear filters</button>}
    </div>
    <Panel flush>
      {!data ? !error && <Loading rows={10} />
        : !data.items.length ? (filtered
          ? <Empty title="No run fits">Take a filter away to see more.</Empty>
          : <Empty icon={<Play />} title="Nothing was tested yet" action={canEdit && <button className="button main" onClick={() => setStarting(true)}>Start a run</button>}>Start a run by hand, or set a time for a pipeline.</Empty>)
        : <><RunTable runs={data.items} />{data.total > SIZE && <Pager page={Number(query.get('page') ?? 1)} size={SIZE} total={data.total} onChange={(page) => setQuery({ page: page === 1 ? null : page })} />}</>}
    </Panel>
    {starting && <StartRun onClose={() => setStarting(false)} />}
  </Page>
}

export function RunTable({ runs }: { runs: RunList['items'] }) {
  const now = useNow(runs.some((r) => r.state === 'running'))
  const longest = Math.max(1, ...runs.map((r) => secondsOf(r, now) ?? 0))
  return <Table label="Runs" rows={runs} rowKey={(r) => r.id} href={(r) => runPath(r.id)} page={SIZE} columns={[
    { key: 'state', title: 'Result', kind: 'tight', cell: (r) => <Badge state={stateOf(r)} /> },
    { key: 'run', title: 'Run', kind: 'wide', cell: (r) => <><a href={runPath(r.id)} className="name">{r.title}</a> <span className="soft num">#{r.id}</span>{r.reason && <small className="clip" title={r.reason}>{r.reason}</small>}</> },
    { key: 'build', title: 'Build', kind: 'tight', cell: (r) => r.build_version && <code>{r.build_version}</code> },
    { key: 'tests', title: 'Tests', kind: 'tight', cell: (r) => <><CountBar counts={r.counts} /><small>{inOrder(r.counts).slice(0, 3).map(([v, n]) => `${n} ${LABEL[v].toLowerCase()}`).join(', ')}</small></> },
    { key: 'review', title: 'To review', kind: 'number', cell: (r) => r.unreviewed > 0 && <Tag tone="bad">{r.unreviewed}</Tag> },
    { key: 'bench', title: 'Bench', kind: 'tight', cell: (r) => r.bench ?? <span className="soft">{r.bench_wanted ?? 'any'}</span> },
    { key: 'by', title: 'Started', kind: 'tight', cell: (r) => <><Time at={r.created_at} /><small>{TRIGGER[r.trigger] || r.created_by}</small></> },
    { key: 'time', title: 'Time', kind: 'number', cell: (r) => { const seconds = secondsOf(r, now); return seconds !== null && <span className="took">{duration(seconds)}<i className={r.state === 'running' ? 'busy' : ''} style={{ width: `${(seconds / longest) * 100}%` }} aria-hidden /></span> } },
  ]} />
}
