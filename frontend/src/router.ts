import { useEffect, useSyncExternalStore } from 'react'

// Real addresses, so that people can send a link to a run, a test or a filtered list.
const read = () => location.pathname + location.search
let current = read()
let unsaved = false
const listeners = new Set<() => void>()
const tell = () => listeners.forEach((listener) => listener())
const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener) } }

/** Asks before unsaved changes get lost. The shell sets a dialog in its place. */
let ask = (): Promise<boolean> => Promise.resolve(confirm('Leave this page? Your changes are not saved.'))
export const askWith = (next: typeof ask) => { ask = next }

/** The address has changed without us, for example after the sign-in */
export function refresh() {
  current = read()
  tell()
}

export async function go(to: string, { replace = false } = {}) {
  if (to === current) return
  const samePage = to.split('?')[0] === current.split('?')[0]
  if (unsaved && !samePage && !(await ask())) return
  if (!samePage) unsaved = false
  history[replace ? 'replaceState' : 'pushState'](null, '', to)
  current = to
  if (!samePage) scrollTo(0, 0)
  tell()
}

addEventListener('popstate', () => {
  if (!unsaved) return refresh()
  const wanted = read()
  history.pushState(null, '', current)
  void go(wanted)
})

// Links stay normal links: a new tab, copying the address and the keyboard work as everywhere.
addEventListener('click', (event) => {
  const anchor = (event.target as Element).closest?.('a')
  if (!anchor || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  if (anchor.target || anchor.hasAttribute('download') || anchor.origin !== location.origin || anchor.pathname.startsWith('/api/')) return
  if (anchor.hash && anchor.pathname === location.pathname) return
  event.preventDefault()
  void go(anchor.pathname + anchor.search)
})

export function useRoute(): { parts: string[]; query: URLSearchParams } {
  const [path, search] = useSyncExternalStore(subscribe, () => current).split('?')
  return { parts: path!.split('/').filter(Boolean).map(decodeURIComponent), query: new URLSearchParams(search) }
}

/** Filters, pages and tabs live in the address. An empty value takes them out of it. */
export function useQueryState(): [URLSearchParams, (changes: Record<string, string | number | null | undefined>) => void] {
  const { query } = useRoute()
  const set = (changes: Record<string, string | number | null | undefined>) => {
    const next = new URLSearchParams(current.split('?')[1])
    for (const [key, value] of Object.entries(changes)) {
      if (value === null || value === undefined || value === '') next.delete(key)
      else next.set(key, String(value))
    }
    const text = next.toString()
    void go(current.split('?')[0] + (text && `?${text}`), { replace: true })
  }
  return [query, set]
}

const path = (...parts: (string | number)[]) => `/${parts.map((p) => encodeURIComponent(p)).join('/')}`
export const inProject = (project: string, ...rest: (string | number)[]) => path('projects', project, ...rest)
export const runPath = (id: number) => path('runs', id)
export const benchPath = (name: string) => `/benches?bench=${encodeURIComponent(name)}`
export const testPath = (project: string, id: string) => inProject(project, 'tests', id)

/** Asks before the page is left. */
export function useUnsaved(changed: boolean) {
  useEffect(() => {
    unsaved = changed
    if (!changed) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    addEventListener('beforeunload', warn)
    return () => { unsaved = false; removeEventListener('beforeunload', warn) }
  }, [changed])
}

/** Before `go` after saving, when the page still has its old state */
export const saved = () => { unsaved = false }
