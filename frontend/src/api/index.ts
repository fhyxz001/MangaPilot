import type { AxiosInstance, AxiosRequestConfig } from 'axios'
import { useToast } from 'vue-toastification'
import router from '@/router'
import { useAuthStore } from '@/stores'
import { initializeRequestOptimizer } from '@/utils/requestOptimizer'
import { invalidateSharedData } from '@/utils/sharedDataCache'
import { useGlobalOfflineStatus } from '@/composables/useOfflineStatus'
import i18n, { getCurrentLocale } from '@/plugins/i18n'
import {
  ApiRequestError,
  createApiClients,
  getApiErrorMessage,
  getApiBusinessErrorMessage,
  isApiBusinessFailure,
  isApiRequestCancellation,
  isApiResponse,
  type ApiFeedbackMode,
  type ApiFallbackMessageKey,
  type DataApiClient,
} from './client'

/** 带连接探测和反馈策略的 MangaPilot 请求配置。 */
export interface ConnectionAwareRequestConfig extends AxiosRequestConfig {
  feedback?: ApiFeedbackMode
  skipConnectionTracking?: boolean
}

const globalOfflineStatus = useGlobalOfflineStatus()
const toast = useToast()
const fallbackMessageKeys: Record<ApiFallbackMessageKey, string> = {
  'invalid-envelope': 'common.invalidApiResponse',
  'network-error': 'common.networkConnectionFailed',
  'request-failed': 'common.apiRequestFailed',
  timeout: 'common.requestTimeout',
}

let redirectingToLogin = false

/** 判断 401 是否属于外部站点（如 kzz.moe Cookie）或登录表单提交失败，避免误退本机登录态。 */
function isUpstreamOrLogin401(error: ApiRequestError): boolean {
  const headers = error.headers as Record<string, unknown> | undefined
  if (headers?.['x-upstream-auth-error']) return true
  const url = String(error.config?.url || '')
  if (/(?:^|\/)user\/(?:login|setup|auth-status)(?:$|\?)/.test(url)) return true
  if (headers?.['x-auth-error'] === 'unauthorized') return false
  if (/(?:^|\/)manga\/(?:explore|suwayomi|115)\//.test(url)) return true
  return false
}

/** 拦截 MangaPilot 自身的 401 响应，清理失效会话并跳转到登录页。 */
function handleUnauthorized(error: ApiRequestError): boolean {
  if (isUpstreamOrLogin401(error)) return false
  const authStore = useAuthStore()
  const currentRoute = router.currentRoute.value
  const currentPath = currentRoute?.fullPath || '/'
  if (currentRoute?.path !== '/login' && currentRoute?.path !== '/service-status') {
    authStore.setOriginalPath(currentPath)
  }
  authStore.resetSession()
  if (currentRoute?.path !== '/login' && !redirectingToLogin) {
    redirectingToLogin = true
    void router.replace('/login').finally(() => {
      redirectingToLogin = false
    })
  }
  return true
}

/** 为 Axios 实例挂载请求取消优化器、语言头、Bearer 认证头与写入缓存失效逻辑。 */
function initializeClient(instance: AxiosInstance) {
  initializeRequestOptimizer(instance)

  instance.interceptors.request.use(config => {
    const authStore = useAuthStore()
    if (authStore.token) {
      config.headers = config.headers ?? {}
      config.headers.Authorization = `Bearer ${authStore.token}`
    }
    config.headers = config.headers ?? {}
    config.headers['Accept-Language'] = getCurrentLocale()
    return config
  })

  instance.interceptors.response.use(response => {
    const method = (response.config.method || '').toLowerCase()
    if (['post', 'put', 'patch', 'delete'].includes(method)) {
      invalidateSharedData('configuration')
    }
    return response
  })
}

const { api } = createApiClients({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  withCredentials: true,
  setupInstance: initializeClient,
  hooks: {
    markServerOnline: globalOfflineStatus.markServerOnline,
    reportConnectionFailure: globalOfflineStatus.reportNetworkError,
    onUnauthorized: handleUnauthorized,
  },
  notifier: {
    error: message => toast.error(message),
    success: message => toast.success(message),
  },
  resolveFallbackMessage: key => i18n.global.t(fallbackMessageKeys[key]),
})
export {
  ApiRequestError,
  getApiErrorMessage,
  getApiBusinessErrorMessage,
  isApiRequestCancellation,
  isApiBusinessFailure,
  isApiResponse,
}
export type { ApiFeedbackMode, DataApiClient }

export default api
