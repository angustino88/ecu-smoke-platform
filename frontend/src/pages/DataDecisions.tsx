import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import type { Change, Own, ProjectData } from '../api'
import { useApp, useLayers } from '../data'
import { testPath } from '../router'
import { Empty, IconButton, Panel, Tag } from '../ui'
import { AdjustDialog } from './AdjustDialog'
import { decisions, isOwn, put } from './layers'

const KIND: Record<Change['kind'], { title: string; tone: 'busy' | 'warn' | 'none' }> = {
  adjust: { title: 'Adjusted', tone: 'busy' }, skip: { title: 'Switched off', tone: 'warn' }, replace: { title: 'Replaced', tone: 'none' }, references: { title: 'Requirements', tone: 'none' },
}

/** What a customer team or this project has decided about tests that it did not write */
export function DataDecisions({ data, own, canEdit, onChange }: { data: ProjectData; own: Own; canEdit: boolean; onChange: (own: Partial<Own>) => void }) {
  const { project } = useApp()
  const { nameOf } = useLayers()
  const [open, setOpen] = useState<string | null>(null)
  const rows = [...decisions(own), ...data.changes.filter((c) => !isOwn(c.by)).map((c) => ({ ...c, more: '' }))]
  const remove = ({ kind, what }: Change) => { if (kind !== 'replace') onChange({ [kind]: put(own[kind] as Record<string, unknown>, what, undefined) }) }
  return <div className="stack">
    <p className="soft">A shared test is not copied and changed. It is adjusted here, with a reason, so this project still gets each improvement of the test. The report shows every change.</p>
    <Panel flush actions={canEdit && <button type="button" className="button small" onClick={() => setOpen('')}><Plus />Change a test</button>} title={rows.length ? `${rows.length} ${rows.length === 1 ? 'change' : 'changes'}` : undefined}>
      {!rows.length ? <Empty title="All shared tests run as they are">Change one when a value, the level or the time does not fit this ECU, or when a test makes no sense for it.</Empty> : <div className="scroll"><table aria-label="Changes to shared tests">
        <thead><tr><th>Test</th><th>Change</th><th>Why</th><th>By</th><th><span hidden>Actions</span></th></tr></thead>
        <tbody>{rows.map((row) => <tr key={`${row.by}/${row.kind}/${row.what}`}>
          <td className="tight">{/^[A-Z0-9-]+(\[.+\])?$/.test(row.what) ? <a href={testPath(project, row.what.split('[')[0]!)}><code>{row.what}</code></a> : <code>{row.what}</code>}</td>
          <td className="tight"><Tag tone={KIND[row.kind].tone}>{KIND[row.kind].title}</Tag></td>
          <td className="wide">{row.reason}{row.more && <small>{row.more}</small>}</td>
          <td className="tight">{nameOf(row.by)}</td>
          <td className="tight">{canEdit && isOwn(row.by) && <span className="tools">
            <IconButton name={`Edit the change of ${row.what}`} onClick={() => setOpen(row.what)}><Pencil /></IconButton><IconButton name={`Take back the change of ${row.what}`} onClick={() => remove(row)}><Trash2 /></IconButton>
          </span>}</td>
        </tr>)}</tbody>
      </table></div>}
    </Panel>
    {open !== null && <AdjustDialog test={open} data={data} own={own} yes="Done" onClose={() => setOpen(null)} onSave={(next) => { onChange(next); setOpen(null) }} />}
  </div>
}
