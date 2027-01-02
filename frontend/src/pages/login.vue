<script setup lang="ts">
import { useTheme } from 'vuetify'
import router from '@/router'
import api, { getApiErrorMessage } from '@/api'
import ThemeLogoMark from '@/components/misc/ThemeLogoMark.vue'
import { useAuthStore, useUserStore } from '@/stores'
import { getInitializationStatus, markInitialized } from '@/utils/initialization'

interface AuthSessionResponse {
  access_token: string
  token_type: string
  user: {
    id: number
    name: string
    avatar?: string | null
    is_superuser?: boolean
    permissions?: Record<string, unknown>
  }
}

const theme = useTheme()
const authStore = useAuthStore()
const userStore = useUserStore()

const loadingStatus = ref(true)
const initialized = ref(true)
const username = ref('admin')
const password = ref('')
const confirmPassword = ref('')
const remember = ref(authStore.remember)
const showPassword = ref(false)
const submitting = ref(false)
const errorMessage = ref('')

const themeClass = computed(() => `login-page--${theme.global.name.value}`)

async function loadStatus() {
  loadingStatus.value = true
  errorMessage.value = ''
  try {
    const status = await getInitializationStatus(true)
    initialized.value = status.initialized
    if (!status.initialized) {
      username.value = status.configuredUsername || 'admin'
    }
  } catch {
    await router.replace('/service-status')
  } finally {
    loadingStatus.value = false
  }
}

async function submit() {
  if (submitting.value) return
  errorMessage.value = ''
  const cleanName = username.value.trim()
  if (!cleanName) {
    errorMessage.value = '请输入用户名'
    return
  }
  if (!password.value) {
    errorMessage.value = '请输入密码'
    return
  }
  if (!initialized.value) {
    if (password.value.length < 6) {
      errorMessage.value = '管理员密码长度不能少于 6 位'
      return
    }
    if (password.value !== confirmPassword.value) {
      errorMessage.value = '两次输入的密码不一致'
      return
    }
  }

  submitting.value = true
  try {
    const endpoint = initialized.value ? 'user/login' : 'user/setup'
    const payload = initialized.value
      ? { username: cleanName, password: password.value, remember: remember.value }
      : { username: cleanName, password: password.value }
    const result = await api.post<AuthSessionResponse>(endpoint, payload, { feedback: 'silent' })
    markInitialized()
    authStore.login({
      token: result.access_token,
      remember: initialized.value ? remember.value : true,
    })
    userStore.applyUser(result.user)
    const target =
      authStore.originalPath && !authStore.originalPath.startsWith('/login') ? authStore.originalPath : '/dashboard'
    authStore.setOriginalPath(null)
    await router.replace(target)
  } catch (error) {
    errorMessage.value =
      getApiErrorMessage(error) || (initialized.value ? '登录失败，请核对用户名和密码' : '初始化账号失败，请重试')
  } finally {
    submitting.value = false
  }
}

onMounted(loadStatus)
</script>

<template>
  <main class="login-page" :class="themeClass">
    <div class="login-page__ambient login-page__ambient--one" aria-hidden="true" />
    <div class="login-page__ambient login-page__ambient--two" aria-hidden="true" />

    <section class="login-shell" aria-labelledby="login-heading">
      <VCard class="login-card" elevation="0">
        <div class="login-card__topline" aria-hidden="true" />
        <div class="login-brand">
          <ThemeLogoMark class="login-brand__logo" decorative />
          <div class="login-brand__kicker">MangaPilot</div>
        </div>

        <div v-if="loadingStatus" class="d-flex flex-column align-center py-8 ga-3">
          <VProgressCircular indeterminate color="primary" :size="28" :width="2" />
          <span class="text-body-2 text-medium-emphasis">正在连接服务…</span>
        </div>

        <template v-else>
          <h1 id="login-heading" class="login-title">
            {{ initialized ? '欢迎回来' : '首次启动 · 创建管理员账号' }}
          </h1>
          <p class="login-subtitle">
            {{
              initialized
                ? '登录后即可访问漫画书架、阅读进度与站点设置。'
                : '请为本机实例设置管理员用户名和登录密码（至少 6 位）。密码将以加盐哈希保存在数据库中。'
            }}
          </p>

          <VAlert v-if="errorMessage" type="error" variant="tonal" density="compact" class="mb-4">
            {{ errorMessage }}
          </VAlert>

          <VForm @submit.prevent="submit">
            <VTextField
              v-model="username"
              label="用户名"
              prepend-inner-icon="mdi-account-outline"
              variant="outlined"
              density="comfortable"
              autocomplete="username"
              :disabled="submitting"
              class="mb-3"
              autofocus
            />

            <VTextField
              v-model="password"
              :label="initialized ? '密码' : '管理员密码'"
              :type="showPassword ? 'text' : 'password'"
              prepend-inner-icon="mdi-lock-outline"
              :append-inner-icon="showPassword ? 'mdi-eye-off-outline' : 'mdi-eye-outline'"
              variant="outlined"
              density="comfortable"
              :autocomplete="initialized ? 'current-password' : 'new-password'"
              :disabled="submitting"
              class="mb-3"
              @click:append-inner="showPassword = !showPassword"
            />

            <VTextField
              v-if="!initialized"
              v-model="confirmPassword"
              label="确认密码"
              :type="showPassword ? 'text' : 'password'"
              prepend-inner-icon="mdi-lock-check-outline"
              variant="outlined"
              density="comfortable"
              autocomplete="new-password"
              :disabled="submitting"
              class="mb-3"
            />

            <VCheckbox
              v-if="initialized"
              v-model="remember"
              label="保持登录"
              density="compact"
              hide-details
              class="mb-4"
            />

            <VBtn
              type="submit"
              color="primary"
              variant="flat"
              size="large"
              block
              :loading="submitting"
              class="mt-2"
            >
              {{ initialized ? '登录' : '完成初始化并进入' }}
            </VBtn>
          </VForm>
        </template>
      </VCard>

      <p class="login-copyright">MangaPilot · {{ new Date().getFullYear() }}</p>
    </section>
  </main>
</template>

<style lang="scss" scoped>
.login-page {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  inline-size: 100%;
  min-block-size: 100dvh;
  padding: clamp(1rem, 4vw, 2.5rem);
  overflow: hidden;
  background: var(--mp-svc-page-bg, rgb(var(--v-theme-background)));
  color: rgb(var(--v-theme-on-surface));
  isolation: isolate;
}

.login-page__ambient {
  position: absolute;
  z-index: -1;
  border-radius: 999px;
  pointer-events: none;
}

.login-page__ambient--one {
  inset-block-start: -18rem;
  inset-inline-start: -14rem;
  inline-size: 38rem;
  block-size: 38rem;
  background: radial-gradient(circle, rgba(var(--v-theme-primary), 0.16), transparent 68%);
}

.login-page__ambient--two {
  inset-inline-end: -12rem;
  inset-block-end: -24rem;
  inline-size: 42rem;
  block-size: 42rem;
  background: radial-gradient(circle, rgba(var(--v-theme-info), 0.13), transparent 66%);
}

.login-shell {
  inline-size: 100%;
  max-inline-size: 420px;
}

.login-card {
  position: relative;
  overflow: hidden;
  padding: clamp(1.5rem, 4vw, 2.25rem);
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  border-radius: 1rem;
  background: rgba(var(--v-theme-surface), 0.92);
  backdrop-filter: blur(14px);
}

.login-card__topline {
  position: absolute;
  inset-block-start: 0;
  inset-inline: 0;
  block-size: 3px;
  background: linear-gradient(90deg, rgb(var(--v-theme-primary)), rgb(var(--v-theme-info)));
}

.login-brand {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-block-end: 1.25rem;
}

.login-brand__logo {
  inline-size: 36px;
  block-size: 36px;
}

.login-brand__kicker {
  font-size: 1.05rem;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.login-title {
  margin: 0 0 0.4rem;
  font-size: 1.35rem;
  font-weight: 700;
  line-height: 1.3;
}

.login-subtitle {
  margin: 0 0 1.35rem;
  font-size: 0.875rem;
  line-height: 1.55;
  color: rgba(var(--v-theme-on-surface), 0.68);
}

.login-copyright {
  margin: 1.25rem 0 0;
  text-align: center;
  font-size: 0.75rem;
  color: rgba(var(--v-theme-on-surface), 0.5);
}
</style>
