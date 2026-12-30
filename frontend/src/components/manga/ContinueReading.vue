<script setup lang="ts">
import { readerApi, type ReadingEntry } from '@/api/mangaReader'

const entries = ref<ReadingEntry[]>([])
const loading = ref(false)
const failed = ref(false)
async function refresh() {
  if (loading.value) return
  loading.value = true
  try {
    entries.value = await readerApi.recent()
    failed.value = false
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}
function onVisible() {
  if (!document.hidden) void refresh()
}
function start() {
  void refresh()
  document.addEventListener('visibilitychange', onVisible)
}
function stop() {
  document.removeEventListener('visibilitychange', onVisible)
}
onMounted(start)
onActivated(start)
onDeactivated(stop)
onBeforeUnmount(stop)
defineExpose({ refresh })
</script>

<template>
  <VCard v-if="entries.length || failed || loading" class="pa-4" :loading="loading">
    <div class="d-flex align-center justify-space-between">
      <h2 class="text-h6">继续阅读</h2>
      <VBtn icon="mdi-refresh" variant="text" size="small" aria-label="同步阅读进度" @click="refresh" />
    </div>
    <p v-if="failed" role="status">阅读记录同步失败，请刷新重试。</p>
    <div class="reading-strip">
      <RouterLink
        v-for="item in entries"
        :key="item.id"
        :to="{ path: '/manga/reader', query: { id: item.id } }"
        class="reading-entry"
      >
        <VImg v-if="item.cover" :src="item.cover" width="58" height="82" rounded cover />
        <VIcon v-else icon="mdi-book-open-page-variant-outline" size="40" color="primary" />
        <div class="overflow-hidden">
          <strong class="d-block text-truncate">{{ item.series || item.title }}</strong>
          <div v-if="item.series" class="text-caption text-truncate">{{ item.title }}</div>
          <VProgressLinear class="my-2" color="primary" :model-value="(100 * item.page) / item.total" rounded />
          <div class="text-caption text-medium-emphasis">第 {{ item.page }} / {{ item.total }} 页</div>
        </div>
      </RouterLink>
    </div>
  </VCard>
</template>

<style scoped>
.reading-strip {
  display: flex;
  overflow-x: auto;
  gap: 14px;
  scroll-snap-type: x proximity;
  padding: 4px;
}
.reading-entry {
  display: grid;
  align-items: center;
  grid-template-columns: 58px minmax(0, 1fr);
  gap: 12px;
  flex: 0 0 min(278px, 94%);
  padding: 10px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.045);
  color: inherit;
  text-decoration: none;
  scroll-snap-align: start;
}
.reading-entry:hover,
.reading-entry:focus-visible {
  background: rgba(var(--v-theme-primary), 0.12);
}
</style>
