<script setup lang="ts">
import { mangaApi, type MangaTask } from '@/api/manga'
import { useVisiblePolling } from '@/composables/useVisiblePolling'

const emit = defineEmits<{ changed: [] }>()
const tasks = ref<MangaTask[]>([])
const total = ref(0)
const page = ref(1)
const kinds: Record<string, string> = {
  scan: '书架扫描',
  ingest: '下载入库',
  convert: '转换 CBZ',
  cover: '生成封面',
  duplicate: '重复检测',
  scrape: '元数据刮削',
  follow: '追更与缺卷检查',
  transfer115: '115 迁移',
}
const labels: Record<string, string> = {
  queued: '等待中',
  running: '进行中',
  pausing: '正在暂停',
  paused: '已暂停',
  cancelling: '正在取消',
  cancelled: '已取消',
  completed: '已完成',
  failed: '失败',
  skipped: '已跳过',
}
const actions: Record<string, string> = { pause: '暂停', resume: '继续', cancel: '取消', retry: '重试' }
const permitted: Record<string, string[]> = {
  queued: ['pause', 'cancel'],
  running: ['pause', 'cancel'],
  paused: ['resume', 'cancel'],
  cancelled: ['retry'],
  failed: ['retry'],
  skipped: ['retry'],
}
let sequence = 0
const poll = useVisiblePolling(async () => {
  const active = await fetchPage()
  if (!active) emit('changed')
  return active
})
async function fetchPage() {
  const current = ++sequence
  const result = await mangaApi.listTasks(page.value)
  if (current !== sequence) return false
  tasks.value = result.items
  total.value = result.total
  return result.items.some(t => ['running', 'queued', 'pausing', 'cancelling'].includes(t.status))
}
async function load() {
  poll(await fetchPage())
}
async function change(request: Promise<unknown>) {
  await request
  if (page.value !== 1) page.value = 1
  else await load()
  emit('changed')
}
function progress(task: MangaTask) {
  const p = task.progress || {}
  const done = p.processed ?? Number(p.scanned || 0) + Number(p.skipped || 0)
  const count = p.total ?? p.total_discovered
  const title = p.current_title || p.current_path || p.current_name || p.message || p.dest || ''
  return [
    count ? `${done} / ${count}` : '',
    p.matched != null ? `匹配 ${p.matched}，未匹配 ${p.missed}` : '',
    p.duplicates != null ? `重复 ${p.duplicates}` : '',
    title,
  ]
    .filter(Boolean)
    .join(' · ')
}
watch(page, load, { immediate: true })
</script>

<template>
  <VCard>
    <div class="d-flex flex-wrap align-center gap-2 pa-3">
      <span class="text-subtitle-2">任务记录 · {{ total }}</span
      ><VSpacer />
      <VBtn variant="tonal" size="small" @click="change(mangaApi.maintain('duplicate'))">重新检测重复</VBtn>
      <VBtn variant="tonal" size="small" @click="change(mangaApi.maintain('cover'))">重建封面</VBtn>
      <VBtn variant="text" size="small" @click="load">刷新</VBtn>
    </div>
    <div v-for="task in tasks" :key="task.id">
      <VDivider />
      <div class="d-flex flex-wrap align-center gap-3 py-3 px-4">
        <div style="flex: 1 1 220px; min-width: 0; overflow-wrap: anywhere">
          <strong class="text-subtitle-2">{{ kinds[task.kind] }} · #{{ task.id }}</strong>
          <span class="text-caption text-medium-emphasis ml-2">{{
            new Date(task.created_at * 1000).toLocaleString()
          }}</span>
          <div class="text-caption">{{ progress(task) }}</div>
          <div v-if="task.error" class="text-caption text-error">{{ task.error }}</div>
          <details v-if="Array.isArray(task.progress?.failures) && task.progress.failures.length" class="text-caption">
            <summary>查看失败明细</summary>
            <div v-for="(failure, index) in task.progress.failures" :key="index">
              {{ failure.path }} · {{ failure.error }}
            </div>
          </details>
        </div>
        <VChip
          size="small"
          :color="task.status === 'failed' ? 'error' : task.status === 'completed' ? 'success' : 'primary'"
          >{{ labels[task.status] }}</VChip
        >
        <VBtn
          v-for="action in permitted[task.status]"
          :key="action"
          size="small"
          variant="text"
          @click="change(mangaApi.controlTask(task.id, action))"
          >{{ actions[action] }}</VBtn
        >
      </div>
    </div>
    <div v-if="!tasks.length" class="pa-8 text-center text-medium-emphasis">还没有任务记录</div>
    <VPagination v-if="total > 20" v-model="page" :length="Math.ceil(total / 20)" />
  </VCard>
</template>
