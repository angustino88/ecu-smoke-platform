import { Ban, Cable, Plus, Rows3, Trash2, Undo2 } from 'lucide-react'
import { useState } from 'react'
import type { BusRows, ProjectData, ProjectList, Row } from '../api'
import { useApp, useLayers, useNames } from '../data'
import { testPath, useQueryState } from '../router'
import { Choice, Dialog, Empty, Field, IconButton, Menu, Panel, SearchBox, Tag } from '../ui'
import { put } from './layers'
import { change, column, columnsOf, isBus, merged, paste, type Merged } from './table'
import { Fields, ValueField } from './ValueField'

type Lists = ProjectData['content']['lists']
type Rows = Lists[string] | undefined // undefined: the project says nothing, null: it takes the list away
const countOf = (list: ProjectList, own: Rows) => {
  if (own === null) return 0
  const rows = own === undefined ? list.below : own
  return isBus(rows) ? 'bus' : merged(list.below, own).filter((r) => !r.own?.leave_out).length
}

/** All lists on the left, the rows of one on the right */
export function DataLists({ data, own, canEdit, onChange }: { data: ProjectData; own: Lists; canEdit: boolean; onChange: (own: Lists) => void }) {
  const [query, setQuery] = useQueryState()
  const [name, setName] = useState('')
  const search = query.get('q') ?? ''
  const only = query.get('from') ?? ''
  const known = new Set(data.lists.map((l) => l.name))
  const all: ProjectList[] = [...data.lists, ...Object.keys(own).filter((key) => !known.has(key)).map((key) => ({ name: key, about: '', fields: [], rows: null, below: null, origin: '', origins: {}, tests: [] }))]
  const found = all.filter((l) => `${l.name} ${l.about} ${l.tests.join(' ')}`.toLowerCase().includes(search.toLowerCase()))
  const empty = (list: ProjectList) => countOf(list, own[list.name]) === 0
  const shown = found.filter((l) => only !== 'missing' || empty(l))
  const chosen = shown.find((l) => l.name === query.get('list')) ?? shown[0]
  return <div className="browse">
    <Panel className="tests" flush>
      <div className="bar">
        <SearchBox value={search} onChange={(q) => setQuery({ q })} placeholder="Search list or test" wait={0} />
        <Choice label="Lists" value={only} onChange={(next) => setQuery({ from: next })} options={[{ key: '', title: 'All', count: found.length }, { key: 'missing', title: 'Empty', count: found.filter(empty).length }]} />
      </div>
      <nav className="list" aria-label="Lists">
        {!shown.length && <p className="soft" style={{ padding: 12 }}>No list fits.</p>}
        {shown.map((list) => {
          const count = countOf(list, own[list.name])
          return <button key={list.name} type="button" className="test" aria-current={list.name === chosen?.name} onClick={() => setQuery({ list: list.name })}>
            <span><b>{list.name}</b><small className="clip">{list.about}</small></span>{count === 'bus' ? <Tag>Bus</Tag> : count ? <Tag>{count}</Tag> : <Tag tone={list.tests.length ? 'warn' : 'none'}>Empty</Tag>}
          </button>
        })}
      </nav>
      {canEdit && <form className="add bar last" onSubmit={(event) => { event.preventDefault(); if (name && !known.has(name) && !(name in own)) { onChange({ ...own, [name]: [{ name: '' }] }); setQuery({ list: name, q: null, from: null }) } setName('') }}>
        <input aria-label="Name of a new list" placeholder="New list" pattern="[A-Za-z_]\w*" value={name} onChange={(event) => setName(event.target.value)} /><button className="button"><Plus />Add</button>
      </form>}
    </Panel>
    {chosen && <OneList key={chosen.name} list={chosen} own={own[chosen.name]} canEdit={canEdit} onChange={(next) => onChange(put<Rows>(own, chosen.name, Array.isArray(next) && !next.length ? undefined : next) as Lists)} />}
  </div>
}

function OneList({ list, own, canEdit, onChange }: { list: ProjectList; own: Rows; canEdit: boolean; onChange: (own: Rows) => void }) {
  const { project } = useApp()
  const { nameOf } = useLayers()
  const source = own === undefined ? list.below : own
  // Only messages can come from a bus.
  const fromBus = list.fields.some((f) => f.type === 'message') || isBus(list.below)
  const actions = canEdit && own !== undefined && list.below !== null && <button type="button" className="button small" onClick={() => onChange(undefined)}><Undo2 />Without the changes of this project</button>
  return <div className="stack">
    <Panel title={<code>{list.name}</code>} about={list.about || undefined} flush actions={actions}>
      {own === null ? <Empty title="This project does not use the rows">They are taken away in its data.</Empty> : isBus(source) ? <Bus rows={source} mine={own !== undefined} canEdit={canEdit} onChange={onChange} /> : <Table list={list} own={own} canEdit={canEdit} onChange={onChange} />}
      {canEdit && fromBus && !(Array.isArray(own) && own.length) && <p className="foot soft">{isBus(source)
        ? <button type="button" className="button small" onClick={() => onChange([{ name: '' }])}><Rows3 />Write the rows here</button>
        : <button type="button" className="button small" onClick={() => onChange({ from_bus: '', direction: 'sent' })}><Cable />Take the rows from a bus database</button>}</p>}
    </Panel>
    <Panel title="About this list"><div className="stack">
      <p className="users">{list.tests.length ? <>Each of these tests runs once for each row: {list.tests.map((test) => <a key={test} href={testPath(project, test)}><code>{test}</code></a>)}</> : 'No test uses this list.'}</p>
      {list.origin && <p className="soft">First given by: {nameOf(list.origin)}</p>}
      {list.fields.length > 0 && <Fields of={list.fields} />}
    </div></Panel>
  </div>
}

function Table({ list, own, canEdit, onChange }: { list: ProjectList; own?: Row[] | BusRows; canEdit: boolean; onChange: (own: Row[]) => void }) {
  const { nameOf } = useLayers()
  const [extra, setExtra] = useState<string[]>([])
  const [adding, setAdding] = useState('')
  const [leaving, setLeaving] = useState<Merged | null>(null)
  const mine = Array.isArray(own) ? own : []
  const rows = merged(list.below, mine)
  const columns = [...columnsOf(list.fields, rows), ...extra.map((name) => column(name))].filter((c, index, all) => all.findIndex((x) => x.name === c.name) === index)
  // The layer that has given a row, without this project
  const giver = (row: Merged) => nameOf(list.origins[row.name]?.find((o) => o !== 'project' && o !== 'web') ?? list.origin)
  return <>
    {rows.length === 0 ? <Empty title="No rows yet">{list.tests.length ? 'The tests with this list are not set up, so they do not run.' : 'Add a row, or paste cells from Excel into it.'}</Empty> : <div className="scroll"><table className="cells" aria-label={list.name}>
      <thead><tr>{columns.map((c) => <th key={c.name} scope="col">{c.name}{c.unit && ` (${c.unit})`}{c.needed && <em title="Needed"> *</em>}</th>)}<th><span hidden>From</span></th><th><span hidden>Actions</span></th></tr></thead>
      <tbody>{rows.map((row, index) => {
        const off = row.own?.leave_out
        return <tr key={row.below ? `b${row.name}` : `o${row.index}`} className={off ? 'off' : ''}>
          {columns.map((c, at) => <td key={c.name}>{c.name === 'name' && row.below ? <b className="fixed">{row.name || `Row ${index + 1}`}</b> : off ? null : <fieldset disabled={!canEdit}><ValueField
            info={c} label={`${row.name || `Row ${index + 1}`}: ${c.name}`} value={row.own?.[c.name]} missing={c.needed && row.below?.[c.name] === undefined}
            below={row.below && row.below[c.name] !== undefined ? { value: row.below[c.name], from: '' } : c.default !== null ? { value: c.default, from: 'default' } : null} from={row.below?.[c.name] !== undefined ? giver(row) : 'Default'}
            onChange={(value) => onChange(change(mine, row, c.name, value))}
            onPaste={(text) => {
              if (!/[\t\n]/.test(text.trim())) return false
              onChange(paste(list.below, mine, columns, text, index, at))
              return true
            }} /></fieldset>}</td>)}
          <td >{off ? <><Tag>Left out</Tag><small>{String(off)}</small></> : row.below ? <><Tag>{giver(row)}</Tag>{row.own && <small>with changes</small>}</> : <Tag tone="busy">This project</Tag>}</td>
          <td>{canEdit && <span className="tools">{row.below
            ? row.own ? <IconButton name={`Use ${row.name} as it was`} onClick={() => onChange(mine.toSpliced(row.index, 1))}><Undo2 /></IconButton>
              : <IconButton name={`Leave out ${row.name}`} disabled={!row.name} onClick={() => setLeaving(row)}><Ban /></IconButton>
            : <IconButton name={`Remove ${row.name || `row ${index + 1}`}`} onClick={() => onChange(mine.toSpliced(row.index, 1))}><Trash2 /></IconButton>}</span>}</td>
        </tr>
      })}</tbody>
    </table></div>}
    {canEdit && <form className="add foot" onSubmit={(event) => { event.preventDefault(); if (adding) setExtra([...extra, adding]); setAdding('') }}>
      <button type="button" className="button small" onClick={() => onChange([...mine, { name: '' }])}><Plus />Add row</button>
      {/* The tests say which columns there are. Only a list that no layer knows can have others. */}
      {!list.fields.length && <><input aria-label={`New column of ${list.name}`} placeholder="New column" pattern="[A-Za-z_]\w*" value={adding} onChange={(event) => setAdding(event.target.value)} /><button className="button small">Add column</button></>}
    </form>}
    {leaving && <LeaveOut row={leaving.name} from={giver(leaving)} onClose={() => setLeaving(null)} onDone={(reason) => { onChange(change(mine, leaving, 'leave_out', reason)); setLeaving(null) }} />}
  </>
}

function LeaveOut({ row, from, onDone, onClose }: { row: string; from: string; onDone: (reason: string) => void; onClose: () => void }) {
  const [reason, setReason] = useState('')
  return <Dialog title={`Leave out ${row}`} about={`The row comes from ${from}. The report shows nothing of it for this project.`} onClose={onClose}>
    <form onSubmit={(event) => { event.preventDefault(); onDone(reason.trim()) }}>
      <Field label="Why does it not fit this project?"><input autoFocus required minLength={5} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
      <footer><button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main">Leave out</button></footer>
    </form>
  </Dialog>
}

/** The bus database gives one row for each message. */
function Bus({ rows, mine, canEdit, onChange }: { rows: BusRows; mine: boolean; canEdit: boolean; onChange: (rows: BusRows) => void }) {
  const { project } = useApp()
  const names = useNames(project).data
  const set = (next: Partial<BusRows>) => onChange({ ...rows, ...next })
  const out = rows.leave_out ?? []
  const messages = Object.keys(names?.messages ?? {}).filter((m) => !out.includes(m))
  return <fieldset disabled={!canEdit} className="stack" style={{ padding: 16 }}>
    <p className="soft">One row for each message in the database of the bus. A new message in the database is tested without any work here. {!mine && 'These rows come from a layer below.'}</p>
    <div className="grid">
      <Field label="Bus"><select value={rows.from_bus} onChange={(event) => set({ from_bus: event.target.value })}>{!names?.buses.includes(rows.from_bus) && <option value={rows.from_bus}>{rows.from_bus || 'Choose a bus'}</option>}{names?.buses.map((bus) => <option key={bus}>{bus}</option>)}</select></Field>
      <Field label="Messages"><select value={rows.direction} onChange={(event) => set({ direction: event.target.value as BusRows['direction'] })}><option value="sent">The ECU sends them</option><option value="received">The ECU receives them</option></select></Field>
      <Field label="Protection"><select value={rows.protected ? 'yes' : 'no'} onChange={(event) => set({ protected: event.target.value === 'yes' })}><option value="no">All messages</option><option value="yes">Only with counter and checksum</option></select></Field>
    </div>
    <div className="row">
      <span>Left out:</span>{out.length ? out.map((message) => <Tag key={message}>{message}{canEdit && <button type="button" className="in-tag" aria-label={`Test ${message} again`} onClick={() => set({ leave_out: out.filter((m) => m !== message) })}>×</button>}</Tag>) : <span className="soft">no message</span>}
      {canEdit && messages.length > 0 && <Menu align="start" trigger={<button type="button" className="button small">Leave out a message</button>} items={messages.map((message) => ({ name: message, onSelect: () => set({ leave_out: [...out, message] }) }))} />}
    </div>
  </fieldset>
}
