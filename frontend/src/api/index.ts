import type { AxiosInstance, AxiosRequestConfig } from 'axios'
import { useToast } from 'vue-toastification'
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

/** 带连接探测和反馈策略的 MoviePilot 请求配置。 */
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

/** MangaPilot 无认证：401 不跳登录、不清会话，交请求层 toast 提示。 */
function handleUnauthorized(): boolean {
  return false
}

/** 为 Axios 实例挂载请求取消优化器、语言头、占位认证头与写入缓存失效逻辑。 */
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
