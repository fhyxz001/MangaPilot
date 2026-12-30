<script setup lang="ts">
import { shallowRef } from 'vue'
import { useTheme } from 'vuetify'
import ContinueReading from '@/components/manga/ContinueReading.vue'
import { formatBytes, mangaApi, type MangaDashboard } from '@/api/manga'

/** 在漫画统计、3D 书架和系统监控间切换。 */
defineEmits<{ shelf: []; system: [] }>()
const theme = useTheme()
const stats = shallowRef<MangaDashboard>()
const loading = ref(false)
const failed = ref(false)
const days = ref(30)
const metric = ref<'count' | 'size'>('count')

async function refresh() {
  if (loading.value) return
  loading.value = true
  failed.value = false
  try {
    const data = await mangaApi.getDashboard()
    if (!data?.daily || !data.formats || !data.ranking) throw new Error('漫画统计数据不完整')
    stats.value = data
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(refresh)
onActivated(refresh)

const daily = computed(() => stats.value?.daily.slice(-days.value) ?? [])
const added = computed(() => daily.value.reduce((sum, row) => sum + row.count, 0))
const accent = computed(() => theme.current.value.colors.primary)
const options = computed(() => ({
  chart: { toolbar: { show: false }, zoom: { enabled: false }, fontFamily: 'inherit', foreColor: 'currentColor' },
  colors: [accent.value],
  dataLabels: { enabled: false },
  stroke: { width: 3, curve: 'straight' },
  fill: { type: 'gradient', gradient: { opacityFrom: 0.42, opacityTo: 0.04 } },
  markers: { size: days.value === 7 ? 4 : 0, hover: { size: 5 } },
  grid: { borderColor: 'rgba(130,140,155,.24)', strokeDashArray: 4 },
  xaxis: {
    categories: daily.value.map(row => row.date.slice(5).replace('-', '/')),
    tickAmount: days.value === 7 ? 6 : 5,
    axisBorder: { show: false },
    axisTicks: { show: false },
    labels: { rotate: 0, hideOverlappingLabels: true },
  },
  yaxis: { min: 0, forceNiceScale: true, decimalsInFloat: 0, max: (n: number) => Math.max(4, n) },
  tooltip: { theme: theme.current.value.dark ? 'dark' : 'light' },
}))

const metrics = computed(() => {
  const s = stats.value
  if (!s) return []
  return [
    ['漫画系列', s.series_count.toLocaleString(), 'mdi-bookshelf'],
    ['在库条目', s.item_count.toLocaleString(), 'mdi-book-open-page-variant-outline'],
    ['占用空间', formatBytes(s.total_size), 'mdi-harddisk'],
    ['今日入库', s.daily.at(-1)?.count.toLocaleString() ?? '0', 'mdi-tray-arrow-down'],
  ]
})
const total = computed(() => (metric.value === 'count' ? stats.value?.item_count : stats.value?.total_size))
function display(value: number) {
  return metric.value === 'size' ? formatBytes(value) : `${value.toLocaleString()} 项`
}
const slices = computed(() => {
  const key = metric.value
  const colors = [accent.value, '#14b8a6', '#e99a34', '#e26478', '#528ad6', '#98a2b3']
  const rows = (stats.value?.formats ?? [])
    .map(row => ({ name: row.format === 'folder' ? '文件夹' : row.format.toUpperCase(), value: row[key] }))
    .filter(row => row.value > 0)
    .sort((a, b) => b.value - a.value)
  if (rows.length > 6) rows.push({ name: '其他', value: rows.splice(5).reduce((n, row) => n + row.value, 0) })
  let end = 0
  return rows.map(({ name, value }, i) => {
    const start = end
    const percent = (value * 100) / (total.value || 1)
    end += percent
    return { name, value, percent, color: colors[i], stop: `${colors[i]} ${start}% ${end}%` }
  })
})
const ring = computed(() => `conic-gradient(${slices.value.map(row => row.stop).join(',')})`)
const rankedSize = computed(() => stats.value?.ranking.reduce((sum, row) => sum + row.size, 0) ?? 0)
</script>

<template>
  <main class="library-board">
    <header class="bar">
      <h1>本地漫画库</h1>
      <div class="actions">
        <VBtn
          icon="mdi-refresh"
          aria-label="刷新统计"
          variant="text"
          size="small"
          :loading="loading"
          @click="refresh"
        />
        <VBtn variant="text" @click="$emit('system')">系统看板</VBtn>
        <VBtn variant="tonal" prepend-icon="mdi-cube-scan" @click="$emit('shelf')">3D 书架</VBtn>
        <VBtn variant="tonal" prepend-icon="mdi-bookshelf" to="/manga">我的书架</VBtn>
        <VBtn color="primary" prepend-icon="mdi-view-dashboard-outline" to="/manga/manage">漫画管理</VBtn>
      </div>
    </header>
    <VAlert v-if="failed" type="error" variant="tonal" role="alert">
      {{ stats ? '刷新失败，当前显示上次统计。' : '漫画库统计加载失败。' }}
      <VBtn variant="text" @click="refresh">重试</VBtn>
    </VAlert>
    <VProgressLinear v-if="loading && !stats" indeterminate aria-label="加载漫画库统计" />
    <template v-if="stats">
      <VCard class="metrics">
        <div v-for="[label, value, icon] in metrics" :key="label" class="metric">
          <VIcon :icon="icon" color="primary" size="24" />
          <div>
            <span class="muted">{{ label }}</span
            ><strong>{{ value }}</strong>
          </div>
        </div>
      </VCard>
      <ContinueReading />
      <div class="charts">
        <VCard class="panel">
          <div class="bar">
            <h2>入库趋势</h2>
            <VBtnToggle v-model="days" density="compact" mandatory color="primary" variant="tonal">
              <VBtn v-for="n in [7, 30]" :key="n" :value="n" size="small">近 {{ n }} 天</VBtn>
            </VBtnToggle>
          </div>
          <p class="muted">新增 {{ added.toLocaleString() }} 项 · 按在库条目首次入库日期统计（北京时间）</p>
          <VApexChart
            :key="days"
            type="area"
            height="230"
            :options="options"
            :series="[{ name: '入库条目', data: daily.map(row => row.count) }]"
          />
        </VCard>
        <VCard class="panel">
          <div class="bar">
            <h2>格式分布</h2>
            <VBtnToggle v-model="metric" density="compact" mandatory color="primary" variant="tonal">
              <VBtn value="count" size="small">数量</VBtn><VBtn value="size" size="small">空间</VBtn>
            </VBtnToggle>
          </div>
          <div v-if="slices.length" class="distribution">
            <div class="ring" :style="{ background: ring }">
              <b>{{ display(total ?? 0) }}</b>
            </div>
            <div class="legend">
              <div v-for="row in slices" :key="row.name" class="slice">
                <i :style="{ background: row.color }" />{{ row.name }} <b>{{ display(row.value) }}</b
                ><span class="muted">{{ row.percent.toFixed(1) }}%</span>
              </div>
            </div>
          </div>
          <p v-else class="empty">暂无{{ metric === 'size' ? '空间' : '格式' }}数据</p>
        </VCard>
      </div>
      <VCard class="bar panel">
        <h2>漫画整理</h2>
        <div class="actions">
          <VBtn variant="tonal" color="warning" to="/manga?tab=duplicates">重复 {{ stats.duplicate_count }}</VBtn>
          <VBtn variant="tonal" color="error" to="/manga?tab=corrupt">坏包 {{ stats.corrupt_count }}</VBtn>
          <VBtn variant="tonal" to="/manga?tab=review">待整理中心 · 缺失 {{ stats.missing_count }}</VBtn>
          <VBtn variant="text" append-icon="mdi-arrow-right" to="/manga/ingest">整理入库</VBtn>
        </div>
      </VCard>
      <VCard class="panel">
        <div class="bar">
          <h2>系列空间占用榜</h2>
          <span v-if="stats.ranking.length" class="muted"
            >前 {{ stats.ranking.length }} 部共 {{ formatBytes(rankedSize) }} · 占全库
            {{ ((100 * rankedSize) / (stats.total_size || 1)).toFixed(1) }}%</span
          >
        </div>
        <RouterLink
          v-for="(row, index) in stats.ranking"
          :key="row.id"
          class="rank"
          :to="{ path: '/manga/detail', query: { id: row.id } }"
        >
          <b class="position">{{ String(index + 1).padStart(2, '0') }}</b>
          <VImg v-if="row.cover_url" :src="row.cover_url" width="34" height="46" rounded cover />
          <VIcon v-else icon="mdi-book-outline" />
          <div class="title">
            <b :title="row.title">{{ row.title }}</b
            ><small>{{ row.count }} 项</small>
          </div>
          <VProgressLinear
            rounded
            height="7"
            :model-value="(100 * row.size) / (stats.ranking[0].size || 1)"
            color="primary"
          />
          <b>{{ formatBytes(row.size) }}</b>
          <VIcon icon="mdi-chevron-right" size="18" />
        </RouterLink>
        <div v-if="!stats.ranking.length" class="empty">
          暂无在库系列<VBtn variant="text" to="/manga">前往书架扫描</VBtn>
        </div>
      </VCard>
    </template>
  </main>
</template>

<style scoped lang="scss">
.library-board {
  --line: rgba(var(--v-theme-on-surface), 0.1);
  display: grid;
  gap: 18px;
  grid-template-columns: minmax(0, 1fr);
  font-variant-numeric: tabular-nums;
  container-type: inline-size;
}
h1 {
  font-size: 1.6rem;
  letter-spacing: 0.03em;
}
h2 {
  font-size: 1.08rem;
}
.bar,
.actions,
.metric,
.distribution,
.empty {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.bar {
  justify-content: space-between;
}
.panel {
  padding: 20px;
  min-width: 0;
}
.muted,
small {
  font-size: 0.82rem;
  color: rgba(var(--v-theme-on-surface), 0.7);
}
p.muted {
  margin: 6px 0 0;
}
.metrics,
.charts {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
}
.metric {
  padding: 20px;
  gap: 16px;
  border-inline-start: 1px solid var(--line);
}
.metric strong {
  display: block;
  font-size: clamp(1.25rem, 2.4cqi, 2rem);
  line-height: 1.35;
}
.charts {
  grid-template-columns: 1.35fr 1fr;
  gap: 18px;
}
.distribution,
.empty {
  justify-content: center;
  min-height: 240px;
  gap: 22px;
}
.ring {
  width: clamp(134px, 15cqi, 190px);
  aspect-ratio: 1;
  border-radius: 50%;
  display: grid;
  place-items: center;
}
.ring b {
  display: grid;
  place-items: center;
  width: 72%;
  aspect-ratio: 1;
  background: rgb(var(--v-theme-surface));
  border-radius: inherit;
}
.legend {
  flex: 1 1 185px;
}
.slice {
  display: grid;
  grid-template-columns: 9px 1fr auto 52px;
  align-items: center;
  gap: 7px;
  padding: 7px 0;
  font-size: 0.83rem;
}
.slice i {
  height: 9px;
  border-radius: 50%;
}
.slice span {
  text-align: end;
}
.rank {
  display: grid;
  grid-template-columns: 28px 34px minmax(0, 1.4fr) 1fr 96px 18px;
  align-items: center;
  gap: 14px;
  color: inherit;
  text-decoration: none;
  border-bottom: 1px solid var(--line);
  padding: 10px 4px;
  text-align: end;
}
.rank:hover,
.rank:focus-visible {
  background: rgba(var(--v-theme-primary), 0.08);
}
.position {
  text-align: start;
  color: rgb(var(--v-theme-primary));
}
.title {
  text-align: start;
}
.title b {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
@container (max-width: 960px) {
  .charts {
    grid-template-columns: 100%;
  }
  .distribution {
    min-height: 190px;
    padding-top: 16px;
  }
  .metric {
    padding: 14px;
    gap: 8px;
  }
}
@container (max-width: 660px) {
  .metrics {
    grid-template-columns: repeat(2, 1fr);
  }
  .panel {
    padding: 14px;
  }
  .rank {
    grid-template-columns: 22px 34px minmax(0, 1fr) auto;
    gap: 8px;
    font-size: 0.86rem;
  }
  .rank .v-progress-linear,
  .rank > :last-child,
  .metric .v-icon {
    display: none;
  }
  .actions {
    gap: 6px;
  }
}
</style>
