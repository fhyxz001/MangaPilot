<script setup lang="ts">
import api from '@/api'
import { formatBytes, type MangaDashboard } from '@/api/manga'
import ContinueReading from '@/components/manga/ContinueReading.vue'
import { useLibraryDashboard, useMangaPanel } from './useMangaPanel'

/** 仅查询本地已保存的追更规则与上次检查结果，不向来源站发起检查。 */
interface FollowActivity {
  id: number
  title: string
  removed?: boolean
  last?: number
  missing_count: number
  added?: number
  task?: string
  error?: string
  rule: { enabled: boolean; kind: 'volume' | 'chapter' }
}

defineEmits<{ shelf: [] }>()
const reading = ref<InstanceType<typeof ContinueReading>>()
const recentTab = ref<'updated' | 'new'>('updated')
const { data: stats, failed, loading, refresh: refreshStats } = useLibraryDashboard()
const {
  data: follows,
  failed: followFailed,
  loading: followLoading,
  refresh: refreshFollow,
} = useMangaPanel(async () => {
  const rows = await api.get<FollowActivity[]>('manga/follow/list', { feedback: 'silent' })
  return rows.filter(row => !row.removed).sort((a, b) => (b.last ?? 0) - (a.last ?? 0))
})
function refresh() {
  void reading.value?.refresh()
  void refreshStats()
  void refreshFollow()
}

const taskNames: Record<string, string> = {
  queued: '排队中',
  running: '检查中',
  pausing: '暂停中',
  paused: '已暂停',
  cancelling: '取消中',
}
function followStatus(row: FollowActivity) {
  if (row.task) return taskNames[row.task] ?? '处理中'
  if (row.error) return '检查失败'
  if (row.added) return `上次提交 ${row.added} 项`
  if (row.missing_count) return `缺 ${row.missing_count} ${row.rule.kind === 'volume' ? '卷' : '话'}`
  if (!row.rule.enabled) return '手动检查'
  return row.last ? '已检查' : '等待检查'
}

function formatUpdatedDate(ts?: number) {
  if (!ts) return ''
  const ms = ts > 1e12 ? ts : ts * 1000
  const date = new Date(ms)
  if (Number.isNaN(date.getTime())) return ''
  const now = new Date()
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const startTarget = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  const diffDays = Math.round((startToday - startTarget) / 86400000)
  if (diffDays === 0) return '今天'
  if (diffDays === 1) return '昨天'
  if (diffDays > 1 && diffDays < 7) return `${diffDays} 天前`
  return `${String(date.getMonth() + 1).padStart(2, '0')}/${String(date.getDate()).padStart(2, '0')}`
}

/** 更新按修改时间标注，入库仅依据首次建档时间，不以修改时间代替。 */
function shelfCards(rows: MangaDashboard['recent_series'], field: 'updated_at' | 'created_at') {
  return (rows ?? []).map(item => ({
    id: item.id,
    title: item.title,
    cover: item.cover_url,
    caption: item.item_count ? `共 ${item.item_count} 卷/话` : '暂无条目',
    dateLabel: formatUpdatedDate(item[field]),
  }))
}
const activeCards = computed(() =>
  recentTab.value === 'updated'
    ? shelfCards(stats.value?.recent_series, 'updated_at')
    : shelfCards(stats.value?.new_series, 'created_at'),
)
const topRanking = computed(() => stats.value?.ranking.slice(0, 5) ?? [])
</script>

<template>
  <main class="library-board">
    <header class="board-head">
      <div class="board-head__title">
        <h1>首页</h1>
      </div>
      <div class="board-actions">
        <VBtn
          icon="mdi-refresh"
          aria-label="刷新首页"
          variant="text"
          size="small"
          :loading="loading || followLoading"
          @click="refresh"
        />
        <VBtn size="small" variant="outlined" prepend-icon="mdi-bookshelf" to="/manga">我的书架</VBtn>
      </div>
    </header>

    <VAlert v-if="failed" type="error" variant="tonal" role="alert">
      {{ stats ? '刷新失败，当前显示上次统计。' : '更新与书库概况加载失败。' }}
      <VBtn variant="text" size="small" @click="refreshStats">重试</VBtn>
    </VAlert>

    <!-- 首页固定四块：继续阅读、追更动态、最近更新（含入库切换）、书库概况（含大小排行） -->
    <div class="board-grid top-row">
      <ContinueReading ref="reading" class="top-row__book" show-history-link />

      <section class="mag-panel top-row__overview" aria-label="追更动态">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>追更动态</h2>
          </div>
          <RouterLink to="/manga/suwayomi" class="section-link">追更中心 →</RouterLink>
        </div>
        <div v-if="followFailed" class="empty-line" role="alert">
          {{ follows ? '刷新失败，显示上次追更动态。' : '追更动态加载失败。' }}
          <VBtn size="small" variant="outlined" @click="refreshFollow">重试</VBtn>
        </div>
        <div v-if="follows?.length" class="follow-feed">
          <div class="follow-total">本地追更 · {{ follows.length }} 部</div>
          <RouterLink
            v-for="row in follows.slice(0, 4)"
            :key="row.id"
            class="follow-item"
            :to="{ path: '/manga/detail', query: { id: row.id } }"
          >
            <strong class="recent-title">{{ row.title }}</strong>
            <small class="meta-label">{{ row.last ? `上次检查：${formatUpdatedDate(row.last)}` : '尚未检查' }}</small>
            <b>{{ followStatus(row) }}</b>
          </RouterLink>
        </div>
        <div v-else-if="followLoading" class="follow-skeleton" aria-label="加载追更动态">
          <div class="skel-line skel-line--sm mb-2" style="inline-size: 38%" />
          <div v-for="n in 4" :key="n" class="follow-skel-row">
            <div class="skel-line" style="inline-size: 62%" />
            <div class="skel-line skel-line--badge" />
          </div>
        </div>
        <div v-else-if="!followFailed" class="follow-empty">
          <span class="mp-empty-bubble">暂无本地追更动态</span>
          <p>在线漫画的未读章节可在追更中心查看。</p>
        </div>
      </section>
      <svg class="panel-cut" viewBox="0 0 64 100" preserveAspectRatio="none" aria-hidden="true">
        <path d="M49 0H63L15 100H1Z" />
        <path
          d="M0 0H49L1 100H0M64 0H63L15 100H64"
          fill="none"
          stroke="currentColor"
          stroke-width="3"
          vector-effect="non-scaling-stroke"
        />
      </svg>
    </div>

    <div class="board-grid lower-grid">
      <svg class="page-cut" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 19L100 1V13L0 31Z" />
        <path
          d="M0 0V19L100 1V0M0 32V31L100 13V32"
          fill="none"
          stroke="currentColor"
          stroke-width="3"
          vector-effect="non-scaling-stroke"
        />
      </svg>

      <section class="mag-panel" :aria-label="recentTab === 'updated' ? '最近更新' : '最近入库'">
        <div class="section-head">
          <div class="section-title-wrap recent-tabs" role="tablist" aria-label="更新与入库切换">
            <button
              type="button"
              role="tab"
              :aria-selected="recentTab === 'updated'"
              :class="{ 'is-active': recentTab === 'updated' }"
              @click="recentTab = 'updated'"
            >
              最近更新
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="recentTab === 'new'"
              :class="{ 'is-active': recentTab === 'new' }"
              @click="recentTab = 'new'"
            >
              最近入库
            </button>
          </div>
          <RouterLink to="/manga/history?view=recommend" class="section-link">推荐 →</RouterLink>
        </div>
        <div
          v-if="activeCards.length"
          class="recent-grid"
          tabindex="0"
          role="group"
          :aria-label="`${recentTab === 'updated' ? '最近更新' : '最近入库'}，可横向滚动`"
        >
          <RouterLink
            v-for="item in activeCards"
            :key="item.id"
            class="recent-card"
            :to="{ path: '/manga/detail', query: { id: item.id } }"
          >
            <div class="recent-cover">
              <VImg v-if="item.cover" :src="item.cover" cover height="100%" />
              <div v-else class="recent-cover-empty">
                <VIcon icon="mdi-book-outline" size="28" />
              </div>
              <span v-if="item.dateLabel === '今天'" class="recent-count">今天</span>
            </div>
            <div class="recent-meta">
              <strong class="recent-title" :title="item.title">{{ item.title }}</strong>
              <span class="recent-sub num">
                <span :title="item.caption">{{ item.caption }}</span>
                <span v-if="item.dateLabel">{{ item.dateLabel }}</span>
              </span>
            </div>
          </RouterLink>
        </div>
        <div v-else-if="loading" class="recent-grid" aria-label="加载最近更新">
          <div v-for="n in 6" :key="n" class="recent-card">
            <div class="recent-cover skel-surface" />
            <div class="recent-meta">
              <div class="skel-line" style="block-size: 2.35rem" />
              <div class="skel-line skel-line--sm" style="inline-size: 65%" />
            </div>
          </div>
        </div>
        <div v-else-if="!failed" class="empty-line">
          {{ recentTab === 'updated' ? '暂无最近更新' : '暂无最近入库' }}
        </div>
        <div v-else class="empty-line">暂时无法读取书库</div>
      </section>

      <section class="mag-panel summary-panel" aria-label="书库概况">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>书库概况</h2>
          </div>
          <RouterLink to="/manga/manage?tab=stats" class="section-link">详细统计 →</RouterLink>
        </div>
        <template v-if="stats">
          <dl class="home-metrics">
            <div>
              <dt>系列数</dt>
              <dd>{{ stats.series_count.toLocaleString() }}</dd>
            </div>
            <div>
              <dt>卷 / 话</dt>
              <dd>{{ stats.item_count.toLocaleString() }}</dd>
            </div>
            <div>
              <dt>占用空间</dt>
              <dd>{{ formatBytes(stats.total_size) }}</dd>
            </div>
          </dl>
          <div v-if="topRanking.length" class="home-rank">
            <RouterLink
              v-for="(row, idx) in topRanking"
              :key="row.id"
              class="home-rank-row"
              :to="{ path: '/manga/detail', query: { id: row.id } }"
            >
              <span class="home-rank-pos num">{{ idx + 1 }}</span>
              <span class="home-rank-title text-truncate">{{ row.title }}</span>
              <span class="home-rank-size num">{{ formatBytes(row.size) }}</span>
            </RouterLink>
          </div>
        </template>
        <div v-else-if="loading" class="summary-skeleton" aria-label="加载书库概况">
          <div class="home-metrics">
            <div v-for="n in 3" :key="n" class="skel-line" style="block-size: 2.2rem" />
          </div>
          <div v-for="n in 4" :key="n" class="skel-line mt-2" style="block-size: 1.5rem" />
        </div>
        <div v-else class="empty-line">暂时无法读取书库概况</div>
      </section>
    </div>
  </main>
</template>

<style scoped lang="scss">
@use './manga-panel';
.library-board {
  --row-cut: clamp(22px, 2.6vw, 38px);
  color: var(--mp-ink);
  display: grid;
  gap: 12px;
  padding: clamp(7px, 1.3vw, 22px);
  background: var(--mp-paper);
  border: 1px solid var(--mp-border-line);
  box-shadow:
    2px 3px 0 var(--mp-paper-alt),
    3px 4px 0 var(--mp-ink-soft);
  grid-template-columns: minmax(0, 1fr);
  font-variant-numeric: tabular-nums;
  container-type: inline-size;
}

/* 顶部栏：简洁杂志刊头，压缩无效高度 */
.board-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 8px;
  border-bottom: 4px double currentColor;
}
.board-head::after {
  content: '';
  flex: 1;
  height: 13px;
  background: var(--mp-hatch-bar);
  clip-path: polygon(6px 0, 100% 0, calc(100% - 6px) 100%, 0 100%);
}
.board-head__title {
  display: inline-flex;
  align-items: baseline;
  gap: 8px;
}
.board-head h1 {
  font-size: var(--mp-text-display);
  font-weight: 900;
  letter-spacing: 0.04em;
  line-height: 1.25;
  margin: 0;
  color: var(--mp-ink);
}
.board-head__tag {
  font-size: var(--mp-text-caption);
  font-weight: 700;
  font-style: italic;
  letter-spacing: 0.08em;
  color: var(--mp-ink-muted);
  user-select: none;
}
.board-actions {
  order: 1;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

/* 上宽下窄的错列构图，页缝不与上下两道竖线形成十字。 */
.board-grid {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 53fr) minmax(0, 47fr);
  gap: 10px;
  align-items: stretch;
}
.top-row {
  grid-template-columns: 59% minmax(0, 1fr);
  gap: 0;
}
.top-row__book.standing-book-panel {
  box-shadow: none;
}
.lower-grid {
  margin-top: calc(var(--row-cut) - 12px);
}
.top-row:has(+ .lower-grid) > .top-row__overview {
  border-bottom: 0;
}
.page-cut,
.panel-cut {
  position: absolute;
  pointer-events: none;
  fill: var(--mp-paper);
  z-index: 1;
}
.page-cut {
  bottom: 100%;
  width: 100%;
  height: var(--row-cut);
  background: var(--mp-tone-strong) var(--mp-paper-alt);
}
.panel-cut {
  display: none;
}
.top-row__overview {
  display: flex;
  flex-direction: column;
  container-type: inline-size;
}

.lower-grid > .mag-panel {
  container-type: inline-size;
}
.lower-grid > .mag-panel:first-of-type {
  grid-column: auto;
  border-top: 0;
  border-bottom-width: 3px;
}
.recent-tabs {
  display: inline-flex;
  align-items: baseline;
  gap: 14px;
}
.recent-tabs button {
  padding: 0;
  border: 0;
  background: transparent;
  font-size: var(--mp-text-title);
  font-weight: 600;
  color: var(--mp-ink-muted);
  cursor: pointer;
}
.recent-tabs button.is-active {
  font-weight: 900;
  color: var(--mp-ink);
  text-decoration: underline;
  text-underline-offset: 4px;
}
.follow-skeleton,
.summary-skeleton {
  flex: 1;
  display: grid;
  align-content: start;
}
.follow-skel-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  min-block-size: 56px;
  border-top: var(--mp-thin-border);
}
.skel-surface,
.skel-line {
  background: var(--mp-tone-soft);
}
.skel-line {
  block-size: 1rem;
  border-radius: 2px;
}
.skel-line--sm {
  block-size: 0.78rem;
}
.skel-line--badge {
  inline-size: 3.8rem;
  block-size: 1.4rem;
}
.home-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  border-block: var(--mp-thin-border);
  padding-block: 10px;
  margin-block-end: 10px;
}
.home-metrics dt {
  font-size: var(--mp-text-caption);
  color: var(--mp-ink-muted);
}
.home-metrics dd {
  margin: 2px 0 0;
  font-size: var(--mp-text-heading);
  font-weight: 800;
}
.home-rank {
  display: grid;
}
.home-rank-row {
  display: grid;
  grid-template-columns: 1.5rem minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  padding-block: 7px;
  border-bottom: 1px solid var(--mp-border-line);
  color: inherit;
  text-decoration: none;
  font-size: var(--mp-text-body);
}
.home-rank-row:last-child {
  border-bottom: 0;
}
.home-rank-row:hover {
  background: var(--mp-tone-soft);
}
.home-rank-pos {
  font-weight: 800;
  color: var(--mp-ink-muted);
}
.home-rank-size {
  font-weight: 700;
  white-space: nowrap;
}
@container (min-width: 961px) {
  .top-row {
    --cut-width: clamp(42px, 5cqi, 78px);
    grid-template-columns: calc(59% - var(--cut-width) / 2) minmax(0, 1fr);
    column-gap: var(--cut-width);
  }
  .top-row__book:not(:only-child) {
    border-right: 0;
  }
  .top-row:has(+ .lower-grid) > .top-row__book {
    border-bottom: 0;
  }
  .top-row > .mag-panel {
    border-width: 3px 2px 3px 0;
  }
  .panel-cut {
    display: block;
    top: 0;
    left: calc(59% - var(--cut-width) / 2);
    width: var(--cut-width);
    height: 100%;
    background:
      var(--mp-hatch-soft),
      var(--mp-tone-strong) var(--mp-paper-alt);
  }
}

.board-skeleton {
  min-height: 140px;
  background: var(--mp-tone-soft);
}
.follow-feed {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: auto;
  grid-auto-rows: minmax(60px, 1fr);
}
.follow-total {
  font-weight: 800;
  font-size: var(--mp-text-body);
  padding-bottom: 8px;
}
.follow-item {
  display: grid;
  align-content: center;
  align-items: center;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 12px;
  border-top: var(--mp-thin-border);
  text-decoration: none;
  padding-block: 6px;
}
.follow-item:hover {
  background: var(--mp-tone-soft);
}
.follow-item strong {
  overflow-wrap: anywhere;
}
.follow-item b {
  grid-column: 2;
  grid-row: 1/3;
  border: 1px solid;
  padding: 3px 6px;
  font-size: var(--mp-text-subbody);
  background: var(--mp-tone-soft);
}
.follow-empty {
  display: grid;
  justify-items: center;
  align-content: center;
  text-align: center;
  padding: 24px 12px;
  flex: 1;
  gap: 18px;
  background: var(--mp-tone-soft);
}
.follow-empty p {
  font-size: var(--mp-text-body);
  color: var(--mp-ink-muted);
}
.library-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 18px;
  padding: 10px 14px;
  border-block: var(--mp-frame-border);
  background: var(--mp-tone-soft);
  text-decoration: none;
  font-size: var(--mp-text-body);
}
.library-summary strong {
  font-size: var(--mp-text-title);
}
.library-summary b {
  margin-inline-start: auto;
}
.library-summary:hover {
  background: var(--mp-tone);
}
.recent-grid {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: clamp(105px, 23%, 146px);
  gap: 14px;
  overflow-x: auto;
  scroll-snap-type: x proximity;
  padding: 8px 6px;
  margin: -8px -6px;
  scrollbar-width: thin;
}
.recent-card {
  scroll-snap-align: start;
  display: flex;
  flex-direction: column;
  gap: 8px;
  color: inherit;
  text-decoration: none;
  min-width: 0;
}
.recent-cover {
  position: relative;
  border: 1px solid var(--mp-ink);
  background: var(--mp-tone), var(--mp-paper-alt);
  aspect-ratio: 2 / 3;
  width: 100%;
  transition:
    transform 0.16s ease,
    box-shadow 0.16s ease,
    border-color 0.16s ease;
}
.recent-card:hover .recent-cover,
.recent-card:focus-visible .recent-cover {
  border-color: var(--mp-ink);
  box-shadow: 3px 3px 0 var(--mp-ink);
  transform: translateY(-2px);
}
.recent-cover-empty {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  color: var(--mp-ink-muted);
}
.recent-count {
  position: absolute;
  inset-block-start: -7px;
  inset-inline-end: -5px;
  padding: 2px 8px;
  transform: rotate(6deg);
  border: 1px solid var(--mp-paper);
  border-radius: 50%;
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-size: var(--mp-text-micro);
  font-weight: 900;
  font-style: italic;
  line-height: 1.4;
}
.recent-count::after {
  content: '';
  position: absolute;
  left: 9px;
  bottom: -5px;
  border-top: 7px solid var(--mp-ink);
  border-right: 7px solid transparent;
}
.recent-meta {
  display: grid;
  gap: 3px;
  min-width: 0;
}
.recent-title {
  font-size: var(--mp-text-body);
  font-weight: 600;
  line-height: 1.35;
  color: var(--mp-ink);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.recent-sub {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: var(--mp-text-caption);
  color: var(--mp-ink-muted);
  white-space: nowrap;
}

.recent-sub > span {
  text-overflow: ellipsis;
  overflow: hidden;
}
@container (max-width: 960px) {
  .board-grid {
    grid-template-columns: 100%;
    gap: 9px;
  }
  .top-row > .mag-panel {
    border-block-width: 3px;
  }
}
@container (max-width: 400px) {
  .board-head__tag,
  .board-head::after {
    display: none;
  }
  .board-actions {
    gap: 0;
  }
  .board-head {
    gap: 4px;
  }
  .board-head h1 {
    font-size: var(--mp-text-page-title);
  }
  .board-actions :deep(.v-btn:not(.v-btn--icon)) {
    padding-inline: 8px;
    min-height: 36px;
  }
}

@container (max-width: 400px) {
  .recent-grid {
    gap: 10px;
    grid-auto-columns: 44%;
  }
  .section-head .edition {
    display: none;
  }
  .library-summary {
    gap: 8px;
  }
  .library-summary strong {
    flex-basis: 100%;
  }
}
</style>
