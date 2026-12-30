<script setup lang="ts">
import { useTheme } from 'vuetify'
import { formatBytes } from '@/api/manga'
import { useLibraryDashboard } from './useMangaPanel'

const theme = useTheme()
const { data: stats, loading, failed, refresh } = useLibraryDashboard()
const daily7 = computed(() => stats.value?.daily.slice(-7) ?? [])
const added7 = computed(() => daily7.value.reduce((sum, row) => sum + row.count, 0))
const isDark = computed(() => theme.current.value.dark)
const ink = computed(() => (isDark.value ? '#e5e4df' : '#1e1e1c'))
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
  <section class="stats-board" aria-label="书库统计">
    <div class="stats-title">
      <h2>书库统计</h2>
      <VBtn variant="outlined" prepend-icon="mdi-refresh" :loading="loading" @click="refresh">刷新统计</VBtn>
    </div>
    <VAlert v-if="failed" type="error" variant="tonal" role="alert">
      {{ stats ? '刷新失败，当前显示上次统计。' : '漫画库统计加载失败。' }}
      <VBtn variant="text" size="small" @click="refresh">重试</VBtn>
    </VAlert>

    <div v-if="stats" class="stats-grid">
      <section class="mag-panel" aria-label="书库概况">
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
            v-if="daily7.length"
            type="line"
            height="156"
            :options="chartOptions"
            :series="[{ name: '入库条目', data: daily7.map(row => row.count) }]"
          />
          <p v-else class="empty-line">暂无入库记录</p>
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

    <VProgressLinear v-else-if="loading" indeterminate aria-label="加载统计" />
  </section>
</template>

<style scoped lang="scss">
@use './manga-panel';
.stats-board {
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(0, 1fr);
  container-type: inline-size;
  font-variant-numeric: tabular-nums;
}
.stats-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.stats-title h2 {
  font-size: 1.2rem;
}
.stats-grid {
  display: grid;
  align-items: start;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.mag-panel {
  container-type: inline-size;
}
@container (max-width: 960px) {
  .stats-grid {
    grid-template-columns: minmax(0, 1fr);
  }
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
}
@container (max-width: 540px) {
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
