import {
  ArrowDown, ArrowUp, Bug, Cable, Copy, FileCode2, GitFork, GripVertical, MessageCircleQuestion, Plus, Puzzle, Stethoscope, Terminal, Trash2, Zap, type LucideIcon,
} from 'lucide-react'
import { useId, useRef, useState } from 'react'
import type { Names, Step, StepInfo } from '../api'
import { useApp, useNames, useSteps } from '../data'
import { Dialog, IconButton, SearchBox } from '../ui'
import { cell, close, fieldsOf, open, read, show, type Args, type FieldInfo } from './form'

const EMPTY: Names = { variables: [], messages: {}, rails: [], lines: [], hosts: [], buses: [], commands: [], profiles: [], blocks: {}, values: [], lists: [], components: [] }

interface Props { steps: Step[]; onChange: (steps: Step[]) => void; pipeline?: boolean }

export function StepList({ steps, onChange, pipeline }: Props) {
  const { project } = useApp()
  const infos = useSteps().data
  const names = useNames(project).data ?? EMPTY
  const [adding, setAdding] = useState(false)
  const dragged = useRef<number | null>(null)
  const [over, setOver] = useState<number | null>(null)
  if (!infos) return null
  const replace = (index: number, ...items: Step[]) => onChange(steps.toSpliced(index, 1, ...items))
  const move = (from: number, to: number) => {
    const next = [...steps]
    next.splice(to, 0, ...next.splice(from, 1))
    onChange(next)
  }
  const drop = (event: React.DragEvent, index: number) => {
    if (dragged.current === null) return // from another list
    event.preventDefault()
    event.stopPropagation()
    if (dragged.current !== index) move(dragged.current, index)
    dragged.current = null
    setOver(null)
  }
  return <div className="steps">
    <ol>
      {steps.map((step, index) => (
        <li key={index} onDragOver={(event) => { if (dragged.current !== null) { event.preventDefault(); setOver(index) } }} onDrop={(event) => drop(event, index)}>
          <StepForm {...{ step, infos, names, pipeline }} over={over === index} onChange={(changed) => replace(index, changed)}
            grip={<span className="grip" draggable title="Drag to another place" onDragStart={(event) => { event.stopPropagation(); dragged.current = index; event.dataTransfer.effectAllowed = 'move' }} onDragEnd={() => { dragged.current = null; setOver(null) }}><GripVertical /></span>}
            tools={<>
              <IconButton name="Move up" disabled={!index} onClick={() => move(index, index - 1)}><ArrowUp /></IconButton>
              <IconButton name="Move down" disabled={index === steps.length - 1} onClick={() => move(index, index + 1)}><ArrowDown /></IconButton>
              <IconButton name="Copy" onClick={() => replace(index, step, structuredClone(step))}><Copy /></IconButton>
              <IconButton name="Remove" onClick={() => replace(index)}><Trash2 /></IconButton>
            </>} />
        </li>
      ))}
    </ol>
    <button type="button" className="button small" onClick={() => setAdding(true)}><Plus />Add step</button>
    {adding && <Choose {...{ infos, names, pipeline }} onClose={() => setAdding(false)} onChoose={(step) => { onChange([...steps, step]); setAdding(false) }} />}
  </div>
}

function StepForm({ step, infos, names, pipeline, onChange, tools, grip, over }: {
  step: Step; infos: StepInfo[]; names: Names; pipeline?: boolean; onChange: (step: Step) => void; tools: React.ReactNode; grip: React.ReactNode; over: boolean
}) {
  const [all, setAll] = useState(false)
  const { name, args } = open(step, infos)
  const fields = fieldsOf(name, args, infos, names.blocks)
  const known = name === 'use' ? names.blocks[String(args.block)] : infos.find((info) => info.name === name)
  const set = (key: string, value: unknown) => onChange(close(name, { ...args, [key]: value }, infos))
  const isShown = (f: FieldInfo) => all || f.required || (args[f.name] !== undefined && args[f.name] !== null) || fields.length < 3
  const hidden = fields.filter((f) => !isShown(f))
  const { icon: Shape } = groupOf(name)
  return <div className={`step ${over ? 'over' : ''}`}>
    <div className="step-head">
      {grip}<span className="kind"><Shape aria-hidden /></span>
      <code>{name === 'use' ? String(args.block) : name}</code>
      <span className="about">{name === 'use' ? 'Block' : infos.find((info) => info.name === name)?.about}</span>
      <div className="tools">{tools}</div>
    </div>
    {!known && <p className="note bad" style={{ margin: '0 12px 12px 34px' }}>There is no step or block with this name.</p>}
    {fields.some((f) => f.kind !== 'steps') && <div className="step-fields">
      {fields.filter((f) => isShown(f) && f.kind !== 'steps').map((f) => (
        <StepField key={f.name} info={f} value={args[f.name]} suggestions={suggest(name, f.name, args, names)} onChange={(value) => set(f.name, value)} />
      ))}
      {hidden.length > 0 && <button type="button" className="button quiet small" onClick={() => setAll(true)} title={hidden.map((f) => f.name).join(', ')}>More fields</button>}
    </div>}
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
      <select aria-label={info.name} value={value === undefined || value === null ? '' : String(value)} onChange={(event) => onChange(event.target.value === '' ? undefined : event.target.value === 'true')}>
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

interface Group { title: string; icon: LucideIcon }
const PROGRAMS: Group = { title: 'Programs and flashing', icon: Terminal }
const GROUPS: Record<string, Group> = {
  power: { title: 'Power supply', icon: Zap }, can: { title: 'CAN bus', icon: Cable }, uds: { title: 'Diagnostics (UDS)', icon: Stethoscope },
  t32: { title: 'Debugger (TRACE32)', icon: Bug }, io: { title: 'Digital and analog lines', icon: FileCode2 },
  cmd: PROGRAMS, remote: PROGRAMS, flash: PROGRAMS, use: { title: 'Blocks of your team', icon: Puzzle }, user: { title: 'People', icon: MessageCircleQuestion },
}
const OTHER: Group = { title: 'Order', icon: GitFork }
const groupOf = (step: string) => GROUPS[step.split('.')[0]!] ?? OTHER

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
  ].filter((item) => `${item.name} ${item.about}`.toLowerCase().includes(search.trim().toLowerCase()))
  // Enter takes the step with this name before a step whose description only mentions it.
  const best = search.trim() ? items.find((item) => item.name.startsWith(search.trim().toLowerCase())) ?? items[0] : undefined
  const groups = Map.groupBy(items, (item) => ('block' in item ? GROUPS.use! : groupOf(item.name)))
  return <Dialog title="Add step" onClose={onClose} wide>
    <div onKeyDown={(event) => { if (event.key === 'Enter' && best && (event.target as Element).tagName === 'INPUT') onChoose(best.step) }}><SearchBox value={search} onChange={setSearch} placeholder="Search steps" wait={0} /></div>
    <div className="choices">
      {[...groups].map(([{ title, icon: Shape }, found]) => <section key={title}>
        <h3><Shape aria-hidden />{title}</h3>
        {found.map((item) => <button key={item.name} type="button" className={item === best ? 'best' : ''} onClick={() => onChoose(item.step)}><code>{item.name}</code><span>{item.about}</span></button>)}
      </section>)}
    </div>
  </Dialog>
}
