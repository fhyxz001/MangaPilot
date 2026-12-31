<script setup lang="ts">
import api from '@/api'

/** 仅在进入 AI 标签时读取，服务端不返回密钥原文。 */
const props = defineProps<{ active: boolean }>()
interface ModelInfo {
  base_url: string
  model: string
  has_key: boolean
}
const saved = ref<ModelInfo>()
const base = ref('')
const model = ref('')
const secret = ref('')
const visible = ref(false)
const busy = ref('')
const error = ref('')
const message = ref('')
const changed = computed(
  () =>
    base.value.trim() !== saved.value?.base_url || model.value.trim() !== saved.value?.model || !!secret.value.trim(),
)
const endpoint = computed(() => {
  const input = base.value.trim()
  let end = input.length
  while (end && input[end - 1] === '/') end--
  const value = input.slice(0, end)
  return value.endsWith('/chat/completions') ? value : value + '/chat/completions'
})
const problem = computed(() => {
  if (!base.value.trim() || !model.value.trim()) return '请填写 Base URL 和模型名称。'
  try {
    const url = new URL(base.value.trim())
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
    if (url.username || url.password || url.search || url.hash || /[\s\\?#]/.test(base.value.trim()))
      return '地址中请勿包含账号、密码、空格、查询参数或片段。'
    if (url.protocol !== 'https:' && !(local && url.protocol === 'http:'))
      return '远程服务请使用 HTTPS，仅本机允许 HTTP。'
    if (saved.value?.has_key && base.value.trim() !== saved.value.base_url)
      return '更换地址前，请先移除旧密钥，再填写新服务的密钥。'
    if (!local && !secret.value.trim() && !saved.value?.has_key) return '远程服务需要 API Key。'
    if (/\s/.test(secret.value.trim())) return 'API Key 不能包含空格或换行，请只填写密钥。'
    return ''
  } catch {
    return '请填写完整的 Base URL，例如 https://api.openai.com/v1。'
  }
})
async function refresh() {
  const info = await api.get<ModelInfo>('manga/health/ai', { feedback: 'silent' })
  saved.value = info
  base.value = info.base_url
  model.value = info.model
  secret.value = ''
  visible.value = false
}
async function run(action: 'load' | 'save' | 'remove' | 'test') {
  if (busy.value) return
  if (action === 'remove' && !window.confirm('确认从服务器移除已保存的 API Key？远程 AI 识别将暂停。')) return
  error.value = message.value = ''
  busy.value = action
  try {
    if (action === 'load') {
      await refresh()
      return
    }
    if (action === 'test') {
      await api.post('manga/health/ai/test', {}, { feedback: 'silent', timeout: 45000 })
      message.value = '测试通过，模型已正确返回文件名识别结果。'
      return
    }
    if (action === 'save' && problem.value) {
      error.value = problem.value
      return
    }
    const key = secret.value.trim()
    const payload =
      action === 'remove'
        ? { LLM_API_KEY: null }
        : { LLM_BASE_URL: base.value.trim(), LLM_MODEL: model.value.trim(), ...(key ? { LLM_API_KEY: key } : {}) }
    await api.post('system/env', payload, { feedback: 'silent' })
    secret.value = ''
    visible.value = false
    await refresh()
    message.value = action === 'remove' ? '密钥已移除。' : 'AI 配置已保存，可测试连接。'
  } catch {
    error.value =
      action === 'test'
        ? '测试失败，请检查地址、模型名、密钥及服务是否支持 Chat Completions。'
        : action === 'load'
          ? '读取 AI 配置失败，请重试。'
          : '保存或重新读取失败，请检查配置目录权限、环境变量或 Secret 文件，刷新后核对。'
  } finally {
    busy.value = ''
  }
}
watch(
  () => props.active,
  active => {
    if (active && !saved.value) void run('load')
    if (!active) {
      secret.value = ''
      visible.value = false
    }
  },
  { immediate: true },
)
watch(
  [base, model, secret],
  () => {
    message.value = error.value = ''
  },
  { flush: 'sync' },
)
</script>
<template>
  <VCard :loading="!!busy" class="pa-2">
    <VCardTitle>AI 配置</VCardTitle>
    <VCardText>
      <p class="mb-5">用于漫画文件名辅助识别。支持 OpenAI 兼容的 Chat Completions 接口，保存时不会发起模型请求。</p>
      <VAlert v-if="error" role="alert" type="error" variant="tonal" class="mb-4"
        >{{ error }} <VBtn v-if="!saved" variant="text" @click="run('load')">重试</VBtn></VAlert
      >
      <VAlert v-if="message" role="status" type="success" variant="tonal" class="mb-4">{{ message }}</VAlert>
      <form v-if="saved" class="model-form" @submit.prevent="run('save')">
        <VTextField
          v-model="base"
          label="Base URL · 接口地址"
          :disabled="!!busy"
          placeholder="https://api.openai.com/v1"
          variant="outlined"
          persistent-hint
          :hint="base.trim() ? '请求地址：' + endpoint : '请包含服务商要求的版本路径，例如 /v1。'"
        />
        <VTextField
          v-model="model"
          label="Model · 模型名称"
          :disabled="!!busy"
          placeholder="填写服务商提供的模型 ID"
          variant="outlined"
          hide-details
        />
        <VTextField
          v-model="secret"
          label="API Key · 密钥"
          :disabled="!!busy"
          :type="visible ? 'text' : 'password'"
          autocomplete="new-password"
          :append-inner-icon="visible ? 'mdi-eye-off-outline' : 'mdi-eye-outline'"
          @click:append-inner="visible = !visible"
          persistent-hint
          :hint="saved.has_key ? '已配置，留空保留原密钥。' : '只填密钥，不需要 Bearer 前缀。本机服务可留空。'"
          variant="outlined"
        />
        <div v-if="problem" class="text-body-2 text-medium-emphasis">{{ problem }}</div>
        <div class="d-flex flex-wrap gap-3">
          <VBtn type="submit" :loading="busy === 'save'" :disabled="!!busy || !!problem || !changed">保存配置</VBtn>
          <VBtn
            type="button"
            variant="tonal"
            :disabled="!!busy || changed || !!problem"
            :loading="busy === 'test'"
            @click="run('test')"
            >测试连接</VBtn
          >
          <VBtn
            v-if="saved.has_key"
            type="button"
            color="error"
            variant="text"
            :disabled="!!busy"
            @click="run('remove')"
            >移除密钥</VBtn
          >
        </div>
        <p class="text-body-2 text-medium-emphasis">
          测试使用已保存的配置，仅发送虚构文件名「星海 第02卷.cbz」，可能产生少量费用。由 Docker 环境变量或 Secret
          文件管理的字段需在部署端修改。
        </p>
      </form>
    </VCardText>
  </VCard>
</template>
<style scoped>
.model-form {
  display: grid;
  gap: 20px;
  max-inline-size: 720px;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}
</style>
