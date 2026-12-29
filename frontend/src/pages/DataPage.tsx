import { useQuery } from '@tanstack/react-query'
import { ChevronDown, FileCode2, History, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { call, e, get, type ProjectData, type Step, type TestRow } from '../api'
import { useApp, useCanEdit, useReload } from '../data'
import { inProject, saved, testPath, useQueryState, useUnsaved } from '../router'
import { cell, hexed, inline, show } from '../steps/form'
import { StepList } from '../steps/StepList'
import { Yaml } from '../steps/Yaml'
import { Badge, Dialog, Failure, IconButton, Loading, Menu, Page, Panel, SaveButton, SearchBox, sure, Tabs, Time, toast, useAction } from '../ui'
import { columnsOf, paste, type Row } from './table'
import { Versions } from './Versions'

type Content = ProjectData['content']

export function DataPage() {
  const { project } = useApp()
  const { data, error } = useQuery({ queryKey: ['data', project], queryFn: () => get<ProjectData>(`/projects/${e(project)}/data`), refetchOnWindowFocus: false })
  return data ? <Editor key={`${project}/${data.version}`} data={data} /> : error ? <Failure error={error} /> : <Loading rows={12} />
}

function Editor({ data }: { data: ProjectData }) {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const [content, setContent] = useState<Content>(() => hexed(data.content))
  const [changed, setChanged] = useState(false)
  const [query, setQuery] = useQueryState()
  const tab = query.get('tab') ?? 'values'
  const [versions, setVersions] = useState(false)
  const [problems, setProblems] = useState<TestRow[] | null>(null)
  const { busy, error, act } = useAction()
  useUnsaved(changed)
  const set = (next: Partial<Content>) => { setContent({ ...content, ...next }); setChanged(true); setProblems(null) }
  const save = () => act(async () => {
    const answer = await call<{ results: TestRow[] }>('PUT', `/projects/${e(project)}/data`, { content, version: data.version })
    setProblems(answer.results.filter((r) => r.status === 'invalid'))
    setChanged(false)
    saved()
    toast('The project data is saved')
    await reload('data', 'tests', 'test', 'names')
  })
  const missing = data.needed.filter((n) => [n.name, n.name.split('.')[0]!].every((name) => content.values[name] === undefined && content.lists[name] === undefined))
  const back = async () => {
    if (!(await sure('Use the file in Git again?', 'The values on this page do not count any more. Their versions stay.', 'Use the project file'))) return
    void act(async () => { await call('DELETE', `/projects/${e(project)}/data`); saved(); await reload('data', 'tests', 'test', 'names') })
  }
  return <Page title="Project data" about={<>{data.version
    ? <>Version {data.version}, {data.changed_by}, <Time at={data.changed_at} />. This page counts, and not the values in the project file.</>
    : 'From the project file in Git. After the first save, this page counts and not the file.'} Tests without their data are not run.</>} actions={canEdit && <>
    {data.version && <Menu trigger={<button className="button">More<ChevronDown /></button>} items={[
      { name: 'Versions', icon: <History />, onSelect: () => setVersions(true) }, { name: 'Use the project file', icon: <FileCode2 />, about: 'The state in Git', onSelect: () => void back() },
    ]} />}
    <SaveButton disabled={busy || !changed} save={() => void save()} />
  </>}>
    <Failure error={error} />
    {problems?.map((r) => <p key={r.key} className="note bad"><a href={testPath(project, r.id)}>{r.key}</a>: {r.reason}</p>)}
    <Tabs value={tab} onChange={(next) => setQuery({ tab: next === 'values' ? null : next })} items={[
      { key: 'values', title: 'Values', count: Object.keys(content.values).length }, { key: 'lists', title: 'Lists', count: Object.keys(content.lists).length }, { key: 'off', title: 'Switched off', count: Object.keys(content.skip).length }, { key: 'yaml', title: 'YAML' },
    ]}>
      {tab === 'yaml' ? <Yaml label="Data as YAML" value={content} readOnly={!canEdit} onChange={(value: Content) => set(value)} /> : <fieldset disabled={!canEdit} className="stack">
        {tab === 'values' && <Values data={data} values={content.values} missing={missing.map((m) => m.name)} onChange={(values) => set({ values })} />}
        {tab === 'lists' && <>
          <p className="soft">A test with a list gives one result for each row. You can copy cells from Excel and paste them into a table.</p>
          {Object.entries(content.lists).map(([name, rows]) => (
            <Panel key={name} title={<code>{name}</code>} about={Array.isArray(rows) ? `${rows.length} ${rows.length === 1 ? 'row' : 'rows'}` : undefined} flush={Array.isArray(rows)}>
              {Array.isArray(rows) ? <ListTable name={name} rows={rows as Row[]} onChange={(next) => set({ lists: { ...content.lists, [name]: next } })} /> : <p className="soft">Comes from the bus database: <code>{inline(rows)}</code></p>}
            </Panel>
          ))}
          <AddList known={Object.keys(content.lists)} onAdd={(name) => set({ lists: { ...content.lists, [name]: [{ name: '' }] } })} />
        </>}
        {tab === 'off' && <Skipped value={content.skip} onChange={(skip) => set({ skip })} />}
      </fieldset>}
    </Tabs>
    {versions && <Versions kind="data" project={project} name="data" onClose={() => setVersions(false)} onUse={(old) => { set(hexed(old) as Content); setVersions(false) }} />}
  </Page>
}

/** Keeps what the person types, and reads it when they leave the field */
function Cell({ value, name, label, onChange, onPaste, missing }: { value: unknown; name: string; label: string; onChange: (value: unknown) => void; onPaste?: (text: string) => boolean; missing?: boolean }) {
  const [draft, setDraft] = useState<string | null>(null)
  const text = value !== null && typeof value === 'object' ? inline(value) : show(value)
  return <input
    className={missing ? 'missing' : ''} aria-label={label} title={text.length > 20 ? text : undefined} spellCheck={false} value={draft ?? text}
    onChange={(event) => setDraft(event.target.value)}
    onBlur={() => { if (draft !== null) { onChange(cell(draft, name)); setDraft(null) } }}
    onPaste={(event) => { if (onPaste?.(event.clipboardData.getData('text/plain'))) event.preventDefault() }}
  />
}

function Values({ data, values, missing, onChange }: { data: ProjectData; values: Record<string, unknown>; missing: string[]; onChange: (values: Record<string, unknown>) => void }) {
  const { project } = useApp()
  const [name, setName] = useState('')
  const [search, setSearch] = useState('')
  const [only, setOnly] = useState(false)
  const names = [...new Set([...missing, ...Object.keys(values)])]
  const set = (key: string, value: unknown) => {
    const next = { ...values, [key]: value }
    if (value === undefined) delete next[key]
    onChange(next)
  }
  const words = search.toLowerCase()
  const about = (key: string) => data.needed.find((n) => n.name === key)
  const shown = names.filter((key) => `${key} ${about(key)?.about ?? ''}`.toLowerCase().includes(words) && (!only || missing.includes(key)))
  return <>
    <div className="filters">
      <SearchBox value={search} onChange={setSearch} placeholder="Search values" wait={0} />
      {missing.length > 0 && <label className="check"><input type="checkbox" checked={only} onChange={(event) => setOnly(event.target.checked)} />Only the {missing.length} missing {missing.length === 1 ? 'value' : 'values'}</label>}
    </div>
    <Panel flush><div className="scroll"><table className="values" aria-label="Values">
      <thead><tr><th>Name</th><th>Value</th><th>What it is</th><th>Used by</th></tr></thead>
      <tbody>{shown.map((key) => {
        const needed = about(key)
        return <tr key={key}>
          <td><code>{key}</code></td>
          <td><Cell name={key} label={key} value={values[key]} missing={missing.includes(key)} onChange={(value) => set(key, value)} /></td>
          <td className="wide">{needed?.about}</td>
          <td>{needed?.tests.slice(0, 3).map((t) => <a key={t} href={testPath(project, t)}><code>{t}</code> </a>)}{(needed?.tests.length ?? 0) > 3 && <a href={`${inProject(project, 'tests')}`}>and {needed!.tests.length - 3} more</a>}</td>
        </tr>
      })}</tbody>
    </table></div></Panel>
    <form className="add" onSubmit={(event) => { event.preventDefault(); if (name && !(name in values)) set(name, ''); setName('') }}>
      <input aria-label="Name of a new value" placeholder="New name" pattern="[A-Za-z_]\w*" value={name} onChange={(event) => setName(event.target.value)} /><button className="button"><Plus />Add value</button>
    </form>
  </>
}

function ListTable({ name, rows, onChange }: { name: string; rows: Row[]; onChange: (rows: Row[]) => void }) {
  const [extra, setExtra] = useState<string[]>([])
  const [column, setColumn] = useState('')
  const columns = [...new Set([...columnsOf(rows), ...extra])]
  const withSteps = new Set(columns.filter((c) => rows.some((row) => isSteps(row[c]))))
  const set = (index: number, key: string, value: unknown) => {
    const row = { ...rows[index], [key]: value }
    if (value === undefined) delete row[key]
    onChange(rows.with(index, row))
  }
  return <>
    <div className="scroll"><table className="cells" aria-label={name}>
      <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}<th /></tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index}>
        {columns.map((c, at) => <td key={c}>{withSteps.has(c) ? <StepsCell label={`${show(row.name) || `Row ${index + 1}`}: ${c}`} value={row[c]} onChange={(value) => set(index, c, value)} /> : <Cell name={c} label={`${name}, row ${index + 1}, ${c}`} value={row[c]} onChange={(value) => set(index, c, value)} onPaste={(text) => {
          if (!/[\t\n]/.test(text.trim())) return false
          onChange(paste(rows, columns, text, index, at))
          return true
        }} />}</td>)}
        <td><IconButton name={`Remove row ${index + 1}`} onClick={() => onChange(rows.toSpliced(index, 1))}><Trash2 /></IconButton></td>
      </tr>)}</tbody>
    </table></div>
    <form className="add" style={{ padding: 12 }} onSubmit={(event) => { event.preventDefault(); if (column) setExtra([...extra, column]); setColumn('') }}>
      <button type="button" className="button small" onClick={() => onChange([...rows, {}])}><Plus />Add row</button>
      <input aria-label={`New column of ${name}`} placeholder="New column" pattern="[A-Za-z_]\w*" value={column} onChange={(event) => setColumn(event.target.value)} /><button className="button small">Add column</button>
    </form>
  </>
}

const isSteps = (value: unknown): value is Step[] => Array.isArray(value) && value.some((item) => item !== null && typeof item === 'object')

/** Some columns are steps, for example how a fault is made */
function StepsCell({ value, label, onChange }: { value: unknown; label: string; onChange: (value: unknown) => void }) {
  const [open, setOpen] = useState(false)
  const steps = isSteps(value) ? value : []
  return <>
    <button type="button" className="button quiet small" aria-label={steps.length ? `${steps.length} ${steps.length === 1 ? 'step' : 'steps'} of ${label}` : `Add steps to ${label}`} onClick={() => setOpen(true)}>{steps.length ? `${steps.length} ${steps.length === 1 ? 'step' : 'steps'}` : 'Add'}</button>
    {open && <Dialog title={label} onClose={() => setOpen(false)} wide>
      <StepList steps={steps} onChange={(next) => onChange(next.length ? next : undefined)} />
      <footer><button className="button main" onClick={() => setOpen(false)}>Done</button></footer>
    </Dialog>}
  </>
}

function AddList({ known, onAdd }: { known: string[]; onAdd: (name: string) => void }) {
  const [name, setName] = useState('')
  return <form className="add" onSubmit={(event) => { event.preventDefault(); if (name && !known.includes(name)) onAdd(name); setName('') }}>
    <input aria-label="Name of a new list" placeholder="New list" pattern="[A-Za-z_]\w*" value={name} onChange={(event) => setName(event.target.value)} /><button className="button"><Plus />Add list</button>
  </form>
}

function Skipped({ value, onChange }: { value: Record<string, string>; onChange: (value: Record<string, string>) => void }) {
  const [id, setId] = useState('')
  const [reason, setReason] = useState('')
  return <>
    <p className="soft">These tests are not run in this project. The report shows them with the reason.</p>
    {Object.keys(value).length > 0 && <Panel flush><div className="lines">{Object.entries(value).map(([test, why]) => <div key={test}><Badge state="skipped" /><span><code>{test}</code><small>{why}</small></span><button type="button" className="button small" onClick={() => onChange(Object.fromEntries(Object.entries(value).filter(([key]) => key !== test)))}>Switch on</button></div>)}</div></Panel>}
    <form className="add" onSubmit={(event) => { event.preventDefault(); onChange({ ...value, [id]: reason }); setId(''); setReason('') }}>
      <input aria-label="ID of the test" placeholder="ID of the test" required value={id} onChange={(event) => setId(event.target.value.toUpperCase())} />
      <input aria-label="Why" placeholder="Why" required minLength={5} value={reason} onChange={(event) => setReason(event.target.value)} /><button className="button">Switch off</button>
    </form>
  </>
}
