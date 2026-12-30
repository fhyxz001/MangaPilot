<script setup lang="ts">
import { shallowRef } from 'vue'
import { useTheme } from 'vuetify'
import ContinueReading from '@/components/manga/ContinueReading.vue'
import { formatBytes, mangaApi, type MangaDashboard } from '@/api/manga'

/** 首页四块聚合：继续阅读 / 书库概况（近 7 天曲线）/ 最近更新 / 本地漫画库大小排行。 */
defineEmits<{ shelf: [] }>()
const theme = useTheme()
const stats = shallowRef<MangaDashboard>()
const loading = ref(false)
const failed = ref(false)

async function refresh() {
  if (loading.value) return
  loading.value = true
  failed.value = false
  try {
    const data = await mangaApi.getDashboard()
    if (!data?.daily || !data.ranking) throw new Error('漫画统计数据不完整')
    stats.value = data
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(refresh)
onActivated(refresh)

const daily7 = computed(() => stats.value?.daily.slice(-7) ?? [])
const added7 = computed(() => daily7.value.reduce((sum, row) => sum + row.count, 0))
const recentSeries = computed(
  () => stats.value?.recent_series?.map(item => ({ ...item, dateLabel: formatUpdatedDate(item.updated_at) })) ?? [],
)
const isDark = computed(() => theme.current.value.dark)
const ink = computed(() => (isDark.value ? '#e5e4df' : '#1e1e1c'))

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

const chartOptions = computed(() => ({
  chart: {
    type: 'line',
    toolbar: { show: false },
    zoom: { enabled: false },
    fontFamily: 'inherit',
    foreColor: ink.value,
    animations: { enabled: false },
    sparkline: { enabled: false },
  },
  colors: [ink.value],
  stroke: {
    show: true,
    curve: 'straight',
    width: 2.2,
  },
  markers: {
    size: 3.5,
    colors: [isDark.value ? '#222226' : '#faf9f5'],
    strokeColors: ink.value,
    strokeWidth: 2,
    hover: { size: 5.5 },
  },
  dataLabels: { enabled: false },
  grid: {
    borderColor: isDark.value ? 'rgba(229,228,223,0.12)' : 'rgba(30,30,28,0.1)',
    strokeDashArray: 3,
    padding: { top: 4, right: 6, bottom: -6, left: 4 },
    yaxis: { lines: { show: true } },
    xaxis: { lines: { show: false } },
  },
  xaxis: {
    categories: daily7.value.map(row => row.date.slice(5).replace('-', '/')),
    axisBorder: { show: true, color: isDark.value ? 'rgba(229,228,223,0.24)' : 'rgba(30,30,28,0.22)' },
    axisTicks: { show: false },
    labels: {
      rotate: 0,
      style: { fontSize: '11px', colors: ink.value },
    },
  },
  yaxis: {
    min: 0,
    tickAmount: 2,
    forceNiceScale: true,
    decimalsInFloat: 0,
    max: (n: number) => Math.max(4, n),
    labels: {
      style: { fontSize: '11px', colors: isDark.value ? '#a6a5a0' : '#575652' },
    },
  },
  tooltip: {
    theme: isDark.value ? 'dark' : 'light',
    y: { formatter: (val: number) => `${val} 项` },
  },
}))

const metrics = computed(() => {
  const s = stats.value
  if (!s) return []
  return [
    ['占用空间', formatBytes(s.total_size)],
    ['系列数', s.series_count.toLocaleString()],
    ['卷 / 话', s.item_count.toLocaleString()],
    ['近 7 日入库', added7.value.toLocaleString()],
  ]
})
const rankedSize = computed(() => stats.value?.ranking.reduce((sum, row) => sum + row.size, 0) ?? 0)
</script>

<template>
  <main class="library-board">
    <header class="board-head">
      <div class="board-head__title">
        <h1>首页</h1>
        <span class="board-head__tag" aria-hidden="true">INDEX</span>
      </div>
      <div class="board-actions">
        <VBtn
          icon="mdi-refresh"
          aria-label="刷新统计"
          variant="text"
          size="small"
          :loading="loading"
          @click="refresh"
        />
        <VBtn size="small" variant="outlined" prepend-icon="mdi-bookshelf" to="/manga">我的书架</VBtn>
      </div>
    </header>

    <VAlert v-if="failed" type="error" variant="tonal" role="alert">
      {{ stats ? '刷新失败，当前显示上次统计。' : '漫画库统计加载失败。' }}
      <VBtn variant="text" size="small" @click="refresh">重试</VBtn>
    </VAlert>

    <!-- 斜切线只画在画格间的留白里，内容和点击区域保持矩形。 -->
    <div class="board-grid top-row">
      <ContinueReading class="top-row__book" />

      <section v-if="stats" class="mag-panel top-row__overview" aria-label="书库概况">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>书库概况</h2>
            <span class="edition" aria-hidden="true">DATA</span>
          </div>
        </div>

        <dl class="metrics-row">
          <div v-for="[label, value] in metrics" :key="label" class="metric-cell">
            <dt class="meta-label">{{ label }}</dt>
            <dd class="metric-value">{{ value }}</dd>
          </div>
        </dl>

        <div class="chart-wrap">
          <h3>近 7 日入库趋势 <small>单位：项</small></h3>
          <VApexChart
            type="line"
            height="156"
            :options="chartOptions"
            :series="[{ name: '入库条目', data: daily7.map(row => row.count) }]"
          />
        </div>
      </section>
      <div v-else-if="loading" class="mag-panel board-skeleton" aria-label="加载漫画库统计" />
      <svg v-if="stats || loading" class="panel-cut" viewBox="0 0 64 100" preserveAspectRatio="none" aria-hidden="true">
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

    <!-- 下半区：最近更新（封面主视觉） + 本地漫画库大小排行 -->
    <div v-if="stats" class="board-grid lower-grid">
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
      <section class="mag-panel" aria-label="最近更新">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>最近更新</h2>
            <span class="edition" aria-hidden="true">UPDATE</span>
          </div>
          <RouterLink to="/manga" class="section-link">查看全部 →</RouterLink>
        </div>

        <div v-if="recentSeries.length" class="recent-grid">
          <RouterLink
            v-for="item in recentSeries"
            :key="item.id"
            class="recent-card"
            :to="{ path: '/manga/detail', query: { id: item.id } }"
          >
            <div class="recent-cover">
              <VImg v-if="item.cover_url" :src="item.cover_url" cover height="100%" />
              <div v-else class="recent-cover-empty">
                <VIcon icon="mdi-book-outline" size="28" />
              </div>
              <span v-if="item.dateLabel === '今天'" class="recent-count" aria-hidden="true">NEW</span>
            </div>
            <div class="recent-meta">
              <strong class="recent-title" :title="item.title">{{ item.title }}</strong>
              <span class="recent-sub num">
                <span>{{ item.item_count ? `共 ${item.item_count} 卷/话` : '暂无条目' }}</span>
                <span v-if="item.dateLabel">{{ item.dateLabel }}</span>
              </span>
            </div>
          </RouterLink>
        </div>
        <div v-else class="empty-line">
          <span>暂无最近更新</span>
          <VBtn size="small" variant="outlined" to="/manga">前往书架扫描</VBtn>
        </div>
      </section>

      <section class="mag-panel" aria-label="本地漫画库大小排行">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>本地漫画库大小排行</h2>
            <span class="edition" aria-hidden="true">RANK</span>
          </div>
          <span v-if="stats.ranking.length" class="meta-label num">
            共 {{ formatBytes(rankedSize) }} · {{ ((100 * rankedSize) / (stats.total_size || 1)).toFixed(1) }}%
          </span>
        </div>

        <div v-if="stats.ranking.length" class="rank-list">
          <RouterLink
            v-for="(row, index) in stats.ranking"
            :key="row.id"
            class="rank-row"
            :to="{ path: '/manga/detail', query: { id: row.id } }"
          >
            <b
              class="rank-pos num"
              :class="{ 'rank-pos--first': index === 0, 'rank-pos--top': index === 1 || index === 2 }"
            >
              {{ index + 1 }}
            </b>
            <div class="rank-cover">
              <VImg v-if="row.cover_url" :src="row.cover_url" width="40" height="56" cover />
              <VIcon v-else icon="mdi-book-outline" size="18" />
            </div>
            <div class="rank-meta">
              <strong class="rank-title" :title="row.title">{{ row.title }}</strong>
              <small class="meta-label num">{{ row.count }} 卷/话</small>
            </div>
            <div class="rank-bar-track" aria-hidden="true">
              <span class="rank-bar-fill" :style="{ width: `${(100 * row.size) / (stats.ranking[0].size || 1)}%` }" />
            </div>
            <b class="rank-size num">{{ formatBytes(row.size) }}</b>
          </RouterLink>
        </div>
        <div v-else class="empty-line">
          <span>暂无本地系列</span>
          <VBtn size="small" variant="outlined" to="/manga">前往书架扫描</VBtn>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped lang="scss">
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
  font-size: 1.65rem;
  font-weight: 900;
  letter-spacing: 0.04em;
  line-height: 1.25;
  margin: 0;
  color: var(--mp-ink);
}
.board-head__tag {
  font-size: 0.72rem;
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
.top-row__book:only-child {
  grid-column: 1 / -1;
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
  justify-content: space-between;
  container-type: inline-size;
}
.mag-panel {
  min-width: 0;
  padding: 0 14px 14px;
  border: 2px solid currentColor;
  background: var(--mp-paper);
}
.lower-grid > .mag-panel {
  border-top: 0;
  border-bottom-width: 3px;
}
.lower-grid > .mag-panel:first-of-type {
  border-inline-end-width: 3px;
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
  .lower-grid > .mag-panel {
    container-type: inline-size;
  }
}
.board-skeleton {
  min-height: 240px;
  background: var(--mp-tone-soft);
}

/* 统一模块标题栏 */
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 8px;
  padding: 6px 14px;
  margin: 0 -14px 14px;
  min-height: 45px;
  border-bottom: 1px solid;
  background: var(--mp-tone);
}
.section-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.section-head h2 {
  font-size: 1.15rem;
  font-weight: 900;
  letter-spacing: 0.02em;
  line-height: 1.3;
  margin: 0;
  color: var(--mp-ink);
}
.edition {
  order: -1;
  padding: 1px 7px;
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-size: 0.68rem;
  font-weight: 800;
  font-style: italic;
  letter-spacing: 0.04em;
  line-height: 1.5;
  transform: skew(-10deg);
  display: inline-block;
  user-select: none;
}
.section-link {
  font-size: var(--mp-font-meta, 0.78125rem);
  font-weight: 600;
  padding: 6px 10px;
  border: 1px solid;
  background: var(--mp-paper);
  color: var(--mp-ink);
  text-decoration: none;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease;
}
.section-link:is(:hover, :focus-visible, :active) {
  background: var(--mp-ink);
  color: var(--mp-paper);
}
.meta-label {
  font-size: var(--mp-font-meta, 0.78125rem);
  color: var(--mp-ink-muted);
  line-height: 1.35;
}

/* 书库概况：紧凑四格指标 + 压缩曲线图高度 */
.metrics-row {
  display: grid;
  grid-template-columns: 1.4fr 1fr 1fr 1fr;
  border-block: 1px solid;
  margin-bottom: 16px;
}
.metric-cell {
  display: grid;
  gap: 4px;
  padding: 10px 6px;
  text-align: center;
  min-width: 0;
}
.metric-cell:first-child {
  background: var(--mp-tone);
}
.metric-cell:not(:first-child) {
  border-inline-start: 1px solid var(--mp-ink-soft);
}
.metric-value {
  font-size: clamp(1.125rem, 4.7cqi, 1.75rem);
  letter-spacing: -0.045em;
  font-weight: 900;
  line-height: 1.25;
  color: var(--mp-ink);
  overflow-wrap: anywhere;
  margin: 0;
}
.chart-wrap {
  min-width: 0;
  margin-top: 2px;
}
.chart-wrap h3 {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.88rem;
  border-inline-start: 5px solid;
  padding-inline-start: 8px;
}
.chart-wrap small {
  color: var(--mp-ink-muted);
  font-weight: 500;
}

/* 最近更新：封面作为主视觉，适当增大封面尺寸并完整展示信息 */
.recent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(124px, 1fr));
  gap: 16px;
}
.recent-card {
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
  aspect-ratio: 0.7;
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
  font-size: 0.6875rem;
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
  font-size: 0.875rem;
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
  font-size: 0.75rem;
  color: var(--mp-ink-muted);
  white-space: nowrap;
}

/* 本地漫画库大小排行：协调排名、封面、标题、容量条、体积比例 */
.rank-list {
  display: grid;
}
.rank-row {
  display: grid;
  grid-template-columns: 32px 40px minmax(0, 1fr) auto;
  grid-template-areas: 'pos cover meta size' 'pos cover track track';
  align-items: center;
  gap: 4px 12px;
  padding: 8px 0;
  color: inherit;
  text-decoration: none;
  border-bottom: 1px solid var(--mp-border-line);
  transition: background-color 0.14s ease;
}
.rank-row:last-child {
  border-bottom: 0;
}
.rank-row:hover,
.rank-row:focus-visible,
.rank-row:active {
  background: var(--mp-tone);
}
.rank-pos {
  grid-area: pos;
  display: grid;
  place-items: center;
  font:
    italic 900 1.4rem/1.25 Georgia,
    serif;
}
.rank-pos--first {
  background: var(--mp-ink);
  font-size: 1.85rem;
  clip-path: polygon(0 0, 100% 0, 100% 100%, 50% 87%, 0 100%);
  padding-bottom: 7px;
  color: var(--mp-paper);
}
.rank-pos--top {
  background: var(--mp-tone-strong);
  border-block: 1px solid;
}
.rank-cover {
  grid-area: cover;
  display: grid;
  place-items: center;
  width: 40px;
  height: 56px;
  border: 1px solid var(--mp-ink-soft);
  overflow: hidden;
  background: var(--mp-paper-alt);
  color: var(--mp-ink-muted);
}
.rank-meta {
  grid-area: meta;
  display: grid;
  gap: 2px;
  min-width: 0;
}
.rank-title {
  display: block;
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.35;
  color: var(--mp-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rank-bar-track {
  grid-area: track;
  height: 8px;
  border: 1px solid var(--mp-ink-soft);
  background: var(--mp-paper-alt);
  overflow: hidden;
}
.rank-bar-fill {
  display: block;
  height: 100%;
  background: var(--mp-hatch-bar);
}
.rank-size {
  grid-area: size;
  text-align: end;
  font-size: 0.94rem;
  font-weight: 800;
  color: var(--mp-ink);
  white-space: nowrap;
}

.empty-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 76px;
  padding: 12px 16px;
  border: 1px dashed var(--mp-ink-soft);
  background: var(--mp-tone-soft);
  font-size: var(--mp-font-body, 0.875rem);
  color: var(--mp-ink-muted);
}

@container (max-width: 960px) {
  .board-grid {
    grid-template-columns: 100%;
    gap: 9px;
  }
  .lower-grid > .mag-panel:last-child {
    border-top: 3px solid currentColor;
  }
  .top-row > .mag-panel {
    border-block-width: 3px;
  }
}
@container (max-width: 400px) {
  .metrics-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .metric-cell:nth-child(3) {
    border-inline-start: 0;
  }
  .metric-cell:nth-child(n + 3) {
    border-top: 1px solid var(--mp-border-line);
    padding-top: 8px;
  }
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
    font-size: 1.3rem;
  }
  .board-actions :deep(.v-btn:not(.v-btn--icon)) {
    padding-inline: 8px;
    min-height: 36px;
  }
}
@container (max-width: 540px) {
  .recent-grid {
    grid-template-columns: repeat(auto-fill, minmax(min(120px, 45%), 1fr));
    gap: 12px;
  }
  .rank-row {
    grid-template-columns: 25px 36px minmax(0, 1fr) auto;
    column-gap: 7px;
  }
  .rank-cover {
    width: 36px;
    height: 50px;
  }
  .rank-size {
    font-size: 0.82rem;
  }
}
</style>
