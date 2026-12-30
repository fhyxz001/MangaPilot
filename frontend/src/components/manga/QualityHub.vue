<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import api from '@/api'
import { useVisiblePolling } from '@/composables/useVisiblePolling'

/** 省略为全库，显式空数组不允许退化为全库任务。 */
const props = defineProps<{ seriesIds?: number[] }>()
const emit = defineEmits<{ changed: [] }>()
const actions = {
  scan: '质量检测',
  optimize: '生成优化副本',
  isolate: '移入隔离区',
  restore: '恢复原文件',
  purge: '永久删除',
}
const views = { all: '全部结果', issues: '质量问题', duplicates: '智能去重', vault: '隔离区' }
const kinds = { hardlink: '同一物理文件', exact: '文件完全相同', content: '页面像素一致' }
type Action = keyof typeof actions
type View = keyof typeof views
/** 服务端串行任务的进度快照，changed 仅在索引或隔离清单发生变动时置位。 */
interface Task {
  action: Action | ''
  job: string
  message: string
  running: boolean
  changed: boolean
  current?: string
  done: number
  total: number
  errors?: number
  potential?: number
  before?: number
  after?: number
}
/** 检测、优化和隔离共用条目；路径只展示，操作使用 ID 和服务端凭据。 */
interface Entry {
  id: number
  series_id: number
  path: string
  size: number
  pages?: number
  bad?: number
  low?: number
  repeat?: number
  resolution?: string
  minimum?: number
  examples?: string[]
  error?: string
  kind?: keyof typeof kinds
  keeper?: { id: number; path: string }
  blocked?: string
  estimate?: number
  token?: string
  isolated_at?: number
  slot?: string
  output?: string
  after?: number
}
/** 报告是全局最新快照，报告范围与面板当前选择可能不同。 */
interface Report {
  scope: {
    action: 'scan' | 'optimize'
    series_ids: number[]
    item_id?: number
    short_edge: number
    quality: number
  } | null
  task: Task
  items: Entry[]
  total: number
  vault: number
}
const root = 'manga/quality'
const silent = { feedback: 'silent' as const }
const shortEdge = ref(900)
const quality = ref(85)
const ids = computed(() => [...new Set(props.seriesIds)])
const scopeLabel = computed(() => (props.seriesIds === undefined ? '全库' : `已选 ${ids.value.length} 个系列`))
const scopeOK = computed(
  () =>
    props.seriesIds === undefined ||
    (ids.value.length > 0 && ids.value.length <= 5000 && ids.value.every(id => Number.isSafeInteger(id) && id > 0)),
)
const canScan = computed(
  () => scopeOK.value && Number.isInteger(shortEdge.value) && shortEdge.value >= 320 && shortEdge.value <= 4096,
)
const canOptimize = computed(
  () => scopeOK.value && Number.isInteger(quality.value) && quality.value >= 30 && quality.value <= 100,
)
const report = shallowRef<Report>()
const task = shallowRef<Task>()
const view = ref<View>('all')
const page = ref(1)
const pages = computed(() => Math.ceil((report.value?.total || 0) / 25))
const loading = ref(false)
const submitting = ref(false)
const stopping = ref('')
const error = ref('')
const busy = computed(() => submitting.value || task.value?.running || !report.value)
const prompt = shallowRef<{ action: Action; row?: Entry }>()
const confirmation = ref('')
const phrase = computed(() => `永久删除 ${prompt.value?.row?.token || ''}`)
const reportLabel = computed(() => {
  const scope = report.value?.scope
  if (!scope) return '暂无报告'
  const range = scope.item_id
    ? `单卷 #${scope.item_id}`
    : scope.series_ids.length
      ? `系列 ${scope.series_ids.map(id => `#${id}`).join('、')}`
      : '全库'
  return `${range} · ${scope.action === 'scan' ? `短边阈值 ${scope.short_edge} px` : `WebP 质量 ${scope.quality}`}`
})
function inScope(row: Entry) {
  return scopeOK.value && (props.seriesIds === undefined || ids.value.includes(row.series_id))
}
function bytes(n = 0) {
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB']
  let i = 0
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024
    i++
  }
  return `${n.toFixed(i ? 1 : 0)} ${units[i]}`
}
function describe(e: unknown) {
  return e instanceof Error ? e.message : '请求失败，请刷新后重试'
}

// 翻页和手动刷新可抢先完成；只接受最后一次读取，写操作期间暂停轮询。
let revision = 0
let disposed = false
const poll = useVisiblePolling(async () => {
  await load()
  return !!task.value?.running
})
onBeforeUnmount(() => {
  disposed = true
  revision++
})
async function load() {
  if (disposed || submitting.value) return
  const current = ++revision
  loading.value = true
  try {
    const result = await api.get<Report>(`${root}/report`, {
      ...silent,
      params: { page: page.value, view: view.value },
    })
    if (current !== revision) return
    const changed = result.task.changed && task.value?.running && task.value.job === result.task.job
    task.value = result.task
    report.value = result
    error.value = ''
    poll(result.task.running)
    if (changed) emit('changed')
    if (page.value > 1 && !result.items.length) page.value = Math.max(1, Math.ceil(result.total / 25))
  } catch (e) {
    if (current === revision) error.value = describe(e)
  } finally {
    if (current === revision) loading.value = false
  }
}
watch(
  view,
  () => {
    page.value = 1
  },
  { flush: 'sync' },
)
watch(
  [view, page],
  () => {
    report.value = undefined
    void load()
  },
  { immediate: true },
)
watch(
  () => JSON.stringify(props.seriesIds),
  () => {
    prompt.value = undefined
  },
)
function review(action: Action, row?: Entry) {
  confirmation.value = ''
  prompt.value = { action, row }
}
async function submit(stop = false) {
  if (submitting.value) return
  const job = task.value?.job
  const { action, row } = prompt.value || {}
  if (stop) {
    if (!task.value?.running || !job) return
  } else {
    if (busy.value || !action || !scopeOK.value || (row && !inScope(row))) return
    if ((action === 'scan' && !canScan.value) || (action === 'optimize' && !canOptimize.value)) return
    if (action === 'purge' && confirmation.value !== phrase.value) return
  }
  revision++
  loading.value = false
  submitting.value = true
  poll(false)
  error.value = ''
  const body =
    action === 'scan'
      ? { action, series_ids: ids.value, short_edge: shortEdge.value }
      : action === 'optimize'
        ? { action, series_ids: ids.value, item_id: row?.id, quality: quality.value }
        : {
            action,
            token: row?.token,
            item_id: action === 'isolate' ? row?.id : undefined,
            confirmation: confirmation.value,
          }
  prompt.value = undefined
  try {
    const state = await api.post<Task>(stop ? `${root}/stop/${job}` : `${root}/start`, stop ? {} : body, silent)
    if (disposed) return
    if (stop && state.changed && job === state.job) emit('changed')
    task.value = state
    stopping.value = stop ? job || '' : ''
    if (!stop && (action === 'scan' || action === 'optimize')) {
      view.value = 'all'
      page.value = 1
    }
  } catch (e) {
    error.value = describe(e)
  } finally {
    submitting.value = false
    if (!disposed) {
      poll(!!task.value?.running)
      if (!error.value) void load()
    }
  }
}
</script>

<template>
  <VCard class="quality">
    <div class="bar pa-4">
      <VIcon icon="mdi-book-check-outline" color="primary" />
      <strong class="text-h6">质量中心</strong>
      <VChip size="small" color="primary">{{ scopeLabel }}</VChip>
      <VSpacer />
      <VBtn variant="text" size="small" :loading="loading" :disabled="submitting" @click="load">刷新</VBtn>
    </div>
    <div class="tools px-4 pb-4">
      <section>
        <div class="bar">
          <VTextField
            v-model.number="shortEdge"
            label="短边阈值 (px)"
            type="number"
            min="320"
            max="4096"
            density="compact"
            hide-details
            :error="scopeOK && !canScan"
          />
          <VBtn :disabled="busy || !canScan" @click="review('scan')">开始检测</VBtn>
        </div>
        <p>320–4096 px · 逐页检查坏页、低分辨率和重复页，同时查找重复卷。</p>
      </section>
      <section>
        <div class="bar">
          <VTextField
            v-model.number="quality"
            label="WebP 质量"
            type="number"
            min="30"
            max="100"
            density="compact"
            hide-details
            :error="scopeOK && !canOptimize"
          />
          <VBtn variant="tonal" :disabled="busy || !canOptimize" @click="review('optimize')">优化副本</VBtn>
        </div>
        <p>30–100 · 另存为 WebP 图片组成的 CBZ，不覆盖原件，也不自动释放空间。</p>
      </section>
    </div>
    <VAlert v-if="!scopeOK" type="warning" variant="tonal">请选择 1–5000 个有效系列。</VAlert>
    <VAlert v-if="error" type="error" variant="tonal" role="alert">{{ error }} · 请刷新确认任务状态。</VAlert>
    <div v-if="task?.action" class="status pa-4" role="status">
      <div class="bar">
        <strong>{{ actions[task.action] }}</strong>
        <span v-if="task.total">{{ task.done }} / {{ task.total }}</span>
        <span :class="{ 'text-error': task.message.startsWith('操作未完成') }">{{ task.message }}</span>
        <VSpacer />
        <VBtn
          v-if="task.running"
          variant="text"
          size="small"
          color="warning"
          :disabled="submitting || stopping === task.job"
          @click="submit(true)"
          >{{ stopping === task.job ? '正在停止' : '停止任务' }}</VBtn
        >
      </div>
      <VProgressLinear
        v-if="task.running"
        class="my-2"
        color="primary"
        :indeterminate="!task.total"
        :model-value="task.total ? (100 * task.done) / task.total : 0"
      />
      <p v-if="task.current">{{ task.current }}</p>
      <p v-if="task.action === 'scan'">
        检测时预计可回收 {{ bytes(task.potential) }} · 失败或未读全 {{ task.errors || 0 }} 项
      </p>
      <p v-if="task.action === 'optimize'">
        原件 {{ bytes(task.before) }} · 新增副本 {{ bytes(task.after) }} · 失败 {{ task.errors || 0 }} 项
      </p>
    </div>
    <VTabs v-model="view" show-arrows density="comfortable" color="primary">
      <VTab v-for="(label, key) in views" :key="key" :value="key"
        >{{ label }}{{ key === 'vault' && report ? ` · ${report.vault}` : '' }}</VTab
      >
    </VTabs>
    <VDivider />
    <div class="pa-4">
      <div class="bar">
        <strong
          >{{ view === 'vault' ? '全库隔离清单' : '全局最近报告' }}{{ report ? ` · ${report.total} 项` : '' }}</strong
        >
        <span v-if="view !== 'vault' && report" class="scope" :title="reportLabel">{{ reportLabel }}</span>
      </div>
      <p v-if="view === 'duplicates'">仅字节完全相同且未受保护的独立副本可隔离。硬链接和仅页面相同的版本仅供比较。</p>
      <p v-if="view === 'vault'">隔离不释放空间。可恢复至原位置，或逐项确认永久删除以回收空间。</p>
      <p v-if="props.seriesIds !== undefined">仅可操作当前选择内的条目。</p>
    </div>
    <VProgressLinear v-if="loading && !report" indeterminate />
    <div v-else-if="report && !report.items.length" class="text-center text-medium-emphasis pa-6">
      {{
        view === 'vault'
          ? '隔离区为空'
          : task?.running
            ? '等待匹配的结果…'
            : !report.scope || (view === 'duplicates' && report.scope.action !== 'scan')
              ? '请先开始质量检测'
              : '当前视图暂无结果'
      }}
    </div>
    <article v-for="row in report?.items" :key="row.token || row.id" class="pa-4">
      <div class="bar">
        <span class="text-caption">系列 #{{ row.series_id }} · 卷 #{{ row.id }}</span>
        <VChip v-if="row.kind" size="small" color="info">{{ kinds[row.kind] }}</VChip>
        <VSpacer />
        <span>{{ bytes(row.size) }}</span>
      </div>
      <strong>{{ row.path }}</strong>
      <p v-if="row.pages">
        {{ row.pages }} 页
        <template v-if="row.resolution">· 平均 {{ row.resolution }} · 最短边 {{ row.minimum }} px</template>
      </p>
      <div v-if="row.bad || row.repeat || row.low" class="bar my-2">
        <VChip v-if="row.bad" color="error" size="small">坏页 {{ row.bad }}</VChip>
        <VChip v-if="row.repeat" color="warning" size="small">重复页 {{ row.repeat }}</VChip>
        <VChip v-if="row.low" color="warning" size="small">低分辨率 {{ row.low }} 页</VChip>
      </div>
      <details v-if="row.examples?.length">
        <summary>查看问题示例</summary>
        <p v-for="(example, index) in row.examples" :key="index">{{ example }}</p>
      </details>
      <p v-if="row.error" class="text-error">{{ row.error }}</p>
      <p v-if="row.output" class="text-success">副本 {{ bytes(row.after) }} · {{ row.output }}</p>
      <p v-if="row.keeper">保留 #{{ row.keeper.id }} · {{ row.keeper.path }}</p>
      <p v-if="row.keeper && row.blocked">仅比较 · {{ row.blocked }}</p>
      <p v-if="row.isolated_at">{{ new Date(row.isolated_at * 1000).toLocaleString() }} 隔离 · {{ row.slot }}</p>
      <div class="bar mt-2">
        <span v-if="row.estimate != null">预计可回收 {{ bytes(row.estimate) }}</span>
        <VSpacer />
        <span v-if="!inScope(row)" class="text-caption">不在当前选择内</span>
        <template v-else-if="view === 'vault'">
          <VBtn size="small" variant="tonal" :disabled="busy || !row.token" @click="review('restore', row)"
            >恢复原文件</VBtn
          >
          <VBtn size="small" variant="text" color="error" :disabled="busy || !row.token" @click="review('purge', row)"
            >永久删除</VBtn
          >
        </template>
        <template v-else>
          <VBtn
            v-if="!row.error && !row.bad && !row.output"
            size="small"
            variant="text"
            :disabled="busy || !canOptimize"
            @click="review('optimize', row)"
            >优化此卷</VBtn
          >
          <VBtn
            v-if="row.kind === 'exact' && row.token && !row.blocked && !row.error"
            size="small"
            color="warning"
            variant="tonal"
            :disabled="busy"
            @click="review('isolate', row)"
            >移入隔离区</VBtn
          >
        </template>
      </div>
    </article>
    <VPagination v-if="pages > 1" v-model="page" :length="pages" :total-visible="5" />
    <VDialog
      :model-value="!!prompt"
      max-width="540"
      @update:model-value="
        open => {
          if (!open) prompt = undefined
        }
      "
    >
      <VCard v-if="prompt" :title="actions[prompt.action]">
        <VCardText class="confirm">
          <strong>{{ prompt.row?.path || scopeLabel }}</strong>
          <p v-if="prompt.row?.keeper && prompt.action !== 'optimize'">保留：{{ prompt.row.keeper.path }}</p>
          <template v-if="prompt.action === 'scan' || prompt.action === 'optimize'">
            <p v-if="prompt.action === 'scan'">按短边 {{ shortEdge }} px 检测，不移动、删除原文件。</p>
            <p v-else>
              将以质量 {{ quality }} 有损转码，额外占用磁盘空间。副本写入书库下的 .mangapilot-quality/optimized。
            </p>
            <p>本次任务会替换全局最近报告，不影响隔离清单。</p>
          </template>
          <p v-else-if="prompt.action === 'isolate'">复核后将此卷移出书架，保留在隔离区，可恢复。此时不会释放空间。</p>
          <p v-else-if="prompt.action === 'restore'">将恢复至原路径；如已有同名文件，操作会停止。</p>
          <template v-else>
            <p class="text-error">
              将永久删除此隔离副本，预计回收 {{ bytes(prompt.row?.estimate) }}。删除后无法从隔离区恢复。
            </p>
            <p>请输入以下完整确认词：</p>
            <code class="phrase">{{ phrase }}</code>
            <VTextField v-model="confirmation" class="mt-3" label="确认词" autocomplete="off" hide-details />
          </template>
        </VCardText>
        <VCardActions>
          <VSpacer /><VBtn @click="prompt = undefined">取消</VBtn>
          <VBtn
            :color="prompt.action === 'purge' ? 'error' : 'primary'"
            :disabled="busy || (prompt.action === 'purge' && confirmation !== phrase)"
            @click="submit()"
            >确认{{ actions[prompt.action] }}</VBtn
          >
        </VCardActions>
      </VCard>
    </VDialog>
  </VCard>
</template>

<style scoped>
.quality,
.confirm {
  overflow-wrap: anywhere;
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
}
.tools {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 290px), 1fr));
  gap: 20px;
}
.bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.bar .v-input {
  flex: 1 1 130px;
}
.quality p,
.scope {
  margin: 5px 0 0;
  font-size: 0.8125rem;
  color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity));
}
.scope {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.status {
  background: rgba(var(--v-theme-primary), 0.06);
  border-inline-start: 3px solid rgb(var(--v-theme-primary));
}
article {
  border-top: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
}
article strong {
  display: block;
  margin-top: 5px;
}
summary {
  cursor: pointer;
  color: rgb(var(--v-theme-primary));
}
summary:focus-visible {
  outline: 2px solid currentColor;
}
.confirm p {
  margin: 12px 0;
}
.phrase {
  user-select: all;
}
</style>
