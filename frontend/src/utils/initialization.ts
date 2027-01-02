/** 探测后端连通性及本地管理员账号是否已完成首次初始化。 */
export interface InitializationStatus {
  initialized: boolean
  configuredUsername: string | null
}

let cachedInitialized = false
let probeRequest: Promise<InitializationStatus> | null = null

/** 公开探测 GET /api/v1/user/auth-status；服务不可达时抛错交路由跳转 service-status。 */
export async function getInitializationStatus(force = false): Promise<InitializationStatus> {
  if (!force && cachedInitialized) {
    return { initialized: true, configuredUsername: null }
  }
  if (!force && probeRequest) return probeRequest
  const baseUrl = String(import.meta.env.VITE_API_BASE_URL || '/api/v1/').replace(/\/$/, '')
  probeRequest = fetch(`${baseUrl}/user/auth-status`, {
    headers: { Accept: 'application/json' },
    credentials: 'same-origin',
  })
    .then(async response => {
      if (!response.ok) throw new Error(`Service probe failed: ${response.status}`)
      const payload = (await response.json()) as Record<string, unknown>
      const body =
        payload && typeof payload === 'object' && 'data' in payload && payload.data && typeof payload.data === 'object'
          ? (payload.data as Record<string, unknown>)
          : payload
      const initialized = Boolean(body?.initialized)
      const configuredUsername = typeof body?.configured_username === 'string' ? body.configured_username : null
      if (initialized) cachedInitialized = true
      return { initialized, configuredUsername }
    })
    .finally(() => {
      probeRequest = null
    })
  return probeRequest
}

export async function getInitializationState(force = false): Promise<boolean> {
  return (await getInitializationStatus(force)).initialized
}

export function markInitialized(): void {
  cachedInitialized = true
}

export function resetInitializationState(): void {
  cachedInitialized = false
  probeRequest = null
}
