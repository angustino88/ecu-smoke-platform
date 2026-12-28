import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { e, get, type Run, type Verdict } from '../api'
import { useApp, useBenches, useCanEdit } from '../data'
import { link } from '../router'
import { Badge, duration, Empty, Failure, Icon, LABEL, Page, Time, useNow } from '../ui'
import { StartRun } from './StartRun'

const TRIGGER = { person: '', time: 'Schedule', build: 'New build' }

export const stateOf = (run: Pick<Run, 'state' | 'verdict'>) => (run.state === 'finished' ? run.verdict ?? 'error' : run.state)

export const Counts = ({ counts }: { counts: Run['counts'] }) => (
  <span className="counts">{Object.entries(counts).map(([verdict, number]) => (
    <span key={verdict} title={LABEL[verdict as Verdict]}><Icon state={verdict as Verdict} />{number}</span>
  ))}</span>
)

export function RunsPage() {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const [starting, setStarting] = useState(false)
  const runs = useInfiniteQuery({
    queryKey: ['runs', project],
    queryFn: ({ pageParam }) => get<Run[]>(`/runs?project=${e(project)}${pageParam ? `&before=${pageParam}` : ''}`),
    initialPageParam: 0,
    getNextPageParam: (page) => (page.length === 50 ? page.at(-1)!.id : undefined),
    refetchInterval: 3000,
  })
  const all = runs.data?.pages.flat()
  return <Page title="Runs" actions={canEdit && <button className="main" onClick={() => setStarting(true)}>Start a run</button>}>
    <Failure error={runs.error} />
    {all && !all.length && <Empty>Nothing was tested yet. Start a run, or set a time for a pipeline.</Empty>}
    {all && all.length > 0 && <RunTable runs={all} />}
    {runs.hasNextPage && <button onClick={() => void runs.fetchNextPage()}>Show older runs</button>}
    {starting && <StartRun onClose={() => setStarting(false)} />}
  </Page>
}

export function RunTable({ runs }: { runs: Run[] }) {
  const now = useNow(runs.some((r) => r.state === 'running'))
  const benches = useBenches().data
  return <table>
    <thead><tr><th>Run</th><th>Result</th><th>What</th><th>Build</th><th>Bench</th><th>Tests</th><th>Started by</th><th>At</th><th className="right">Time</th></tr></thead>
    <tbody>
      {runs.map((run) => (
        <tr key={run.id}>
          <td><a href={link('runs', run.id)}>{run.id}</a></td>
          <td><a href={link('runs', run.id)}><Badge state={stateOf(run)} /></a></td>
          <td className="wide"><a href={link('runs', run.id)}>{run.title}</a>{run.reason && <small className="clip" title={run.reason}>{run.reason}</small>}</td>
          <td>{run.build_version}</td>
          <td>{run.bench ?? run.bench_wanted ?? (benches && <small>any</small>)}</td>
          <td><Counts counts={run.counts} /></td>
          <td>{TRIGGER[run.trigger] || run.created_by}</td>
          <td><Time at={run.created_at} /></td>
          <td className="right">{run.started_at && duration(((run.finished_at ? Date.parse(run.finished_at) : now) - Date.parse(run.started_at)) / 1000)}</td>
        </tr>
      ))}
    </tbody>
  </table>
}
