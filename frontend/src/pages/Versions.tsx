import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { e, get, type Version } from '../api'
import { useCanEdit } from '../data'
import { toYaml } from '../steps/form'
import { Dialog, Failure, Loading, Time } from '../ui'
import { compare } from './logic'

/** Each saved state, and what it has changed */
export function Versions({ kind, project, name, onUse, onClose }: { kind: string; project: string; name: string; onUse: (content: Record<string, unknown>) => void; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ['versions', kind, project, name], queryFn: () => get<Version[]>(`/documents/${kind}/${e(project)}/${e(name)}/versions`), gcTime: 0 })
  const [chosen, setChosen] = useState(0)
  const canEdit = useCanEdit()
  const version = data?.[chosen], before = data?.[chosen + 1]
  return <Dialog title={`Versions of ${name}`} onClose={onClose} wide>
    <Failure error={error} />
    {!data && !error && <Loading />}
    <div className="browse" style={{ gridTemplateColumns: '220px minmax(0, 1fr)' }}>
      <nav aria-label="Versions">{data?.map((v, index) => <button key={v.version} className="test" aria-current={index === chosen} onClick={() => setChosen(index)}><span><b>Version {v.version}</b><small>{v.by}, <Time at={v.at} /></small></span></button>)}</nav>
      <pre className="diff" tabIndex={0} aria-label="Content">{version && (before
        ? compare(toYaml(before.content), toYaml(version.content)).map((line, index) => <span key={index} className={line.kind}>{{ same: '  ', new: '+ ', old: '- ' }[line.kind]}{line.text}{'\n'}</span>)
        : toYaml(version.content))}</pre>
    </div>
    <footer><button className="button" onClick={onClose}>Close</button>{canEdit && version && <button className="button main" onClick={() => onUse(version.content)}>Load into the editor</button>}</footer>
  </Dialog>
}
