import { useQuery } from '@tanstack/react-query'
import { CircuitBoard, ListChecks, Play, Timer, TriangleAlert, TrendingUp, type LucideIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { e, get, type Overview, type TestStatistics } from '../api'
import { RunColumns, TrendChart } from '../charts'
import { Spark, VerdictBar } from '../charts/figures'
import { ComponentHeat } from '../charts/heat'
import { Cells } from '../charts/marks'
import { BenchTimeline } from '../charts/timeline'
import { useActivity, useApp, useBenches, useCanEdit, useLayers } from '../data'
import { go, inProject, runPath, testPath, useQueryState } from '../router'
import { Choice, type Column, duration, Empty, Failure, LABEL, Loading, Page, Panel, percent, StateIcon, Table, Time, TONE } from '../ui'
import { CAUSE, passedShare, perDay } from './logic'
import { NOBODY } from './RunTestsView'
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
    <Lab />
    {starting && <StartRun onClose={() => setStarting(false)} />}
  </Page>
}

function Numbers({ data, days }: { data: Overview; days: string }) {
  const { project } = useApp()
  const { components } = useLayers()
  const { pass_rate: rate, pass_rate_before: before } = data
  const points = rate !== null && before !== null ? (rate - before) * 100 : null
  const shares = data.runs.map((r) => ({ run: r, share: passedShare(r) })).filter((r): r is { run: Overview['runs'][number]; share: number } => r.share !== null)
  const failed = data.runs.filter((r) => r.verdict !== 'passed').length
  const runs = inProject(project, 'runs')
  return <>
    <Newest data={data} />
    <div className="tiles">
      <div className="tile"><Name icon={TrendingUp}>Tests that pass</Name><strong>{rate === null ? 'None ran' : percent(rate)}</strong>
        <small>{points === null ? `Nothing to compare in the ${days} days before` : Math.abs(points) < 0.05 ? `As in the ${days} days before` : <><b className={points > 0 ? 'up' : 'down'}>{points > 0 ? '▲' : '▼'} {Math.abs(points).toFixed(1)} points</b> to the {days} days before</>}</small><Spark values={shares.map((r) => r.share)} label="Share of tests that pass, run by run" /></div>
      <a className="tile" href={runs}><Name icon={Play}>Runs</Name><strong>{data.runs.length}</strong><small>{failed ? `${failed} not passed` : 'All passed'}, {data.runs_before} in the {days} days before</small><Spark values={perDay(data.runs, Number(days))} label="Runs of each day" /></a>
      <a className="tile" href={`${runs}?show=failed`}><Name icon={ListChecks}>Failures to review</Name><strong>{data.open}</strong><small>{data.open ? 'Nobody has said the cause yet' : 'Everything is reviewed'}</small><Reviewed data={data} /></a>
      <div className="tile"><Name icon={Timer}>Time of a run</Name><strong>{data.duration === null ? 'Not known' : duration(data.duration)}</strong><small>Average on the bench, without waiting</small><Spark values={data.runs.map((r) => r.duration)} label="Time of each run" /></div>
    </div>
    <EachRun runs={data.runs.slice(-60)} shares={shares.slice(-60)} />
    {data.components.length > 0 && <Panel title="Where tests fail" about="Number of failed tests in each component and run. A red column is a bad build, a red row is a weak component" flush actions={<HeatLegend />}>
      <ComponentHeat rows={data.components} runs={data.runs.slice(-30)} names={components} /></Panel>}
    <div className="halves">
      <Panel title="Tests that fail most" about="A test with many failures hides new problems" flush><Statistics rows={data.failing} label="Tests that fail most" column={{ key: 'failures', title: 'Failures', kind: 'number', cell: (t) => <Share part={t.failures / t.runs} tone="bad" text={`${t.failures} of ${t.runs}`} /> }} nothing="No test has failed." /></Panel>
      <Panel title="Unstable tests" about="The result has changed although the build was the same" flush><Statistics rows={data.unstable} label="Unstable tests" column={{ key: 'changes', title: 'Changes', kind: 'number', cell: (t) => <span className="num">{t.changes} in {t.runs} runs</span> }} nothing="Every test gives the same result with the same build." /></Panel>
      <Teams rows={data.teams} />
      <Causes data={data} />
      <Slowest rows={data.slow} />
    </div>
  </>
}

const Name = ({ icon: Shape, children }: { icon: LucideIcon; children: ReactNode }) => <span><Shape aria-hidden />{children}</span>

/** What a person asks first: is the software good now, and since when? */
function Newest({ data }: { data: Overview }) {
  const run = data.runs.at(-1)!
  const since = data.runs.findLastIndex((r) => (r.verdict === 'passed') !== (run.verdict === 'passed'))
  const same = data.runs.length - 1 - since
  return <section className={`hero ${TONE[run.verdict]}`} aria-label="Newest result">
    <div className="hero-state"><StateIcon state={run.verdict} quiet />
      <div><small>Newest result</small><strong>{LABEL[run.verdict]}</strong><small>{same > 1 ? `The last ${same} runs ${run.verdict === 'passed' ? 'have passed' : 'have not passed'}` : since < 0 ? 'The first run' : 'The run before had another result'}</small></div></div>
    <div className="hero-about">
      <p><a className="name" href={runPath(run.id)}>{run.title}</a> <span className="soft num">#{run.id}</span>, {run.build ? <>build <code>{run.build}</code></> : 'without a build'}, on {run.bench}, <Time at={run.at} /></p>
      <VerdictBar counts={run.counts} />
    </div>
    <div className="hero-past"><small>Last {Math.min(24, data.runs.length)} runs</small>
      <Cells label="Results of the last runs" onOpen={(key) => void go(runPath(Number(key)))} cells={data.runs.slice(-24).map((r) => ({ key: String(r.id), state: r.verdict, title: `Run ${r.id}, ${r.build || 'without a build'}`, about: <Time at={r.at} /> }))} /></div>
  </section>
}

/** How many of the failures have a cause */
function Reviewed({ data }: { data: Overview }) {
  const all = Object.values(data.causes).reduce((sum, n) => sum + n, 0)
  return all ? <span className="meter" role="img" aria-label={`${all - data.open} of ${all} are reviewed`} title={`${all - data.open} of ${all} are reviewed`}><i className="busy" style={{ width: `${((all - data.open) / all) * 100}%` }} /></span> : null
}

function EachRun({ runs, shares }: { runs: Overview['runs']; shares: { run: Overview['runs'][number]; share: number }[] }) {
  const [view, setView] = useState<'tests' | 'share' | 'time'>('tests')
  const [factor, unit] = Math.max(...runs.map((r) => r.duration)) > 120 ? [60, 'min'] : [1, 's']
  const point = (r: Overview['runs'][number], value: number) => ({ run: r.id, at: r.at, build: r.build, bench: r.bench, value, low: null, high: null, verdict: 'info' as const })
  return <Panel title="Each run" about={{ tests: 'How many tests have passed and failed', share: 'How many percent of the tests have passed', time: 'How long the bench has worked' }[view]} actions={
    <Choice label="Show" value={view} onChange={setView} options={[{ key: 'tests', title: 'Tests' }, { key: 'share', title: 'Share that passes' }, { key: 'time', title: 'Time' }]} />}>
    {view === 'tests' ? <RunColumns runs={runs} />
      : view === 'share' ? <TrendChart name="Share of tests that pass" unit="%" most={100} points={shares.map((r) => point(r.run, r.share * 100))} />
      : <TrendChart name="Time" unit={unit} points={runs.map((r) => point(r, r.duration / factor))} />}
  </Panel>
}

const HeatLegend = () => <p className="legend heat-key"><span><i className="none" />None</span><span><i className="few" />Up to 10 %</span><span><i className="many" />Up to a third</span><span><i className="most" />More</span></p>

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

/** A shared test that fails is a question for the team that keeps it, and not only for the project */
function Teams({ rows }: { rows: Overview['teams'] }) {
  const most = Math.max(1, ...rows.map((t) => t.failures))
  return <Panel title="Who has to look" about="Failures of the tests that each team keeps" flush>
    {rows.length ? <table className="bars" aria-label="Who has to look"><tbody>{rows.map((team) => <tr key={team.name}>
      <td>{team.name || 'Nobody is named'}</td><td className="wide" aria-hidden><span className="share" style={{ justifyContent: 'start' }}><i className="bad" style={{ width: `${(team.failures / most) * 100}%` }} /></span></td><td className="number">{team.failures}</td>
      <td className="number"><a href={`${runPath(team.last_run)}?only=failed&team=${e(team.name || NOBODY)}`}>{team.open ? `${team.open} to review` : 'All reviewed'}</a></td>
    </tr>)}</tbody></table> : <p className="soft" style={{ padding: 16 }}>There was no failure in this time.</p>}
  </Panel>
}

function Causes({ data }: { data: Overview }) {
  const { project } = useApp()
  const rows = (['software', 'test', 'bench', 'none', 'open'] as const).map((key) => ({ key, name: key === 'open' ? 'Not reviewed yet' : CAUSE[key].name, count: data.causes[key] ?? 0 }))
  const most = Math.max(1, ...rows.map((r) => r.count))
  const total = rows.reduce((sum, r) => sum + r.count, 0)
  return <Panel title="Causes of failures" about="From the reviews of people" actions={data.open > 0 && <a className="button small" href={`${inProject(project, 'runs')}?show=failed`}><TriangleAlert />Review {data.open}</a>} flush>
    {total ? <table className="bars" aria-label="Causes of failures"><tbody>{rows.map((r) => <tr key={r.key}>
      <td>{r.name}</td><td className="wide" aria-hidden><span className="share" style={{ justifyContent: 'start' }}><i className={r.key === 'open' ? '' : 'busy'} style={{ width: `${(r.count / most) * 100}%`, visibility: r.count ? 'visible' : 'hidden', background: r.key === 'open' ? 'var(--none-mark)' : undefined }} /></span></td><td className="number">{r.count}</td>
    </tr>)}</tbody></table> : <p className="soft" style={{ padding: 16 }}>There was no failure in this time.</p>}
  </Panel>
}

function Slowest({ rows }: { rows: TestStatistics[] }) {
  const { project } = useApp()
  const most = Math.max(0.001, ...rows.map((t) => t.duration))
  return <Panel title="Slowest tests" about="Average time. Here a run can become faster" flush>
    {rows.length ? <table className="bars" aria-label="Slowest tests"><tbody>{rows.slice(0, 6).map((t) => <tr key={t.key}>
      <td><a href={`${testPath(project, t.test)}?tab=history`}><code>{t.key}</code></a></td><td className="wide" aria-hidden><span className="share" style={{ justifyContent: 'start' }}><i className="busy" style={{ width: `${(t.duration / most) * 100}%` }} /></span></td><td className="number">{duration(t.duration)}</td>
    </tr>)}</tbody></table> : <p className="soft" style={{ padding: 16 }}>No test has run.</p>}
  </Panel>
}

function Lab() {
  const benches = useBenches().data
  const { data } = useActivity('24')
  return <Panel title="Benches in the last 24 hours" about="Runs of all projects" actions={<a className="button small" href="/benches"><CircuitBoard />All benches</a>}>
    {!benches || !data ? <Loading rows={3} /> : !benches.length ? <Empty icon={<CircuitBoard />} title="No bench yet">Benches are files in the assets repository.</Empty>
      : <BenchTimeline activity={data} names={benches.map((b) => b.name)} />}
  </Panel>
}
