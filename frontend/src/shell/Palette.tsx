import { CircuitBoard, FlaskConical, Hash, Package, Settings, Workflow } from 'lucide-react'
import { Dialog } from 'radix-ui'
import { useState, type ReactNode } from 'react'
import { useApp, useBenches, useBuilds, usePipelines, useTests } from '../data'
import { benchPath, go, inProject, runPath, testPath } from '../router'
import { PAGES } from './Shell'

interface Found { key: string; icon: ReactNode; title: string; about: string; to: string }

/** Search for everything that has a page. Works with the keyboard alone. */
export function Palette({ onClose }: { onClose: () => void }) {
  const { project, user } = useApp()
  const tests = useTests(project).data ?? []
  const pipelines = usePipelines(project).data ?? []
  const builds = useBuilds(project).data ?? []
  const benches = useBenches().data ?? []
  const [text, setText] = useState('')
  const [at, setAt] = useState(0)
  const all: Found[] = [
    ...PAGES.flatMap((g) => g.pages).map((p) => ({ key: `page/${p.key}`, icon: <p.icon />, title: p.title, about: 'Page', to: inProject(project, p.key) })),
    { key: 'page/benches', icon: <CircuitBoard />, title: 'Benches', about: 'Page', to: '/benches' },
    ...(user.role === 'admin' ? [{ key: 'page/settings', icon: <Settings />, title: 'Settings', about: 'Page', to: '/settings' }] : []),
    ...[...new Map(tests.map((t) => [t.id, t])).values()].map((t) => ({ key: `test/${t.id}`, icon: <FlaskConical />, title: `${t.id} ${t.title}`, about: 'Test', to: testPath(project, t.id) })),
    ...pipelines.map((p) => ({ key: `pipeline/${p.id}`, icon: <Workflow />, title: p.name, about: 'Pipeline', to: inProject(project, 'pipelines', p.id) })),
    ...builds.map((b) => ({ key: `build/${b.id}`, icon: <Package />, title: b.version, about: 'Runs with this build', to: `${inProject(project, 'runs')}?q=${encodeURIComponent(b.version)}` })),
    ...benches.map((b) => ({ key: `bench/${b.name}`, icon: <CircuitBoard />, title: b.name, about: 'Bench', to: benchPath(b.name) })),
  ]
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  const number = /^#?(\d{1,9})$/.exec(text.trim())
  const found = [
    ...(number ? [{ key: 'run', icon: <Hash />, title: `Run ${number[1]}`, about: 'Open this run', to: runPath(Number(number[1])) }] : []),
    ...all.filter((f) => words.every((w) => f.title.toLowerCase().includes(w))),
  ].slice(0, 40)
  const open = (item: Found | undefined) => { if (item) { onClose(); void go(item.to) } }
  const move = (to: number) => { setAt(to); document.getElementById(`found-${to}`)?.scrollIntoView({ block: 'nearest' }) }
  return <Dialog.Root open onOpenChange={(open) => { if (!open) onClose() }}><Dialog.Portal>
    <Dialog.Overlay className="overlay" />
    <Dialog.Content className="dialog palette" aria-label="Search" aria-describedby={undefined}>
      <Dialog.Title hidden>Search</Dialog.Title>
      <input autoFocus role="combobox" aria-expanded aria-controls="found" aria-activedescendant={found[at] && `found-${at}`} aria-label="Search" placeholder="Search for a page, a test, a build or the number of a run" value={text}
        onChange={(event) => { setText(event.target.value); setAt(0) }}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown') move(Math.min(at + 1, found.length - 1))
          else if (event.key === 'ArrowUp') move(Math.max(at - 1, 0))
          else if (event.key === 'Enter') open(found[at])
          else return
          event.preventDefault()
        }} />
      {found.length ? <ul id="found" role="listbox" aria-label="Found">{found.map((f, index) => (
        <li key={f.key} id={`found-${index}`} role="option" aria-selected={index === at} onPointerMove={() => setAt(index)} onClick={() => open(f)}>{f.icon}<span>{f.title}</span><small>{f.about}</small></li>
      ))}</ul> : <p>Nothing has this name.</p>}
    </Dialog.Content>
  </Dialog.Portal></Dialog.Root>
}
