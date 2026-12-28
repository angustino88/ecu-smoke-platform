import { useId, useState } from 'react'
import type { Names, Step, StepInfo } from '../api'
import { useApp, useNames, useSteps } from '../data'
import { Dialog } from '../ui'
import { cell, close, fieldsOf, open, read, show, type Args, type FieldInfo } from './form'

const EMPTY: Names = { variables: [], messages: {}, rails: [], lines: [], hosts: [], buses: [], commands: [], profiles: [], blocks: {}, values: [], lists: [], components: [] }

interface Props { steps: Step[]; onChange: (steps: Step[]) => void; pipeline?: boolean }

export function StepList({ steps, onChange, pipeline }: Props) {
  const { project } = useApp()
  const infos = useSteps().data
  const names = useNames(project).data ?? EMPTY
  const [adding, setAdding] = useState(false)
  if (!infos) return null
  const replace = (index: number, ...items: Step[]) => onChange(steps.toSpliced(index, 1, ...items))
  const move = (index: number, by: number) => {
    const next = [...steps]
    next.splice(index + by, 0, ...next.splice(index, 1))
    onChange(next)
  }
  return <div className="steps">
    <ol>
      {steps.map((step, index) => (
        <li key={index}>
          <StepForm {...{ step, infos, names, pipeline }} onChange={(changed) => replace(index, changed)} tools={<>
            <button className="plain" disabled={!index} onClick={() => move(index, -1)} aria-label="Move up" title="Move up">↑</button>
            <button className="plain" disabled={index === steps.length - 1} onClick={() => move(index, 1)} aria-label="Move down" title="Move down">↓</button>
            <button className="plain" onClick={() => replace(index, step, structuredClone(step))} aria-label="Copy" title="Copy">⧉</button>
            <button className="plain" onClick={() => replace(index)} aria-label="Remove" title="Remove">✕</button>
          </>} />
        </li>
      ))}
    </ol>
    <button onClick={() => setAdding(true)}>Add step</button>
    {adding && <Choose {...{ infos, names, pipeline }} onClose={() => setAdding(false)} onChoose={(step) => { onChange([...steps, step]); setAdding(false) }} />}
  </div>
}

function StepForm({ step, infos, names, pipeline, onChange, tools }: {
  step: Step; infos: StepInfo[]; names: Names; pipeline?: boolean; onChange: (step: Step) => void; tools: React.ReactNode
}) {
  const [all, setAll] = useState(false)
  const { name, args } = open(step, infos)
  const fields = fieldsOf(name, args, infos, names.blocks)
  const known = name === 'use' ? names.blocks[String(args.block)] : infos.find((info) => info.name === name)
  const set = (key: string, value: unknown) => onChange(close(name, { ...args, [key]: value }, infos))
  const isShown = (f: FieldInfo) => all || f.required || (args[f.name] !== undefined && args[f.name] !== null) || fields.length < 3
  const hidden = fields.filter((f) => !isShown(f))
  return <div className="step">
    <div className="step-head">
      <code>{name === 'use' ? String(args.block) : name}</code>
      <span>{name === 'use' ? 'Block' : infos.find((info) => info.name === name)?.about}</span>
      <div className="tools">{tools}</div>
    </div>
    {!known && <p className="failure">There is no step or block with this name.</p>}
    <div className="step-fields">
      {fields.filter((f) => isShown(f) && f.kind !== 'steps').map((f) => (
        <StepField key={f.name} info={f} value={args[f.name]} suggestions={suggest(name, f.name, args, names)} onChange={(value) => set(f.name, value)} />
      ))}
      {hidden.length > 0 && <button className="plain more" onClick={() => setAll(true)} title={hidden.map((f) => f.name).join(', ')}>More fields</button>}
    </div>
    {fields.some((f) => f.kind === 'steps') && <StepList pipeline={pipeline} steps={(args.steps as Step[] | undefined) ?? []} onChange={(steps) => set('steps', steps)} />}
  </div>
}

/** null: variables of the ECU, which are searched on the server because there are thousands */
function suggest(step: string, field: string, args: Args, names: Names): string[] | null {
  const message = names.messages[String(args.message)]
  const placeholders = names.values.map((v) => `\${${v}}`)
  switch (field) {
    case 'variable': return null
    case 'message': return Object.keys(names.messages)
    case 'signal': return message ?? Object.values(names.messages).flat()
    case 'rail': case 'rails': return names.rails
    case 'line': return names.lines
    case 'bus': return names.buses
    case 'host': return names.hosts
    case 'profile': return names.profiles
    case 'only': return names.components
    case 'command': return step === 'cmd.run' ? names.commands : []
    default: return placeholders
  }
}

function StepField({ info, value, suggestions, onChange }: {
  info: FieldInfo; value: unknown; suggestions: string[] | null; onChange: (value: unknown) => void
}) {
  const id = useId()
  const { project } = useApp()
  const [draft, setDraft] = useState<string | null>(null)
  const searched = useNames(project, suggestions === null ? show(value) : '').data?.variables
  const list = suggestions ?? searched ?? []
  const label = <span>{info.name}{info.required && <em title="Needed"> *</em>}</span>
  if (info.kind === 'switch' && typeof value !== 'string') {
    const preset = info.example === 'true' ? 'yes' : info.example === 'false' ? 'no' : ''
    return <label className="field" title={info.about}>{label}
      <select value={value === undefined || value === null ? '' : String(value)} onChange={(event) => onChange(event.target.value === '' ? undefined : event.target.value === 'true')}>
        <option value="">{preset && `(${preset})`}</option><option value="true">yes</option><option value="false">no</option>
      </select>
    </label>
  }
  if (info.kind === 'choice' && !(typeof value === 'string' && value.includes('${'))) {
    return <label className="field" title={info.about}>{label}
      <select value={show(value)} onChange={(event) => onChange(event.target.value || undefined)}>
        <option value="">{info.example && `(${info.example})`}</option>
        {info.options.map((option) => <option key={option}>{option}</option>)}
      </select>
    </label>
  }
  // A list or YAML is only read when the person leaves the field, else commas disappear while typing.
  const late = info.kind === 'list' || info.kind === 'yaml'
  return <label className={`field ${info.kind === 'yaml' ? 'long' : ''}`} title={info.about}>{label}
    <input
      list={list.length ? id : undefined} placeholder={info.example} spellCheck={false} value={draft ?? show(value)}
      onChange={(event) => (late ? setDraft(event.target.value) : onChange(read(event.target.value, info)))}
      onBlur={() => { if (draft !== null) { onChange(info.kind === 'yaml' ? cell(draft) : read(draft, info)); setDraft(null) } }}
    />
    {list.length > 0 && <datalist id={id}>{list.slice(0, 200).map((item) => <option key={item} value={item} />)}</datalist>}
  </label>
}

const GROUPS: Record<string, string> = {
  power: 'Power supply', can: 'CAN bus', uds: 'Diagnostics (UDS)', t32: 'Debugger (TRACE32)', io: 'Digital and analog lines',
  cmd: 'Programs', remote: 'Programs', flash: 'Programs', use: 'Blocks of your team',
}

function Choose({ infos, names, pipeline, onChoose, onClose }: {
  infos: StepInfo[]; names: Names; pipeline?: boolean; onChoose: (step: Step) => void; onClose: () => void
}) {
  const [search, setSearch] = useState('')
  const { user } = useApp()
  const items = [
    ...infos
      .filter((info) => (pipeline || info.name !== 'suite.run') && (user.role === 'admin' || info.name !== 'remote.run'))
      .map((info) => ({ name: info.name, about: info.about, step: { [info.name]: null } as Step })),
    ...Object.keys(names.blocks).map((block) => ({ name: block, about: 'Block', step: { use: block } as Step, block: true })),
  ].filter((item) => `${item.name} ${item.about}`.toLowerCase().includes(search.toLowerCase()))
  const groups = Map.groupBy(items, (item) => ('block' in item ? GROUPS.use! : GROUPS[item.name.split('.')[0]!] ?? 'Order and people'))
  return <Dialog title="Add step" onClose={onClose} wide>
    <input autoFocus type="search" placeholder="Search" aria-label="Search" value={search} onChange={(event) => setSearch(event.target.value)}
      onKeyDown={(event) => { if (event.key === 'Enter' && items[0]) onChoose(items[0].step) }} />
    <div className="choices">
      {[...groups].map(([title, found]) => <section key={title}>
        <h3>{title}</h3>
        {found.map((item) => <button key={item.name} className="choice" onClick={() => onChoose(item.step)}><code>{item.name}</code><span>{item.about}</span></button>)}
      </section>)}
    </div>
  </Dialog>
}
