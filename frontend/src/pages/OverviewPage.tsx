import { useQuery } from '@tanstack/react-query'
import { CircuitBoard, Play, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { e, get, type Overview, type TestStatistics } from '../api'
import { RunColumns } from '../charts'
import { useApp, useBenches, useCanEdit } from '../data'
import { inProject, runPath, testPath, useQueryState } from '../router'
import { Badge, Choice, type Column, duration, Empty, Failure, Loading, Page, Panel, percent, StateIcon, Table } from '../ui'
import { benchState } from './BenchesPage'
import { CAUSE } from './logic'
import { StartRun } from './StartRun'

export function OverviewPage() {
  const { project, projects } = useApp()
  const canEdit = useCanEdit()
  const [query, setQuery] = useQueryState()
  const days = query.get('days') ?? '14'
  const [starting, setStarting] = useState(false)
  const { data, error } = useQuery({
    queryKey: ['overview', project, days], queryFn: () => get<Overview>(`/projects/${e(project)}/overview?days=${e(days)}`), refetchInterval: 30_000, placeholderData: (before) => before,
  })
  const title = projects.projects.find((p) => p.name === project)?.title
  return <Page title={title} about={`Results of all pipelines in the last ${days} days`} actions={<>
    <Choice label="Period" value={days} onChange={(value) => setQuery({ days: value === '14' ? null : value })} options={[{ key: '7', title: '7 days' }, { key: '14', title: '14 days' }, { key: '30', title: '30 days' }, { key: '90', title: '90 days' }]} />
    {canEdit && <button className="button main" onClick={() => setStarting(true)}><Play />Start a run</button>}
  </>}>
    <Failure error={error} />
    {!data ? !error && <Loading rows={9} /> : !data.runs.length
      ? <Panel><Empty icon={<Play />} title="No pipeline has ended in this time" action={canEdit && <button className="button main" onClick={() => setStarting(true)}>Start a run</button>}>After the first run you see here how many tests pass, which tests fail often, and how busy the benches are.</Empty></Panel>
      : <Numbers data={data} days={days} />}
    <div className="halves">
      {data && data.runs.length > 0 && <Causes data={data} />}
      <Lab busy={data?.benches ?? []} days={days} />
    </div>
    {starting && <StartRun onClose={() => setStarting(false)} />}
  </Page>
}

function Numbers({ data, days }: { data: Overview; days: string }) {
  const { project } = useApp()
  const { pass_rate: rate, pass_rate_before: before } = data
  const points = rate !== null && before !== null ? (rate - before) * 100 : null
  const failed = data.runs.filter((r) => r.verdict !== 'passed').length
  const runs = inProject(project, 'runs')
  return <>
    <div className="tiles">
      <div className="tile"><span>Tests that pass</span><strong>{rate === null ? 'None ran' : percent(rate)}</strong>
        <small>{points === null ? `Nothing to compare in the ${days} days before` : Math.abs(points) < 0.05 ? `As in the ${days} days before` : <><b className={points > 0 ? 'up' : 'down'}>{points > 0 ? '▲' : '▼'} {Math.abs(points).toFixed(1)} points</b> to the {days} days before</>}</small></div>
      <a className="tile" href={runs}><span>Runs</span><strong>{data.runs.length}</strong><small>{failed ? `${failed} not passed` : 'All passed'}, {data.runs_before} in the {days} days before</small></a>
      <a className="tile" href={`${runs}?show=failed`}><span>Failures to review</span><strong>{data.open}</strong><small>{data.open ? 'Nobody has said the cause yet' : 'Everything is reviewed'}</small></a>
      <div className="tile"><span>Time of a run</span><strong>{data.duration === null ? 'Not known' : duration(data.duration)}</strong><small>Average on the bench, without waiting</small></div>
    </div>
    <Panel title="Results of each run" about="Click a column to open the run"><RunColumns runs={data.runs.slice(-60)} /></Panel>
    <div className="halves">
      <Panel title="Tests that fail most" about="A test with many failures hides new problems" flush><Statistics rows={data.failing} label="Tests that fail most" column={{ key: 'failures', title: 'Failures', kind: 'number', cell: (t) => <Share part={t.failures / t.runs} tone="bad" text={`${t.failures} of ${t.runs}`} /> }} nothing="No test has failed." /></Panel>
      <Panel title="Unstable tests" about="The result has changed although the build was the same" flush><Statistics rows={data.unstable} label="Unstable tests" column={{ key: 'changes', title: 'Changes', kind: 'number', cell: (t) => <span className="num">{t.changes} in {t.runs} runs</span> }} nothing="Every test gives the same result with the same build." /></Panel>
    </div>
  </>
}

const Share = ({ part, tone, text }: { part: number; tone: string; text: string }) => (
  <span className="share"><span className="track" aria-hidden><i className={tone} style={{ width: `${part * 100}%` }} /></span><span className="num" style={{ minWidth: 58 }}>{text}</span></span>
)

function Statistics({ rows, column, label, nothing }: { rows: TestStatistics[]; column: Column<TestStatistics>; label: string; nothing: string }) {
  const { project } = useApp()
  if (!rows.length) return <p className="inside soft" style={{ padding: 16 }}>{nothing}</p>
  return <Table label={label} rows={rows} rowKey={(t) => t.key} href={(t) => `${testPath(project, t.test)}?tab=history`} columns={[
    { key: 'test', title: 'Test', kind: 'wide', cell: (t) => <><a href={`${testPath(project, t.test)}?tab=history`}><code>{t.key}</code></a><small>{t.title}</small></> },
    column,
    { key: 'last', title: 'Last', kind: 'tight', cell: (t) => <a href={`${runPath(t.last_run)}?q=${e(t.key)}`} aria-label={`Run ${t.last_run}`}><StateIcon state={t.verdict} /></a> },
  ]} />
}

function Causes({ data }: { data: Overview }) {
  const { project } = useApp()
  const rows = (['software', 'test', 'bench', 'none', 'open'] as const).map((key) => ({ key, name: key === 'open' ? 'Not reviewed yet' : CAUSE[key].name, count: data.causes[key] ?? 0 }))
  const most = Math.max(1, ...rows.map((r) => r.count))
  const total = rows.reduce((sum, r) => sum + r.count, 0)
  return <Panel title="Causes of failures" about="From the reviews of people" actions={data.open > 0 && <a className="button small" href={`${inProject(project, 'runs')}?show=failed`}><TriangleAlert />Review {data.open}</a>} flush>
    {total ? <table aria-label="Causes of failures"><tbody>{rows.map((r) => <tr key={r.key}>
      <td>{r.name}</td><td className="wide" aria-hidden><span className="share" style={{ justifyContent: 'start' }}><i className={r.key === 'open' ? '' : 'busy'} style={{ width: `${(r.count / most) * 100}%`, visibility: r.count ? 'visible' : 'hidden', background: r.key === 'open' ? 'var(--none-mark)' : undefined }} /></span></td><td className="number">{r.count}</td>
    </tr>)}</tbody></table> : <p className="soft" style={{ padding: 16 }}>There was no failure in this time.</p>}
  </Panel>
}

function Lab({ busy, days }: { busy: Overview['benches']; days: string }) {
  const benches = useBenches().data
  return <Panel title="Benches" about={`How much of the last ${days} days they have worked, for all projects`} flush>
    {!benches ? <Loading rows={3} /> : !benches.length ? <Empty icon={<CircuitBoard />} title="No bench yet">Benches are files in the assets repository.</Empty>
      : <Table label="Benches" rows={benches} rowKey={(b) => b.name} href={(b) => (b.run ? runPath(b.run.id) : '/benches')} columns={[
        { key: 'name', title: 'Bench', kind: 'wide', cell: (b) => <><span className="name">{b.name}</span><small>{b.run ? `Run ${b.run.id}, ${b.run.title}` : b.title}</small></> },
        { key: 'busy', title: 'Busy', kind: 'number', cell: (b) => { const share = busy.find((x) => x.name === b.name)?.busy ?? 0; return <Share part={share} tone="busy" text={share && share < 0.01 ? '< 1 %' : `${Math.round(share * 100)} %`} /> } },
        { key: 'state', title: 'State', kind: 'tight', cell: (b) => { const [state, text] = benchState(b); return <Badge state={state}>{text}</Badge> } },
      ]} />}
  </Panel>
}
