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
  <section class="continue-panel" aria-label="继续阅读">
    <div class="continue-head">
      <h2>继续阅读</h2>
      <div class="continue-actions">
        <span v-if="entries.length" class="continue-count num">{{ entries.length }} 部进行中</span>
        <VBtn icon="mdi-refresh" variant="text" size="small" aria-label="同步阅读进度" :loading="loading" @click="refresh" />
      </div>
    </div>
    <p v-if="failed" role="status" class="continue-tip">阅读记录同步失败，请刷新重试。</p>
    <div v-else-if="entries.length" class="reading-strip">
      <RouterLink
        v-for="(item, idx) in entries"
        :key="item.id"
        :to="{ path: '/manga/reader', query: { id: item.id } }"
        class="reading-entry"
        :class="{ 'reading-entry--lead': idx === 0 }"
      >
        <div class="reading-cover">
          <VImg v-if="item.cover" :src="item.cover" cover aspect-ratio="0.72" />
          <div v-else class="reading-cover-empty">
            <VIcon icon="mdi-book-open-page-variant-outline" size="28" />
          </div>
          <span class="reading-badge num">{{ Math.round((100 * item.page) / Math.max(1, item.total)) }}%</span>
        </div>
        <div class="reading-meta">
          <strong class="reading-title">{{ item.series || item.title }}</strong>
          <div v-if="item.series" class="reading-chapter">{{ item.title }}</div>
          <div class="reading-track" role="progressbar" :aria-valuenow="item.page" :aria-valuemax="item.total">
            <span class="reading-fill" :style="{ width: `${Math.min(100, (100 * item.page) / Math.max(1, item.total))}%` }" />
          </div>
          <div class="reading-page num">第 {{ item.page }} / {{ item.total }} 页</div>
        </div>
      </RouterLink>
    </div>
    <div v-else-if="!loading" class="continue-empty">
      <span>暂无在读记录</span>
      <VBtn size="small" variant="outlined" to="/manga">前往书架</VBtn>
    </div>
    <div v-else class="reading-skeleton" aria-label="加载阅读记录" />
  </section>
</template>

<style scoped>
.continue-panel {
  border: var(--mp-frame-border, 2.5px solid #111);
  background: var(--mp-surface);
  padding: 16px 18px;
}
.continue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 10px;
  margin-bottom: 14px;
  border-bottom: 2px solid var(--mp-ink, #111);
}
.continue-head h2 {
  font-size: 1.05rem;
  font-weight: 800;
  letter-spacing: 0.04em;
  margin: 0;
}
.continue-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.continue-count {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border: 1.5px solid var(--mp-ink, #111);
  background: var(--mp-surface);
  font-size: 0.72rem;
  font-weight: 700;
  border-radius: 999px;
}
.continue-tip,
.continue-empty {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 88px;
  font-size: 0.88rem;
  color: var(--mp-muted-fg);
}
.reading-strip {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(250px, 100%), 1fr));
  gap: 12px;
}
.reading-entry {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  padding: 10px;
  border: 1.5px solid var(--mp-ink, #111);
  background: var(--mp-surface);
  color: inherit;
  text-decoration: none;
  transition: background-image 0.15s ease, transform 0.15s ease, box-shadow 0.15s ease;
}
.reading-entry--lead {
  background-image: var(--mp-tone-soft);
}
.reading-entry:hover,
.reading-entry:focus-visible {
  background-image: var(--mp-hatch-soft);
  box-shadow: 3px 3px 0 var(--mp-ink, #111);
  transform: translate(-1px, -1px);
  outline: none;
}
.reading-cover {
  position: relative;
  border: 1px solid var(--mp-ink, #111);
  overflow: hidden;
  background: var(--mp-muted);
  aspect-ratio: 0.72;
}
.reading-cover-empty {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
}
.reading-badge {
  position: absolute;
  inset-block-end: 3px;
  inset-inline-end: 3px;
  padding: 1px 5px;
  border: 1px solid var(--mp-ink, #111);
  background: var(--mp-surface);
  color: var(--mp-ink, #111);
  font-size: 0.65rem;
  font-weight: 800;
  line-height: 1.2;
}
.reading-meta {
  min-width: 0;
  display: grid;
  gap: 5px;
}
.reading-title {
  font-size: 0.92rem;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.reading-chapter,
.reading-page {
  font-size: 0.76rem;
  color: var(--mp-muted-fg);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.reading-track {
  height: 8px;
  border: 1px solid var(--mp-ink, #111);
  background: var(--mp-surface);
  overflow: hidden;
}
.reading-fill {
  display: block;
  height: 100%;
  background: var(--mp-hatch-bar, repeating-linear-gradient(-45deg, #111 0 4px, #555 4px 6px));
}
.reading-skeleton {
  height: 104px;
  background-image: var(--mp-tone);
  border: 1px dashed var(--mp-border);
}
</style>
