<script setup lang="ts">
import { useRouter } from 'vue-router'
import { mangaApi, type BangumiRelationItem, type SeriesRelationsResult } from '@/api/manga'
import { getApiErrorMessage } from '@/api'

const props = defineProps<{
  seriesId: number
  metadataSource?: string | null
  metadataId?: string | null
}>()

const router = useRouter()
const loading = ref(false)
const refreshing = ref(false)
const error = ref('')
const includeVolumes = ref(false)
const data = ref<SeriesRelationsResult | null>(null)

const isBangumiBound = computed(
  () => props.metadataSource === 'bangumi' && Boolean(props.metadataId && /^\d+$/.test(props.metadataId)),
)

let seq = 0

async function load(refresh = false) {
  if (!isBangumiBound.value || !props.seriesId) {
    data.value = null
    error.value = ''
    return
  }
  const current = ++seq
  if (refresh) refreshing.value = true
  else loading.value = true
  error.value = ''
  try {
    const result = await mangaApi.getSeriesRelations(props.seriesId, {
      refresh,
      includeVolumes: includeVolumes.value,
    })
    if (current !== seq) return
    data.value = result
  } catch (cause) {
    if (current !== seq) return
    error.value = getApiErrorMessage(cause) || '加载 Bangumi 关联作品失败'
  } finally {
    if (current === seq) {
      loading.value = false
      refreshing.value = false
    }
  }
}

function toggleVolumes() {
  includeVolumes.value = !includeVolumes.value
  void load(false)
}

function openLocalManga(id: number) {
  void router.push({ path: '/manga/detail', query: { id: String(id) } })
}

function openLocalNovel(name: string) {
  void router.push({ path: '/novel/detail', query: { name } })
}

function openExplore(item: BangumiRelationItem) {
  void router.push({ path: '/explore/detail', query: { id: item.id, source: 'bangumi' } })
}

watch(
  () => [props.seriesId, props.metadataSource, props.metadataId] as const,
  () => {
    includeVolumes.value = false
    void load(false)
  },
  { immediate: true },
)
</script>

<template>
  <VCard v-if="isBangumiBound" class="mb-4 relations-card" variant="outlined">
    <div class="d-flex flex-wrap align-center justify-space-between pa-3 gap-2">
      <div class="d-flex flex-wrap align-center gap-2">
        <strong>关联作品</strong>
        <VChip v-if="data?.source === 'archive'" size="x-small" color="success" variant="tonal">
          Bangumi Archive 离线
        </VChip>
        <VChip v-else-if="data?.source === 'api'" size="x-small" color="primary" variant="tonal">
          Bangumi 在线
        </VChip>
        <span v-if="data && data.items.length" class="text-caption text-medium-emphasis num">
          共 {{ data.items.length }} 项
        </span>
      </div>
      <div class="d-flex flex-wrap align-center gap-1">
        <VBtn
          v-if="data && data.volume_count > 0"
          size="small"
          variant="text"
          @click="toggleVolumes"
        >
          {{ includeVolumes ? '隐藏单行本' : `显示单行本（${data.volume_count}）` }}
        </VBtn>
        <VBtn
          size="small"
          variant="tonal"
          prepend-icon="mdi-refresh"
          :loading="refreshing"
          :disabled="loading"
          @click="load(true)"
        >
          在线刷新
        </VBtn>
      </div>
    </div>

    <VDivider />

    <div v-if="loading && !data" class="pa-4 d-flex align-center gap-3 text-body-2 text-medium-emphasis">
      <VProgressCircular indeterminate size="18" width="2" color="primary" />
      <span>正在加载 Bangumi 关联条目…</span>
    </div>

    <VAlert v-else-if="error" type="warning" variant="tonal" density="compact" class="ma-3">
      <div class="d-flex align-center justify-space-between gap-2 flex-wrap">
        <span>{{ error }}</span>
        <VBtn size="x-small" variant="text" @click="load(false)">重试</VBtn>
      </div>
    </VAlert>

    <div v-else-if="data && !data.items.length" class="pa-4 text-body-2 text-medium-emphasis">
      暂无系列关联作品{{ data.volume_count > 0 ? `（含 ${data.volume_count} 条单行本关联，可点击上方展开）` : '' }}。
    </div>

    <div v-else-if="data?.items.length" class="relations-grid pa-3">
      <div v-for="item in data.items" :key="`${item.id}-${item.relation}`" class="relation-item">
        <div class="relation-cover">
          <VImg v-if="item.cover_url" :src="item.cover_url" cover aspect-ratio="0.72" />
          <div v-else class="relation-cover__fallback">
            <VIcon :icon="item.type === 1 ? 'mdi-book-open-variant' : item.type === 2 ? 'mdi-television-play' : 'mdi-link-variant'" size="22" />
          </div>
        </div>
        <div class="relation-body">
          <div class="d-flex flex-wrap align-center gap-1 mb-1">
            <VChip size="x-small" color="primary" variant="flat">{{ item.relation }}</VChip>
            <VChip size="x-small" variant="tonal">{{ item.type_label }}</VChip>
            <span v-if="item.score" class="text-caption text-medium-emphasis num">★ {{ item.score.toFixed(1) }}</span>
            <span v-if="item.date" class="text-caption text-medium-emphasis num">{{ item.date.slice(0, 7) }}</span>
          </div>
          <div class="relation-title text-body-2 font-weight-medium text-truncate" :title="item.title">
            {{ item.title }}
          </div>
          <div
            v-if="item.name && item.name !== item.title"
            class="text-caption text-medium-emphasis text-truncate"
            :title="item.name"
          >
            {{ item.name }}
          </div>
          <div class="d-flex flex-wrap align-center gap-1 mt-2">
            <VBtn
              v-if="item.local_series_id"
              size="x-small"
              color="success"
              variant="tonal"
              prepend-icon="mdi-bookshelf"
              @click="openLocalManga(item.local_series_id)"
            >
              漫画在库
            </VBtn>
            <VBtn
              v-if="item.local_novel_series"
              size="x-small"
              color="info"
              variant="tonal"
              prepend-icon="mdi-book-open-page-variant-outline"
              @click="openLocalNovel(item.local_novel_series)"
            >
              轻小说在库
            </VBtn>
            <VBtn
              v-if="item.explore_source === 'bangumi' && !item.local_series_id"
              size="x-small"
              variant="tonal"
              prepend-icon="mdi-compass-outline"
              @click="openExplore(item)"
            >
              探索详情
            </VBtn>
            <VBtn
              size="x-small"
              variant="text"
              :href="item.url"
              target="_blank"
              rel="noopener noreferrer"
              append-icon="mdi-open-in-new"
            >
              Bangumi
            </VBtn>
          </div>
        </div>
      </div>
    </div>
  </VCard>
</template>

<style scoped>
.relations-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 12px;
}

.relation-item {
  display: flex;
  gap: 10px;
  padding: 10px;
  border-radius: 10px;
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  background: rgba(var(--v-theme-surface-variant), 0.14);
  min-width: 0;
}

.relation-cover {
  flex: 0 0 54px;
  inline-size: 54px;
  block-size: 76px;
  border-radius: 6px;
  overflow: hidden;
  background: rgba(var(--v-border-color), var(--v-border-opacity));
}

.relation-cover__fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  inline-size: 100%;
  block-size: 100%;
  color: rgba(var(--v-theme-on-surface), 0.45);
}

.relation-body {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
}

.relation-title {
  line-height: 1.35;
}

.num {
  font-variant-numeric: tabular-nums;
}
</style>
