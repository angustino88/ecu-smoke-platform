import { useState } from 'react'
import type { Adjustment, Own, ProjectData, Row, Step } from '../api'
import { useLayers, useTests, useApp } from '../data'
import { StepList } from '../steps/StepList'
import { Choice, Dialog, Failure, Field, useAction } from '../ui'
import { below, chosen, isOwn, problemOf, put, written, type Below } from './layers'
import { ValueField } from './ValueField'

/** Changes a shared test only for this project, or switches it off. There is always a reason. */
export function AdjustDialog({ test, data, own, yes = 'Save', onSave, onClose }: {
  test: string; data: ProjectData; own: Own; yes?: string; onSave: (own: Own) => void | Promise<void>; onClose: () => void
}) {
  const { project } = useApp()
  const { nameOf } = useLayers()
  const tests = useTests(project).data ?? []
  const [what, setWhat] = useState(test) // BASE-006, FM-002[LampOpen] or COM-*
  const id = what.split('[')[0]!
  const mine = tests.filter((t) => id && chosen(what, t.id))
  const rows = [...new Set(mine.filter((t) => t.id === id).map((t) => t.row).filter(Boolean))]
  const [off, setOff] = useState(what in own.skip)
  const [reason, setReason] = useState(own.skip[what] ?? own.adjust[what]?.reason ?? '')
  const [given, setGiven] = useState<Partial<Adjustment>>(own.adjust[what] ?? {})
  const [names, setNames] = useState(own.references[what]?.join(', ') ?? '')
  const { busy, error, act } = useAction()
  const choose = (next: string) => {
    setWhat(next)
    const known = own.adjust[next]
    if (!known && !(next in own.skip) && !own.references[next]) return // nothing yet, so what is typed stays
    setOff(next in own.skip)
    setReason(own.skip[next] ?? known?.reason ?? '')
    setGiven(known ?? {})
    setNames(own.references[next]?.join(', ') ?? '')
  }
  const set = (key: keyof Adjustment, value: unknown) => setGiven(put(given as Row, key, value === '' || (Array.isArray(value) && !value.length) ? undefined : value))
  const used = data.values.filter((v) => v.tests.some((t) => mine.some((m) => m.id === t)))
  // A customer can have another value for this test than for all others.
  const lower = (value: ProjectData['values'][number]): Below | null => value.only.find((o) => o.test === id && !isOwn(o.from)) ?? (own.values[value.name] !== undefined && own.values[value.name] !== null ? { value: own.values[value.name], from: 'project' } : below(value))
  const wrong = used.some((v) => problemOf(given.values?.[v.name], v))
  const changes = Object.keys(given).some((key) => key !== 'reason')
  const words = names.split(',').map((w) => w.trim()).filter(Boolean)
  const save = () => act(async () => onSave({
    ...own,
    skip: put(own.skip, what, off ? reason.trim() : undefined),
    adjust: put(own.adjust, what, !off && changes ? { ...given, reason: reason.trim() } : undefined),
    references: put(own.references, what, !off && words.length ? words : undefined),
  }))
  const only = mine.length === 1 || new Set(mine.map((t) => t.id)).size === 1 ? mine[0] : undefined
  return <Dialog wide title={test ? `Change ${test} for this project` : 'Change a shared test for this project'} onClose={onClose}
    about="The test itself stays shared, so this project still gets each improvement of it. The report shows the change with its reason.">
    <form onSubmit={(event) => { event.preventDefault(); void save() }}>
      <div className="grid">
        {!test && <Field label="Test" hint="An ID, or several tests with a star: COM-*"><input autoFocus required list="shared-tests" value={what} onChange={(event) => choose(event.target.value.toUpperCase())} /></Field>}
        {!test && <datalist id="shared-tests">{[...new Map(tests.map((t) => [t.id, t.title]))].map(([key, title]) => <option key={key} value={key}>{title}</option>)}</datalist>}
        {rows.length > 0 && <Field label="For"><select value={what} onChange={(event) => choose(event.target.value)}><option value={id}>All rows</option>{rows.map((row) => <option key={row} value={`${id}[${row}]`}>Only {row}</option>)}</select></Field>}
      </div>
      <Choice label="What to change" value={off ? 'off' : 'on'} onChange={(next) => setOff(next === 'off')} options={[{ key: 'on', title: 'Runs with changes' }, { key: 'off', title: 'Does not run here' }]} />
      {!off && <>
        {used.length > 0 && <div className="scroll"><table className="values" aria-label="Values of this test">
          <thead><tr><th>Value</th><th>Only for this test</th><th>Else</th></tr></thead>
          <tbody>{used.map((value) => {
            const other = lower(value)
            return <tr key={value.name}><td className="wide"><code>{value.name}</code><small>{value.about}</small></td>
              <td><span className="value"><ValueField info={value} label={value.name} value={given.values?.[value.name]} below={other} from={other ? nameOf(other.from) : ''} onChange={(next) => {
                const values = put(given.values ?? {}, value.name, next)
                set('values', Object.keys(values).length ? values : undefined)
              }} />{value.unit && <span className="soft">{value.unit}</span>}</span></td>
              <td>{other ? <>{written(other.value, value.type)}<small>{nameOf(other.from)}</small></> : <span className="soft">Missing</span>}</td></tr>
          })}</tbody>
        </table></div>}
        <div className="grid">
          <Field label="Level"><select value={given.level ?? ''} onChange={(event) => set('level', event.target.value)}><option value="">As it is{only && !given.level ? ` (${only.level})` : ''}</option><option value="smoke">Smoke</option><option value="full">Full</option></select></Field>
          <Field label="Longest time"><input placeholder="As it is" pattern="\s*\d+(\.\d+)?\s*(ms|s|min|h)\s*" title="With the unit: 5min" value={typeof given.timeout === 'number' ? `${given.timeout}s` : given.timeout ?? ''} onChange={(event) => set('timeout', event.target.value)} /></Field>
          <Field label="Owner"><input placeholder={only?.owner || 'As it is'} value={given.owner ?? ''} onChange={(event) => set('owner', event.target.value)} /></Field>
          <Field label="More requirements"><input placeholder="CB-1201, CB-1202" value={names} onChange={(event) => setNames(event.target.value)} /></Field>
        </div>
        <details open={Boolean(given.setup?.length || given.teardown?.length)}><summary>More steps before or after the test</summary><div className="stack">
          <div><h3>Before</h3><StepList steps={(given.setup ?? []) as Step[]} onChange={(steps) => set('setup', steps)} /></div>
          <div><h3>After</h3><StepList steps={(given.teardown ?? []) as Step[]} onChange={(steps) => set('teardown', steps)} /></div>
        </div></details>
      </>}
      {(off || changes || !words.length) && <Field label="Why?" hint="For the report, and for the team that keeps the test"><input required minLength={5} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>}
      <Failure error={error} />
      <footer><button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main" disabled={busy || wrong || (!off && !changes && !words.length)}>{yes}</button></footer>
    </form>
  </Dialog>
}
