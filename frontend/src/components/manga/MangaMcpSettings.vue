<script setup lang="ts">
/** 设置页只持有令牌元数据；签发时的明文不写入浏览器存储。 */
interface TokenInfo {
  key_id: string
  name: string
  read_only: boolean
  key_prefix: string
  last_used_at: number | null
}
interface Settings {
  enabled: boolean
  tokens: TokenInfo[]
}
interface AuditEntry {
  timestamp: string
  key_id: string | null
  tool_name: string
  input_summary: string
  outcome: string
  duration_ms: number
}

const props = defineProps<{ active: boolean }>()
const endpoint = `${window.location.origin}/api/v1/manga-mcp`
const settings = ref<Settings>()
const log = ref<AuditEntry[]>([])
const name = ref('')
const readOnly = ref(true)
const secret = ref('')
const busy = ref(false)
const error = ref('')
const outcome: Record<string, string> = {
  executed: '成功',
  accepted: '已接收',
  failed: '失败',
  denied_read_only: '权限不足',
  http_401: '令牌无效',
  http_403: '拒绝访问',
  http_404: '服务已关闭',
  http_429: '请求过多',
}

/** 管理接口拒绝 Bearer；不经过全局请求拦截器，避免占位令牌及响应缓存。 */
async function request<T>(path: string, method = 'GET', body?: object): Promise<T> {
  const response = await fetch(`${endpoint}/${path}`, {
    method,
    mode: 'same-origin',
    cache: 'no-store',
    headers: { 'X-MangaPilot-Settings': '1', 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
  })
  if (!response.ok) throw new Error(String(response.status))
  const payload = await response.json()
  if (!payload.success) throw new Error('request_failed')
  return payload.data
}

const confirmRevokeId = ref<string | null>(null)
async function run(action: 'refresh' | 'toggle' | 'create' | 'revoke', token?: TokenInfo) {
  if (busy.value || (action === 'create' && !name.value.trim())) return
  if (action === 'revoke' && token) {
    if (confirmRevokeId.value !== token.key_id) {
      confirmRevokeId.value = token.key_id
      return
    }
    confirmRevokeId.value = null
  }
  busy.value = true
  error.value = ''
  try {
    if (action === 'toggle') await request('settings', 'PUT', { enabled: !settings.value?.enabled })
    if (action === 'revoke' && token) await request(`tokens/${token.key_id}`, 'DELETE')
    if (action === 'create') {
      const created = await request<{ secret: string }>('tokens', 'POST', {
        name: name.value.trim(),
        read_only: readOnly.value,
      })
      if (props.active) secret.value = created.secret
      name.value = ''
      readOnly.value = true
    } else if (action !== 'refresh') secret.value = ''
    settings.value = await request<Settings>('settings')
    log.value = await request<AuditEntry[]>('audit')
  } catch (reason) {
    error.value =
      reason instanceof Error && reason.message === '409'
        ? '令牌数量已达上限，请先吊销不再使用的令牌。'
        : '操作或刷新失败。请使用内网同源地址访问，并刷新核对当前状态。'
  } finally {
    busy.value = false
  }
}

watch(
  () => props.active,
  active => {
    if (active) void run('refresh')
    else secret.value = ''
  },
  { immediate: true },
)
onDeactivated(() => {
  secret.value = ''
})
</script>

<template>
  <VCard class="pa-2" :loading="busy">
    <div class="d-flex align-center flex-wrap justify-space-between">
      <VCardTitle>MCP 内网接入</VCardTitle>
      <VBtn class="me-2" variant="text" :disabled="busy" @click="run('refresh')">刷新</VBtn>
    </div>
    <VCardText>
      <VAlert v-if="error" type="error" variant="tonal" class="mb-4" role="alert">{{ error }}</VAlert>
      <p>仅在可信内网开启。当前版本没有网页登录，能访问设置页的人都可以管理令牌。请勿向公网转发服务。</p>
      <template v-if="settings">
        <VSwitch
          :model-value="settings.enabled"
          :disabled="busy"
          :label="settings.enabled ? '已开启 · 关闭后所有令牌暂停使用' : '已关闭 · 不接受客户端连接'"
          hide-details
          @update:model-value="run('toggle')"
        />
        <div class="mcp-address pa-3 mb-4">
          <strong>Streamable HTTP</strong> <code>{{ endpoint }}</code>
        </div>
        <h3 class="text-h6 mb-2">客户端令牌</h3>
        <p class="mb-4">
          每个客户端单独签发，在请求头中设置 Authorization: Bearer &lt;令牌&gt;。只读可查漫画、同人志和追更状态。
        </p>
        <form class="mcp-form" @submit.prevent="run('create')">
          <VTextField v-model="name" label="客户端名称" maxlength="64" :disabled="busy" hide-details />
          <VSelect
            v-model="readOnly"
            label="权限"
            :items="[
              { title: '只读', value: true },
              { title: '读写', value: false },
            ]"
            :disabled="busy"
            hide-details
          />
          <VBtn type="submit" :disabled="busy || !name.trim() || !!secret">生成令牌</VBtn>
        </form>
        <VAlert v-if="!readOnly" type="warning" variant="tonal" class="mt-3"
          >读写令牌还能触发扫描、刮削、重试和追更检查。已开启自动下载的订阅可能会提交下载。</VAlert
        >
        <VAlert v-if="secret" type="success" variant="tonal" class="mt-3" role="status">
          令牌只显示一次，请复制后妥善保存。离开此页后无法找回。
          <code class="mcp-secret my-2">{{ secret }}</code>
          <VBtn size="small" variant="outlined" @click="secret = ''">已保存，隐藏令牌</VBtn>
        </VAlert>
        <p v-if="!settings.tokens.length" class="text-medium-emphasis mt-4">尚未签发令牌</p>
        <div v-for="token in settings.tokens" :key="token.key_id" class="mcp-token py-3 mt-2">
          <div>
            <strong>{{ token.name }}</strong> · {{ token.read_only ? '只读' : '读写' }}
            <div class="text-caption text-medium-emphasis">
              {{ token.key_prefix }} ·
              {{ token.last_used_at ? `最近使用 ${new Date(token.last_used_at * 1000).toLocaleString()}` : '尚未使用' }}
            </div>
          </div>
          <VBtn
            :variant="confirmRevokeId === token.key_id ? 'flat' : 'text'"
            color="error"
            :disabled="busy"
            @click="run('revoke', token)"
            >{{ confirmRevokeId === token.key_id ? '确认吊销？' : '吊销' }}</VBtn
          >
          <VBtn v-if="confirmRevokeId === token.key_id" variant="text" @click="confirmRevokeId = null">取消</VBtn>
        </div>
        <h3 class="text-h6 mt-6 mb-2">调用记录 · 最近 100 条</h3>
        <p v-if="!log.length" class="text-medium-emphasis">暂无调用记录</p>
        <VTable v-else density="compact" height="360" fixed-header>
          <thead>
            <tr>
              <th>时间</th>
              <th>令牌编号</th>
              <th>工具 / 方法</th>
              <th>参数摘要</th>
              <th>结果</th>
              <th>耗时</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(entry, i) in log" :key="i">
              <td>{{ new Date(entry.timestamp).toLocaleString() }}</td>
              <td>{{ entry.key_id?.slice(0, 8) || '—' }}</td>
              <td>{{ entry.tool_name }}</td>
              <td>{{ entry.input_summary || '—' }}</td>
              <td>{{ outcome[entry.outcome] || entry.outcome }}</td>
              <td>{{ entry.duration_ms }} ms</td>
            </tr>
          </tbody>
        </VTable>
      </template>
    </VCardText>
  </VCard>
</template>

<style scoped>
.mcp-form {
  display: grid;
  align-items: center;
  gap: 1rem;
  grid-template-columns: 2fr 1fr auto;
}
.mcp-address {
  border-inline-start: 3px solid var(--mp-ink);
  background: var(--mp-tone-soft);
}
.mcp-address code,
.mcp-secret {
  display: block;
  user-select: all;
  overflow-wrap: anywhere;
}
.mcp-token {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  border-block-end: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  overflow-wrap: anywhere;
}
th,
td {
  white-space: nowrap;
}
@media (max-width: 650px) {
  .mcp-form {
    grid-template-columns: 1fr;
  }
}
</style>
