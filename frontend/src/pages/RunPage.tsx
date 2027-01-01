import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, Download, FileText, RotateCcw, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { call, e, get, type EventPage, type Question, type Release, type Run, type RunMeasurement, type RunTests } from '../api'
import { Gauge, limits } from '../charts'
import { VerdictBar } from '../charts/figures'
import { Cells, type Cell } from '../charts/marks'
import { Waterfall } from '../charts/timeline'
import { useBenches, useCanEdit, useReload, useRunTests } from '../data'
import { go, inProject, runPath, useQueryState } from '../router'
import { show } from '../steps/form'
import {
  Badge, Choice, duration, Empty, Fact, Failure, Loading, Menu, number, Page, Panel, percent, SearchBox, size, StateIcon, sure, Table, Tabs, Time, toast, TONE, useAction, useNow,
} from '../ui'
import { RunProgress } from './BenchesPage'
import { csv, download, passedShare } from './logic'
import { add, EMPTY, isBad, openQuestions, whyWaiting, type Live, type Part } from './live'
import { RunTestsView } from './RunTestsView'
import { secondsOf, stateOf } from './RunsPage'

/** Loads the events once, and then only the new ones */
function useLive(id: number) {
  const live = useRef<Live>(EMPTY)
  const [shown, setShown] = useState<Live>(EMPTY)
  const query = useQuery({
    queryKey: ['events', id],
    queryFn: async () => {
      let page: EventPage
      do {
        page = await get<EventPage>(`/runs/${id}/events?after=${live.current.last}`)
        live.current = add(live.current, page.events)
      } while (page.more)
      setShown(live.current)
      return { run: page.run, questions: page.questions }
    },
    refetchInterval: (q) => (q.state.data?.run.state === 'finished' ? false : 1000),
    gcTime: 0,
  })
  return { live: shown, page: query.data, error: query.error }
}

export function RunPage({ id }: { id: number }) {
  const { live, page, error } = useLive(id)
  const about = useQuery({ queryKey: ['run', id], queryFn: () => get<Run & { stages: string[]; variables: Record<string, unknown>; usual: number | null }>(`/runs/${id}`), staleTime: Infinity })
  const [query, setQuery] = useQueryState()
  const canEdit = useCanEdit()
  const reload = useReload()
  const { busy, error: problem, act } = useAction()
  const run = page?.run
  const over = run?.state === 'finished'
  const now = useNow(run?.state === 'running')
  const results = useRunTests(id, query.get('against'), Boolean(over && run?.kind !== 'check'))
  const client = useQueryClient()
  // The lists still show this run as going on until they are asked again.
  useEffect(() => { if (over) void client.invalidateQueries({ queryKey: ['runs'] }) }, [over, client])
  if (!run || !about.data) return error ?? about.error ? <Page title={`Run ${id}`}><Failure error={error ?? about.error} /></Page> : <Loading rows={9} />

  const seconds = secondsOf(run, now)
  const failures = (run.counts.failed ?? 0) + (run.counts.error ?? 0)
  const again = (only: boolean) => void act(async () => { const next = await call<Run>('POST', `/runs/${id}/again`, { only_failed: only }); await reload('runs'); toast(`Run ${next.id} has started`); void go(runPath(next.id)) })
  const files = Object.entries(run.files).map(([name, bytes]) => ({ name, bytes, href: `/api/v1/runs/${id}/files/${e(name)}` }))
  const share = passedShare(run)
  const report = files.find((f) => f.name === 'report.html')
  const tab = query.get('tab') ?? 'tests'
  return <Page
    crumbs={run.project ? [{ title: 'Runs', to: inProject(run.project, 'runs') }, { title: `Run ${run.id}` }] : [{ title: 'Benches', to: '/benches' }, { title: `Run ${run.id}` }]}
    title={run.title} badge={<Badge state={stateOf(run)} />}
    actions={<>
      {report && <a className="button" href={report.href} target="_blank" rel="noreferrer"><FileText />Report</a>}
      {files.length > 0 && <Menu trigger={<button className="button"><Download />Files<ChevronDown /></button>} items={files.map((f) => ({ name: f.name, about: `${size(f.bytes)}${FILES[f.name] ? `, ${FILES[f.name]}` : ''}`, href: f.href, download: true }))} />}
      {canEdit && !over && <button className="button danger" disabled={busy || run.canceled_by !== null} onClick={() => void act(async () => {
        if (await sure('Cancel this run?', 'The step that goes on is stopped, and the bench is switched off as after every run.', 'Cancel the run')) await call('POST', `/runs/${id}/cancel`)
      })}><Square />{run.canceled_by ? 'Stopping…' : 'Cancel run'}</button>}
      {canEdit && over && run.kind !== 'check' && <Menu trigger={<button className="button main" disabled={busy}><RotateCcw />Run again<ChevronDown /></button>} items={[
        failures > 0 && { name: `Only the ${failures} failed ${failures === 1 ? 'test' : 'tests'}`, about: 'The other tests are left out. Does not count for the statistics', onSelect: () => again(true) },
        { name: 'Everything', about: 'With the same build, tests and data as in this run', onSelect: () => again(false) },
      ]} />}
    </>}
  >
    <Failure error={problem ?? error ?? results.error} />
    {openQuestions(page.questions, now).map((q) => <Ask key={q.name} question={q} />)}
    <Panel className={`verdict ${TONE[stateOf(run)]}`}><div className="summary">
      <dl className="facts">
        {run.build_version && <Fact name="Build"><code>{run.build_version}</code></Fact>}
        <Fact name="Bench">{run.bench ?? run.bench_wanted ?? 'The first free one'}</Fact>
        {seconds !== null && <Fact name="Time"><span className="num">{duration(seconds)}</span></Fact>}
        <Fact name="Started"><Time at={run.created_at} />, {run.trigger === 'person' ? run.created_by : run.trigger === 'time' ? 'by a schedule' : 'by a new build'}</Fact>
        {run.pipeline_version && <Fact name="Pipeline"><a href={inProject(run.project, 'pipelines', run.pipeline_id ?? 0)}>Version {run.pipeline_version}</a></Fact>}
        <Fact name="Tests from"><code title="Commit of the assets repository">{run.assets.slice(0, 8)}</code></Fact>
        {Object.entries(about.data.variables).map(([name, value]) => <Fact key={name} name={name}><code>{show(value)}</code></Fact>)}
      </dl>
      {run.state === 'queued' && <Waiting run={run} />}
      {run.state !== 'queued' && run.reason && !failures && <p className="note warn">{run.reason}</p>}
      {over && run.canceled_by && <p className="soft">Canceled by {run.canceled_by}</p>}
      {run.state === 'running' && run.started_at && <div>
        <RunProgress started={run.started_at} usual={about.data.usual} />
        {live.now && <p className="now-step"><StateIcon state="running" quiet /><span><b>{live.now.place}</b> {live.now.text}</span></p>}
      </div>}
      {Object.keys(run.counts).length > 0 && <div className="score">
        {share !== null && <p><strong>{percent(share)}</strong><small>of the tests pass</small></p>}
        <VerdictBar counts={run.counts} />
      </div>}
      {over && results.data && results.data.tests.length > 0 && <Changes run={run} results={results.data} onShow={(change) => setQuery({ only: change, tab: null, test: null })} onAgainst={(other) => setQuery({ against: other })} />}
    </div></Panel>
    {run.release && <ReleaseCriteria release={run.release} />}
    {run.kind === 'check' ? <Devices live={live} /> : <>
      {(run.state !== 'queued' || live.stages.length > 0) && <Stages names={about.data.stages} live={live} chosen={query.get('test')} onChoose={(key) => setQuery({ test: key, tab: null, only: null, q: null })} over={Boolean(over)} />}
      {run.state !== 'queued' && <Tabs value={tab} onChange={(next) => setQuery({ tab: next === 'tests' ? null : next })} items={[
        { key: 'tests', title: 'Tests', count: live.tests.size }, { key: 'time', title: 'Time' }, { key: 'values', title: 'Measured values' },
      ]}>
        {tab === 'time' ? <Times live={live} now={now} onOpen={(key) => setQuery({ test: key, tab: null, only: null, q: null })} />
          : tab === 'values' ? <Values run={run} over={Boolean(over)} against={query.get('against')} other={results.data?.against?.id} /> : <RunTestsView run={run} live={live} results={results.data?.tests} now={now} />}
      </Tabs>}
    </>}
  </Page>
}

const FILES: Record<string, string> = {
  'report.html': 'for people', 'result.json': 'everything as data', 'junit.xml': 'for other tools', 'measurements.csv': 'for a spreadsheet', 'supply.csv': 'voltage and current over the whole run', 'run.log': 'what the bench has done', 'worker.log': 'messages of the program',
}

/** The criteria help a person to decide. They do not release anything. */
function ReleaseCriteria({ release: { met, level, criteria } }: { release: Release }) {
  const open = criteria.filter((c) => !c.met)
  return <Panel title={met ? 'The release criteria are met' : `The release criteria are not met: ${open.length} of ${criteria.length} open`} about={`What the project wants to see of the ${level} tests before a release`}>
    <ul className="criteria">{criteria.map((c) => <li key={c.name}>
      <StateIcon state={c.met ? 'passed' : 'failed'} /><div>{c.name}{c.open.length > 0 && <Some label={`${c.open.length} open`} of={c.open} />}{c.accepted.length > 0 && <Some label={`${c.accepted.length} accepted with a deviation`} of={c.accepted} />}</div>
    </li>)}</ul>
  </Panel>
}

const Some = ({ label, of }: { label: string; of: string[] }) => <details><summary>{label}</summary><ul>{of.map((text) => <li key={text}>{text}</li>)}</ul></details>

/** What this build has made better or worse */
function Changes({ run, results, onShow, onAgainst }: { run: Run; results: RunTests; onShow: (change: string) => void; onAgainst: (run: string | null) => void }) {
  const others = useQuery({
    queryKey: ['runs', 'others', run.pipeline_id], enabled: run.pipeline_id !== null, staleTime: 30_000,
    queryFn: () => get<{ items: Run[] }>(`/runs?project=${e(run.project)}&pipeline=${run.pipeline_id}&kind=pipeline&state=finished&size=50`),
  }).data?.items.filter((r) => r.id !== run.id)
  const count = (change: string) => results.tests.filter((t) => t.change === change).length
  const kinds = [['new failure', 'new failures', 'bad'], ['still failing', 'still failing', 'warn'], ['fixed', 'fixed', 'good']] as const
  if (!results.against && !others?.length) return <p className="soft">The first run of this pipeline, so there is nothing to compare it with.</p>
  const none = !kinds.some(([key]) => count(key))
  return <div className="changes">
    <span>Compared with</span>
    <select aria-label="Compare with" value={results.against?.id ?? ''} onChange={(event) => onAgainst(event.target.value || null)}>
      {!results.against && <option value="">no other run</option>}
      {results.against && !others?.some((r) => r.id === results.against!.id) && <option value={results.against.id}>run {results.against.id}</option>}
      {others?.map((r) => <option key={r.id} value={r.id}>run {r.id}, {r.build_version || 'without a build'}</option>)}
    </select>
    {kinds.map(([key, many, tone]) => count(key) > 0 && <button key={key} className={`badge ${tone}`} onClick={() => onShow(key)}>{count(key)} {count(key) === 1 ? key : many}</button>)}
    {results.against && none && <span>no test has another result</span>}
    {results.missing.length > 0 && <span className="soft" title={results.missing.join(', ')}>{results.missing.length} {results.missing.length === 1 ? 'test' : 'tests'} did not run this time</span>}
  </div>
}

function Waiting({ run }: { run: Run }) {
  const benches = useBenches().data
  return <p className="note">{benches ? whyWaiting(run, benches) : 'Waits for a bench.'}</p>
}

export function Ask({ question, linked }: { question: Question; linked?: boolean }) {
  const canEdit = useCanEdit()
  const reload = useReload()
  const now = useNow()
  const { busy, error, act } = useAction()
  const answer = (yes: boolean) => act(async () => {
    try { await call('POST', `/runs/${question.run}/questions/${e(question.name)}`, { yes }) } finally { await reload('questions') }
  })
  return <section className="ask" aria-label="Question of a run">
    <div>
      <strong>{question.message}</strong>
      <small>
        {linked && <><a href={runPath(question.run)}>Run {question.run}, {question.title}</a> on bench {question.bench}. </>}
        The run waits {duration(Math.max(0, (Date.parse(question.until) - now) / 1000))} more for an answer.
      </small>
      <Failure error={error} />
    </div>
    {canEdit && <><button className="button main" disabled={busy} onClick={() => void answer(true)}>Yes</button><button className="button" disabled={busy} onClick={() => void answer(false)}>No</button></>}
  </section>
}

function Stages({ names, live, chosen, onChoose, over }: { names: string[]; live: Live; chosen: string | null; onChoose: (key: string) => void; over: boolean }) {
  return <ol className="stages" aria-label="Stages">
    {names.map((name) => {
      const stage = live.stages.find((s) => s.id === name)
      const tests = [...live.tests.values()].filter((t) => t.stage === name)
      const done = tests.filter((t) => t.state !== 'running').length
      const running = stage?.state === 'running'
      // A stage has its own steps, such as flashing, or tests, or both.
      const place = stage?.steps.length ? name : (tests.find(isBad) ?? tests[0])?.key ?? name
      const cells: Cell[] = tests.map((t) => ({ key: t.key, state: t.state, title: t.id, about: t.reason || t.title }))
      // While the stage goes on, its map already has a place for each test that comes.
      for (let n = tests.length; running && n < stage.total; n++) cells.push({ key: `${name} ${n}`, state: 'queued', title: `Test ${n + 1} of ${stage.total}` })
      return <li key={name} className={cells.length ? 'wide' : ''}>
        <button className="stage" aria-pressed={chosen === name || tests.some((t) => t.key === chosen)} disabled={!stage} onClick={() => onChoose(place)}>
          <StateIcon state={stage?.state ?? (over ? 'not run' : 'queued')} />
          <span><strong>{name}</strong><small>
            {!stage ? (over ? 'Not run' : 'Waits') : running ? (stage.total ? `${done} of ${stage.total} tests` : 'Running') : stage.duration ? duration(stage.duration) : 'Not run'}
            {(stage?.attempts ?? 0) > 1 && `, ${stage!.attempts} tries`}
          </small>{running && stage.total > 0 && <progress max={stage.total} value={done} aria-label={`Tests of ${name}`} />}</span>
        </button>
        {cells.length > 0 && <Cells kind="map" label={`Tests of ${name}`} cells={cells} chosen={chosen} onOpen={(key) => { if (live.tests.has(key)) onChoose(key) }} />}
      </li>
    })}
  </ol>
}

/** Where the time of the run went */
function Times({ live, now, onOpen }: { live: Live; now: number; onOpen: (key: string) => void }) {
  const [order, setOrder] = useState<'time' | 'slow'>('time')
  const start = Math.min(...live.stages.map((s) => Date.parse(s.at)))
  const bar = (part: Part, name: string) => {
    const from = (Date.parse(part.at) - start) / 1000
    return { key: part.key, name, title: part.title, state: part.state, start: from, seconds: part.state === 'running' ? Math.max(0, (now - start) / 1000 - from) : part.duration }
  }
  const tests = [...live.tests.values()].map((t) => ({ stage: t.stage, ...bar(t, t.id) }))
  const stages = live.stages.map((s) => bar(s, s.id))
  if (!stages.length) return <Empty title="Nothing has run yet" />
  const end = Math.max(...[...stages, ...tests].map((b) => b.start + b.seconds))
  const groups = order === 'slow' ? [{ name: 'Slowest first', bars: tests.toSorted((a, b) => b.seconds - a.seconds) }]
    : stages.map((s) => { const mine = tests.filter((t) => t.stage === s.key); return { name: s.name, bars: mine.length ? mine : [s] } })
  return <Panel title={`${duration(end)} from the first to the last test`} about="Click a row to see its steps" flush actions={
    <Choice label="Order" value={order} onChange={setOrder} options={[{ key: 'time', title: 'As it has run' }, { key: 'slow', title: 'Slowest first' }]} />}>
    <Waterfall groups={groups} end={end} onOpen={onOpen} />
  </Panel>
}

/** All measured values of the run in one table */
function Values({ run, over, against, other }: { run: Run; over: boolean; against: string | null; other?: number }) {
  const { data, error } = useQuery({ queryKey: ['values', run.id, against], queryFn: () => get<RunMeasurement[]>(`/runs/${run.id}/measurements${against ? `?against=${e(against)}` : ''}`), enabled: over, staleTime: 60_000 })
  const [search, setSearch] = useState('')
  if (!over) return <Empty title="The values come at the end of the run">Until then each test shows its own values.</Empty>
  if (!data) return error ? <Failure error={error} /> : <Loading />
  if (!data.length) return <Empty title="Nothing was measured">Steps such as t32.expect, uds.read or power.measure give values.</Empty>
  const shown = data.filter((m) => `${m.test} ${m.name}`.toLowerCase().includes(search.toLowerCase()))
  return <div className="stack">
    <div className="filters"><SearchBox value={search} onChange={setSearch} placeholder="Search test or value" wait={0} /><span className="end">{shown.length} of {data.length}</span>
      <button className="button small" onClick={() => download(`run-${run.id}-values.csv`, csv([['test', 'name', 'value', 'unit', 'low', 'high', 'verdict', 'before'], ...shown.map((m) => [m.test, m.name, m.value, m.unit, m.low, m.high, m.verdict, m.before])]))}><Download />CSV</button></div>
    <Panel flush><Table label="Measured values" rows={shown} rowKey={(m) => `${m.test}/${m.name}`} columns={[
      { key: 'test', title: 'Test', sort: (m) => m.test, cell: (m) => <code>{m.test}</code> },
      { key: 'name', title: 'Value of', kind: 'wide', sort: (m) => m.name, cell: (m) => m.name },
      { key: 'value', title: 'Measured', kind: 'number', sort: (m) => m.value, cell: (m) => <b>{number(m.value)} {m.unit}</b> },
      { key: 'before', title: other ? `Run ${other}` : 'Before', kind: 'number', sort: (m) => m.before, cell: (m) => m.before !== null && <span className="soft">{number(m.before)}</span> },
      { key: 'limits', title: 'Allowed', kind: 'number', cell: (m) => limits(m) },
      { key: 'gauge', title: 'Place', kind: 'tight', cell: (m) => <Gauge measurement={m} /> },
      { key: 'verdict', title: 'Result', kind: 'tight', sort: (m) => m.verdict, cell: (m) => (m.verdict === 'info' ? <span className="soft">No limit</span> : <Badge state={m.verdict} />) },
    ]} /></Panel>
  </div>
}

const Devices = ({ live }: { live: Live }) => (
  <Panel title="Devices" flush><Table label="Devices" rows={live.devices} rowKey={(d) => d.device} columns={[
    { key: 'device', title: 'Device', cell: (d) => <span className="row"><StateIcon state={d.works ? 'passed' : 'error'} />{d.device}</span> },
    { key: 'text', title: 'Answer', kind: 'wide', cell: (d) => d.text },
  ]} /></Panel>
)
