import { useId, useState } from 'react'
import type { Column, Names, Parameter, Step } from '../api'
import { useApp, useNames } from '../data'
import { StepList } from '../steps/StepList'
import { Dialog } from '../ui'
import { EXAMPLE, problemOf, typed, written, type Below } from './layers'

interface Props {
  info: Parameter; value: unknown; label: string; onChange: (value: unknown) => void
  below: Below | null; from: string // the value of a layer below, and the name of this layer
  missing?: boolean; onPaste?: (text: string) => boolean; about?: string // id of a text that explains the field
}

/** One value of a project, for each type. An empty field takes the value of the layer below, which it shows in gray. */
export function ValueField(props: Props) {
  const { info, value, label, onChange, below, from } = props
  const mine = value !== undefined && value !== null
  const inherited = below ? `${written(below.value, info.type)} (${from})` : 'Not set'
  if (info.type === 'steps' || isSteps(value) || isSteps(below?.value)) return <StepsField label={label} value={value} below={below?.value} onChange={onChange} />
  const free = typeof value === 'string' && value.includes('${')
  if (info.type === 'flag' && !free) {
    return <select aria-label={label} className={mine ? 'mine' : ''} value={mine ? String(value) : ''} onChange={(event) => onChange(event.target.value === '' ? undefined : event.target.value === 'true')}>
      <option value="">{inherited}</option><option value="true">Yes</option><option value="false">No</option>
    </select>
  }
  if (info.choices.length && !free) {
    return <select aria-label={label} className={mine ? 'mine' : ''} value={mine ? info.choices.indexOf(value) : ''} onChange={(event) => onChange(event.target.value === '' ? undefined : info.choices[Number(event.target.value)])}>
      <option value="">{inherited}</option>{info.choices.map((choice, index) => <option key={index} value={index}>{written(choice, info.type)}</option>)}
    </select>
  }
  return <TextField {...props} />
}

/** Keeps what the person types, and reads it when they leave the field */
function TextField({ info, value, label, onChange, below, missing, onPaste, about }: Props) {
  const [draft, setDraft] = useState<string | null>(null)
  const [active, setActive] = useState(false) // only then the names are in the page, because there can be thousands
  const id = useId()
  const text = written(value, info.type)
  const known = value !== undefined && value !== null
  const problem = problemOf(value, info)
  const placeholder = below ? written(below.value, info.type) : value === null ? 'Taken away' : EXAMPLE[info.type] ? `for example ${EXAMPLE[info.type]}` : info.unit && `in ${info.unit}`
  return <>
    <input
      aria-label={label} aria-describedby={[problem && `${id}-problem`, about].filter(Boolean).join(' ') || undefined} aria-invalid={problem ? true : undefined}
      className={missing && !known ? 'missing' : known ? 'mine' : ''} title={text.length > 24 ? text : undefined} spellCheck={false}
      list={NAMES[info.type] ? `${id}-names` : undefined} placeholder={placeholder} value={draft ?? text}
      onFocus={() => setActive(true)} onChange={(event) => setDraft(event.target.value)}
      onBlur={() => { setActive(false); if (draft !== null) { onChange(typed(draft, info)); setDraft(null) } }}
      onPaste={(event) => { if (onPaste?.(event.clipboardData.getData('text/plain'))) event.preventDefault() }}
    />
    {active && NAMES[info.type] && <Known id={`${id}-names`} type={info.type} text={draft ?? text} />}
    {problem && <small id={`${id}-problem`} className="problem">{problem}</small>}
  </>
}

/** Names that the project knows. Variables are searched on the server, because there are thousands. */
function Known({ id, type, text }: { id: string; type: string; text: string }) {
  const { project } = useApp()
  const names = useNames(project, type === 'variable' ? text : '').data
  const found = names ? NAMES[type]?.(names) : null
  return <datalist id={id}>{found?.slice(0, 200).map((name) => <option key={name} value={name} />)}</datalist>
}
const NAMES: Record<string, (names: Names) => string[]> = {
  variable: (names) => names.variables, message: (names) => Object.keys(names.messages), rail: (names) => names.rails, line: (names) => names.lines,
  signal: (names) => [...new Set(Object.values(names.messages).flat())],
}

const isSteps = (value: unknown): value is Step[] => Array.isArray(value) && value.some((item) => item !== null && typeof item === 'object')

/** Some values are steps, for example how a fault is made */
function StepsField({ value, below, label, onChange }: { value: unknown; below: unknown; label: string; onChange: (value: unknown) => void }) {
  const [open, setOpen] = useState(false)
  const steps = isSteps(value) ? value : isSteps(below) ? below : []
  const many = `${steps.length} ${steps.length === 1 ? 'step' : 'steps'}`
  return <>
    <button type="button" className={`button quiet small ${isSteps(value) ? 'mine' : ''}`} aria-label={steps.length ? `${many} of ${label}` : `Add steps to ${label}`} onClick={() => setOpen(true)}>{steps.length ? many : 'Add'}</button>
    {open && <Dialog title={label} onClose={() => setOpen(false)} wide>
      <StepList steps={steps} onChange={(next) => onChange(next.length ? next : undefined)} />
      <footer><button type="button" className="button main" onClick={() => setOpen(false)}>Done</button></footer>
    </Dialog>}
  </>
}

/** What the columns or the fields mean, for people who fill them in for the first time */
export const Fields = ({ of }: { of: Column[] }) => <dl className="fields">{of.map((f) => <div key={f.name}>
  <dt><code>{f.name}</code></dt>
  <dd>{[f.about || TYPE[f.type], f.unit && `in ${f.unit}`, f.needed && 'needed', f.default !== null && `else ${written(f.default, f.type)}`].filter(Boolean).join(', ') || 'Any value'}
    {f.fields.length > 0 && <Fields of={f.fields} />}</dd>
</div>)}</dl>
const TYPE: Record<string, string> = {
  text: 'Text', number: 'Number', count: 'Whole number', time: 'Time', flag: 'Yes or no', did: 'Identifier', dtc: 'Fault code', dtcs: 'Fault codes, with a comma', bytes: 'Bytes', message: 'Message of a bus',
  signal: 'Signal of a message', variable: 'Variable of the software', rail: 'Rail of the bench', line: 'Line of the bench', steps: 'Steps', group: 'Several fields', rows: 'Rows with these fields',
}
