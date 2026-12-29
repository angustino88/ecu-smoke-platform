import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext } from 'react'
import { e, get, type Activity, type Bench, type Build, type Names, type Pipeline, type Projects, type RunList, type RunTests, type StepInfo, type TestRow, type User } from './api'
import { layerName } from './pages/layers'

export const App = createContext<{ user: User; project: string; projects: Projects }>(null!)
export const useApp = () => useContext(App)
export const useCanEdit = () => useApp().user.role !== 'viewer'
/** The layers of a project, from the platform tests up, and the names of the components in all of them */
export function useLayers() {
  const { project, projects } = useApp()
  const { layers, components } = projects.projects.find((p) => p.name === project) ?? { layers: [], components: {} }
  return { layers, components: components as Record<string, string>, nameOf: (origin: string) => layerName(origin, layers) }
}

export const usePipelines = (project: string) =>
  useQuery({ queryKey: ['pipelines', project], queryFn: () => get<Pipeline[]>(`/pipelines?project=${e(project)}`), refetchInterval: 10_000 })
export const useBuilds = (project: string) =>
  useQuery({
    queryKey: ['builds', project],
    queryFn: () => get<Build[]>(`/builds?project=${e(project)}`),
    refetchInterval: (query) => (query.state.data?.some((b) => b.complete && b.variables === null) ? 2000 : 30_000),
  })
export const useBenches = () =>
  useQuery({ queryKey: ['benches'], queryFn: () => get<Bench[]>('/benches'), refetchInterval: 4000 })
export const useActivity = (hours: string) =>
  useQuery({ queryKey: ['activity', hours], queryFn: () => get<Activity>(`/benches/activity?hours=${hours}`), refetchInterval: 10_000, placeholderData: (before) => before })
export const useSteps = () =>
  useQuery({ queryKey: ['steps'], queryFn: () => get<StepInfo[]>('/steps'), staleTime: Infinity })
export const useNames = (project: string, search = '') =>
  useQuery({
    queryKey: ['names', project, search],
    queryFn: () => get<Names>(`/projects/${e(project)}/names?q=${e(search)}`),
    placeholderData: (before) => before,
    staleTime: 60_000,
  })

export const useTests = (project: string) =>
  useQuery({ queryKey: ['tests', project], queryFn: () => get<TestRow[]>(`/projects/${e(project)}/tests`), staleTime: 30_000, enabled: Boolean(project) })
export const useRuns = (query: string) =>
  useQuery({ queryKey: ['runs', query], queryFn: () => get<RunList>(`/runs?${query}`), refetchInterval: 3000, placeholderData: (before) => before })
/** The results of a finished run, compared with the run before or with a chosen one */
export const useRunTests = (id: number, against: string | null, enabled: boolean) =>
  useQuery({
    queryKey: ['results', id, against],
    queryFn: () => get<RunTests>(`/runs/${id}/tests${against ? `?against=${e(against)}` : ''}`),
    enabled, staleTime: 60_000, placeholderData: (before) => before,
  })

/** Loads these lists again after a change */
export function useReload() {
  const client = useQueryClient()
  return (...keys: string[]) => Promise.all(keys.map((key) => client.invalidateQueries({ queryKey: [key] })))
}
