<script setup lang="ts">
import { useToast } from 'vue-toastification'
import router from '@/router'
import avatar1 from '@images/avatars/avatar-1.png'
import api, { getApiErrorMessage } from '@/api'
import { openSharedDialog } from '@/composables/useSharedDialog'
import { useAuthStore, useUserStore } from '@/stores'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'
import type { ThemeSwitcherTheme } from '@layouts/types'
import { useConfirm } from '@/composables/useConfirm'
import { usePWA, type UIMode } from '@/composables/usePWA'
import {
  readThemeCustomizerSettings,
  THEME_CUSTOMIZER_CHANGE_EVENT,
  THEME_CUSTOMIZER_OPEN_EVENT,
  type ThemeCustomizerSettings,
} from '@/composables/useThemeCustomizer'
import { useSystemRestartStatus } from '@/composables/useSystemRestart'
import { useSystemUpdateStatus } from '@/composables/useSystemUpdateStatus'
import { buildUserPermissionContext, hasPermission } from '@/utils/permission'
import type { SystemUpdateItemStatus } from '@/api/types'
import { useNativeGlobalAction, type NativePanelEntry, type NativePanelSource } from '@/native/registry'
import { nativeChromeActive } from '@/native/layout'
import { nativeProfileAvatar } from '@/native/profile'

const AboutDialog = defineAsyncComponent(() => import('@/components/dialog/AboutDialog.vue'))
const CustomCssDialog = defineAsyncComponent(() => import('@/components/dialog/CustomCssDialog.vue'))
const ProgressDialog = defineAsyncComponent(() => import('@/components/dialog/ProgressDialog.vue'))

// 用户与认证 Store
const authStore = useAuthStore()
const userStore = useUserStore()

// 修改密码弹窗状态
const passwordDialog = ref(false)
const currentPassword = ref('')
const newPassword = ref('')
const confirmNewPassword = ref('')
const passwordError = ref('')
const changingPassword = ref(false)
const loggingOut = ref(false)

function openPasswordDialog() {
  showUserMenu.value = false
  currentPassword.value = ''
  newPassword.value = ''
  confirmNewPassword.value = ''
  passwordError.value = ''
  passwordDialog.value = true
}

async function submitChangePassword() {
  if (changingPassword.value) return
  passwordError.value = ''
  if (!currentPassword.value || !newPassword.value) {
    passwordError.value = '请完整填写当前密码和新密码'
    return
  }
  if (newPassword.value.length < 6) {
    passwordError.value = '新密码长度不能少于 6 位'
    return
  }
  if (newPassword.value !== confirmNewPassword.value) {
    passwordError.value = '两次输入的新密码不一致'
    return
  }
  changingPassword.value = true
  try {
    const result = await api.post<{ access_token: string }>(
      'user/password',
      { current_password: currentPassword.value, new_password: newPassword.value },
      { feedback: 'silent' },
    )
    if (result?.access_token) {
      authStore.setToken(result.access_token)
    }
    passwordDialog.value = false
    $toast.success('密码已修改，其他设备会话已失效')
  } catch (error) {
    passwordError.value = getApiErrorMessage(error) || '修改密码失败，请核对当前密码'
  } finally {
    changingPassword.value = false
  }
}

async function handleLogout() {
  if (loggingOut.value) return
  showUserMenu.value = false
  loggingOut.value = true
  try {
    await authStore.logout()
    await router.replace('/login')
  } finally {
    loggingOut.value = false
  }
}
// 国际化
const { t } = useI18n()
// PWA
const { appMode, uiMode, setUIMode } = usePWA()

// 提示框
const $toast = useToast()

// UI模式菜单是否显示
const showUIModeMenu = ref(false)

// 用户头像主菜单是否显示；打开布局级面板前需要主动关闭，避免菜单 overlay 残留。
const showUserMenu = ref(false)
useNativeGlobalAction({
  id: 'profile',
  title: () => t('common.user'),
  icon: 'profile',
  dataAttr: 'native-profile',
  panel: () => nativeProfilePanel(),
  invoke: () => {
    showUserMenu.value = true
  },
})
const userAvatarRef = ref<{ $el: HTMLElement } | null>(null)

// 主题菜单是否显示
const showThemeMenu = ref(false)

// 自定义CSS
const customCSS = ref('')

// 重启轮询控制标识
const restartPollingId = ref<number | null>(null)
const { isRestarting, startSystemRestart, finishSystemRestart } = useSystemRestartStatus()
const {
  status: systemUpdateStatus,
  startPolling: startSystemUpdatePolling,
  stopPolling: stopSystemUpdatePolling,
  requestMenuUpdate,
} = useSystemUpdateStatus()
let progressDialogController: ReturnType<typeof openSharedDialog> | null = null
let customCssDialogController: ReturnType<typeof openSharedDialog> | null = null

// 确认框
const { createConfirm } = useConfirm()

/** 重启恢复后校验登录态并跳转。 */
function resetSession() {
  finishSystemRestart()
  if (restartPollingId.value) {
    clearTimeout(restartPollingId.value)
    restartPollingId.value = null
  }
  void router.push(authStore.token ? '/dashboard' : '/login')
}

/** 打开重启进度共享弹窗。 */
function showRestartProgress() {
  progressDialogController?.close()
  progressDialogController = openSharedDialog(ProgressDialog, { text: t('app.restarting') }, {}, { closeOn: false })
}

/** 关闭重启进度共享弹窗。 */
function closeRestartProgress() {
  progressDialogController?.close()
  progressDialogController = null
}

/** 检测服务状态 */
async function checkServiceStatus(): Promise<boolean> {
  try {
    await api.get<null>('system/ping', { timeout: 3000, feedback: 'silent' })
    return true
  } catch {
    // 探测失败表示服务尚未就绪，交由既有轮询间隔重试。
    return false
  }
}

/** 轮询检测服务恢复状态 */
async function pollServiceStatus() {
  // 如果已经有轮询在运行，先清除
  if (restartPollingId.value) {
    clearTimeout(restartPollingId.value)
    restartPollingId.value = null
  }

  // 最大重试次数（约3分钟）
  const maxRetries = 60
  let retryCount = 0

  const poll = async () => {
    // 如果不在重启状态，停止轮询
    if (!isRestarting.value) {
      return
    }

    retryCount++
    const isServiceUp = await checkServiceStatus()

    if (isServiceUp) {
      // 服务已恢复，重新登录只清理会话，不撤销本机及配对网页的通知绑定。
      finishSystemRestart()
      closeRestartProgress()
      restartPollingId.value = null

      setTimeout(() => {
        resetSession()
      }, 1000)
      return
    }

    if (retryCount >= maxRetries) {
      // 超时未恢复，清理状态并提示用户
      finishSystemRestart()
      closeRestartProgress()
      restartPollingId.value = null
      $toast.error(t('app.restartTimeout'))
      return
    }

    // 继续轮询，每3秒检测一次
    restartPollingId.value = setTimeout(poll, 3000) as unknown as number
  }

  // 开始轮询
  poll()
}

/** 执行重启操作 */
async function restart() {
  if (!canAdmin.value) return

  // 设置重启状态（全局共享，供离线探测和连接提示抑制）
  startSystemRestart()

  // 调用API重启
  try {
    // 显示等待框
    showRestartProgress()
    await api.get<null>('system/restart')
  } catch (error) {
    // 重启失败，清理状态
    finishSystemRestart()
    closeRestartProgress()
    $toast.error(t('app.restartFailed'))
    console.error(error)
    return
  }

  // 重启请求成功，开始轮询检测服务状态
  setTimeout(() => {
    pollServiceStatus()
  }, 5000)
}

/** 显示重启确认对话框 */
async function showRestartDialog() {
  if (!canAdmin.value) return

  const isConfirmed = await createConfirm({
    type: 'warn',
    title: t('app.confirmRestart'),
    content: t('app.restartTip'),
  })

  if (!isConfirmed) return

  await restart()
}

/** 显示关于共享弹窗。 */
function showAboutDialog() {
  if (!canAdmin.value) return

  openSharedDialog(AboutDialog, {}, {}, { closeOn: ['close', 'update:modelValue'] })
}

// 从用户 Store中获取信息
const superUser = computed(() => userStore.superUser)
const userPermissions = computed(() => buildUserPermissionContext(userStore.superUser, userStore.permissions))
const canAdmin = computed(() => hasPermission(userPermissions.value, 'admin'))
const userName = computed(() => userStore.userName)
const avatar = computed(() => userStore.avatar || avatar1)
const userLevel = computed(() => userStore.level)
const nativeAvatar = ref<string>()
// 仅 App 接管后准备原生头像；切换账号、头像或退出时作废迟到的缩略图。
watch(
  [nativeChromeActive, avatar],
  async ([active, reference], _previous, onCleanup) => {
    let stale = false
    onCleanup(() => (stale = true))
    nativeAvatar.value = undefined
    if (!active) return
    const image = await nativeProfileAvatar(reference)
    if (!stale) nativeAvatar.value = image
  },
  { immediate: true },
)
const systemUpdateItems = computed<SystemUpdateItemStatus[]>(() => {
  if (systemUpdateStatus.value?.updates?.length) return systemUpdateStatus.value.updates
  if (!systemUpdateStatus.value) return []
  return [
    {
      type: 'application',
      state: systemUpdateStatus.value.state,
      current_version: systemUpdateStatus.value.current_version,
      version: systemUpdateStatus.value.version,
      frontend_version: systemUpdateStatus.value.frontend_version,
      downloaded_bytes: systemUpdateStatus.value.downloaded_bytes,
      total_bytes: systemUpdateStatus.value.total_bytes,
      progress: systemUpdateStatus.value.progress,
      error: systemUpdateStatus.value.error,
      can_update: systemUpdateStatus.value.can_update,
      can_install: systemUpdateStatus.value.can_install,
    },
  ]
})

const systemUpdateMenuItems = computed(() =>
  systemUpdateItems.value.filter(item => ['available', 'ready'].includes(item.state)),
)

function systemUpdateMenuVersion(item: SystemUpdateItemStatus): string {
  if (item.type === 'application') return item.version || ''
  return [item.auth_version, item.indexer_version].filter(Boolean).join(' / ')
}

function openSystemUpdate(item: SystemUpdateItemStatus) {
  showUserMenu.value = false
  requestMenuUpdate(item.type)
}

watch(
  canAdmin,
  enabled => {
    if (enabled) startSystemUpdatePolling()
    else stopSystemUpdatePolling()
  },
  { immediate: true },
)

// UI模式相关
const uiModes = computed(() => [
  {
    name: 'auto',
    title: t('theme.autoUI'),
    icon: 'mdi-devices',
  },
  {
    name: 'desktop',
    title: t('common.sideNavigation'),
    icon: 'mdi-dock-left',
  },
  {
    name: 'app',
    title: t('common.appNavigation'),
    icon: 'mdi-dock-bottom',
  },
])

/** 更新网页导航偏好，原生容器继续由宿主控制系统导航。 */
function changeUIMode(mode: UIMode) {
  setUIMode(mode)
  showUIModeMenu.value = false
}

// 获取当前UI模式图标
const getUIModeIcon = computed(() => {
  const mode = uiModes.value.find(m => m.name === uiMode.value)
  return mode?.icon || 'mdi-devices'
})

// 主题相关功能
const { global: globalTheme } = useTheme()
const themeCustomizerSettings = ref(readThemeCustomizerSettings())
const currentThemeName = computed(() => themeCustomizerSettings.value.theme)

const themes: ThemeSwitcherTheme[] = [
  { name: 'light', title: t('theme.light'), icon: 'mdi-weather-sunny' },
  { name: 'dark', title: t('theme.dark'), icon: 'mdi-weather-night' },
  { name: 'auto', title: t('theme.auto'), icon: 'mdi-laptop' },
]

function getThemeLayoutTitle(layout: ThemeCustomizerSettings['layout']) {
  switch (layout) {
    case 'collapsed':
      return t('theme.customizer.layoutCollapsed')
    case 'horizontal':
      return t('theme.customizer.layoutHorizontal')
    case 'vertical':
    default:
      return t('theme.customizer.layoutVertical')
  }
}

const currentThemeSummary = computed(() => {
  const themeTitle = themes.find(theme => theme.name === currentThemeName.value)?.title || t('theme.auto')
  const layoutTitle = appMode.value ? '' : getThemeLayoutTitle(themeCustomizerSettings.value.layout)

  if (layoutTitle) return `${themeTitle} · ${layoutTitle}`
  return themeTitle
})

// Ace 跟随 Vuetify 当前生效主题，避免 auto 模式或弹窗打开后切主题时颜色不同步。
const editorTheme = computed(() => (globalTheme.current.value.dark ? 'github_dark' : 'github_light_default'))

/** 同步主题定制面板的选择，不重复提交服务端设置。 */
function handleThemeCustomizerSettingsChange(event: Event) {
  themeCustomizerSettings.value = (event as CustomEvent<ThemeCustomizerSettings>).detail
}

/** 获取自定义 CSS */
async function getCustomCSS() {
  if (!canAdmin.value) return

  try {
    const result = await api.get<{ value?: string }>('system/setting/UserCustomCSS')
    if (result.value) {
      customCSS.value = result.value
      if (customCSS.value) {
        const style = document.createElement('style')
        style.innerHTML = result.value
        document.head.appendChild(style)
      }
    }
  } catch (error) {
    console.error(error)
  }
}

/** 打开自定义 CSS 共享弹窗。 */
function showCustomCssDialog() {
  if (!canAdmin.value) return

  customCssDialogController?.close()
  customCssDialogController = openSharedDialog(
    CustomCssDialog,
    {
      css: customCSS.value,
      editorTheme: editorTheme.value,
    },
    {
      save: saveCustomCSS,
    },
    { closeOn: ['close', 'update:modelValue'] },
  )
}

// 共享弹窗打开后也要同步主题变化，否则 Ace 会停留在打开时的配色。
watch(editorTheme, theme => {
  customCssDialogController?.updateProps({ editorTheme: theme })
})

/** 从用户菜单打开主题定制器，原生套壳显示明暗与主色选择。 */
function showThemeCustomizerDrawer() {
  showUserMenu.value = false
  showThemeMenu.value = false

  // 主题定制器由 DefaultLayout 统一挂载
  window.dispatchEvent(new CustomEvent(THEME_CUSTOMIZER_OPEN_EVENT))
}

/** 保存自定义 CSS。 */
async function saveCustomCSS(css: string) {
  if (!canAdmin.value) return

  customCSS.value = css
  try {
    await api.post<null>('system/setting/UserCustomCSS', css, {
      headers: {
        'Content-Type': 'text/plain',
      },
    })

    customCssDialogController?.close()
    customCssDialogController = null
    $toast.success(t('theme.customCssSaveSuccess'))
  } catch {
    console.error(t('theme.customCssSaveFailed'))
  }
}

/** 原生用户菜单只投影当前权限下的项目，设置弹窗仍由现有组件处理。 */
function nativeProfilePanel(): NativePanelSource {
  const account: NativePanelEntry[] = []
  if (canAdmin.value) {
    account.push({
      id: 'settings',
      title: t('user.systemSettings'),
      icon: 'mdi-cog-outline',
      invoke: () => {
        void router.push('/setting')
      },
    })
  }
  const themeItems: NativePanelEntry[] = [
    {
      id: 'customizer',
      title: t('common.theme'),
      subtitle: t(`theme.${currentThemeName.value}`),
      icon: 'mdi-tune',
      invoke: showThemeCustomizerDrawer,
    },
  ]
  return {
    title: t('common.user'),
    profile: {
      name: userName.value,
      detail: superUser.value ? t('user.admin') : t('user.normal'),
      image: nativeAvatar.value,
    },
    sections: [
      { id: 'account', items: account },
      // 明暗与主色放在同组，不重复显示主题分类标题。
      {
        id: 'preferences',
        items: [...themeItems],
      },
    ],
  }
}

// 获取当前主题图标
const getThemeIcon = computed(() => {
  const theme = themes.find(t => t.name === currentThemeName.value)
  return theme?.icon || 'mdi-laptop'
})

onMounted(() => {
  if (canAdmin.value) getCustomCSS()
  window.addEventListener(THEME_CUSTOMIZER_CHANGE_EVENT, handleThemeCustomizerSettingsChange)
})

// 组件卸载时清理轮询
onUnmounted(() => {
  // 清理重启轮询
  if (restartPollingId.value) {
    clearTimeout(restartPollingId.value)
    restartPollingId.value = null
  }
  finishSystemRestart()
  if (canAdmin.value) stopSystemUpdatePolling()
  closeRestartProgress()
  customCssDialogController?.close()
  window.removeEventListener(THEME_CUSTOMIZER_CHANGE_EVENT, handleThemeCustomizerSettingsChange)
})
</script>

<template>
  <VAvatar
    ref="userAvatarRef"
    class="cursor-pointer ms-3 border"
    color="primary"
    variant="tonal"
    role="button"
    tabindex="0"
    aria-haspopup="menu"
    :aria-label="t('common.userMenu')"
    :aria-expanded="showUserMenu"
    @contextmenu.prevent="showUserMenu = true"
    @keydown.enter.prevent="showUserMenu = true"
    @keydown.space.prevent="showUserMenu = true"
  >
    <VImg :src="avatar" alt="" />

    <VMenu
      v-model="showUserMenu"
      :activator="nativeChromeActive ? '[data-menu-activator=native-profile]' : 'parent'"
      width="15rem"
      location="bottom end"
      offset="14px"
      class="user-menu user-profile-menu"
      :close-on-content-click="true"
      scrim
    >
      <VList class="pt-0">
        <!-- 👉 User Avatar & Name -->
        <VListItem class="py-4" bg-color="primary" bg-opacity="0.05">
          <template #prepend>
            <VAvatar size="60" color="primary" rounded="sm" class="border-2 border-opacity-10">
              <VImg :src="avatar" />
            </VAvatar>
          </template>
          <div>
            <span class="text-primary text-sm font-medium d-block">
              {{ superUser ? t('user.admin') : t('user.normal') }}
            </span>
            <span class="text-high-emphasis text-lg font-weight-bold">
              {{ userName }}
            </span>
          </div>
        </VListItem>
        <VDivider class="mb-2" />
        <div class="px-2">
          <VListItem v-if="canAdmin" link @click="router.push('/setting')" class="mb-1 rounded-lg" hover>
            <template #prepend>
              <VIcon icon="mdi-cog-outline" />
            </template>
            <VListItemTitle>{{ t('user.systemSettings') }}</VListItemTitle>
          </VListItem>

          <!-- 👉 UI模式设置 - 使用嵌套菜单 -->
          <VMenu
            class="user-profile-menu"
            location="end"
            offset-x
            width="15rem"
            v-model="showUIModeMenu"
            :close-on-content-click="true"
          >
            <template v-slot:activator="{ props: menuProps }">
              <VListItem v-bind="menuProps" class="mb-1 rounded-lg" hover>
                <template #prepend>
                  <VIcon :icon="getUIModeIcon" />
                </template>
                <VListItemTitle>{{ t('common.uiMode') }}</VListItemTitle>
                <VListItemSubtitle>
                  {{ uiModes.find(m => m.name === uiMode)?.title || t('theme.autoUI') }}
                </VListItemSubtitle>
                <template #append>
                  <VIcon icon="mdi-chevron-right" size="small" />
                </template>
              </VListItem>
            </template>
            <VList>
              <VListItem
                v-for="mode in uiModes"
                :key="mode.name"
                @click="changeUIMode(mode.name as UIMode)"
                :active="uiMode === mode.name"
                class="mb-1"
              >
                <template #prepend>
                  <VIcon :icon="mode.icon" />
                </template>
                <VListItemTitle>{{ mode.title }}</VListItemTitle>
                <template #append v-if="uiMode === mode.name">
                  <VIcon icon="mdi-check" color="primary" size="small" />
                </template>
              </VListItem>
            </VList>
          </VMenu>

          <!-- 👉 主题设置 - 使用嵌套菜单 -->
          <VMenu
            class="user-profile-menu"
            location="end"
            offset-x
            width="15rem"
            v-model="showThemeMenu"
            :close-on-content-click="true"
          >
            <template v-slot:activator="{ props: menuProps }">
              <VListItem v-bind="menuProps" class="mb-1 rounded-lg" hover>
                <template #prepend>
                  <VIcon :icon="getThemeIcon" />
                </template>
                <VListItemTitle>{{ t('common.theme') }}</VListItemTitle>
                <VListItemSubtitle>
                  {{ currentThemeSummary }}
                </VListItemSubtitle>
                <template #append>
                  <VIcon icon="mdi-chevron-right" size="small" />
                </template>
              </VListItem>
            </template>
            <VList>
              <VListItem @click="showThemeCustomizerDrawer">
                <template #prepend>
                  <VIcon icon="mdi-tune-variant" />
                </template>
                <VListItemTitle>{{ t('theme.customizer.title') }}</VListItemTitle>
                <template #append>
                  <VIcon icon="mdi-chevron-right" size="small" />
                </template>
              </VListItem>

              <VDivider v-if="canAdmin" class="my-2" />

              <VListItem v-if="canAdmin" @click="showCustomCssDialog">
                <template #prepend>
                  <VIcon icon="mdi-palette" />
                </template>
                <VListItemTitle>{{ t('theme.custom') }}</VListItemTitle>
                <template #append>
                  <VIcon icon="mdi-chevron-right" size="small" />
                </template>
              </VListItem>
            </VList>
          </VMenu>

          <VDivider class="my-2" />

          <VListItem link class="mb-1 rounded-lg" hover @click="openPasswordDialog">
            <template #prepend>
              <VIcon icon="mdi-lock-reset" />
            </template>
            <VListItemTitle>修改密码</VListItemTitle>
          </VListItem>

          <VListItem link class="rounded-lg text-error" hover :disabled="loggingOut" @click="handleLogout">
            <template #prepend>
              <VIcon icon="mdi-logout" color="error" />
            </template>
            <VListItemTitle>{{ t('app.logout') }}</VListItemTitle>
          </VListItem>
        </div>
      </VList>
    </VMenu>
    <!-- !SECTION -->

    <VDialog v-model="passwordDialog" max-width="440">
      <VCard>
        <VCardTitle>修改登录密码</VCardTitle>
        <VCardText>
          <p class="text-caption text-medium-emphasis mb-3">
            修改密码后，其他设备上的历史登录会话将立即失效。
          </p>
          <VForm @submit.prevent="submitChangePassword">
            <VTextField
              v-model="currentPassword"
              label="当前密码"
              type="password"
              variant="outlined"
              density="compact"
              autocomplete="current-password"
              class="mb-3"
            />
            <VTextField
              v-model="newPassword"
              label="新密码（至少 6 位）"
              type="password"
              variant="outlined"
              density="compact"
              autocomplete="new-password"
              class="mb-3"
            />
            <VTextField
              v-model="confirmNewPassword"
              label="确认新密码"
              type="password"
              variant="outlined"
              density="compact"
              autocomplete="new-password"
            />
            <VAlert v-if="passwordError" type="error" variant="tonal" density="compact" class="mt-3">
              {{ passwordError }}
            </VAlert>
          </VForm>
        </VCardText>
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" :disabled="changingPassword" @click="passwordDialog = false">取消</VBtn>
          <VBtn color="primary" variant="flat" :loading="changingPassword" @click="submitChangePassword">保存</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </VAvatar>
</template>

<style lang="scss" scoped>
.v-list-item__prepend {
  min-inline-size: 24px !important;
}
</style>
