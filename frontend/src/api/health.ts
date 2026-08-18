export interface HealthResponse {
  status: 'ok'
  service: 'corpusdelta-api'
}

export interface ReadinessResponse {
  status: 'ready' | 'not_ready'
  checks: {
    database: 'ok' | 'unavailable'
  }
}

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

async function request<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    headers: { Accept: 'application/json' },
  })
  const body = (await response.json()) as T
  if (!response.ok) {
    throw Object.assign(new Error(`Request failed with status ${response.status}`), { body })
  }
  return body
}

export const getHealth = () => request<HealthResponse>('/api/health')
export const getReadiness = () => request<ReadinessResponse>('/api/ready')

