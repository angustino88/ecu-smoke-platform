import { useEffect, useSyncExternalStore } from 'react'

// Parts of the address after #/: #/runs/12 is ['runs', '12'].
const read = () => location.hash.replace(/^#\/?/, '')

let current = read()
let unsaved = false
const listeners = new Set<() => void>()

addEventListener('hashchange', () => {
  if (read() === current) return
  if (unsaved && !confirm('Leave this page? Your changes are not saved.')) {
    history.replaceState(null, '', `#/${current}`)
    return
  }
  unsaved = false
  current = read()
  scrollTo(0, 0)
  listeners.forEach((tell) => tell())
})

const subscribe = (tell: () => void) => { listeners.add(tell); return () => { listeners.delete(tell) } }

export const useRoute = (): string[] =>
  useSyncExternalStore(subscribe, () => current).split('/').map(decodeURIComponent)

export const link = (...parts: (string | number)[]) => `#/${parts.map((p) => encodeURIComponent(p)).join('/')}`
export const go = (...parts: (string | number)[]) => { location.hash = link(...parts) }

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
