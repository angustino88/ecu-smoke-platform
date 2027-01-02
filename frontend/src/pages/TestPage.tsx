import { useQuery } from '@tanstack/react-query'
import { ChevronDown, Copy, ExternalLink, FlaskConical, History, Pencil, SlidersHorizontal, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { call, e, get, type Run, type Step, type TestContent, type TestDetail, type TestRow } from '../api'
import { useApp, useBenches, useCanEdit, useLayers, useNames, useReload, useSteps } from '../data'
import { go, inProject, runPath, saved, testPath, useQueryState, useUnsaved } from '../router'
import { hexed } from '../steps/form'
import { StepList } from '../steps/StepList'
import { Yaml } from '../steps/Yaml'
import { Dialog, Fact, Failure, Field, IconButton, Loading, Menu, Page, Panel, SaveButton, sure, Tabs, Tag, Time, toast, useAction } from '../ui'
import { AdjustDialog } from './AdjustDialog'
import { DATA_KEYS, useProjectData } from './DataPage'
import { adjustedBy, isOwn, whole, written } from './layers'
import { ResultRows } from './RunTestsView'
import { TestHistory, TestTrends } from './TestHistory'
import { Versions } from './Versions'

const NEW: TestContent = { id: '', title: '', steps: [] }

/** `tests/new?copy=COM-001` is a new test with the content of another one */
export function TestPage({ id }: { id: string }) {
  const { project } = useApp()
  const [query] = useQueryState()
  const copy = id === 'new' ? query.get('copy') : null
  const name = copy ?? id
  const { data, error } = useQuery({ queryKey: ['test', project, name], queryFn: () => get<TestDetail>(`/projects/${e(project)}/tests/${e(name)}`), enabled: name !== 'new' })
  const [editing, setEditing] = useState(false)
  if (name === 'new') return <Editor content={NEW} version={null} />
  if (!data) return error ? <Page title={name}><Failure error={error} /></Page> : <Loading rows={10} />
  if (copy) return <Editor content={{ ...data.content, id: '' }} version={null} />
  return editing ? <Editor key={data.version} content={data.content} version={data.version} onClose={() => setEditing(false)} /> : <Detail id={id} test={data} onEdit={() => setEditing(true)} />
}

const PART: Record<string, string> = { before: 'Before the test', steps: 'Test', after: 'After the test' }

function Detail({ id, test, onEdit }: { id: string; test: TestDetail; onEdit: () => void }) {
  const { project } = useApp()
  const { layers, components, nameOf } = useLayers()
  const canEdit = useCanEdit()
  const reload = useReload()
  const [query, setQuery] = useQueryState()
  const [adjusting, setAdjusting] = useState(false)
  const [trying, setTrying] = useState(false)
  const [versions, setVersions] = useState(false)
  const { error, act } = useAction()
  const { content } = test
  const web = test.layer === 'web'
  const layer = layers.find((l) => l.key === test.layer) // only of a shared test
  const tab = query.get('tab') ?? 'specification'
  const component = test.results[0]?.component
  const remove = async () => {
    if (!(await sure(`Delete the test ${id}?`, 'Its results in old runs stay.', 'Delete the test'))) return
    void act(async () => { await call('DELETE', `/projects/${e(project)}/tests/${e(id)}`); await reload('tests'); toast(`${id} is deleted`); void go(inProject(project, 'tests')) })
  }
  return <Page crumbs={[{ title: 'Tests', to: inProject(project, 'tests') }, { title: id }]} title={content.title} about={content.objective} actions={canEdit && <>
    <button className="button" onClick={() => setTrying(true)}><FlaskConical />Try on a bench</button>
    {web && <button className="button main" onClick={onEdit}><Pencil />Edit</button>}
    {layer && !test.replaced_by && <button className="button main" onClick={() => setAdjusting(true)}><SlidersHorizontal />Change for this project</button>}
    <Menu trigger={<button className="button">More<ChevronDown /></button>} items={[
      { name: 'Copy as a new test', icon: <Copy />, onSelect: () => void go(`${testPath(project, 'new')}?copy=${e(id)}`) },
      web && { name: 'Versions', icon: <History />, onSelect: () => setVersions(true) },
      web && { name: 'Delete', icon: <Trash2 />, danger: true, onSelect: () => void remove() },
    ]} />
  </>}>
    <Failure error={error} />
    {test.replaced_by && <p className="note">Does not run in this project: <a href={testPath(project, test.replaced_by)}>{test.replaced_by}</a> runs in its place.</p>}
    {test.own.skip && <p className="note warn"><b>Switched off for this project:</b> {test.own.skip}</p>}
    {test.adjusted.map((text) => <p key={text} className="note"><b>{adjustedBy(text, nameOf).who}:</b> {adjustedBy(text, nameOf).reason}</p>)}
    <Panel><dl className="facts">
      <Fact name="ID"><code>{id}</code></Fact>
      {component && <Fact name="Component">{components[component] ?? component}</Fact>}
      <Fact name="Level">{(test.results[0]?.level ?? content.level) === 'smoke' ? 'Smoke' : 'Full'}</Fact>
      <Fact name="From">{nameOf(test.layer)}{layer?.version && <span className="soft"> {layer.version}</span>}{web && <span className="soft">, version {test.version}, {test.changed_by}, <Time at={test.changed_at} /></span>}</Fact>
      {(test.results[0]?.owner || test.team) && <Fact name="Owner">{test.results[0]?.owner || test.team}</Fact>}
      {content.for_each && <Fact name="One result for each row of"><a href={`${inProject(project, 'data')}?tab=lists&list=${e(content.for_each)}`}>{content.for_each}</a></Fact>}
      {test.references.length ? <Fact name="Requirements"><References of={test.references} links={test.links} /></Fact> : null}
      {content.methods?.length ? <Fact name="Method">{content.methods.map((m) => METHODS[m] ?? m).join(', ')}</Fact> : null}
      {content.design?.length ? <Fact name="Derived by">{content.design.map((d) => DESIGN[d] ?? d).join(', ')}</Fact> : null}
      {/* A test of the web page has no review in Git, so the release criteria never count it as approved */}
      <Fact name="Status">{content.status === 'approved' && !web ? 'Approved' : 'Draft'}</Fact>
      {content.tags?.length ? <Fact name="Tags"><span className="row">{content.tags.map((t) => <Tag key={t}>{t}</Tag>)}</span></Fact> : null}
    </dl></Panel>
    <Tabs value={tab} onChange={(next) => setQuery({ tab: next === 'specification' ? null : next })} items={[
      { key: 'specification', title: 'Specification' }, { key: 'history', title: 'History' }, { key: 'values', title: 'Measured values' }, { key: 'yaml', title: 'YAML' },
    ]}>
      {tab === 'history' ? <Panel><TestHistory project={project} test={id} /></Panel>
        : tab === 'values' ? <TestTrends project={project} test={id} rows={test.results.map((r) => r.row)} />
        : tab === 'yaml' ? <Yaml label="Test as YAML" value={content} readOnly />
        : <Specification test={test} />}
    </Tabs>
    {trying && <TryDialog test={content} onClose={() => setTrying(false)} />}
    {adjusting && <Adjust id={id} onClose={() => setAdjusting(false)} />}
    {versions && <Versions kind="test" project={project} name={id} onClose={() => setVersions(false)} onUse={() => { setVersions(false); onEdit() }} />}
  </Page>
}

/** The words of the framework, see `Method` and `Design` there */
const METHODS: Record<string, string> = { requirements: 'Requirements-based', interface: 'Interface', 'fault-injection': 'Fault injection', 'resource-usage': 'Resource usage' }
const DESIGN: Record<string, string> = {
  'requirements-analysis': 'Analysis of requirements', 'equivalence-classes': 'Equivalence classes', 'boundary-values': 'Boundary values',
  'error-guessing': 'Error guessing', 'functional-dependencies': 'Functional dependencies', 'operational-use-cases': 'Operational use cases',
}

/** Several of a few words */
const Several = ({ label, of, value = [], onChange }: { label: string; of: Record<string, string>; value?: string[]; onChange: (value: string[] | undefined) => void }) =>
  <fieldset className="several"><legend>{label}</legend><div className="row">{Object.entries(of).map(([key, name]) => <label key={key} className="row">
    <input type="checkbox" checked={value.includes(key)} onChange={(event) => { const next = event.target.checked ? [...value, key] : value.filter((v) => v !== key); onChange(next.length ? next : undefined) }} />{name}
  </label>)}</div></fieldset>

/** The tool of the requirements keeps them. Here is only the way to it. */
const References = ({ of, links }: { of: string[]; links: Record<string, string> }) => {
  const { project } = useApp()
  return <span className="row">{of.map((name) => links[name]
    ? <a key={name} href={links[name]} target="_blank" rel="noreferrer">{name}<ExternalLink className="outside" aria-label="in a new tab" /></a>
    : <a key={name} href={`${inProject(project, 'coverage')}?q=${e(name)}`}>{name}</a>)}</span>
}

/** Saves at once, because only this one test changes */
function Adjust({ id, onClose }: { id: string; onClose: () => void }) {
  const { project } = useApp()
  const reload = useReload()
  const { data, error } = useProjectData(project)
  if (!data) return error ? <Dialog title={`Change ${id}`} onClose={onClose}><Failure error={error} /></Dialog> : null
  return <AdjustDialog test={id} data={data} own={hexed(whole(data.content))} onClose={onClose} onSave={async (content) => {
    await call('PUT', `/projects/${e(project)}/data`, { content, version: data.version })
    await reload(...DATA_KEYS)
    toast(`${id} is changed for this project`)
    onClose()
  }} />
}

function Specification({ test }: { test: TestDetail }) {
  const { project } = useApp()
  const { nameOf } = useLayers()
  const { content } = test
  return <div className="stack">
    {content.precondition && <p className="note">Precondition: {content.precondition}</p>}
    <Panel title="Steps" flush><div className="scroll"><table aria-label="Steps">
      <thead><tr><th>Step</th><th>Action</th><th>Expected result</th></tr></thead>
      <tbody className="steps-done">{test.specification.map((row, index) => <SpecificationRow key={index} row={row} heading={row.part !== test.specification[index - 1]?.part} />)}</tbody>
    </table></div></Panel>
    <Panel title="In this project" about="What runs with the project data of today" flush><ResultRows rows={test.results} /></Panel>
    {test.values.length > 0 && <Panel title="Project data that it uses" about="With the values that count for this test" flush><div className="scroll"><table aria-label="Project data">
      <thead><tr><th>Name</th><th>What it is</th><th>Value</th><th>From</th></tr></thead>
      <tbody>{test.values.map((value) => <tr key={value.name}>
        <td className="tight"><a href={`${inProject(project, 'data')}?q=${e(value.name)}`}><code>{value.name}</code></a></td><td className="wide">{value.about}</td>
        <td>{value.origin ? <code>{written(value.value, value.type)}{value.unit && ` ${value.unit}`}</code> : <Tag tone="warn">Missing</Tag>}</td>
        <td className="tight">{value.origin && <Tag tone={isOwn(value.origin) ? 'busy' : 'none'}>{nameOf(value.origin)}</Tag>}</td>
      </tr>)}</tbody>
    </table></div></Panel>}
  </div>
}

const SpecificationRow = ({ row, heading }: { row: TestDetail['specification'][number]; heading: boolean }) => <>
  {heading && <tr className="phase"><th colSpan={3}>{PART[row.part]}</th></tr>}
  <tr><td className="num soft">{row.place}</td><td style={{ paddingLeft: (row.place.split('.').length - 1) * 20 + 12 }}>{row.action}</td><td>{row.expected}</td></tr>
</>

export function TryDialog({ test, onClose }: { test: TestContent; onClose: () => void }) {
  const { project } = useApp()
  const benches = useBenches().data
  const [bench, setBench] = useState('')
  const reload = useReload()
  const { busy, error, act } = useAction()
  if (!benches) return null
  const chosen = bench || benches.find((b) => b.online)?.name || benches[0]?.name || ''
  return <Dialog title={`Try ${test.id || 'this test'}`} onClose={onClose}>
    <form onSubmit={(event) => { event.preventDefault(); void act(async () => { const run = await call<Run>('POST', '/runs', { kind: 'try', project, bench: chosen, test }); await reload('runs'); onClose(); window.open(runPath(run.id), '_blank') }) }}>
      <p className="soft">Only this test runs, also if it is not saved yet. The result opens in a new tab and does not count for the history.</p>
      <Field label="Bench"><select value={chosen} onChange={(event) => setBench(event.target.value)}>{benches.map((b) => <option key={b.name} value={b.name}>{b.name}{b.online ? '' : ' (offline)'}</option>)}</select></Field>
      <Failure error={error} />
      <footer><button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main" disabled={busy}>Start</button></footer>
    </form>
  </Dialog>
}

function Editor({ content: start, version, onClose }: { content: TestContent; version: number | null; onClose?: () => void }) {
  const { project } = useApp()
  const names = useNames(project).data
  const infos = useSteps().data
  const reload = useReload()
  const [content, setContent] = useState<TestContent>(() => hexed(start))
  const [changed, setChanged] = useState(false)
  const [asText, setAsText] = useState(false)
  const [trying, setTrying] = useState(false)
  const [results, setResults] = useState<TestRow[] | null>(null)
  const { busy, error, act } = useAction()
  useUnsaved(changed)
  const set = (next: Partial<TestContent>) => { setContent({ ...content, ...next }); setChanged(true); setResults(null) }
  const save = () => act(async () => {
    await call('PUT', `/projects/${e(project)}/tests/${e(content.id)}`, { content, version })
    setChanged(false)
    saved()
    await reload('tests', 'test', 'names', 'data')
    onClose?.()
    toast(`${content.id} is saved`)
    void go(testPath(project, content.id))
  })
  const steps = (name: 'setup' | 'steps' | 'teardown') => <StepList steps={(content[name] as Step[] | undefined) ?? []} onChange={(value) => set({ [name]: value })} />
  const close = async () => { if (!changed || (await sure('Close without saving?', 'Your changes get lost.', 'Close without saving'))) onClose?.() }
  return <Page
    crumbs={[{ title: 'Tests', to: inProject(project, 'tests') }, ...(version === null ? [] : [{ title: start.id }])]}
    title={version === null ? 'New test' : `Edit ${start.id}`}
    actions={<>
      {onClose && <button className="button" onClick={() => void close()}>Close</button>}
      <button className="button" disabled={busy} onClick={() => void act(async () => setResults(await call('POST', `/projects/${e(project)}/check`, { kind: 'test', content })))}>Check</button>
      <button className="button" disabled={!content.id} onClick={() => setTrying(true)}><FlaskConical />Try on a bench</button>
      <SaveButton disabled={busy || !changed || !content.id} save={() => void save()} />
    </>}
  >
    <Failure error={error} />
    {results && <Panel title="Result of the check" flush actions={<IconButton name="Close" onClick={() => setResults(null)}><X /></IconButton>}><ResultRows rows={results} /></Panel>}
    <Tabs value={asText ? 'yaml' : 'form'} onChange={(tab) => setAsText(tab === 'yaml')} items={[{ key: 'form', title: 'Form' }, { key: 'yaml', title: 'YAML' }]}>
      {asText ? <Yaml label="Test as YAML" value={content} words={[...(infos?.map((i) => i.name) ?? []), ...(names ? Object.keys(names.blocks) : [])]} onChange={(value: TestContent) => set(value)} /> : <div className="stack">
        <Panel title="About the test"><div className="stack">
          <div className="grid">
            {version === null && <Field label="ID" hint="Component, topic, three digits: COM-LAMP-001"><input autoFocus value={content.id} onChange={(event) => set({ id: event.target.value.toUpperCase() })} /></Field>}
            <Field label="Title"><input value={content.title} onChange={(event) => set({ title: event.target.value })} /></Field>
            <Field label="Level" hint="Smoke: the short run after each build"><select value={content.level ?? 'full'} onChange={(event) => set({ level: event.target.value })}><option value="smoke">Smoke</option><option value="full">Full</option></select></Field>
            <Field label="One result for each row of"><select value={content.for_each ?? ''} onChange={(event) => set({ for_each: event.target.value || undefined })}><option value="">No list</option>{names?.lists.map((l) => <option key={l}>{l}</option>)}</select></Field>
            <Field label="References" hint="Requirements, with a comma"><Words value={content.references} onChange={(references) => set({ references })} /></Field>
            <Field label="Owner" hint="Who knows this test"><input value={content.owner ?? ''} onChange={(event) => set({ owner: event.target.value || undefined })} /></Field>
            <Field label="Tags" hint="Small letters, with a comma: nightly, power"><Words value={content.tags} onChange={(tags) => set({ tags })} /></Field>
          </div>
          <Several label="Test method" of={METHODS} value={content.methods} onChange={(methods) => set({ methods })} />
          <Several label="How the test case was derived" of={DESIGN} value={content.design} onChange={(design) => set({ design })} />
          <Field label="Why this test exists"><textarea rows={2} value={content.objective ?? ''} onChange={(event) => set({ objective: event.target.value || undefined })} /></Field>
        </div></Panel>
        <Panel title="Before the test" about="If this fails, the result is Error and not Failed">{steps('setup')}</Panel>
        <Panel title="Test">{steps('steps')}</Panel>
        <Panel title="After the test" about="Also if the test has failed">{steps('teardown')}</Panel>
      </div>}
    </Tabs>
    {trying && <TryDialog test={content} onClose={() => setTrying(false)} />}
  </Page>
}

/** Words with a comma between them. They are read when the person leaves the field. */
function Words({ value, onChange }: { value?: string[]; onChange: (value: string[] | undefined) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  return <input value={draft ?? value?.join(', ') ?? ''} onChange={(event) => setDraft(event.target.value)} onBlur={() => {
    if (draft === null) return
    const words = draft.split(',').map((w) => w.trim()).filter(Boolean)
    onChange(words.length ? words : undefined)
    setDraft(null)
  }} />
}
