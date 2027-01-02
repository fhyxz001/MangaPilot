import { defineStore } from 'pinia'
import type { userState } from '@/stores/types'
import { ADMIN_PERMISSIONS } from '@/utils/permission'
import api from '@/api'

interface CurrentUserPayload {
  id: number
  name: string
  avatar?: string | null
  is_superuser?: boolean
  permissions?: Record<string, unknown>
}

function emptyUserState(): userState {
  return {
    superUser: false,
    userID: 0,
    userName: '',
    avatar: '',
    level: 1,
    permissions: {},
  }
}

let pendingLoad: Promise<boolean> | null = null

export const useUserStore = defineStore('user', {
  state: (): userState => emptyUserState(),
  persist: false,
  actions: {
    setSuperUser(superUser: boolean) {
      this.superUser = superUser
    },
    setUserID(userID: number) {
      this.userID = userID
    },
    setUserName(userName: string) {
      this.userName = userName
    },
    setAvatar(avatar: string) {
      this.avatar = avatar
    },
    setLevel(level: number) {
      this.level = level
    },
    setPermissions(permissions: Record<string, unknown>) {
      this.permissions = permissions
    },
    applyUser(payload: CurrentUserPayload) {
      const isSuper = Boolean(payload.is_superuser)
      this.superUser = isSuper
      this.userID = Number(payload.id || 0)
      this.userName = String(payload.name || '')
      this.avatar = String(payload.avatar || '')
      this.level = this.userID > 0 ? 2 : 1
      this.permissions = isSuper
        ? { ...ADMIN_PERMISSIONS, features: { ...ADMIN_PERMISSIONS.features } }
        : { ...(payload.permissions || {}) }
    },
    loginUser(payload: userState) {
      Object.assign(this, payload)
    },
    async ensureCurrentUserLoaded(force = false): Promise<boolean> {
      if (!force && this.userID > 0 && this.userName) return true
      if (!force && pendingLoad) return pendingLoad
      const task = (async () => {
        try {
          const data = await api.get<CurrentUserPayload>('user/current', {
            feedback: 'silent',
            skipNavigationCancellation: true,
          })
          if (!data || !data.id) return false
          this.applyUser(data)
          return true
        } catch {
          return false
        } finally {
          if (pendingLoad === task) pendingLoad = null
        }
      })()
      pendingLoad = task
      return task
    },
    reset() {
      pendingLoad = null
      Object.assign(this, emptyUserState())
    },
  },
  getters: {
    getSuperUser: state => state.superUser,
    getUserID: state => state.userID,
    getUserName: state => state.userName,
    getAvatar: state => state.avatar,
    getLevel: state => state.level,
    getPermissions: state => state.permissions,
  },
})
