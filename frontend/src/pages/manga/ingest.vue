<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { formatBytes, mangaApi, type IngestCandidate, type IngestRecord, type IngestStatus } from '@/api/manga'

const labels: Record<string, [string, string]> = {
  pending: ['待入库', 'secondary'],
  processing: ['整理中', 'info'],
  completed: ['已入库', 'success'],
  failed: ['失败', 'error'],
  skipped: ['已跳过', 'warning'],
  skipped_unsupported: ['格式不支持', 'warning'],
}
const tab = ref<'pending' | 'done' | 'history'>('pending')
const candidates = ref<IngestCandidate[]>([])
const records = ref<IngestRecord[]>([])
const recordPage = ref(1)
const recordCount = ref(0)
const status = ref<IngestStatus | null>(null)
const warning = ref<string | null>(null)
const loading = ref(false)
const historyLoading = ref(false)
const historyError = ref(false)
const submitting = ref(false)
const busy = computed(() => submitting.value || loading.value || !!status.value?.running)
const pending = computed(() => candidates.value.filter(c => c.ingest_status !== 'completed'))
const done = computed(() => candidates.value.filter(c => c.ingest_status === 'completed'))
const tasks = computed(() => (tab.value === 'pending' ? pending.value : done.value))
const manual = ref(false)
const manualPath = ref('')
const manualName = ref('')
const manualMode = ref('normal')

// 历史按需请求，快速翻页时只接收最后一次响应。
let historyVersion = 0
async function loadHistory() {
  const version = ++historyVersion
  historyLoading.value = true
  historyError.value = false
  try {
    const result = await mangaApi.getIngestRecords(recordPage.value, 50)
    if (version !== historyVersion) return
    records.value = result.items
    recordCount.value = result.total
  } catch {
    if (version === historyVersion) historyError.value = true
  } finally {
    if (version === historyVersion) historyLoading.value = false
  }
}
watch([tab, recordPage], () => {
  if (tab.value === 'history') void loadHistory()
})
const startPolling = useVisiblePolling(async () => {
  status.value = await mangaApi.getIngestStatus()
  if (!status.value.running) await refresh()
  return !!status.value?.running
})
async function refresh() {
  if (tab.value === 'history') void loadHistory()
  if (loading.value) return
  loading.value = true
  try {
    const result = await mangaApi.getIngestCandidates()
    candidates.value = result.items
    warning.value = result.warning
    status.value = result.status
    if (status.value?.running) startPolling()
  } catch {
    warning.value = '未能刷新下载任务，请稍后重试。'
  } finally {
    loading.value = false
  }
}
onMounted(refresh)
async function runTasks(task?: IngestCandidate) {
  if (busy.value || (task && !task.path_exists)) return
  submitting.value = true
  try {
    await mangaApi.runIngest(task ? { download_hash: task.hash, force: task.ingest_status === 'completed' } : {})
    status.value = await mangaApi.getIngestStatus()
    if (status.value.running) startPolling()
    else await refresh()
  } catch {
    startPolling()
  } finally {
    submitting.value = false
  }
}
async function runManualIngest() {
  if (!manualPath.value.trim() || busy.value) return
  submitting.value = true
  try {
    await mangaApi.runIngest({
      source_path: manualPath.value.trim(),
      torrent_name: manualName.value.trim() || undefined,
      force: manualMode.value === 'recheck',
      create_copy: manualMode.value === 'copy',
    })
    manual.value = false
    manualMode.value = 'normal'
    manualPath.value = ''
    manualName.value = ''
    await refresh()
  } catch {
    /* 接口已提示错误，保留输入便于修正。 */
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section class="ingest pa-2 pa-md-4">
    <header class="bar mb-4">
      <h1 class="text-h5 font-weight-bold">整理入库</h1>
      <div class="bar">
        <VBtn variant="text" size="small" to="/manga">我的书架</VBtn>
        <VBtn variant="text" size="small" :loading="loading || historyLoading" @click="refresh">刷新</VBtn>
        <VBtn variant="tonal" size="small" prepend-icon="mdi-plus" @click="manual = true">手动入库</VBtn>
      </div>
    </header>
    <VAlert v-if="status?.running" type="info" variant="tonal" class="mb-3">
      正在整理：{{ status.current_name || '扫描已完成任务…' }}
      <div class="text-caption">
        已处理 {{ status.processed }} · 成功 {{ status.completed }} · 跳过 {{ status.skipped }} · 失败
        {{ status.failed }}
      </div>
      <VProgressLinear indeterminate class="mt-2" aria-label="入库进度" />
    </VAlert>
    <VCard elevation="0" border>
      <nav aria-label="入库分类">
        <button :aria-pressed="tab === 'pending'" @click="tab = 'pending'">待处理 {{ pending.length }}</button>
        <button :aria-pressed="tab === 'done'" @click="tab = 'done'">已入库 {{ done.length }}</button>
        <button :aria-pressed="tab === 'history'" @click="tab = 'history'">入库历史</button>
      </nav>
      <template v-if="tab !== 'history'">
        <VProgressLinear v-if="loading" indeterminate />
        <VAlert v-if="warning" class="ma-3" type="warning" variant="tonal">{{ warning }}</VAlert>
        <div class="bar pa-4 text-body-2 text-medium-emphasis">
          <span>qBittorrent 已完成下载</span>
          <VBtn
            v-if="tab === 'pending' && tasks.length"
            size="small"
            color="primary"
            :disabled="busy || !tasks.some(t => t.path_exists)"
            @click="runTasks()"
            >一键整理</VBtn
          >
        </div>
        <article v-for="task in tasks" :key="task.hash">
          <div class="info">
            <h2>{{ task.name }}</h2>
            <div class="text-body-2 text-medium-emphasis">
              {{ formatBytes(task.size) }} <span v-if="task.downloader"> · {{ task.downloader }}</span>
            </div>
            <div v-if="!task.path_exists" class="text-error text-body-2">路径不可达，请检查目录映射</div>
            <div v-if="task.ingest_message" class="text-body-2">{{ task.ingest_message }}</div>
            <details class="text-caption text-medium-emphasis">
              <summary>任务详情</summary>
              <div>映射路径：{{ task.mapped_path || '未设置' }}</div>
              <div v-if="task.tags?.length">标签：{{ task.tags.join('、') }}</div>
              <div v-for="path in task.target_paths" :key="path">输出：{{ path }}</div>
            </details>
          </div>
          <div class="bar">
            <VChip size="small" :color="labels[task.ingest_status]?.[1]">{{
              labels[task.ingest_status]?.[0] || '未知状态'
            }}</VChip>
            <VBtn size="small" variant="tonal" :disabled="busy || !task.path_exists" @click="runTasks(task)">{{
              task.ingest_status === 'completed' ? '重新处理' : task.ingest_status === 'failed' ? '重试' : '入库'
            }}</VBtn>
          </div>
        </article>
        <p v-if="!loading && !tasks.length && !warning" class="empty">
          {{ tab === 'pending' ? '暂无待处理任务，可手动导入本地文件或目录。' : '暂无已入库的下载任务' }}
        </p>
      </template>
      <template v-else>
        <VProgressLinear v-if="historyLoading" indeterminate />
        <p v-else-if="historyError" class="empty">
          历史记录加载失败 <VBtn variant="text" @click="loadHistory">重试</VBtn>
        </p>
        <template v-else>
          <p v-if="!records.length" class="empty">暂无入库记录</p>
          <article v-for="record in records" :key="record.id">
            <div class="info">
              <h2>{{ record.torrent_name || record.source_path }}</h2>
              <p class="text-body-2 text-medium-emphasis">{{ record.message || record.stage }}</p>
              <details class="text-caption text-medium-emphasis">
                <summary>查看路径</summary>
                <div>来源：{{ record.source_path }}</div>
                <div v-for="path in record.target_paths" :key="path">输出：{{ path }}</div>
              </details>
            </div>
            <VChip size="small" :color="labels[record.status]?.[1]">{{
              labels[record.status]?.[0] || '未知状态'
            }}</VChip>
          </article>
        </template>
        <VPagination
          v-if="recordCount > 50"
          v-model="recordPage"
          :length="Math.ceil(recordCount / 50)"
          :total-visible="4"
          density="compact"
        />
      </template>
    </VCard>
    <VDialog v-model="manual" max-width="520" :persistent="submitting">
      <VCard v-if="manual" title="手动入库">
        <form @submit.prevent="runManualIngest">
          <VCardText class="d-flex flex-column gap-4">
            <p class="text-body-2 text-medium-emphasis">填写服务器可访问的本地或 NAS 文件、目录路径。</p>
            <VTextField v-model="manualPath" label="源路径" placeholder="/data/downloads/OnePiece" hide-details />
            <VTextField v-model="manualName" label="标题提示（可选）" hide-details />
            <VSelect
              v-model="manualMode"
              label="处理方式"
              hide-details
              :items="[
                { title: '正常入库（去重）', value: 'normal' },
                { title: '重新处理，不建副本', value: 'recheck' },
                { title: '强制创建新副本', value: 'copy' },
              ]"
            />
          </VCardText>
          <VCardActions
            ><VSpacer /><VBtn :disabled="submitting" @click="manual = false">取消</VBtn
            ><VBtn
              type="submit"
              variant="flat"
              color="primary"
              :loading="submitting"
              :disabled="busy || !manualPath.trim()"
              >立即入库</VBtn
            ></VCardActions
          >
        </form>
      </VCard>
    </VDialog>
  </section>
</template>
<style scoped>
.ingest {
  max-width: 1080px;
  margin: auto;
  overflow-wrap: anywhere;
}
.bar,
article,
nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
nav {
  justify-content: flex-start;
  padding: 0 16px;
  gap: 24px;
  border-bottom: 1px solid rgba(var(--v-border-color), 0.15);
}
nav button {
  padding: 14px 0;
  border-bottom: 3px solid transparent;
  font-size: 14px;
  font-weight: 600;
  color: rgba(var(--v-theme-on-surface), 0.68);
}
nav button[aria-pressed='true'] {
  color: rgb(var(--v-theme-primary));
  border-color: currentColor;
}
article {
  padding: 16px;
  border-top: 1px solid rgba(var(--v-border-color), 0.15);
}
.info {
  flex: 1;
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 5px;
}
h2 {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
}
summary {
  cursor: pointer;
  width: fit-content;
}
.empty {
  text-align: center;
  padding: 40px 16px;
  color: rgba(var(--v-theme-on-surface), 0.68);
}
@media (max-width: 650px) {
  nav {
    gap: 6px;
    padding: 0 8px;
    justify-content: space-around;
  }
  nav button {
    font-size: 13px;
  }
  .bar {
    gap: 6px;
  }
  article {
    align-items: stretch;
    flex-direction: column;
  }
  article .v-chip {
    align-self: flex-start;
  }
  article .bar .v-chip {
    align-self: center;
  }
}
</style>
