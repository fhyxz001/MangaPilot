// MangaPilot 已去作者认证/初始化：此处仅作后端连通探测，供路由 service-status 兜底。
export interface InitializationStatus { initialized: boolean; configuredUsername: string | null }

let serviceReachable = false
let probeRequest: Promise<InitializationStatus> | null = null

/** 探测保留的 GET /user/current（后端默认管理员桩）；失败抛错由调用方转 service-status。 */
export async function getInitializationStatus(force = false): Promise<InitializationStatus> {
  if (!force && serviceReachable) return { initialized: true, configuredUsername: 'admin' }
  if (!force && probeRequest) return probeRequest
  const baseUrl = String(import.meta.env.VITE_API_BASE_URL || '/api/v1/').replace(/\/$/, '')
  probeRequest = fetch(baseUrl + '/user/current', {
    headers: { Accept: 'application/json' },
    credentials: 'same-origin',
  })
    .then(response => {
      if (!response.ok) throw new Error('Service probe failed: ' + response.status)
      serviceReachable = true
      return { initialized: true, configuredUsername: 'admin' }
    })
    .finally(() => { probeRequest = null })
  return probeRequest
}

export async function getInitializationState(force = false): Promise<boolean> {
  return (await getInitializationStatus(force)).initialized
}

export function markInitialized(): void { serviceReachable = true }
export function resetInitializationState(): void { serviceReachable = false; probeRequest = null }
