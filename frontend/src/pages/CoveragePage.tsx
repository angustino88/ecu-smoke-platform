import { useQuery } from '@tanstack/react-query'
import { Download, ExternalLink, FileCheck2 } from 'lucide-react'
import { e, get, type Coverage, type CoveredTest } from '../api'
import { PartsBar } from '../charts/figures'
import { useApp } from '../data'
import { runPath, testPath, useQueryState } from '../router'
import { Badge, Choice, Empty, Failure, LABEL, Loading, Page, Panel, SearchBox, Table, Tag } from '../ui'
import { csv, download } from './logic'

type Reference = Coverage['references'][number]
/** One failed test is enough for a problem, and one test without a result leaves a question */
export const stateOfReference = ({ tests }: Pick<Reference, 'tests'>) => !tests.length ? 'none'
  : tests.some((t) => t.verdict === 'failed' || t.verdict === 'error') ? 'failed' : tests.every((t) => t.verdict === 'passed') ? 'passed' : 'open'

const keyOf = ({ id, row }: CoveredTest) => (row ? `${id}[${row}]` : id)

const Results = ({ project, tests }: { project: string; tests: CoveredTest[] }) => <div className="stack" style={{ gap: 4 }}>{!tests.length && <span><Tag>No test</Tag></span>}{tests.map((t) => <span key={keyOf(t)} className="row covered">
  {t.verdict ? <a href={`${runPath(t.run!)}?q=${e(t.id)}`}><Badge state={t.verdict} /></a> : <Tag>No result</Tag>}<a href={testPath(project, t.id)}><code>{keyOf(t)}</code></a><span className="soft">{t.title}</span>
</span>)}</div>

/** From a requirement to its tests and to the last result */
export function CoveragePage() {
  const { project } = useApp()
  const [query, setQuery] = useQueryState()
  const { data, error } = useQuery({ queryKey: ['coverage', project], queryFn: () => get<Coverage>(`/projects/${e(project)}/coverage`), refetchInterval: 60_000 })
  const search = (query.get('q') ?? '').toLowerCase()
  const show = query.get('show') ?? ''
  const found = data?.references.filter((r) => `${r.name} ${r.title} ${r.tests.map((t) => t.id).join(' ')}`.toLowerCase().includes(search)) ?? []
  const shown = found.filter((r) => !show || stateOfReference(r) === show)
  const count = (state: string) => found.filter((r) => stateOfReference(r) === state).length
  const every = (state: string) => data?.references.filter((r) => stateOfReference(r) === state).length ?? 0
  return <Page title="Requirements" about="Which test checks which requirement, with the newest result. The requirements stay in their own tool, and the project names a file with them" actions={data && <button className="button" onClick={() => download(`${project}-requirements.csv`, csv([
    ['requirement', 'text', 'ASIL', 'link', 'test', 'title', 'last result', 'run'],
    ...data.references.flatMap((r) => r.tests.length ? r.tests.map((t) => [r.name, r.title, r.asil, r.link, keyOf(t), t.title, t.verdict ? LABEL[t.verdict] : 'No result', t.run]) : [[r.name, r.title, r.asil, r.link, '', '', 'No test', null]]),
    ...data.without.map((t) => ['', '', '', '', t.id, t.title, t.verdict ? LABEL[t.verdict] : 'No result', t.run]),
  ]))}><Download />CSV</button>}>
    <Failure error={error} />
    {!data ? !error && <Loading /> : <>
      {data.problem && <p className="note warn">The file with the requirements cannot be read: {data.problem}</p>}
      {data.references.length > 0 && <Panel><PartsBar label="Requirements" parts={[
        { key: 'passed', name: 'All tests passed', count: every('passed'), tone: 'good' }, { key: 'failed', name: 'With a failure', count: every('failed'), tone: 'bad' }, { key: 'open', name: 'Without a full result', count: every('open'), tone: 'none' }, { key: 'none', name: 'Without any test', count: every('none'), tone: 'warn' },
      ]} /></Panel>}
      <div className="filters">
        <SearchBox value={query.get('q') ?? ''} onChange={(q) => setQuery({ q })} placeholder="Search requirement or test" />
        <Choice label="Result" value={show} onChange={(next) => setQuery({ show: next })} options={[{ key: '', title: 'All', count: found.length }, { key: 'passed', title: 'All tests passed', count: count('passed') }, { key: 'failed', title: 'With a failure', count: count('failed') }, { key: 'open', title: 'Without a full result', count: count('open') }, { key: 'none', title: 'Without any test', count: count('none') }]} />
      </div>
      <Panel flush>{!shown.length ? <Empty icon={<FileCheck2 />} title="No requirement fits">{data.references.length ? 'Take a filter away to see more.' : 'Write the names of requirements into the field References of a test.'}</Empty>
        : <Table label="Requirements" rows={shown} rowKey={(r) => r.name} columns={[
          { key: 'name', title: 'Requirement', sort: (r) => r.name, cell: (r) => <div className="stack" style={{ gap: 2 }}>
            <span className="row">{r.link ? <a className="name" href={r.link} target="_blank" rel="noreferrer">{r.name}<ExternalLink className="outside" aria-label="in a new tab" /></a> : <span className="name">{r.name}</span>}{r.asil && <Tag>{r.asil === 'QM' ? 'QM' : `ASIL ${r.asil}`}</Tag>}</span>
            {r.title && <span className="soft">{r.title}</span>}{r.unknown && <span className="soft">Not in the file with the requirements. Is it an old or a wrong name?</span>}
          </div> },
          { key: 'tests', title: 'Tests and newest result', kind: 'wide', cell: (r) => <Results project={project} tests={r.tests} /> },
        ]} />}</Panel>
      {data.without.length > 0 && !show && <Panel title={`${data.without.length} tests without a requirement`} about="They are run, but nobody can say what they prove" flush><Table label="Tests without a requirement" rows={data.without} rowKey={(t) => t.id} href={(t) => testPath(project, t.id)} page={10} columns={[
        { key: 'id', title: 'Test', sort: (t) => t.id, cell: (t) => <a href={testPath(project, t.id)}><code>{t.id}</code></a> }, { key: 'title', title: 'Title', kind: 'wide', cell: (t) => t.title }, { key: 'verdict', title: 'Newest result', kind: 'tight', cell: (t) => (t.verdict ? <Badge state={t.verdict} /> : <Tag>No result</Tag>) },
      ]} /></Panel>}
    </>}
  </Page>
}
