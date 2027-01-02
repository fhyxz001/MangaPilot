<script setup lang="ts">
import { readerApi, type ReadingEntry } from '@/api/mangaReader'

/** 历史页复用此组件时不需要指向自身的链接。 */
defineProps<{ showHistoryLink?: boolean }>()

const entries = ref<ReadingEntry[]>([])
const loading = ref(false)
const failed = ref(false)

/** 最近一本作为主画格，另外三本在下方分镜中直接续读。 */
const items = computed(() => entries.value.slice(0, 4))
function percentOf(entry: ReadingEntry) {
  return Math.min(100, Math.round((100 * entry.page) / Math.max(1, entry.total)))
}

/** 本地与在线章节的编号可能相同，列表键和链接都要带上来源。 */
function entryKey(entry: ReadingEntry) {
  return `${entry.source ?? 'local'}:${entry.id}`
}
function readerLink(entry: ReadingEntry) {
  return {
    path: '/manga/reader',
    query: entry.source ? { id: entry.id, source: entry.source, cid: entry.cid } : { id: entry.id },
  }
}

async function refresh() {
  if (loading.value) return
  loading.value = true
  try {
    entries.value = await readerApi.recent({ online: true })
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
    <div class="standing-head">
      <h2>继续阅读</h2>
      <RouterLink v-if="showHistoryLink" class="history-link" to="/manga/history">阅读历史 →</RouterLink>
      <VBtn
        icon="mdi-refresh"
        variant="text"
        size="small"
        aria-label="同步阅读进度"
        :loading="loading"
        @click="refresh"
      />
    </div>

    <div v-if="failed || (!items.length && !loading)" role="status" class="standing-empty">
      <div class="book-stage" aria-hidden="true">
        <!-- 翻开的书页和书签。线稿继承纸墨色，深浅主题共用。 -->
        <svg
          viewBox="0 0 160 136"
          fill="var(--mp-paper)"
          stroke="currentColor"
          stroke-width="3"
          stroke-linejoin="round"
        >
          <path fill="currentColor" d="M4 50L77 63 149 36 155 108Q110 107 82 128Q51 108 5 118Z" />
          <path d="M9 43Q46 36 76 55Q108 30 145 29L151 102Q107 103 82 122Q46 103 9 111Z" />
          <path d="M16 34Q47 26 76 50Q100 26 139 20L145 95Q105 98 81 118Q47 97 15 105Z" />
          <path
            d="M76 50L81 118M25 47Q50 44 67 58M25 55Q48 52 67 66M26 63Q44 60 56 67M91 56Q107 42 131 39M92 65Q107 51 132 48M93 74Q105 63 126 58"
            stroke-width="2"
            fill="none"
          />
          <path fill="currentColor" d="M43 35L44 76 51 71 58 80 57 39Z" />
          <path d="M68 27L60 10 72 25M81 22L82 3 85 21M94 22L108 9 98 24" stroke-width="1" fill="currentColor" />
        </svg>
      </div>
      <div class="standing-empty__copy">
        <strong class="speech-empty">{{ failed ? '阅读记录同步失败' : '暂无在读记录' }}</strong>
        <p>{{ failed ? '请检查网络或稍后再试。' : '打开书架中的任意漫画开始阅读，这里会自动同步进度与书签。' }}</p>
        <VBtn v-if="failed" variant="outlined" @click="refresh">重试</VBtn>
        <VBtn v-else variant="flat" prepend-icon="mdi-bookshelf" to="/manga">前往书架</VBtn>
      </div>
    </div>

    <div v-else-if="items.length" class="standing-grid" :style="{ '--book-columns': Math.max(1, items.length - 1) }">
      <RouterLink
        v-for="(entry, index) in items"
        :key="entryKey(entry)"
        :to="readerLink(entry)"
        class="standing-book"
        :class="{ 'standing-lead': index === 0 }"
      >
        <div :class="{ 'book-stage': index === 0 }">
          <div class="standing-cover">
            <VImg v-if="entry.cover" :src="entry.cover" cover height="100%" width="100%" />
            <VIcon v-else icon="mdi-book-open-page-variant-outline" />
          </div>
        </div>
        <div class="standing-meta">
          <strong class="standing-title" :title="entry.series || entry.title">{{ entry.series || entry.title }}</strong>
          <span v-if="entry.series" class="standing-chapter" :title="entry.title">{{ entry.title }}</span>
          <div
            class="standing-track"
            role="progressbar"
            :aria-label="`${entry.title} 阅读进度`"
            :aria-valuenow="entry.page"
            :aria-valuemax="entry.total"
          >
            <span :style="{ width: `${percentOf(entry)}%` }" />
          </div>
          <div class="standing-page">
            <span>{{ entry.page }} / {{ entry.total }} 页</span><b>{{ percentOf(entry) }}%</b>
          </div>
          <span v-if="!index" class="read-link">继续阅读 <VIcon icon="mdi-arrow-right" size="18" /></span>
        </div>
      </RouterLink>
    </div>
    <div v-else class="standing-grid" style="--book-columns: 3" aria-label="加载阅读记录">
      <div v-for="n in 4" :key="n" class="standing-book" :class="{ 'standing-lead': n === 1 }">
        <div :class="{ 'book-stage': n === 1 }">
          <div class="standing-cover standing-skel-surface" />
        </div>
        <div class="standing-meta">
          <div class="standing-skel-line" style="inline-size: 72%" />
          <div class="standing-skel-line" style="inline-size: 52%; block-size: 0.78rem" />
          <div class="standing-skel-line" style="inline-size: 100%; block-size: 0.45rem" />
        </div>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.standing-book-panel {
  min-width: 0;
  display: flex;
  flex-direction: column;
  container-type: inline-size;
  color: var(--mp-ink);
  background: var(--mp-paper);
  border: 3px solid currentColor;
  box-shadow: 3px 3px 0 var(--mp-ink);
}
.standing-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-inline-end: 5px;
  border-bottom: 2px solid currentColor;
  background: var(--mp-tone);
}
.standing-head h2 {
  margin: 0;
  background: var(--mp-ink);
  color: var(--mp-paper);
  padding: 6px 34px 8px 16px;
  font-size: var(--mp-text-display);
  font-weight: 900;
  letter-spacing: 0.06em;
  line-height: 1.25;
  clip-path: polygon(0 0, 100% 0, calc(100% - 17px) 100%, 0 100%);
}
.standing-head span {
  margin-inline-end: auto;
  font: 900 var(--mp-text-caption) serif;
  letter-spacing: 0.12em;
}
.standing-head :deep(.v-btn),
.history-link {
  margin-inline-start: auto;
}
.history-link {
  padding: 8px 4px;
  font-size: var(--mp-text-subbody);
  font-weight: 700;
  white-space: nowrap;
  text-decoration: none;
  background: var(--mp-paper);
}
.history-link:hover {
  text-decoration: underline;
}
.history-link + :deep(.v-btn) {
  margin-inline-start: 0;
}
.standing-grid {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(var(--book-columns), minmax(0, 1fr));
  grid-template-rows: 1fr;
}
.standing-book,
.standing-empty {
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 10px;
  color: inherit;
  text-decoration: none;
}
.standing-book:not(.standing-lead) {
  border-top: 2px solid currentColor;
}
.standing-book:nth-child(n + 3) {
  border-inline-start: 1px solid var(--mp-ink-soft);
}
.standing-lead,
.standing-empty {
  flex: 1;
  grid-column: 1 / -1;
  grid-template-columns: 40% minmax(0, 1fr);
  padding: 0;
  gap: 0;
}
.book-stage {
  align-self: stretch;
  display: grid;
  place-items: center;
  position: relative;
  isolation: isolate;
  padding: 16px 10px;
  background: var(--mp-tone-strong), var(--mp-paper-alt);
  border-inline-end: 2px solid currentColor;
}
.book-stage::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  background: repeating-conic-gradient(
    from 26deg,
    currentColor 0deg 0.65deg,
    transparent 1deg 7deg,
    currentColor 7.1deg 7.4deg,
    transparent 7.7deg 11deg
  );
  mask-image: radial-gradient(ellipse closest-side, transparent 55%, black 155%);
}
.book-stage svg {
  width: min(86%, 165px);
  transform: rotate(-7deg);
}
.standing-cover {
  position: relative;
  display: grid;
  place-items: center;
  width: 100%;
  aspect-ratio: 0.7;
  overflow: hidden;
  border: 1px solid currentColor;
  background: var(--mp-paper);
}
.standing-cover :deep(.v-img) {
  position: absolute;
  inset: 0;
}
.standing-lead .standing-cover {
  width: min(82%, 154px);
  border-width: 2px;
  box-shadow:
    2px 2px var(--mp-paper),
    4px 4px var(--mp-ink);
  transform: rotate(-3deg);
}
.standing-meta,
.standing-empty__copy {
  display: flex;
  align-items: stretch;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  font-size: var(--mp-text-caption);
  line-height: 1.4;
}
.standing-lead .standing-meta,
.standing-empty__copy {
  gap: 8px;
  font-size: var(--mp-text-body);
  padding: clamp(12px, 4cqi, 32px);
}
.standing-title,
.standing-chapter {
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
}
.standing-title {
  font-size: var(--mp-text-body);
  font-weight: 800;
}
.standing-lead .standing-title {
  font:
    900 clamp(1.1rem, 4.5cqi, 1.85rem)/1.25 'Songti SC',
    'SimSun',
    serif;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  white-space: normal;
  overflow-wrap: anywhere;
}
.standing-chapter,
.standing-empty__copy p {
  color: var(--mp-ink-muted);
}
.standing-page {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
}
.standing-track {
  background: var(--mp-paper-alt);
  height: 5px;
  border: 1px solid var(--mp-ink-soft);
}
.standing-lead .standing-track {
  height: 9px;
  border-color: currentColor;
  margin-top: 6px;
}
.standing-track span {
  display: block;
  height: 100%;
  background: var(--mp-hatch-bar);
}
.read-link {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  align-self: start;
  margin-top: 4px;
  padding: 8px 14px;
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-weight: 800;
}
.standing-book:is(:hover, :focus-visible, :active) {
  background: var(--mp-tone-soft);
}
.standing-book:is(:hover, :focus-visible, :active) .standing-title {
  text-decoration: underline;
}
.standing-book:focus-visible {
  outline: 2px solid;
  outline-offset: -4px;
}
.standing-empty__copy {
  align-items: flex-start;
  gap: 16px;
}
.standing-empty__copy p {
  line-height: 1.7;
  margin: 0;
}
.speech-empty {
  position: relative;
  border: 2px solid;
  padding: 12px 20px;
  border-radius: 51% 46% 55% 45% / 48% 53% 48% 52%;
  font-size: clamp(0.94rem, 3.5cqi, 1.3rem);
  transform: rotate(-3deg);
}
.speech-empty::after {
  content: '';
  position: absolute;
  left: 4px;
  bottom: 3px;
  width: 15px;
  height: 12px;
  transform: skew(-42deg) rotate(-13deg);
  border-left: 2px solid;
  border-bottom: 2px solid;
  background: var(--mp-paper);
}
.standing-skel-surface,
.standing-skel-line {
  background: var(--mp-tone-soft);
}
.standing-skel-line {
  block-size: 1rem;
  border-radius: 2px;
}
@container (max-width: 530px) {
  .standing-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .standing-book:not(.standing-lead) {
    grid-template-columns: 34px minmax(0, 1fr);
    padding: 8px 12px;
    border-inline: none;
    border-top-width: 1px;
  }
  .standing-book:not(.standing-lead) .standing-meta {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 10px;
  }
  .standing-chapter {
    grid-column: 1;
  }
  .standing-page {
    grid-row: 1 / 3;
    grid-column: 2;
    flex-direction: column-reverse;
    text-align: end;
  }
  .standing-track {
    grid-column: 1 / -1;
  }
  .standing-lead .standing-cover {
    width: min(95%, 132px);
  }
}
@container (max-width: 430px) {
  .standing-head span {
    display: none;
  }
  .standing-head {
    gap: 4px;
    flex-wrap: wrap;
  }
  .standing-head h2 {
    font-size: var(--mp-text-heading);
    padding-inline: 10px 24px;
  }
}
@container (max-width: 360px) {
  .speech-empty {
    padding: 12px;
    font-size: var(--mp-text-body);
  }
  .standing-empty__copy {
    gap: 12px;
  }
  .read-link {
    padding: 8px 10px;
    gap: 6px;
  }
}
</style>
