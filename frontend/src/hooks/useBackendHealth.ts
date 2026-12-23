import { useQuery } from '@tanstack/react-query'
import { fetchLiveness, fetchReadiness } from '../api/health'

export type OverallConnectionState = 'checking' | 'ok' | 'degraded' | 'offline'

export function useBackendHealth() {
  const livenessQuery = useQuery({
    queryKey: ['health', 'liveness'],
    queryFn: ({ signal }) => fetchLiveness(signal),
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    staleTime: 5_000,
    retry: false,
  })

  const readinessQuery = useQuery({
    queryKey: ['health', 'readiness'],
    queryFn: ({ signal }) => fetchReadiness(signal),
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    staleTime: 5_000,
    retry: false,
  })

  const isLoading = livenessQuery.isLoading || readinessQuery.isLoading
  const isFetching = livenessQuery.isFetching || readinessQuery.isFetching

  const liveness = livenessQuery.data ?? null
  const readiness = readinessQuery.data ?? null

  let state: OverallConnectionState = 'checking'
  if (!isLoading) {
    if (!liveness?.reachable) {
      state = 'offline'
    } else if (readiness?.data?.status === 'ok' && readiness.httpStatus === 200) {
      state = 'ok'
    } else {
      state = 'degraded'
    }
  }

  const refreshAll = async () => {
    await Promise.all([livenessQuery.refetch(), readinessQuery.refetch()])
  }

  return {
    state,
    isLoading,
    isFetching,
    liveness,
    readiness,
    refreshAll,
  }
}
