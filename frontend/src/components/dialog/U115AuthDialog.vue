<script lang="ts" setup>
import { manageStorage } from '@/api/manage'
import { useI18n } from 'vue-i18n'
import { useDisplay } from 'vuetify'

import QRCode from 'qrcode'

// 常量定义

const POLL_INTERVAL = 2000
const AUTH_STATUS_SUCCESS = 2

// 显示器宽度
const display = useDisplay()

// 多语言支持
const { t } = useI18n()

// Props 定义
const props = defineProps({
  conf: {
    type: Object as PropType<Record<string, unknown>>,
    required: true,
  },
  storage: { type: String, default: 'u115' },
})

// Events 定义
const emit = defineEmits(['done', 'close'])

// 响应式状态
const qrImage = ref('')
const loading = ref(false)
const text = ref('')
const alertType = ref<'success' | 'info' | 'error' | 'warning'>('info')

let pollTimer: NodeJS.Timeout | undefined
let disposed = false
let authGeneration = 0
let authController = new AbortController()

/** 撤销当前代次的请求和轮询。 */
function cleanup() {
  authGeneration++
  authController.abort()
  authController = new AbortController()
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = undefined
  }
  qrImage.value = ''
}

/** 更新当前会话的授权提示。 */
function setMessage(type: typeof alertType.value, message: string) {
  alertType.value = type
  text.value = message
}

/** 完成当前账号授权，阻止重复完成或迟到操作。 */
function handleDone() {
  if (disposed) return
  disposed = true
  cleanup()
  emit('done')
}

/** 重置精确账号，忽略关闭或切换后的回执。 */
async function handleReset() {
  if (disposed) return
  cleanup()
  loading.value = true
  const generation = authGeneration
  try {
    await manageStorage(props.storage, 'reset_config', {}, { feedback: 'silent', signal: authController.signal })
    if (disposed || generation !== authGeneration) return
    setMessage('success', t('dialog.u115Auth.authSuccess'))
    handleDone()
  } catch (error) {
    if (disposed || generation !== authGeneration) return
    console.error('Reset failed:', error)
    setMessage('error', error instanceof Error ? error.message : t('dialog.u115Auth.authFailed'))
  } finally {
    if (generation === authGeneration) loading.value = false
  }
}

/** 由当前存储实例申请扫码内容，二维码只在浏览器本地绘制。 */
async function fetchQrCode() {
  if (disposed) return
  const generation = authGeneration
  loading.value = true
  try {
    const { codeContent } = await manageStorage<{ codeContent: string }>(
      props.storage,
      'generate_qrcode',
      {},
      { feedback: 'silent', signal: authController.signal },
    )
    if (disposed || generation !== authGeneration) return
    if (!codeContent) throw new Error(t('dialog.u115Auth.authFailed'))
    const image = await QRCode.toDataURL(codeContent, { width: 240, margin: 4 })
    if (disposed || generation !== authGeneration) return
    qrImage.value = image
    setMessage('info', t('dialog.u115Auth.scan'))
    pollTimer = setTimeout(checkAuthStatus, POLL_INTERVAL)
  } catch (error) {
    if (disposed || generation !== authGeneration) return
    setMessage('error', error instanceof Error ? error.message : t('dialog.u115Auth.authFailed'))
  } finally {
    if (generation === authGeneration) loading.value = false
  }
}

/** 轮询当前授权会话；关闭和实例切换后不能接纳旧状态。 */
async function checkAuthStatus() {
  if (disposed) return
  const generation = authGeneration
  try {
    const result = await manageStorage<{ status: number; tip?: string }>(
      props.storage,
      'check_login',
      {},
      { feedback: 'silent', signal: authController.signal },
    )
    if (disposed || generation !== authGeneration) return
    const { status, tip } = result

    if (status === AUTH_STATUS_SUCCESS) {
      // 授权成功
      setMessage('success', t('dialog.u115Auth.authSuccess'))
      handleDone()
      return
    }

    if (status < 0) {
      // 授权失败或过期
      setMessage('error', tip || t('dialog.u115Auth.authFailed'))
      cleanup()
      return
    }

    if (status === 1) setMessage('info', t('dialog.u115Auth.confirm'))
  } catch (error) {
    if (disposed || generation !== authGeneration) return
    setMessage('error', error instanceof Error ? error.message : t('dialog.u115Auth.authFailed'))
    cleanup()
    return
  }

  // 继续轮询
  pollTimer = setTimeout(checkAuthStatus, POLL_INTERVAL)
}

/** 关闭弹窗并释放授权资源。 */
function handleClose() {
  disposed = true
  cleanup()
  emit('close')
}

/** 实例切换或刷新时开启独立扫码会话。 */
function startSession(): void {
  cleanup()
  disposed = false

  text.value = ''
  alertType.value = 'info'
  void fetchQrCode()
}

watch(() => props.storage, startSession)
onMounted(startSession)

onBeforeUnmount(() => {
  disposed = true
  cleanup()
})
</script>

<template>
  <VDialog width="40rem" scrollable :fullscreen="!display.mdAndUp.value">
    <VCard>
      <VDialogCloseBtn @click="handleClose" />

      <VCardItem>
        <template #prepend>
          <VIcon icon="mdi-shield-key" class="me-2" />
        </template>
        <VCardTitle>
          {{ t('dialog.u115Auth.loginTitle') }}
        </VCardTitle>
      </VCardItem>

      <VDivider />

      <VCardText class="pt-2 flex flex-col items-center justify-center">
        <VProgressCircular v-if="loading" indeterminate color="primary" />
        <img v-else-if="qrImage" :src="qrImage" :alt="t('dialog.u115Auth.scan')" width="240" height="240" />

        <!-- 状态提示 -->
        <div v-if="text" class="w-full">
          <VAlert variant="tonal" :type="alertType" :text="text" class="my-4 text-center">
            <template #prepend />
          </VAlert>
        </div>
      </VCardText>

      <VCardActions class="app-dialog-actions">
        <VBtn color="error" variant="tonal" prepend-icon="mdi-restore" :disabled="loading" @click="handleReset">
          {{ t('dialog.u115Auth.reset') }}
        </VBtn>

        <VSpacer />

        <VBtn color="primary" variant="flat" prepend-icon="mdi-refresh" :disabled="loading" @click="startSession">{{
          t('dialog.u115Auth.refresh')
        }}</VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>
