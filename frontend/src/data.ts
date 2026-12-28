import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext } from 'react'
import { e, get, type Bench, type Build, type Names, type Pipeline, type Projects, type StepInfo, type User } from './api'

export const App = createContext<{ user: User; project: string; projects: Projects }>(null!)
export const useApp = () => useContext(App)
export const useCanEdit = () => useApp().user.role !== 'viewer'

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
export const useSteps = () =>
  useQuery({ queryKey: ['steps'], queryFn: () => get<StepInfo[]>('/steps'), staleTime: Infinity })
export const useNames = (project: string, search = '') =>
  useQuery({
    queryKey: ['names', project, search],
    queryFn: () => get<Names>(`/projects/${e(project)}/names?q=${e(search)}`),
    placeholderData: (before) => before,
    staleTime: 60_000,
  })

/** Loads these lists again after a change */
export function useReload() {
  const client = useQueryClient()
  return (...keys: string[]) => Promise.all(keys.map((key) => client.invalidateQueries({ queryKey: [key] })))
}
