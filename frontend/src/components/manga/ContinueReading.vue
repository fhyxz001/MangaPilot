<script setup lang="ts">
import { readerApi, type ReadingEntry } from '@/api/mangaReader'

const entries = ref<ReadingEntry[]>([])
const loading = ref(false)
const failed = ref(false)

/** 首页左上角仅立式陈列上一次阅读的那一本书（#18）。 */
const latest = computed(() => entries.value[0])
const percent = computed(() =>
  latest.value ? Math.min(100, Math.round((100 * latest.value.page) / Math.max(1, latest.value.total))) : 0,
)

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
  <aside class="standing-book-panel" aria-label="继续阅读">
    <span class="standing-sfx" aria-hidden="true">ドン!</span>
    <div class="standing-head">
      <h2>继续阅读</h2>
      <VBtn icon="mdi-refresh" variant="text" size="x-small" aria-label="同步阅读进度" :loading="loading" @click="refresh" />
    </div>

    <div v-if="failed" role="status" class="standing-empty">
      <span>阅读记录同步失败</span>
      <VBtn size="small" variant="outlined" @click="refresh">重试</VBtn>
    </div>

    <RouterLink
      v-else-if="latest"
      :to="{ path: '/manga/reader', query: { id: latest.id } }"
      class="standing-book"
    >
      <div class="standing-cover">
        <VImg v-if="latest.cover" :src="latest.cover" cover aspect-ratio="0.68" />
        <div v-else class="standing-cover-empty">
          <VIcon icon="mdi-book-open-page-variant-outline" size="42" />
        </div>
        <span class="standing-badge num">{{ percent }}%</span>
      </div>

      <div class="standing-meta">
        <strong class="standing-title" :title="latest.series || latest.title">
          {{ latest.series || latest.title }}
        </strong>
        <span v-if="latest.series" class="standing-chapter" :title="latest.title">{{ latest.title }}</span>
        <div class="standing-track" role="progressbar" :aria-valuenow="latest.page" :aria-valuemax="latest.total">
          <span class="standing-fill" :style="{ width: `${percent}%` }" />
        </div>
        <span class="standing-page num">第 {{ latest.page }} / {{ latest.total }} 页</span>
        <span class="standing-cta">继续阅读 →</span>
      </div>
    </RouterLink>

    <div v-else-if="!loading" class="standing-empty">
      <div class="standing-cover-placeholder">
        <VIcon icon="mdi-book-outline" size="36" />
        <span class="placeholder-spark" aria-hidden="true">✦</span>
      </div>
      <div class="speech-empty">暂无在读记录</div>
      <VBtn size="small" variant="outlined" to="/manga">前往书架</VBtn>
    </div>

    <div v-else class="standing-skeleton" aria-label="加载阅读记录" />
  </aside>
</template>

<style scoped>
.standing-book-panel {
  position: relative;
  display: flex;
  flex-direction: column;
  border-top: 2px solid var(--mp-ink, #111);
  border-inline-start: 2px solid var(--mp-ink, #111);
  border-inline-end: 3.5px solid var(--mp-ink, #111);
  border-bottom: 3.5px solid var(--mp-ink, #111);
  background: var(--mp-paper, #fff);
  background-image: radial-gradient(circle, rgba(17, 17, 17, 0.055) 1px, transparent 1.1px);
  background-size: 7px 7px;
  padding: 14px;
  box-shadow: 5px 5px 0 var(--mp-ink, #111);
  height: 100%;
  min-width: 0;
}
.standing-sfx {
  position: absolute;
  top: -10px;
  inset-inline-start: 10px;
  padding: 0 7px;
  background: var(--mp-ink, #111);
  color: var(--mp-paper, #fff);
  font-size: 0.68rem;
  font-weight: 900;
  font-style: italic;
  letter-spacing: 0.06em;
  transform: rotate(-4deg);
  pointer-events: none;
  user-select: none;
}
.standing-cover-placeholder {
  position: relative;
  aspect-ratio: 0.68;
  border: 1.5px dashed var(--mp-ink, #111);
}
.placeholder-spark {
  position: absolute;
  top: 10px;
  inset-inline-end: 12px;
  font-size: 0.9rem;
  opacity: 0.55;
}
.speech-empty {
  padding: 4px 12px;
  border: 1.5px solid var(--mp-ink, #111);
  border-radius: 999px;
  background: var(--mp-paper, #fff);
  color: var(--mp-ink, #111);
  font-size: 0.8rem;
  font-weight: 700;
  box-shadow: 2px 2px 0 var(--mp-ink, #111);
}
.standing-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding-bottom: 8px;
  margin-bottom: 12px;
  border-bottom: 2px solid var(--mp-ink, #111);
}
.standing-head h2 {
  font-size: 1rem;
  font-weight: 800;
  letter-spacing: 0.04em;
  margin: 0;
}
.standing-book {
  display: flex;
  flex-direction: column;
  flex: 1;
  gap: 12px;
  color: inherit;
  text-decoration: none;
  min-width: 0;
}
.standing-cover {
  position: relative;
  border: 2px solid var(--mp-ink, #111);
  background: var(--mp-paper-alt, #f7f7f7);
  overflow: hidden;
  aspect-ratio: 0.68;
  width: 100%;
  box-shadow: 4px 4px 0 var(--mp-ink, #111);
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}
.standing-book:hover .standing-cover,
.standing-book:focus-visible .standing-cover {
  transform: translate(-2px, -2px);
  box-shadow: 6px 6px 0 var(--mp-ink, #111);
}
.standing-cover-empty,
.standing-cover-placeholder {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  background-image: var(--mp-tone-soft);
}
.standing-cover-placeholder {
  aspect-ratio: 0.68;
  border: 1.5px dashed var(--mp-ink, #111);
}
.standing-badge {
  position: absolute;
  inset-block-end: 6px;
  inset-inline-end: 6px;
  padding: 2px 7px;
  border: 1.5px solid var(--mp-ink, #111);
  border-radius: 999px;
  background: var(--mp-paper, #fff);
  color: var(--mp-ink, #111);
  font-size: 0.72rem;
  font-weight: 800;
  box-shadow: 1.5px 1.5px 0 var(--mp-ink, #111);
}
.standing-meta {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.standing-title {
  font-size: 0.96rem;
  font-weight: 800;
  line-height: 1.3;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.standing-chapter,
.standing-page {
  font-size: 0.76rem;
  color: var(--mp-muted-fg);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.standing-track {
  height: 8px;
  border: 1.5px solid var(--mp-ink, #111);
  background: var(--mp-paper, #fff);
  overflow: hidden;
}
.standing-fill {
  display: block;
  height: 100%;
  background: var(--mp-hatch-bar, repeating-linear-gradient(-45deg, #111 0 3px, #777 3px 5px));
}
.standing-cta {
  margin-top: 4px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 6px 12px;
  border: 2px solid var(--mp-ink, #111);
  border-radius: 999px;
  background: var(--mp-ink, #111);
  color: var(--mp-paper, #fff);
  font-size: 0.8rem;
  font-weight: 800;
  text-align: center;
}
.standing-book:hover .standing-cta {
  background: var(--mp-paper, #fff);
  color: var(--mp-ink, #111);
  box-shadow: 2px 2px 0 var(--mp-ink, #111);
}
.standing-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex: 1;
  gap: 10px;
  font-size: 0.84rem;
  color: var(--mp-muted-fg);
  text-align: center;
}
.standing-skeleton {
  flex: 1;
  min-height: 280px;
  background-image: var(--mp-tone);
  border: 1px dashed var(--mp-ink-soft);
}
</style>
