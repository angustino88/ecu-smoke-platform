import { Plus, Undo2, X } from 'lucide-react'
import { useId, useState } from 'react'
import type { ProjectData, ProjectValue, Row } from '../api'
import { useApp, useLayers } from '../data'
import { testPath, useQueryState } from '../router'
import { Choice, Empty, IconButton, Panel, SearchBox, Tag } from '../ui'
import { column } from './table'
import { below, isOwn, limitsOf, put, written } from './layers'
import { Fields, ValueField } from './ValueField'

/** Where the value comes from that counts now, also before it is saved */
const originOf = (value: ProjectValue, own: Row) =>
  own[value.name] !== undefined && own[value.name] !== null ? 'project' : below(value)?.from ?? (value.tests.length ? 'missing' : '')

export function DataValues({ data, own, canEdit, onChange }: { data: ProjectData; own: Row; canEdit: boolean; onChange: (own: Row) => void }) {
  const { nameOf } = useLayers()
  const [query, setQuery] = useQueryState()
  const [name, setName] = useState('')
  const [search, from] = [query.get('q') ?? '', query.get('from') ?? '']
  const known = new Set(data.values.map((v) => v.name))
  const all: ProjectValue[] = [...data.values, ...Object.keys(own).filter((key) => !known.has(key)).map((key) => ({ ...column(key), value: null, origin: '', said: [], tests: [], only: [] }))]
  const words = search.toLowerCase()
  const found = all.filter((v) => `${v.name} ${v.about} ${v.tests.join(' ')}`.toLowerCase().includes(words))
  const shown = found.filter((v) => !from || originOf(v, own) === from)
  const count = (origin: string) => found.filter((v) => originOf(v, own) === origin).length
  const order = ['missing', 'project', ...data.layers.map((l) => l.key).filter((key) => key !== 'project').toReversed(), 'default']
  return <div className="stack">
    <div className="filters">
      <SearchBox value={search} onChange={(q) => setQuery({ q })} placeholder="Search value or test" wait={0} />
      <Choice label="From" value={from} onChange={(next) => setQuery({ from: next })} options={[
        { key: '', title: 'All', count: found.length }, ...order.filter((key) => key === from || count(key)).map((key) => ({ key, title: key === 'missing' ? 'Missing' : nameOf(key), count: count(key) })),
      ]} />
    </div>
    <Panel flush>{!shown.length ? <Empty title="No value fits">Take a filter away to see more.</Empty> : <div className="scroll"><table className="values" aria-label="Values">
      <thead><tr><th>Name</th><th>Value</th><th>From</th><th>Used by</th></tr></thead>
      <tbody>{shown.map((value) => <ValueRow key={value.name} value={value} own={own[value.name]} canEdit={canEdit} onChange={(next) => onChange(put(own, value.name, next))} />)}</tbody>
    </table></div>}</Panel>
    {canEdit && <form className="add" onSubmit={(event) => { event.preventDefault(); if (name && !known.has(name) && !(name in own)) onChange({ ...own, [name]: '' }); setName('') }}>
      <input aria-label="Name of a new value" placeholder="New name" pattern="[A-Za-z_]\w*" value={name} onChange={(event) => setName(event.target.value)} /><button className="button"><Plus />Add value</button>
    </form>}
  </div>
}

function ValueRow({ value, own, canEdit, onChange }: { value: ProjectValue; own: unknown; canEdit: boolean; onChange: (own: unknown) => void }) {
  const { project } = useApp()
  const { nameOf } = useLayers()
  const id = useId()
  const [all, setAll] = useState(false)
  const lower = below(value)
  const origin = originOf(value, { [value.name]: own })
  const limits = limitsOf(value)
  const others = value.only.filter((o) => written(o.value, value.type) !== written(value.value, value.type))
  return <tr>
    <td className="wide"><code>{value.name}</code><small id={id}>{[value.about, limits].filter(Boolean).join('. ')}</small></td>
    <td>
      <fieldset disabled={!canEdit} className="value">
        <ValueField info={value} value={own} below={lower} from={lower ? nameOf(lower.from) : ''} label={value.name} missing={origin === 'missing'} about={id} onChange={onChange} />
        {value.unit && <span className="soft">{value.unit}</span>}
        {own !== undefined && canEdit && (lower
          ? <IconButton name={`Use ${written(lower.value, value.type)} (${nameOf(lower.from)}) again`} onClick={() => onChange(undefined)}><Undo2 /></IconButton>
          : <IconButton name={`Remove ${value.name}`} onClick={() => onChange(undefined)}><X /></IconButton>)}
      </fieldset>
      {others.map((o) => <small key={o.test}><a href={testPath(project, o.test)}>{o.test}</a> uses {written(o.value, value.type)} ({nameOf(o.from)})</small>)}
      {value.fields.length > 0 && <details><summary>Fields</summary><Fields of={value.fields} /></details>}
    </td>
    <td>{origin === 'missing' ? <Tag tone="warn">Missing</Tag> : origin && <Tag tone={isOwn(origin) ? 'busy' : 'none'}>{nameOf(origin)}</Tag>}
      {isOwn(origin) && lower && <small>in place of {written(lower.value, value.type)} ({nameOf(lower.from)})</small>}</td>
    <td className="users">{!value.tests.length ? <span className="soft">No test</span> : <>
      {value.tests.slice(0, all ? undefined : 3).map((test) => <a key={test} href={testPath(project, test)}><code>{test}</code></a>)}
      {value.tests.length > 3 && !all && <button type="button" className="button quiet small" aria-label={`and ${value.tests.length - 3} more tests that use ${value.name}`} onClick={() => setAll(true)}>and {value.tests.length - 3} more</button>}
    </>}</td>
  </tr>
}
