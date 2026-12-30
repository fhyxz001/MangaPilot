<script setup lang="ts">
import { shallowRef } from 'vue'
import { useTheme } from 'vuetify'
import ContinueReading from '@/components/manga/ContinueReading.vue'
import { formatBytes, mangaApi, type MangaDashboard } from '@/api/manga'

/** 首页四块聚合：继续阅读（分镜框主视觉）/ 最近更新 / 书库概况（近 14 天柱状图）/ 本地漫画库大小排行。 */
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
const ink = computed(() => (isDark.value ? '#f4f4f4' : '#111111'))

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
  plotOptions: {
    bar: {
      columnWidth: '58%',
      borderRadius: 0,
    },
  },
  dataLabels: { enabled: false },
  grid: {
    borderColor: isDark.value ? 'rgba(255,255,255,0.16)' : 'rgba(17,17,17,0.14)',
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
      style: { fontSize: '11px' },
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
        <VBtn size="small" variant="outlined" prepend-icon="mdi-cube-scan" @click="$emit('shelf')">3D 书架</VBtn>
        <VBtn size="small" variant="outlined" prepend-icon="mdi-bookshelf" to="/manga">我的书架</VBtn>
      </div>
    </header>

    <VAlert v-if="failed" type="error" variant="outlined" role="alert">
      {{ stats ? '刷新失败，当前显示上次统计。' : '漫画库统计加载失败。' }}
      <VBtn variant="text" size="small" @click="refresh">重试</VBtn>
    </VAlert>

    <div v-if="loading && !stats" class="board-skeleton" aria-label="加载漫画库统计" />

    <!-- 1. 继续阅读：主视觉保留漫画粗分镜框 -->
    <ContinueReading />

    <template v-if="stats">
      <!-- 2. 最近更新：无外边框，网点纸下划线分隔 -->
      <section class="plain-section" aria-label="最近更新">
        <div class="section-head">
          <h2>最近更新</h2>
          <RouterLink to="/manga" class="section-link">查看全部</RouterLink>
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
                <VIcon icon="mdi-book-outline" size="26" />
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

      <!-- 下半双栏：书库概况 + 本地漫画库大小排行（均无盒子边框） -->
      <div class="lower-grid">
        <!-- 3. 书库概况：总空间、系列数、卷数及近 14 天按天柱状图 -->
        <section class="plain-section panel" aria-label="书库概况">
          <div class="section-head">
            <h2>书库概况</h2>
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
              height="210"
              :options="chartOptions"
              :series="[{ name: '入库条目', data: daily14.map(row => row.count) }]"
            />
          </div>
        </section>

        <!-- 4. 本地漫画库大小排行：按占用空间降序 -->
        <section class="plain-section panel" aria-label="本地漫画库大小排行">
          <div class="section-head">
            <h2>本地漫画库大小排行</h2>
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
              <b class="rank-pos num">{{ String(index + 1).padStart(2, '0') }}</b>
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
    </template>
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
}
.board-head h1 {
  font-size: 1.45rem;
  font-weight: 800;
  letter-spacing: 0.04em;
  margin: 0;
}
.board-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.board-skeleton {
  height: 220px;
  background-image: var(--mp-tone);
}
.plain-section {
  min-width: 0;
  padding: 0;
  border: 0;
  background: transparent;
}
.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-bottom: 10px;
  margin-bottom: 14px;
  border-bottom: 4px solid transparent;
  background-image: var(--mp-tone-line);
  background-repeat: repeat-x;
  background-position: bottom;
  background-size: 8px 4px;
}
.section-head h2 {
  font-size: 1.04rem;
  font-weight: 800;
  letter-spacing: 0.03em;
  margin: 0;
}
.section-link {
  font-size: 0.8rem;
  color: inherit;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.muted {
  font-size: 0.8rem;
  color: var(--mp-muted-fg);
}
.recent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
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
  background: var(--mp-muted);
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
  inset-block-end: 4px;
  inset-inline-end: 4px;
  padding: 0 5px;
  border: 1px solid var(--mp-ink, #111);
  background: var(--mp-surface);
  color: var(--mp-ink, #111);
  font-size: 0.68rem;
  font-weight: 700;
  line-height: 1.4;
  border-radius: 999px;
}
.recent-title {
  font-size: 0.8rem;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.lower-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
  gap: 28px;
}
.metrics-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.metric-cell {
  display: grid;
  gap: 2px;
  padding: 8px 0;
  border-bottom: 1px solid var(--mp-ink-soft, rgba(17, 17, 17, 0.2));
}
.metric-cell strong {
  font-size: clamp(1.05rem, 1.8cqi, 1.4rem);
  font-weight: 800;
}
.chart-wrap {
  min-width: 0;
}
.rank-list {
  display: grid;
}
.rank-row {
  display: grid;
  grid-template-columns: 26px 32px minmax(0, 1.2fr) minmax(56px, 0.9fr) 76px;
  align-items: center;
  gap: 10px;
  padding: 8px 4px;
  color: inherit;
  text-decoration: none;
  border-bottom: 1px solid var(--mp-ink-soft, rgba(17, 17, 17, 0.16));
  transition: background-image 0.15s ease;
}
.rank-row:hover,
.rank-row:focus-visible {
  background-image: var(--mp-tone-soft);
  outline: none;
}
.rank-pos {
  font-size: 0.82rem;
  font-weight: 800;
}
.rank-cover {
  display: grid;
  place-items: center;
  width: 32px;
  height: 44px;
  border: 1px solid var(--mp-ink, #111);
  overflow: hidden;
  background: var(--mp-muted);
}
.rank-meta {
  min-width: 0;
}
.rank-title {
  display: block;
  font-size: 0.86rem;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rank-bar-track {
  height: 8px;
  border: 1px solid var(--mp-ink, #111);
  background: var(--mp-surface);
  overflow: hidden;
}
.rank-bar-fill {
  display: block;
  height: 100%;
  background: var(--mp-hatch-bar, repeating-linear-gradient(-45deg, #111 0 4px, #555 4px 6px));
}
.rank-size {
  text-align: end;
  font-size: 0.82rem;
}
.empty-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 92px;
  font-size: 0.88rem;
  color: var(--mp-muted-fg);
}
@container (max-width: 900px) {
  .lower-grid {
    grid-template-columns: 100%;
  }
}
@container (max-width: 600px) {
  .metrics-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .recent-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .rank-row {
    grid-template-columns: 22px 32px minmax(0, 1fr) auto;
    gap: 8px;
  }
  .rank-bar-track {
    display: none;
  }
}
</style>
