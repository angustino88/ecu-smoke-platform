import { lazy, Suspense } from 'react'
import { Loading } from '../ui'

// The editor is larger than all pages together, so it is loaded when somebody needs it.
const YamlBox = lazy(() => import('./YamlBox'))
export const Yaml = <T,>(props: { value: T; onChange?: (value: T) => void; label: string; words?: string[]; readOnly?: boolean }) => (
  <Suspense fallback={<Loading rows={12} />}><YamlBox {...(props as { value: unknown; label: string })} /></Suspense>
)
