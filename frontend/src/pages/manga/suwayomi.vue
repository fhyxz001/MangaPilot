<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import client from '@/api'
import { useMangaPanel } from '@/views/dashboard/useMangaPanel'
import { mangaSuwayomiApi as api, type SuwayomiDownloadStatus, type SuwayomiSettings } from '@/api/mangaSuwayomi'
import MangaFollow from '@/components/manga/MangaFollow.vue'
import SuwayomiDetail from '@/components/manga/SuwayomiDetail.vue'
import SuwayomiQueue from '@/components/manga/SuwayomiQueue.vue'
import SuwayomiLibrary from '@/components/manga/SuwayomiLibrary.vue'
import SuwayomiSearch from '@/components/manga/SuwayomiSearch.vue'
import SuwayomiSettingsPanel from '@/components/manga/SuwayomiSettings.vue'
import { suwayomiError } from '@/components/manga/suwayomi'

const sections = [
  { id: 'local', title: '本地追更', icon: 'mdi-bell-outline' },
  { id: 'library', title: '在线书架', icon: 'mdi-bookshelf' },
  { id: 'search', title: '在线检索', icon: 'mdi-magnify' },
  { id: 'downloads', title: '下载队列', icon: 'mdi-download-outline' },
  { id: 'settings', title: '连接设置', icon: 'mdi-cog-outline' },
] as const
type Section = (typeof sections)[number]['id']
// 布局按 fullPath 创建页面。只在进入时解析意图，切换页签不重建路由。
const { q, tab: requestedTab } = useRoute().query
const keyword = typeof q === 'string' ? q.trim() : ''
const entry = sections.find(section => section.id === requestedTab)?.id ?? (keyword ? 'search' : 'local')
const tab = ref<Section>(entry)
const settings = ref<SuwayomiSettings>()
const enabled = computed(() => !!settings.value?.enabled)
const visibleSections = computed(() => sections.filter(s => s.id === 'local' || s.id === 'settings' || enabled.value))

/** 本地最近检查结果独立加载，不触发站点搜索或下载。 */
interface Activity {
  id: number
  title: string
  removed?: boolean
  last?: number
  added?: number
  error?: string
  missing_count: number
  rule: { kind: 'chapter' | 'volume' }
}
const {
  data: activity,
  loading: localLoading,
  failed: localFailed,
  refresh: refreshLocal,
} = useMangaPanel(async () => {
  const rows = await client.get<Activity[]>('manga/follow/list', { feedback: 'silent' })
  return rows.filter(row => !row.removed).sort((a, b) => (b.last ?? 0) - (a.last ?? 0))
})
const initializing = ref(true)
const initError = ref('')
const revision = ref(0)
// 在线面板首次打开才挂载。离开面板保留筛选状态，首次进入设置不读取队列。
const opened = ref(new Set<Section>())
const library = ref<InstanceType<typeof SuwayomiLibrary>>()
const search = ref<InstanceType<typeof SuwayomiSearch>>()
const queue = ref<InstanceType<typeof SuwayomiQueue>>()
const detail = ref<InstanceType<typeof SuwayomiDetail>>()
const queuedIds = ref<number[]>([])
function updateQueue(status: SuwayomiDownloadStatus) {
  queuedIds.value = status.queue.map(row => row.chapter_id)
}
function onQueued(id: number) {
  if (!queuedIds.value.includes(id)) queuedIds.value.push(id)
  void queue.value?.refresh()
}
function onFollow(id: number, followed: boolean) {
  library.value?.onFollow(id, followed)
  search.value?.onFollow(id, followed)
}
function onProgress(id: number, delta: number) {
  library.value?.onProgress(id, delta)
  search.value?.onProgress(id, delta)
}

function selectTab(section: Section) {
  tab.value = enabled.value || section === 'local' ? section : 'settings'
  if (tab.value !== 'local') opened.value.add(tab.value)
}

/** 保存后重建在线面板，隔离不同服务器的缓存、在途请求和下载队列。 */
function applySettings(data: SuwayomiSettings) {
  const firstLoad = !settings.value
  const resumeSearch = !enabled.value && data.enabled && entry !== 'local' && entry !== 'settings'
  settings.value = data
  revision.value++
  queuedIds.value = []
  opened.value.clear()
  if (firstLoad && tab.value === 'local') return
  selectTab(firstLoad || resumeSearch ? entry : tab.value)
}

async function loadSettings() {
  initializing.value = true
  initError.value = ''
  try {
    applySettings(await api.getSettings())
  } catch (err) {
    initError.value = suwayomiError(err, '读取配置失败')
  } finally {
    initializing.value = false
  }
}
onMounted(loadSettings)
</script>

<template>
  <section class="tracking pa-2 pa-md-4" aria-label="追更中心">
    <VCard class="mb-4">
      <div class="d-flex align-center justify-space-between flex-wrap gap-2 pa-3 pa-md-4">
        <div class="tracking-title d-flex align-center flex-wrap gap-2">
          <h1 class="text-h5 font-weight-bold">追更中心</h1>
        </div>
        <MangaFollow />
      </div>
      <nav class="sections" aria-label="追更中心导航">
        <button
          v-for="section in visibleSections"
          :key="section.id"
          type="button"
          :aria-current="tab === section.id ? 'page' : undefined"
          :disabled="!settings && section.id !== 'local'"
          @click="selectTab(section.id)"
        >
          <VIcon :icon="section.icon" size="small" />{{ section.title }}
          <span
            v-if="section.id === 'downloads' && queuedIds.length"
            class="num queue-count"
            :aria-label="`队列 ${queuedIds.length} 项`"
            >{{ queuedIds.length > 99 ? '99+' : queuedIds.length }}</span
          >
        </button>
      </nav>
    </VCard>
    <VCard v-if="tab === 'local'" class="pa-4 mb-4">
      <div class="d-flex align-center gap-2">
        <h2 class="text-subtitle-1 font-weight-bold">最近检查</h2>
        <span v-if="activity" class="text-caption text-medium-emphasis">共 {{ activity.length }} 部</span>
        <VSpacer />
        <VBtn
          icon="mdi-refresh"
          variant="text"
          size="small"
          aria-label="刷新本地追更"
          :loading="localLoading"
          @click="refreshLocal"
        />
      </div>
      <VAlert v-if="localFailed" type="warning" variant="tonal">本地追更加载失败，请刷新重试。</VAlert>
      <div v-if="!localLoading && !localFailed && !activity?.length" class="empty">
        <strong>还没有追更的漫画</strong>
        <span>在漫画详情中选择「缺卷与追更」即可添加。</span>
        <VBtn color="primary" variant="tonal" to="/manga">去书架挑一本</VBtn>
      </div>
      <RouterLink
        v-for="row in activity"
        :key="row.id"
        class="activity"
        :to="{ path: '/manga/detail', query: { id: row.id } }"
      >
        <div class="text-truncate">
          <div class="text-truncate font-weight-bold">{{ row.title }}</div>
          <small class="text-medium-emphasis">{{
            row.last ? new Date(row.last * 1000).toLocaleString() : '尚未检查'
          }}</small>
        </div>
        <span v-if="row.error" class="text-warning">检查失败</span>
        <span v-else-if="row.added" class="text-primary">已提交 {{ row.added }} 项</span>
        <span v-else-if="row.missing_count"
          >缺 {{ row.missing_count }} {{ row.rule.kind === 'volume' ? '卷' : '话' }}</span
        >
        <VIcon icon="mdi-chevron-right" />
      </RouterLink>
      <p v-if="settings && !enabled" class="mt-4 text-caption text-medium-emphasis">
        需要在线追更？在「连接设置」中启用 Suwayomi。
      </p>
    </VCard>
    <VProgressLinear v-if="initializing" indeterminate aria-label="正在读取连接设置" />
    <VAlert v-else-if="initError" type="error" variant="tonal"
      >{{ initError }}<VBtn variant="text" @click="loadSettings">重试</VBtn></VAlert
    >
    <template v-else-if="settings">
      <div v-if="enabled && (opened.has('library') || opened.has('search') || opened.has('downloads'))" :key="revision">
        <SuwayomiLibrary
          v-if="opened.has('library')"
          ref="library"
          :active="tab === 'library'"
          @select="detail?.open($event)"
          @search="selectTab('search')"
        />
        <SuwayomiSearch
          v-if="opened.has('search')"
          ref="search"
          :active="tab === 'search'"
          :keyword="keyword"
          @select="detail?.open($event)"
        />
        <div v-show="tab === 'downloads'">
          <SuwayomiQueue ref="queue" :enabled="enabled" :active="tab === 'downloads'" @updated="updateQueue" />
        </div>
        <SuwayomiDetail
          ref="detail"
          :queued-ids="queuedIds"
          @queued="onQueued"
          @follow="onFollow"
          @progress="onProgress"
        />
      </div>
      <SuwayomiSettingsPanel
        v-if="opened.has('settings')"
        v-show="tab === 'settings'"
        :settings="settings"
        @saved="applySettings"
      />
    </template>
  </section>
</template>

<style scoped>
.tracking {
  container-type: inline-size;
}
.activity {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px 0;
  border-top: var(--mp-thin-border);
  color: inherit;
  font-size: 14px;
}
.activity > div {
  flex: 1;
  min-width: 0;
}
.sections {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  border-block-start: var(--mp-frame-border);
}
.sections button {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  padding: 0.875rem 0.25rem;
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-body);
  border-inline-end: var(--mp-thin-border);
}
.sections button:not(:disabled, [aria-current]):hover {
  background: var(--mp-tone);
  color: var(--mp-ink);
}
.sections button[aria-current] {
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-weight: 800;
}
.sections button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.sections button:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -0.25rem;
}
.queue-count {
  font-size: var(--mp-text-caption);
  line-height: 1.4;
  padding-inline: 0.35rem;
  border: 1px solid currentColor;
  border-radius: 1rem;
}
.tracking :deep(.empty) {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1.375rem;
  background: var(--mp-tone-soft);
  padding: 3rem 0.5rem;
  text-align: center;
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-body);
}
@container (max-width: 33rem) {
  .tracking-title {
    flex-direction: column;
    align-items: flex-start !important;
  }
  .sections button {
    position: relative;
    flex-direction: column;
    gap: 0.25rem;
    font-size: var(--mp-text-caption);
    padding: 0.625rem 0.125rem;
  }
  .queue-count {
    position: absolute;
    top: 0.2rem;
    right: 0.15rem;
    font-size: var(--mp-text-micro);
    padding-inline: 0.2rem;
  }
}
</style>
