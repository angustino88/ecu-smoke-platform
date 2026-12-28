import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { call, e, get, type ProjectData, type Step, type TestRow } from '../api'
import { useApp, useCanEdit, useReload } from '../data'
import { link, saved, useUnsaved } from '../router'
import { cell, hexed, inline, show } from '../steps/form'
import { StepList } from '../steps/StepList'
import { YamlBox } from '../steps/YamlBox'
import { Badge, Dialog, Failure, Page, Time, useAction } from '../ui'
import { columnsOf, paste, type Row } from './table'
import { Versions } from './Versions'

type Content = ProjectData['content']

export function DataPage() {
  const { project } = useApp()
  const { data, error } = useQuery({ queryKey: ['data', project], queryFn: () => get<ProjectData>(`/projects/${e(project)}/data`), refetchOnWindowFocus: false })
  return data ? <Editor key={`${project}/${data.version}`} data={data} /> : <Failure error={error} />
}

function Editor({ data }: { data: ProjectData }) {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const [content, setContent] = useState<Content>(() => hexed(data.content))
  const [changed, setChanged] = useState(false)
  const [asText, setAsText] = useState(false)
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
    await reload('data', 'tests', 'test', 'names')
  })
  const missing = data.needed.filter((n) => [n.name, n.name.split('.')[0]!].every((name) => content.values[name] === undefined && content.lists[name] === undefined))
  return <Page title="Project data" actions={canEdit && <>
    {data.version && <button onClick={() => setVersions(true)}>Versions</button>}
    {data.version && <button disabled={busy} onClick={() => { if (confirm('Use the data of the project file in Git again? The versions from this page stay.')) void act(async () => { await call('DELETE', `/projects/${e(project)}/data`); saved(); await reload('data', 'tests', 'test', 'names') }) }}>Use the project file</button>}
    <button className="main" disabled={busy || !changed} onClick={() => void save()}>Save</button>
  </>}>
    <Failure error={error} />
    <p className="hint">{data.version
      ? <>Version {data.version}, {data.changed_by}, <Time at={data.changed_at} />. This page counts, and not the values in the project file.</>
      : 'From the project file in Git. After the first save, this page counts and not the file.'} Tests without their data are not run and are shown as not set up.</p>
    {problems?.map((r) => <p key={r.key} className="failure"><a href={link('tests', r.id)}>{r.key}</a>: {r.reason}</p>)}
    <div className="tabs" role="tablist"><button role="tab" aria-selected={!asText} onClick={() => setAsText(false)}>Form</button><button role="tab" aria-selected={asText} onClick={() => setAsText(true)}>YAML</button></div>
    {asText ? <YamlBox label="Data as YAML" value={content} rows={32} onChange={(value) => set(value)} /> : <fieldset disabled={!canEdit}>
      <h2>Values</h2>
      <Values data={data} values={content.values} missing={missing.map((m) => m.name)} onChange={(values) => set({ values })} />
      <h2>Lists</h2>
      <p className="hint">You can copy cells from Excel and paste them into a table.</p>
      {Object.entries(content.lists).map(([name, rows]) => (
        <section key={name} className="list"><h3>{name}</h3>
          {Array.isArray(rows) ? <ListTable name={name} rows={rows as Row[]} onChange={(next) => set({ lists: { ...content.lists, [name]: next } })} /> : <p className="hint">Comes from the bus database: <code>{inline(rows)}</code></p>}
        </section>
      ))}
      <AddList known={Object.keys(content.lists)} onAdd={(name) => set({ lists: { ...content.lists, [name]: [{ name: '' }] } })} />
      <h2>Tests that are switched off</h2>
      <Skipped value={content.skip} onChange={(skip) => set({ skip })} />
    </fieldset>}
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
  const [name, setName] = useState('')
  const names = [...new Set([...missing, ...Object.keys(values)])]
  const set = (key: string, value: unknown) => {
    const next = { ...values, [key]: value }
    if (value === undefined) delete next[key]
    onChange(next)
  }
  return <>
    <table className="values">
      <thead><tr><th>Name</th><th>Value</th><th>What it is</th><th>Used by</th></tr></thead>
      <tbody>{names.map((key) => {
        const needed = data.needed.find((n) => n.name === key)
        return <tr key={key}>
          <td><code>{key}</code></td>
          <td><Cell name={key} label={key} value={values[key]} missing={missing.includes(key)} onChange={(value) => set(key, value)} /></td>
          <td className="wide">{needed?.about}</td>
          <td><small>{needed?.tests.slice(0, 3).map((t) => <a key={t} href={link('tests', t)}>{t} </a>)}{(needed?.tests.length ?? 0) > 3 && `and ${needed!.tests.length - 3} more`}</small></td>
        </tr>
      })}</tbody>
    </table>
    <form className="add" onSubmit={(event) => { event.preventDefault(); if (name && !(name in values)) set(name, ''); setName('') }}>
      <input aria-label="Name of a new value" placeholder="New name" pattern="[A-Za-z_]\w*" value={name} onChange={(event) => setName(event.target.value)} /><button>Add value</button>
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
    <div className="scroll"><table className="cells">
      <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}<th /></tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index}>
        {columns.map((c, at) => <td key={c}>{withSteps.has(c) ? <StepsCell label={`${show(row.name) || `Row ${index + 1}`}: ${c}`} value={row[c]} onChange={(value) => set(index, c, value)} /> : <Cell name={c} label={`${name}, row ${index + 1}, ${c}`} value={row[c]} onChange={(value) => set(index, c, value)} onPaste={(text) => {
          if (!/[\t\n]/.test(text.trim())) return false
          onChange(paste(rows, columns, text, index, at))
          return true
        }} />}</td>)}
        <td><button className="plain" aria-label={`Remove row ${index + 1}`} onClick={() => onChange(rows.toSpliced(index, 1))}>✕</button></td>
      </tr>)}</tbody>
    </table></div>
    <form className="add" onSubmit={(event) => { event.preventDefault(); if (column) setExtra([...extra, column]); setColumn('') }}>
      <button type="button" onClick={() => onChange([...rows, {}])}>Add row</button>
      <input aria-label={`New column of ${name}`} placeholder="New column" pattern="[A-Za-z_]\w*" value={column} onChange={(event) => setColumn(event.target.value)} /><button>Add column</button>
    </form>
  </>
}

const isSteps = (value: unknown): value is Step[] => Array.isArray(value) && value.some((item) => item !== null && typeof item === 'object')

/** Some columns are steps, for example how a fault is made */
function StepsCell({ value, label, onChange }: { value: unknown; label: string; onChange: (value: unknown) => void }) {
  const [open, setOpen] = useState(false)
  const steps = isSteps(value) ? value : []
  return <>
    <button type="button" className="plain" aria-label={`Steps of ${label}`} onClick={() => setOpen(true)}>{steps.length ? `${steps.length} ${steps.length === 1 ? 'step' : 'steps'}` : 'Add'}</button>
    {open && <Dialog title={label} onClose={() => setOpen(false)} wide>
      <StepList steps={steps} onChange={(next) => onChange(next.length ? next : undefined)} />
      <footer><button className="main" onClick={() => setOpen(false)}>Done</button></footer>
    </Dialog>}
  </>
}

function AddList({ known, onAdd }: { known: string[]; onAdd: (name: string) => void }) {
  const [name, setName] = useState('')
  return <form className="add" onSubmit={(event) => { event.preventDefault(); if (name && !known.includes(name)) onAdd(name); setName('') }}>
    <input aria-label="Name of a new list" placeholder="New list" pattern="[A-Za-z_]\w*" value={name} onChange={(event) => setName(event.target.value)} /><button>Add list</button>
  </form>
}

function Skipped({ value, onChange }: { value: Record<string, string>; onChange: (value: Record<string, string>) => void }) {
  const [id, setId] = useState('')
  const [reason, setReason] = useState('')
  return <>
    {Object.entries(value).map(([test, why]) => <p key={test}><Badge state="skipped">{test}</Badge> {why} <button className="plain" onClick={() => onChange(Object.fromEntries(Object.entries(value).filter(([key]) => key !== test)))}>Switch on</button></p>)}
    <form className="add" onSubmit={(event) => { event.preventDefault(); onChange({ ...value, [id]: reason }); setId(''); setReason('') }}>
      <input aria-label="ID of the test" placeholder="ID of the test" required value={id} onChange={(event) => setId(event.target.value.toUpperCase())} />
      <input aria-label="Why" placeholder="Why" required minLength={5} value={reason} onChange={(event) => setReason(event.target.value)} /><button>Switch off</button>
    </form>
  </>
}
