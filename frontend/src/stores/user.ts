import { defineStore } from 'pinia'
import type { userState } from '@/stores/types'
import { ADMIN_PERMISSIONS } from '@/utils/permission'

// MangaPilot 无作者认证：固定默认管理员，全权限。persist 关闭，避免旧登录快照覆盖桩。
function adminState(): userState {
  return {
    superUser: true,
    userID: 1,
    userName: 'admin',
    avatar: '',
    level: 2,
    permissions: { ...ADMIN_PERMISSIONS, features: { ...ADMIN_PERMISSIONS.features } },
  }
}

export const useUserStore = defineStore('user', {
  state: (): userState => adminState(),
  persist: false,
  actions: {
    setSuperUser(_superUser: boolean) { this.superUser = true },
    setUserID(_userID: number) { this.userID = 1 },
    setUserName(userName: string) { this.userName = userName || 'admin' },
    setAvatar(avatar: string) { this.avatar = avatar },
    setLevel(_level: number) { this.level = 2 },
    setPermissions(_permissions: object) {
      this.permissions = { ...ADMIN_PERMISSIONS, features: { ...ADMIN_PERMISSIONS.features } }
    },
    loginUser(_payload: userState) { Object.assign(this, adminState()) },
    async ensureCurrentUserLoaded(): Promise<boolean> { Object.assign(this, adminState()); return true },
    reset() { Object.assign(this, adminState()) },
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
