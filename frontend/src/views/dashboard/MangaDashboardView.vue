<script setup lang="ts">
import { shallowRef } from 'vue'
import { useTheme } from 'vuetify'
import ContinueReading from '@/components/manga/ContinueReading.vue'
import { formatBytes, mangaApi, type MangaDashboard } from '@/api/manga'

/** 首页四块聚合：左上竖版立书继续阅读（分镜框）/ 书库概况（近14天柱状图）/ 最近更新 / 本地漫画库大小排行。 */
defineEmits<{ shelf: []; system: [] }>()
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

const daily14 = computed(() => stats.value?.daily.slice(-14) ?? [])
const added14 = computed(() => daily14.value.reduce((sum, row) => sum + row.count, 0))
const recentSeries = computed(() => stats.value?.recent_series ?? [])
const isDark = computed(() => theme.current.value.dark)
const ink = computed(() => (isDark.value ? '#f2f2f2' : '#111111'))

const chartOptions = computed(() => ({
  chart: {
    type: 'bar',
    toolbar: { show: false },
    zoom: { enabled: false },
    fontFamily: 'inherit',
    foreColor: ink.value,
    animations: { enabled: false },
  },
  colors: [ink.value],
  fill: {
    type: 'pattern',
    pattern: {
      style: 'slantedLines',
      width: 5,
      height: 5,
      strokeWidth: 1.5,
    },
  },
  stroke: {
    show: true,
    width: 1.5,
    colors: [ink.value],
  },
  plotOptions: {
    bar: {
      columnWidth: '58%',
      borderRadius: 0,
    },
  },
  dataLabels: { enabled: false },
  grid: {
    borderColor: isDark.value ? 'rgba(242,242,242,0.16)' : 'rgba(17,17,17,0.14)',
    strokeDashArray: 3,
    yaxis: { lines: { show: true } },
    xaxis: { lines: { show: false } },
  },
  xaxis: {
    categories: daily14.value.map(row => row.date.slice(5).replace('-', '/')),
    axisBorder: { show: true, color: ink.value },
    axisTicks: { show: false },
    labels: {
      rotate: 0,
      hideOverlappingLabels: true,
      style: { fontSize: '11px', colors: ink.value },
    },
  },
  yaxis: {
    min: 0,
    forceNiceScale: true,
    decimalsInFloat: 0,
    max: (n: number) => Math.max(4, n),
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
    ['卷 / 话数', s.item_count.toLocaleString()],
    ['近 14 天入库', added14.value.toLocaleString()],
  ]
})
const rankedSize = computed(() => stats.value?.ranking.reduce((sum, row) => sum + row.size, 0) ?? 0)
</script>

<template>
  <main class="library-board">
    <header class="board-head">
      <h1>首页</h1>
      <div class="board-actions">
        <VBtn
          icon="mdi-refresh"
          aria-label="刷新统计"
          variant="text"
          size="small"
          :loading="loading"
          @click="refresh"
        />
        <VBtn size="small" variant="text" @click="$emit('system')">系统看板</VBtn>
        <VBtn size="small" variant="outlined" prepend-icon="mdi-bookshelf" to="/manga">我的书架</VBtn>
      </div>
    </header>

    <VAlert v-if="failed" type="error" variant="outlined" role="alert">
      {{ stats ? '刷新失败，当前显示上次统计。' : '漫画库统计加载失败。' }}
      <VBtn variant="text" size="small" @click="refresh">重试</VBtn>
    </VAlert>

    <!-- 上半区：左上角竖版立书「继续阅读」+ 右侧无边框「书库概况」 -->
    <div class="top-row">
      <ContinueReading class="top-row__book" />

      <section v-if="stats" class="plain-section top-row__overview" aria-label="书库概况">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>书库概况</h2>
            <span class="manga-sfx" aria-hidden="true">バン!</span>
          </div>
          <span class="muted num">近 14 天入库 {{ added14.toLocaleString() }} 项</span>
        </div>
        <div class="metrics-row">
          <div v-for="[label, value] in metrics" :key="label" class="metric-cell">
            <span class="muted">{{ label }}</span>
            <strong class="num">{{ value }}</strong>
          </div>
        </div>
        <div class="chart-wrap">
          <VApexChart
            type="bar"
            height="220"
            :options="chartOptions"
            :series="[{ name: '入库条目', data: daily14.map(row => row.count) }]"
          />
        </div>
      </section>
      <div v-else-if="loading" class="board-skeleton" aria-label="加载漫画库统计" />
    </div>

    <!-- 下半区：最近更新 + 本地漫画库大小排行（均无盒子边框） -->
    <div v-if="stats" class="lower-grid">
      <section class="plain-section" aria-label="最近更新">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>最近更新</h2>
            <span class="manga-sfx" aria-hidden="true">✦ キラキラ</span>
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
              <VImg v-if="item.cover_url" :src="item.cover_url" cover aspect-ratio="0.7" />
              <div v-else class="recent-cover-empty">
                <VIcon icon="mdi-book-outline" size="24" />
              </div>
              <span v-if="item.item_count" class="recent-count num">{{ item.item_count }}</span>
            </div>
            <span class="recent-title" :title="item.title">{{ item.title }}</span>
          </RouterLink>
        </div>
        <div v-else class="empty-line">
          <span>暂无最近更新</span>
          <VBtn size="small" variant="outlined" to="/manga">前往书架扫描</VBtn>
        </div>
      </section>

      <section class="plain-section" aria-label="本地漫画库大小排行">
        <div class="section-head">
          <div class="section-title-wrap">
            <h2>本地漫画库大小排行</h2>
            <span class="manga-sfx" aria-hidden="true">No.1–10</span>
          </div>
          <span v-if="stats.ranking.length" class="muted num">
            共 {{ formatBytes(rankedSize) }} · 占 {{ ((100 * rankedSize) / (stats.total_size || 1)).toFixed(1) }}%
          </span>
        </div>
        <div v-if="stats.ranking.length" class="rank-list">
          <RouterLink
            v-for="(row, index) in stats.ranking"
            :key="row.id"
            class="rank-row"
            :to="{ path: '/manga/detail', query: { id: row.id } }"
          >
            <b class="rank-pos num">{{ index + 1 }}</b>
            <div class="rank-cover">
              <VImg v-if="row.cover_url" :src="row.cover_url" width="32" height="44" cover />
              <VIcon v-else icon="mdi-book-outline" size="18" />
            </div>
            <div class="rank-meta">
              <strong class="rank-title" :title="row.title">{{ row.title }}</strong>
              <small class="muted num">{{ row.count }} 项</small>
            </div>
            <div class="rank-bar-track" aria-hidden="true">
              <span
                class="rank-bar-fill"
                :style="{ width: `${Math.max(4, (100 * row.size) / (stats.ranking[0].size || 1))}%` }"
              />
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
  display: grid;
  gap: 24px;
  grid-template-columns: minmax(0, 1fr);
  font-variant-numeric: tabular-nums;
  container-type: inline-size;
}
.board-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 10px;
  border-bottom: 2px solid var(--mp-ink, #111);
  background-image: linear-gradient(
    90deg,
    var(--mp-ink, #111) 0 18%,
    transparent 18% 20%,
    var(--mp-ink, #111) 20% 24%,
    transparent 24%
  );
  background-repeat: no-repeat;
  background-position: bottom left;
  background-size: 100% 3px;
}
.section-title-wrap {
  display: inline-flex;
  align-items: baseline;
  gap: 8px;
}
.manga-sfx {
  font-size: 0.7rem;
  font-weight: 900;
  font-style: italic;
  letter-spacing: 0.04em;
  color: var(--mp-ink, #111);
  opacity: 0.62;
  user-select: none;
  transform: rotate(-3deg);
  display: inline-block;
}
.board-head h1 {
  font-size: 1.45rem;
  font-weight: 900;
  letter-spacing: 0.04em;
  margin: 0;
}
.board-head h1::after {
  content: ' //';
  font-size: 0.85rem;
  font-style: italic;
  opacity: 0.45;
  margin-inline-start: 4px;
}
.board-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.top-row {
  display: grid;
  grid-template-columns: minmax(210px, 248px) minmax(0, 1fr);
  gap: 24px;
  align-items: stretch;
}
.top-row__overview {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.board-skeleton {
  height: 300px;
  background-image: var(--mp-tone);
}
.plain-section {
  position: relative;
  min-width: 0;
  padding: 6px 2px 0;
  border: 0;
  background: transparent;
}
.plain-section::before {
  content: '';
  position: absolute;
  top: 0;
  inset-inline-start: 0;
  width: 14px;
  height: 14px;
  border-top: 2px solid var(--mp-ink, #111);
  border-inline-start: 2px solid var(--mp-ink, #111);
  pointer-events: none;
  opacity: 0.65;
}
.plain-section::after {
  content: '';
  position: absolute;
  top: 0;
  inset-inline-end: 0;
  width: 14px;
  height: 14px;
  border-top: 2px solid var(--mp-ink, #111);
  border-inline-end: 2px solid var(--mp-ink, #111);
  pointer-events: none;
  opacity: 0.65;
}
.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-inline: 6px;
  padding-bottom: 10px;
  margin-bottom: 14px;
  border-bottom: 4px solid transparent;
  background-image: var(--mp-tone-line);
  background-repeat: repeat-x;
  background-position: bottom;
  background-size: 8px 4px;
}
.section-head h2 {
  font-size: 1.12rem;
  font-weight: 900;
  letter-spacing: 0.03em;
  margin: 0;
}
.section-link {
  font-size: 0.78rem;
  font-weight: 700;
  padding: 2px 10px;
  border: 1.5px solid var(--mp-ink, #111);
  border-radius: 999px;
  color: inherit;
  text-decoration: none;
}
.section-link:hover {
  background-image: var(--mp-tone-soft);
}
.muted {
  font-size: 0.8rem;
  color: var(--mp-muted-fg);
}
.metrics-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.metric-cell {
  display: grid;
  gap: 2px;
  padding: 8px 0;
  border-bottom: 1px solid var(--mp-ink-soft);
}
.metric-cell strong {
  font-size: clamp(1.1rem, 2cqi, 1.55rem);
  font-weight: 900;
}
.chart-wrap {
  min-width: 0;
}
.lower-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 28px;
}
.recent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
  gap: 12px;
}
.recent-card {
  display: grid;
  gap: 6px;
  color: inherit;
  text-decoration: none;
  min-width: 0;
}
.recent-cover {
  position: relative;
  border: 1.5px solid var(--mp-ink, #111);
  background: var(--mp-paper-alt);
  overflow: hidden;
  aspect-ratio: 0.7;
  transition: box-shadow 0.15s ease, transform 0.15s ease;
}
.recent-card:hover .recent-cover,
.recent-card:focus-visible .recent-cover {
  box-shadow: 3px 3px 0 var(--mp-ink, #111);
  transform: translate(-1px, -1px);
}
.recent-cover-empty {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
}
.recent-count {
  position: absolute;
  inset-block-start: 4px;
  inset-inline-end: 4px;
  padding: 0 5px;
  border: 1px solid var(--mp-ink, #111);
  background: var(--mp-ink, #111);
  color: var(--mp-paper, #fff);
  font-size: 0.65rem;
  font-weight: 800;
  line-height: 1.4;
}
.recent-title {
  font-size: 0.78rem;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rank-list {
  display: grid;
}
.rank-row {
  display: grid;
  grid-template-columns: 24px 32px minmax(0, 1.2fr) minmax(56px, 0.9fr) 74px;
  align-items: center;
  gap: 10px;
  padding: 8px 4px;
  color: inherit;
  text-decoration: none;
  border-bottom: 1px solid var(--mp-ink-soft);
  transition: background-image 0.15s ease;
}
.rank-row:hover,
.rank-row:focus-visible {
  background-image: var(--mp-tone-soft);
  outline: none;
}
.rank-pos {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border: 1.5px solid var(--mp-ink, #111);
  font-size: 0.78rem;
  font-weight: 900;
}
.rank-cover {
  display: grid;
  place-items: center;
  width: 32px;
  height: 44px;
  border: 1px solid var(--mp-ink, #111);
  overflow: hidden;
  background: var(--mp-paper-alt);
}
.rank-meta {
  min-width: 0;
}
.rank-title {
  display: block;
  font-size: 0.85rem;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rank-bar-track {
  height: 8px;
  border: 1.5px solid var(--mp-ink, #111);
  background: var(--mp-paper);
  overflow: hidden;
}
.rank-bar-fill {
  display: block;
  height: 100%;
  background: var(--mp-hatch-bar);
}
.rank-size {
  text-align: end;
  font-size: 0.82rem;
  font-weight: 800;
}
.empty-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 82px;
  padding: 12px 16px;
  border: 1.5px solid var(--mp-ink, #111);
  border-radius: 14px;
  background: var(--mp-paper, #fff);
  background-image: var(--mp-tone-soft);
  box-shadow: 2px 2px 0 var(--mp-ink, #111);
  font-size: 0.86rem;
  color: var(--mp-ink, #111);
}
@container (max-width: 920px) {
  .lower-grid {
    grid-template-columns: 100%;
  }
}
@container (max-width: 720px) {
  .top-row {
    grid-template-columns: 100%;
  }
  .top-row__book {
    max-width: 260px;
    width: 100%;
    margin-inline: auto;
  }
  .metrics-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .recent-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .rank-row {
    grid-template-columns: 24px 32px minmax(0, 1fr) auto;
    gap: 8px;
  }
  .rank-bar-track {
    display: none;
  }
}
</style>
