import { useState } from 'react'
import { call, e, upload, type Build } from '../api'
import { useApp, useBuilds, useCanEdit, useReload } from '../data'
import { Dialog, Empty, Failure, Field, Page, size, Time, useAction } from '../ui'
import { kinds } from './logic'
import { StartRun } from './StartRun'

export function BuildsPage() {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const builds = useBuilds(project)
  const [uploading, setUploading] = useState(false)
  const [starting, setStarting] = useState<number | null>(null)
  const { error, act } = useAction()
  const remove = (build: Build) => {
    if (confirm(`Delete build ${build.version} and its files?`)) void act(async () => { await call('DELETE', `/builds/${build.id}`); await reload('builds') })
  }
  return <Page title="Builds" actions={canEdit && <button className="main" onClick={() => setUploading(true)}>Upload a build</button>}>
    <Failure error={error ?? builds.error} />
    {builds.data && !builds.data.length && <Empty>Upload the files that your build has made: ELF, HEX, BIN or IMG.</Empty>}
    {builds.data && builds.data.length > 0 && <table>
      <thead><tr><th>Version</th><th>Files</th><th>Variables</th><th>Uploaded by</th><th>At</th><th>Runs</th><th /></tr></thead>
      <tbody>{builds.data.map((b) => <tr key={b.id}>
        <td><strong>{b.version}</strong>{b.note && <small>{b.note}</small>}{!b.complete && <small className="failure">The upload did not end</small>}</td>
        <td className="wide">{b.files.map((f) => <div key={f.id} title={`SHA-256 ${f.sha256}`}><a href={`/api/v1/builds/${b.id}/files/${e(f.name)}`}>{f.name}</a> <small className="inline">${f.kind}, {size(f.size)}</small></div>)}</td>
        <td>{b.variables ?? (b.complete ? '…' : '')}</td><td>{b.created_by}</td><td><Time at={b.created_at} /></td><td>{b.runs || ''}</td>
        <td className="right">{canEdit && <>{b.complete && <button onClick={() => setStarting(b.id)}>Run</button>}<button className="plain" onClick={() => remove(b)}>Delete</button></>}</td>
      </tr>)}</tbody>
    </table>}
    {uploading && <UploadDialog onClose={() => setUploading(false)} />}
    {starting !== null && <StartRun build={starting} onClose={() => setStarting(null)} />}
  </Page>
}

interface Chosen { file: File; kind: string }

function UploadDialog({ onClose }: { onClose: () => void }) {
  const { project } = useApp()
  const reload = useReload()
  const [version, setVersion] = useState('')
  const [note, setNote] = useState('')
  const [files, setFiles] = useState<Chosen[]>([])
  const [share, setShare] = useState<number | null>(null)
  const { busy, error, act } = useAction()
  const choose = (found: FileList | null) => {
    const list = [...(found ?? [])]
    const names = kinds(list.map((f) => f.name))
    setFiles(list.map((file, index) => ({ file, kind: names[index]! })))
  }
  const send = () => act(async () => {
    const total = files.reduce((sum, f) => sum + f.file.size, 0) || 1
    const build = await call<Build>('POST', '/builds', { project, version: version.trim(), note })
    try {
      let done = 0
      for (const { file, kind } of files) {
        await upload(`/builds/${build.id}/files/${e(file.name)}?kind=${e(kind)}`, file, (part) => setShare((done + part * file.size) / total))
        done += file.size
      }
      await call('POST', `/builds/${build.id}/complete`)
    } catch (problem) {
      await call('DELETE', `/builds/${build.id}`).catch(() => {})
      throw problem
    } finally {
      setShare(null)
      await reload('builds', 'names', 'runs')
    }
    onClose()
  })
  return <Dialog title="Upload a build" onClose={() => { if (!busy) onClose() }}>
    <form onSubmit={(event) => { event.preventDefault(); void send() }}>
      <Field label="Version" hint="Tests compare it with the version in the ECU, as ${build.sw_version}."><input autoFocus required maxLength={80} value={version} onChange={(event) => setVersion(event.target.value)} /></Field>
      <Field label="Note"><input maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} /></Field>
      <Field label="Files"><input type="file" multiple required onChange={(event) => choose(event.target.files)} /></Field>
      {files.length > 0 && <table><thead><tr><th>File</th><th>Name in flash profiles</th></tr></thead><tbody>
        {files.map((f, index) => <tr key={f.file.name}><td>{f.file.name} <small className="inline">{size(f.file.size)}</small></td><td>$<input className="kind" aria-label={`Name of ${f.file.name}`} required pattern="[a-z][a-z0-9_]{0,29}" value={f.kind} onChange={(event) => setFiles(files.with(index, { ...f, kind: event.target.value }))} /></td></tr>)}
      </tbody></table>}
      {share !== null && <progress value={share} aria-label="Upload" />}
      <Failure error={error} />
      <footer><button type="button" disabled={busy} onClick={onClose}>Cancel</button><button className="main" disabled={busy}>Upload</button></footer>
    </form>
  </Dialog>
}
