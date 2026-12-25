const rawApiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? ''
const rawWsBase = (import.meta.env.VITE_WS_BASE_URL as string | undefined)?.trim() ?? ''

export const env = {
  apiBaseUrl: rawApiBase.replace(/\/+$/, ''),
  wsBaseUrl: rawWsBase.replace(/\/+$/, ''),
  mode: import.meta.env.MODE,
  usesProxy: rawApiBase.length === 0,
} as const

export function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  return `${env.apiBaseUrl}${normalizedPath}`
}

export function buildWsUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  if (env.wsBaseUrl) {
    return `${env.wsBaseUrl}${normalizedPath}`
  }
  if (env.apiBaseUrl) {
    const wsBase = env.apiBaseUrl.replace(/^https:\/\//i, 'wss://').replace(/^http:\/\//i, 'ws://')
    return `${wsBase}${normalizedPath}`
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}${normalizedPath}`
}

export const backendDocsUrl = `${env.apiBaseUrl}/docs`
export const backendRedocUrl = `${env.apiBaseUrl}/redoc`
export const backendOpenApiUrl = `${env.apiBaseUrl}/openapi.json`
