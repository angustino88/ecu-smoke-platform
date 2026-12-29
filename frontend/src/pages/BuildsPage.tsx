import { Package, Play, Trash2, Upload } from 'lucide-react'
import { useState } from 'react'
import { call, e, upload, type Build } from '../api'
import { useApp, useBuilds, useCanEdit, useReload } from '../data'
import { inProject, useQueryState } from '../router'
import { Dialog, Empty, Failure, Field, IconButton, Loading, Page, Panel, SearchBox, size, sure, Table, Time, toast, useAction } from '../ui'
import { kinds } from './logic'
import { StartRun } from './StartRun'

export function BuildsPage() {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const builds = useBuilds(project)
  const [query, setQuery] = useQueryState()
  const [uploading, setUploading] = useState(false)
  const [starting, setStarting] = useState<number | null>(null)
  const { error, act } = useAction()
  const remove = async (build: Build) => {
    if (!(await sure(`Delete build ${build.version}?`, 'Its files are deleted. Old runs and their reports stay.', 'Delete the build'))) return
    void act(async () => { await call('DELETE', `/builds/${build.id}`); await reload('builds'); toast(`Build ${build.version} is deleted`) })
  }
  const add = canEdit && <button className="button main" onClick={() => setUploading(true)}><Upload />Upload a build</button>
  const search = (query.get('q') ?? '').toLowerCase()
  const shown = builds.data?.filter((b) => `${b.version} ${b.note} ${b.created_by}`.toLowerCase().includes(search))
  return <Page title="Builds" about="The files of finished software versions. Nothing is compiled here" actions={add}>
    <Failure error={error ?? builds.error} />
    <div className="filters"><SearchBox value={query.get('q') ?? ''} onChange={(q) => setQuery({ q })} placeholder="Search version or person" /></div>
    <Panel flush>
      {!shown ? !builds.error && <Loading /> : !shown.length ? (search ? <Empty title="No build fits" /> : <Empty icon={<Package />} title="No build yet" action={add}>Upload the files that your build has made: ELF, HEX, BIN or IMG.</Empty>)
        : <Table label="Builds" rows={shown} rowKey={(b) => b.id} page={25} columns={[
          { key: 'version', title: 'Version', sort: (b) => b.version, cell: (b) => <><span className="name">{b.version}</span>{b.note && <small>{b.note}</small>}{!b.complete && <small style={{ color: 'var(--bad)' }}>The upload did not end</small>}</> },
          { key: 'files', title: 'Files', kind: 'wide', cell: (b) => b.files.map((f) => <div key={f.id} title={`SHA-256 ${f.sha256}`}><a href={`/api/v1/builds/${b.id}/files/${e(f.name)}`}>{f.name}</a> <span className="soft">${f.kind}, {size(f.size)}</span></div>) },
          { key: 'variables', title: 'Variables', kind: 'number', sort: (b) => b.variables, cell: (b) => b.variables?.toLocaleString('en-US') ?? (b.complete ? 'Reading…' : '') },
          { key: 'by', title: 'Uploaded', kind: 'tight', sort: (b) => b.created_at, cell: (b) => <><Time at={b.created_at} /><small>{b.created_by}</small></> },
          { key: 'runs', title: 'Runs', kind: 'number', sort: (b) => b.runs, cell: (b) => (b.runs ? <a href={`${inProject(project, 'runs')}?q=${e(b.version)}`}>{b.runs}</a> : <span className="soft">0</span>) },
          { key: 'actions', title: '', kind: 'number', cell: (b) => canEdit && <span className="row" style={{ justifyContent: 'flex-end', flexWrap: 'nowrap' }}>{b.complete && <button className="button small" onClick={() => setStarting(b.id)}><Play />Run</button>}<IconButton name={`Delete ${b.version}`} onClick={() => void remove(b)}><Trash2 /></IconButton></span> },
        ]} />}
    </Panel>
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
  const [over, setOver] = useState(false)
  const { busy, error, act } = useAction()
  const choose = (found: FileList | null | undefined) => {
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
    toast(`Build ${version.trim()} is uploaded`)
    onClose()
  })
  return <Dialog title="Upload a build" onClose={() => { if (!busy) onClose() }}>
    <form onSubmit={(event) => { event.preventDefault(); void send() }}>
      <Field label="Version" hint="Tests compare it with the version in the ECU, as ${build.sw_version}."><input autoFocus required maxLength={80} value={version} onChange={(event) => setVersion(event.target.value)} /></Field>
      <Field label="Note"><input maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} /></Field>
      <label className={`drop ${over ? 'over' : ''}`} onDragOver={(event) => { event.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={(event) => { event.preventDefault(); setOver(false); choose(event.dataTransfer.files) }}>
        <Upload aria-hidden /><b>Drop files here, or choose them</b><small>ELF, HEX, BIN, IMG and everything else that your flash tool needs</small>
        <input type="file" aria-label="Files" multiple required={!files.length} onChange={(event) => choose(event.target.files)} />
      </label>
      {files.length > 0 && <table aria-label="Chosen files"><thead><tr><th>File</th><th>Name in flash profiles</th></tr></thead><tbody>
        {files.map((f, index) => <tr key={f.file.name}><td>{f.file.name} <span className="soft">{size(f.file.size)}</span></td><td><span className="row" style={{ flexWrap: 'nowrap' }}>$<input aria-label={`Name of ${f.file.name}`} required pattern="[a-z][a-z0-9_]{0,29}" value={f.kind} onChange={(event) => setFiles(files.with(index, { ...f, kind: event.target.value }))} /></span></td></tr>)}
      </tbody></table>}
      {share !== null && <progress value={share} aria-label="Upload" />}
      <Failure error={error} />
      <footer><button type="button" className="button" disabled={busy} onClick={onClose}>Cancel</button><button className="button main" disabled={busy}>Upload</button></footer>
    </form>
  </Dialog>
}
