import { clearSharedDialogs } from '@/composables/useSharedDialog'
import { defineStore } from 'pinia'
import type { authState } from '@/stores/types'
import { useUserStore } from '@/stores/user'
import { invalidateSharedData } from '@/utils/sharedDataCache'

// MangaPilot 无作者认证：token 仅占位，守卫不查、401 不跳登录。persist 关闭防旧值覆盖。
export const LOCAL_ADMIN_TOKEN = 'mangapilot-local-admin'

export const useAuthStore = defineStore('auth', {
  state: (): authState => ({ token: LOCAL_ADMIN_TOKEN, remember: true, originalPath: null }),
  persist: false,
  actions: {
    setToken(_token: string | null) { this.token = LOCAL_ADMIN_TOKEN },
    clearToken() { this.token = LOCAL_ADMIN_TOKEN },
    setRemember(remember: boolean) { this.remember = remember },
    setOriginalPath(originalPath: string | null) { this.originalPath = originalPath },
    login(_payload: authState) { this.token = LOCAL_ADMIN_TOKEN; this.remember = true },
    resetSession() {
      clearSharedDialogs()
      invalidateSharedData()
      this.token = LOCAL_ADMIN_TOKEN
      this.setOriginalPath(null)
      useUserStore().reset()
    },
    logout() { this.resetSession() },
  },
  getters: {
    getToken: state => state.token,
    getRemember: state => state.remember,
    getOriginalPath: state => state.originalPath,
  },
})
