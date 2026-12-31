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
const models = ref<string[]>([])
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
const baseProblem = computed(() => {
  const input = base.value.trim()
  if (!input) return '请先填写 Base URL。'
  try {
    const url = new URL(input)
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
    if (url.username || url.password || url.search || url.hash || /[\s\\?#]/.test(input))
      return '地址中请勿包含账号、密码、空格、查询参数或片段。'
    if (url.protocol !== 'https:' && url.protocol !== 'http:') return '接口地址仅支持 HTTP 或 HTTPS。'
    const key = secret.value.trim()
    if (/\s/.test(key)) return 'API Key 不能包含空格或换行，请只填写密钥。'
    const reuseSaved = !!saved.value?.has_key && input === saved.value.base_url
    if (!local && !key && !reuseSaved) return '远程服务需要 API Key。'
    return ''
  } catch {
    return '请填写完整的 Base URL，例如 https://api.openai.com/v1。'
  }
})
const problem = computed(() => {
  if (!base.value.trim() || !model.value.trim()) return '请填写 Base URL 和模型名称。'
  try {
    const url = new URL(base.value.trim())
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
    if (url.username || url.password || url.search || url.hash || /[\s\\?#]/.test(base.value.trim()))
      return '地址中请勿包含账号、密码、空格、查询参数或片段。'
    if (url.protocol !== 'https:' && url.protocol !== 'http:') return '接口地址仅支持 HTTP 或 HTTPS。'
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
const confirmRemove = ref(false)
async function run(action: 'load' | 'save' | 'remove' | 'test' | 'models') {
  if (busy.value) return
  if (action === 'remove') {
    if (!confirmRemove.value) {
      confirmRemove.value = true
      return
    }
    confirmRemove.value = false
  }
  error.value = message.value = ''
  busy.value = action
  try {
    if (action === 'load') {
      await refresh()
      return
    }
    if (action === 'models') {
      if (baseProblem.value) {
        error.value = baseProblem.value
        return
      }
      const key = secret.value.trim()
      const list = await api.post<string[]>(
        'manga/health/ai/models',
        { base_url: base.value.trim(), ...(key ? { api_key: key } : {}) },
        { feedback: 'silent', timeout: 25000 },
      )
      models.value = Array.isArray(list) ? list : []
      if (models.value.length && !model.value.trim()) model.value = models.value[0]
      message.value = models.value.length
        ? `已拉取 ${models.value.length} 个可用模型，可直接从下拉列表选择。`
        : '接口已响应，但未返回可用模型。'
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
        : action === 'models'
          ? '拉取模型列表失败，请检查地址、密钥及服务是否支持 /models 接口。'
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
  ([nextBase], [prevBase]) => {
    if (nextBase !== prevBase) models.value = []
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
      <p v-if="message" role="status" class="text-body-2 mb-4">{{ message }}</p>
      <form v-if="saved" class="model-form" @submit.prevent="run('save')">
        <VTextField
          v-model="base"
          label="Base URL · 接口地址"
          :disabled="!!busy"
          placeholder="https://api.openai.com/v1"
          variant="outlined"
          :hint="base.trim() ? '请求地址：' + endpoint : '请包含服务商要求的版本路径，例如 /v1。'"
        />
        <VCombobox
          v-model="model"
          :items="models"
          label="Model · 模型名称"
          :disabled="!!busy"
          placeholder="填写或选择服务商提供的模型 ID"
          variant="outlined"
          :hint="models.length > 0 ? `已拉取 ${models.length} 个模型，可直接输入或从下拉列表选择。` : undefined"
          :hide-details="models.length === 0"
        />
        <VTextField
          v-model="secret"
          label="API Key · 密钥"
          :disabled="!!busy"
          :type="visible ? 'text' : 'password'"
          autocomplete="new-password"
          :append-inner-icon="visible ? 'mdi-eye-off-outline' : 'mdi-eye-outline'"
          @click:append-inner="visible = !visible"
          :hint="saved.has_key ? '已配置，留空保留原密钥。' : '只填密钥，不需要 Bearer 前缀。本机服务可留空。'"
          variant="outlined"
        />
        <div v-if="problem" class="text-body-2 text-medium-emphasis">{{ problem }}</div>
        <div class="d-flex flex-wrap gap-3">
          <VBtn type="submit" :loading="busy === 'save'" :disabled="!!busy || !!problem || !changed">保存配置</VBtn>
          <VBtn
            type="button"
            variant="tonal"
            :disabled="!!busy || !!baseProblem"
            :loading="busy === 'models'"
            @click="run('models')"
            >拉取模型</VBtn
          >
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
            :variant="confirmRemove ? 'flat' : 'text'"
            :disabled="!!busy"
            @click="run('remove')"
            >{{ confirmRemove ? '确认移除？' : '移除密钥' }}</VBtn
          >
          <VBtn v-if="confirmRemove" type="button" variant="text" @click="confirmRemove = false">取消</VBtn>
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
