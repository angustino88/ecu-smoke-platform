import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { e, get, type Version } from '../api'
import { useCanEdit } from '../data'
import { toYaml } from '../steps/form'
import { Dialog, Failure, Time } from '../ui'

export function Versions({ kind, project, name, onUse, onClose }: { kind: string; project: string; name: string; onUse: (content: Record<string, unknown>) => void; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ['versions', kind, project, name], queryFn: () => get<Version[]>(`/documents/${kind}/${e(project)}/${e(name)}/versions`), gcTime: 0 })
  const [chosen, setChosen] = useState(0)
  const canEdit = useCanEdit()
  const version = data?.[chosen]
  return <Dialog title={`Versions of ${name}`} onClose={onClose} wide>
    <Failure error={error} />
    <div className="split">
      <nav className="tests">{data?.map((v, index) => <button key={v.version} className={`test ${index === chosen ? 'chosen' : ''}`} onClick={() => setChosen(index)}><span><b>{v.version}</b>{v.by}, <Time at={v.at} /></span></button>)}</nav>
      <pre className="detail">{version && toYaml(version.content)}</pre>
    </div>
    <footer><button onClick={onClose}>Close</button>{canEdit && version && <button className="main" onClick={() => onUse(version.content)}>Load into the editor</button>}</footer>
  </Dialog>
}
