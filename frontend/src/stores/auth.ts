import { clearSharedDialogs } from '@/composables/useSharedDialog'
import { defineStore } from 'pinia'
import type { authState } from '@/stores/types'
import { useUserStore } from '@/stores/user'
import { invalidateSharedData } from '@/utils/sharedDataCache'

const TOKEN_LOCAL_KEY = 'mp-auth-token'
const TOKEN_SESSION_KEY = 'mp-auth-token-session'
const REMEMBER_KEY = 'mp-auth-remember'

function readStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_LOCAL_KEY) || sessionStorage.getItem(TOKEN_SESSION_KEY) || null
  } catch {
    return null
  }
}

function readStoredRemember(): boolean {
  try {
    const raw = localStorage.getItem(REMEMBER_KEY)
    return raw === null ? true : raw === '1'
  } catch {
    return true
  }
}

function writeStoredToken(token: string | null, remember: boolean) {
  try {
    localStorage.removeItem(TOKEN_LOCAL_KEY)
    sessionStorage.removeItem(TOKEN_SESSION_KEY)
    if (!token) return
    if (remember) localStorage.setItem(TOKEN_LOCAL_KEY, token)
    else sessionStorage.setItem(TOKEN_SESSION_KEY, token)
  } catch {
    // 浏览器禁用存储时保留内存登录态。
  }
}

function writeStoredRemember(remember: boolean) {
  try {
    localStorage.setItem(REMEMBER_KEY, remember ? '1' : '0')
  } catch {
    // 忽略存储异常。
  }
}

export const useAuthStore = defineStore('auth', {
  state: (): authState => ({
    token: readStoredToken(),
    remember: readStoredRemember(),
    originalPath: null,
  }),
  persist: false,
  actions: {
    setToken(token: string | null) {
      this.token = token
      writeStoredToken(token, this.remember)
    },
    clearToken() {
      this.token = null
      writeStoredToken(null, this.remember)
    },
    setRemember(remember: boolean) {
      this.remember = remember
      writeStoredRemember(remember)
      if (this.token) writeStoredToken(this.token, remember)
    },
    setOriginalPath(originalPath: string | null) {
      this.originalPath = originalPath
    },
    login(payload: authState) {
      const remember = payload.remember ?? this.remember
      this.remember = remember
      writeStoredRemember(remember)
      this.token = payload.token
      writeStoredToken(payload.token, remember)
    },
    resetSession() {
      clearSharedDialogs()
      invalidateSharedData()
      this.clearToken()
      useUserStore().reset()
    },
    async logout(allSessions = false) {
      const currentToken = this.token
      const baseUrl = String(import.meta.env.VITE_API_BASE_URL || '/api/v1/').replace(/\/$/, '')
      try {
        await fetch(`${baseUrl}/user/logout`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...(currentToken ? { Authorization: `Bearer ${currentToken}` } : {}),
          },
          credentials: 'same-origin',
          body: JSON.stringify({ all_sessions: allSessions }),
        })
      } catch {
        // 网络不可达时仍清理本地会话状态。
      }
      this.resetSession()
      this.setOriginalPath(null)
    },
  },
  getters: {
    getToken: state => state.token,
    getRemember: state => state.remember,
    getOriginalPath: state => state.originalPath,
  },
})
