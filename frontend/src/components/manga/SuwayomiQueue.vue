<script setup lang="ts">
import { computed, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { getApiErrorMessage } from '@/api'
import { mangaSuwayomiApi, type SuwayomiDownloadStatus } from '@/api/mangaSuwayomi'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import MoreActions from './MoreActions.vue'

/** 首次加载用于同步父级计数，后续仅在下载页可见时轮询。 */
const props = defineProps<{ active: boolean; enabled: boolean }>()
const emit = defineEmits<{ updated: [status: SuwayomiDownloadStatus] }>()
type Action = 'start' | 'stop' | 'clear'
const status = ref<SuwayomiDownloadStatus>()
const queue = computed(() => status.value?.queue ?? [])
const running = computed(() => ['STARTED', 'RUNNING', 'DOWNLOADING'].includes(status.value?.state ?? ''))
const loading = ref(false)
const action = ref<Action>()
const error = ref('')
const confirming = ref(false)
const busy = computed(() => loading.value || !!action.value)
const labels: Record<string, string> = {
  STARTED: '运行中',
  RUNNING: '运行中',
  STOPPED: '已停止',
  PAUSED: '已暂停',
  QUEUED: '排队中',
  PENDING: '等待中',
  DOWNLOADING: '下载中',
  FINISHED: '已完成',
  DOWNLOADED: '已下载',
  COMPLETE: '已完成',
  ERROR: '下载失败',
  FAILED: '下载失败',
}
function progress(value: number) {
  return Number.isFinite(value) ? Math.min(100, Math.max(0, Math.round(value * 100))) : 0
}

let generation = 0
let disposed = false
let pending = false
let request: Promise<void> | undefined

/** 控制与读取共用串行通道；入队期间已有请求时，丢弃旧快照并在其结束后补读一次。 */
async function run(command?: Action) {
  const current = generation
  action.value = command
  loading.value = !command
  try {
    const next = command ? await mangaSuwayomiApi.controlDownloads(command) : await mangaSuwayomiApi.getDownloads()
    if (current !== generation || pending) return
    status.value = next
    error.value = ''
    emit('updated', next)
  } catch (err) {
    if (current === generation && (!pending || command)) {
      error.value = getApiErrorMessage(err) || (command ? '队列操作失败，请刷新后核对状态' : '无法读取下载队列')
    }
  } finally {
    loading.value = false
    action.value = undefined
    request = undefined
    if (pending) {
      pending = false
      await refresh()
    }
  }
}

/** 新章节入队后即使当前未选中下载页，也需要刷新页签数量。 */
async function refresh() {
  if (disposed || !props.enabled) return
  if (request) pending = true
  else request = run()
  await request
}
defineExpose({ refresh })

function control(command: Action) {
  if (!props.active || !props.enabled || disposed || busy.value || !status.value || error.value) return
  if (command === 'clear' && (!confirming.value || !queue.value.length)) return
  confirming.value = false
  request = run(command)
}

const schedule = useVisiblePolling(async () => {
  if (props.active && props.enabled && !busy.value && !confirming.value && !error.value) await refresh()
  return props.active && props.enabled
}, 5000)

onMounted(() => {
  void refresh()
  schedule(props.enabled && props.active)
})
watch(
  () => [props.enabled, props.active] as const,
  ([enabled, active], [wasEnabled]) => {
    schedule(enabled && active)
    confirming.value = false
    if (!enabled) {
      generation++
      pending = false
      status.value = undefined
      error.value = ''
    } else if (!wasEnabled || (active && !document.hidden && !busy.value)) void refresh()
  },
)
onDeactivated(() => {
  confirming.value = false
})
onBeforeUnmount(() => {
  disposed = true
  generation++
  pending = false
})
</script>

<template>
  <VCard v-if="enabled">
    <div class="queue-header d-flex flex-wrap align-center justify-space-between gap-3 pa-4">
      <div class="d-flex flex-wrap align-center gap-2">
        <strong class="text-subtitle-1">下载队列</strong>
        <span v-if="status" class="num text-body-2 text-medium-emphasis">{{ queue.length }} 项</span>
        <VChip v-if="status" size="small" variant="tonal" :color="running ? 'success' : undefined">{{
          labels[status.state] || '状态未知'
        }}</VChip>
      </div>
      <div class="d-flex align-center gap-1">
        <VBtn
          v-if="status && (running || queue.length)"
          :loading="action === 'start' || action === 'stop'"
          :disabled="busy || !!error"
          :prepend-icon="running ? 'mdi-stop' : 'mdi-play'"
          :variant="running ? 'tonal' : 'flat'"
          color="primary"
          @click="control(running ? 'stop' : 'start')"
          >{{ running ? '停止下载' : '启动下载' }}</VBtn
        >
        <VBtn
          icon="mdi-refresh"
          title="刷新下载队列"
          aria-label="刷新下载队列"
          variant="text"
          size="small"
          :loading="loading"
          :disabled="busy"
          @click="refresh"
        />
        <MoreActions v-if="queue.length" label="下载队列操作" compact>
          <VListItem
            prepend-icon="mdi-delete-sweep-outline"
            title="清空队列"
            class="text-error"
            :disabled="busy || !!error"
            @click="confirming = true"
          />
        </MoreActions>
      </div>
    </div>
    <VAlert v-if="error" type="error" variant="tonal" class="mx-4 mb-4" role="alert">
      {{ error }}
      <VBtn variant="text" :disabled="busy" @click="refresh">重试</VBtn>
    </VAlert>
    <VProgressLinear v-if="!status && loading" indeterminate aria-label="读取下载队列" />
    <div v-else-if="status && !queue.length && !error" class="pa-8 text-center text-medium-emphasis">
      <div class="mp-empty-bubble"><VIcon icon="mdi-tray-arrow-down" size="20" class="me-1" />下载队列为空</div>
      <div class="text-caption mt-4">在漫画详情中选择章节下载后，可在这里查看进度。</div>
    </div>
    <ul v-else class="queue-list">
      <li v-for="item in queue" :key="item.chapter_id" class="queue-row border-t px-4 py-3">
        <div class="queue-title">
          <div class="text-body-2 font-weight-medium text-truncate" :title="item.manga_title">
            {{ item.manga_title || '未命名漫画' }}
          </div>
          <div class="text-caption text-medium-emphasis text-truncate" :title="item.chapter_name">
            {{ item.chapter_name || (item.chapter_number != null ? `第 ${item.chapter_number} 话` : '未命名章节') }}
          </div>
        </div>
        <div class="queue-progress" :class="{ failed: ['ERROR', 'FAILED'].includes(item.state) }">
          <div class="d-flex align-center justify-space-between gap-2 text-caption mb-1">
            <span :class="['ERROR', 'FAILED'].includes(item.state) ? 'text-error' : 'text-medium-emphasis'"
              >{{ labels[item.state] || '状态未知'
              }}<span v-if="item.tries > 1" class="num"> · 尝试 {{ item.tries }} 次</span></span
            >
            <strong class="num">{{ progress(item.progress) }}%</strong>
          </div>
          <VProgressLinear
            height="6"
            :model-value="progress(item.progress)"
            :aria-label="`${item.chapter_name} 下载进度`"
            :color="['ERROR', 'FAILED'].includes(item.state) ? 'error' : 'primary'"
          />
        </div>
      </li>
    </ul>
    <VDialog v-model="confirming" max-width="420">
      <VCard>
        <VCardTitle>清空下载队列？</VCardTitle>
        <VCardText
          >将清空 Suwayomi 服务器上的整个下载队列（当前
          {{ queue.length }} 项），包括正在下载的任务。此操作无法撤销。</VCardText
        >
        <VCardActions>
          <VSpacer />
          <VBtn @click="confirming = false">取消</VBtn>
          <VBtn color="error" variant="flat" :disabled="busy || !queue.length || !!error" @click="control('clear')"
            >确认清空</VBtn
          >
        </VCardActions>
      </VCard>
    </VDialog>
  </VCard>
</template>

<style scoped>
.queue-header {
  background: var(--mp-tone-soft), var(--mp-paper-alt);
  border-bottom: var(--mp-frame-border);
}
.queue-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.queue-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(12rem, 35%);
  align-items: center;
  gap: 1rem;
}
.queue-row:hover {
  background: var(--mp-tone-soft), var(--mp-hover-bg);
}
.queue-progress.failed {
  border-inline-start: 3px solid var(--mp-ink);
  padding-inline-start: 10px;
}
.queue-title,
.queue-progress {
  min-width: 0;
}
@media (max-width: 37.5rem) {
  .queue-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 0.5rem;
  }
}
</style>
