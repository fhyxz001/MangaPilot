<script setup lang="ts">
import {
  formatBytes,
  mangaApi,
  type IngestCandidate,
  type IngestRecord,
  type IngestStatus,
} from '@/api/manga'

const loading = ref(false)
const warning = ref<string | null>(null)
const candidates = ref<IngestCandidate[]>([])
const records = ref<IngestRecord[]>([])
const status = ref<IngestStatus | null>(null)

const manualPath = ref('')
const manualName = ref('')
const manualRunning = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null

async function loadAll() {
  loading.value = true
  try {
    const [candRes, recRes] = await Promise.all([
      mangaApi.getIngestCandidates(),
      mangaApi.getIngestRecords(1, 50),
    ])
    candidates.value = candRes.items
    warning.value = candRes.warning
    status.value = candRes.status
    records.value = recRes.items
    if (status.value?.running) startPolling()
  } finally {
    loading.value = false
  }
}

function startPolling() {
  if (pollTimer) return
  pollTimer = setInterval(async () => {
    status.value = await mangaApi.getIngestStatus()
    if (!status.value.running) {
      stopPolling()
      await loadAll()
    }
  }, 2000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function runAllIngest() {
  await mangaApi.runIngest({})
  startPolling()
}

async function ingestSingle(cand: IngestCandidate, force = false) {
  await mangaApi.runIngest({ download_hash: cand.hash, force })
  startPolling()
}

async function runManualIngest() {
  if (!manualPath.value.trim()) return
  manualRunning.value = true
  try {
    await mangaApi.runIngest({
      source_path: manualPath.value.trim(),
      torrent_name: manualName.value.trim() || undefined,
      force: true,
    })
    manualPath.value = ''
    manualName.value = ''
    await loadAll()
  } finally {
    manualRunning.value = false
  }
}

const statusColor = (st: string) =>
  ({ completed: 'success', processing: 'info', failed: 'error', skipped: 'warning', pending: 'grey' })[st] || 'grey'

onMounted(loadAll)
onBeforeUnmount(stopPolling)
</script>

<template>
  <div class="pa-2 pa-md-4">
    <div class="d-flex flex-wrap align-center justify-space-between mb-3 gap-2">
      <div class="d-flex align-center gap-2">
        <VBtn variant="text" prepend-icon="mdi-arrow-left" to="/manga">返回书架</VBtn>
        <h2 class="text-h6 font-weight-bold">下载整理入库（qBittorrent）</h2>
      </div>
      <div class="d-flex gap-2">
        <VBtn variant="tonal" prepend-icon="mdi-refresh" :loading="loading" @click="loadAll">刷新</VBtn>
        <VBtn color="primary" prepend-icon="mdi-auto-fix" :loading="Boolean(status?.running)" @click="runAllIngest">
          一键整理待入库任务
        </VBtn>
      </div>
    </div>

    <VAlert v-if="warning" type="warning" variant="tonal" class="mb-3">{{ warning }}</VAlert>

    <VAlert v-if="status?.running" type="info" variant="tonal" class="mb-3">
      正在入库：{{ status.current_name || '扫描已完成任务...' }}
      （已处理 {{ status.processed }}，成功 {{ status.completed }}，跳过 {{ status.skipped }}，失败 {{ status.failed }}）
      <VProgressLinear indeterminate color="primary" class="mt-2" />
    </VAlert>

    <!-- 手动路径入库 -->
    <VCard class="mb-4 pa-3">
      <div class="text-subtitle-2 mb-2">手动路径整理入库（自动改名、解压嵌套包、转 CBZ、写 ComicInfo.xml、按系列/卷归位）</div>
      <div class="d-flex flex-wrap gap-2 align-center">
        <VTextField
          v-model="manualPath"
          label="本地/NAS 源路径（文件或目录）"
          placeholder="/downloads/OnePiece"
          variant="outlined"
          density="compact"
          hide-details
          class="flex-grow-1"
          style="min-width: 240px"
        />
        <VTextField
          v-model="manualName"
          label="标题提示（可选）"
          variant="outlined"
          density="compact"
          hide-details
          style="min-width: 180px; max-width: 260px"
        />
        <VBtn color="primary" :loading="manualRunning" @click="runManualIngest">立即入库</VBtn>
      </div>
    </VCard>

    <!-- qBittorrent 已完成种子 -->
    <VCard class="mb-4">
      <VCardTitle class="text-subtitle-1">qBittorrent 已完成种子（{{ candidates.length }}）</VCardTitle>
      <VTable density="comfortable">
        <thead>
          <tr>
            <th>种子名称</th>
            <th>大小</th>
            <th>标签</th>
            <th>映射路径</th>
            <th>状态</th>
            <th class="text-right">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in candidates" :key="c.hash">
            <td>
              <div class="font-weight-medium">{{ c.name }}</div>
              <div v-if="c.ingest_message" class="text-caption text-medium-emphasis">{{ c.ingest_message }}</div>
            </td>
            <td>{{ formatBytes(c.size) }}</td>
            <td>
              <VChip v-for="t in c.tags" :key="t" size="x-small" class="mr-1">{{ t }}</VChip>
            </td>
            <td class="text-caption">
              {{ c.mapped_path }}
              <VChip v-if="!c.path_exists" size="x-small" color="error" class="ml-1">路径不可达</VChip>
            </td>
            <td>
              <VChip size="x-small" :color="statusColor(c.ingest_status)">{{ c.ingest_status }}</VChip>
            </td>
            <td class="text-right">
              <VBtn
                size="x-small"
                color="primary"
                variant="tonal"
                :disabled="!c.path_exists"
                @click="ingestSingle(c, c.ingest_status === 'completed')"
              >
                {{ c.ingest_status === 'completed' ? '重新入库' : '入库' }}
              </VBtn>
            </td>
          </tr>
          <tr v-if="!candidates.length">
            <td colspan="6" class="text-center text-medium-emphasis py-6">暂无已完成任务</td>
          </tr>
        </tbody>
      </VTable>
    </VCard>

    <!-- 入库历史 -->
    <VCard>
      <VCardTitle class="text-subtitle-1">入库历史记录（{{ records.length }}）</VCardTitle>
      <VTable density="compact">
        <thead>
          <tr>
            <th>任务名</th>
            <th>状态</th>
            <th>输出路径</th>
            <th>说明</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in records" :key="r.id">
            <td>{{ r.torrent_name }}</td>
            <td><VChip size="x-small" :color="statusColor(r.status)">{{ r.status }}</VChip></td>
            <td class="text-caption">{{ (r.target_paths || []).join('；') || '-' }}</td>
            <td class="text-caption text-medium-emphasis">{{ r.message || '-' }}</td>
          </tr>
          <tr v-if="!records.length">
            <td colspan="4" class="text-center text-medium-emphasis py-6">暂无入库记录</td>
          </tr>
        </tbody>
      </VTable>
    </VCard>
  </div>
</template>
