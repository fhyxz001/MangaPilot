<script setup lang="ts">
import { formatDuration, statsApi, type ReadingStats } from '@/api/mangaStats'
import { flushReadingLog } from '@/composables/useReadingLog'

const stats = shallowRef<ReadingStats>()
const year = ref<number>()
const loading = ref(false)
const failed = ref(false)
const exporting = ref(false)
let sequence = 0

const monthNames = Array.from({ length: 12 }, (_, i) => `${i + 1} 月`)
const years = computed(() => {
  const current = stats.value?.year ?? new Date().getFullYear()
  return [...new Set([current, new Date().getFullYear(), ...(stats.value?.years ?? [])])].sort((a, b) => b - a)
})
const empty = computed(() => !!stats.value && !stats.value.seconds && !stats.value.pages)
const cards = computed(() => {
  const data = stats.value
  if (!data) return []
  return [
    ['阅读时长', formatDuration(data.seconds)],
    ['看过漫画', `${data.pages.toLocaleString()} 页`],
    ['读完', `${data.finished.toLocaleString()} 本/话`],
    ['读过作品', `${data.works.toLocaleString()} 部`],
    ['阅读天数', `${data.active_days} 天`],
    ['连续阅读', `当前 ${data.current_streak} 天 · 最长 ${data.longest_streak} 天`],
  ]
})

/** 以周日为一列的起点补齐年初空格，日期按 UTC 计算，不受浏览器时区影响。 */
const heatmap = computed(() => {
  const data = stats.value
  if (!data) return []
  const byDay = new Map(data.days.map(row => [row.date, row]))
  const first = new Date(Date.UTC(data.year, 0, 1))
  const cells: ({ date: string; level: number; label: string } | null)[] = Array(first.getUTCDay()).fill(null)
  for (const day = first; day.getUTCFullYear() === data.year; day.setUTCDate(day.getUTCDate() + 1)) {
    const date = day.toISOString().slice(0, 10)
    const row = byDay.get(date)
    const minutes = (row?.seconds ?? 0) / 60
    const level = !row ? 0 : minutes < 15 ? 1 : minutes < 45 ? 2 : minutes < 90 ? 3 : 4
    // 轻小说没有固定页数，只统计时长。
    const label = row ? [date, formatDuration(row.seconds), row.pages ? `${row.pages} 页` : ''] : [date, '未阅读']
    cells.push({ date, level, label: label.filter(Boolean).join(' · ') })
  }
  return cells
})
const monthPeak = computed(() => Math.max(1, ...(stats.value?.months ?? [])))
const busiestHour = computed(() => {
  const hours = stats.value?.hours ?? []
  const peak = Math.max(0, ...hours)
  return peak ? hours.indexOf(peak) : -1
})
const habit = computed(() => {
  const hour = busiestHour.value
  if (hour < 0) return ''
  const label =
    hour < 5 ? '深夜' : hour < 9 ? '清晨' : hour < 12 ? '上午' : hour < 14 ? '午间' : hour < 18 ? '下午' : '晚上'
  return `最常在${label} ${hour} 点前后阅读`
})
const busiestMonth = computed(() => {
  const months = stats.value?.months ?? []
  const peak = Math.max(0, ...months)
  return peak ? `${months.indexOf(peak) + 1} 月读得最多，共 ${formatDuration(peak)}` : ''
})

async function load(next = year.value) {
  const current = ++sequence
  loading.value = true
  failed.value = false
  try {
    await flushReadingLog()
    const data = await statsApi.get(next)
    if (current !== sequence) return
    stats.value = data
    year.value = data.year
  } catch {
    if (current === sequence) failed.value = true
  } finally {
    if (current === sequence) loading.value = false
  }
}

/** 年度报告直接绘制为图片，不依赖截图服务，也不会上传数据。 */
async function exportReport() {
  const data = stats.value
  if (!data || exporting.value) return
  exporting.value = true
  try {
    const canvas = document.createElement('canvas')
    canvas.width = 1080
    canvas.height = 1620
    const draw = canvas.getContext('2d')
    if (!draw) return
    const font = (size: number, weight = 700) => `${weight} ${size}px "PingFang SC", "Microsoft YaHei", sans-serif`
    const fit = (text: string, width: number) => {
      if (draw.measureText(text).width <= width) return text
      let cut = text
      while (cut && draw.measureText(`${cut}…`).width > width) cut = cut.slice(0, -1)
      return `${cut}…`
    }
    draw.fillStyle = '#fff'
    draw.fillRect(0, 0, 1080, 1620)
    draw.strokeStyle = draw.fillStyle = '#111'
    draw.lineWidth = 8
    draw.strokeRect(36, 36, 1008, 1548)
    draw.fillRect(36, 36, 1008, 210)
    draw.fillStyle = '#fff'
    draw.font = font(72, 900)
    draw.fillText(`${data.year} 年漫画阅读报告`, 84, 168)
    draw.fillStyle = '#111'
    draw.lineWidth = 3
    cards.value.forEach(([label, value], index) => {
      const x = 84 + (index % 2) * 468
      const y = 300 + Math.floor(index / 2) * 150
      draw.font = font(30, 500)
      draw.fillText(label, x, y)
      draw.font = font(44, 900)
      draw.fillText(fit(value, 440), x, y + 62)
    })
    let y = 790
    draw.font = font(32, 500)
    for (const line of [habit.value, busiestMonth.value].filter(Boolean)) {
      draw.fillText(line, 84, y)
      y += 52
    }
    y += 30
    draw.font = font(42, 900)
    draw.fillText('读得最久的作品', 84, y)
    draw.strokeRect(84, y + 22, 912, 1)
    y += 84
    data.series.slice(0, 8).forEach((row, index) => {
      draw.font = font(34, 700)
      const time = formatDuration(row.seconds)
      const width = draw.measureText(time).width
      draw.fillText(fit(`${index + 1}. ${row.title}`, 880 - width), 84, y)
      draw.fillText(time, 996 - width, y)
      y += 62
    })
    draw.font = font(26, 500)
    draw.fillText('MangaPilot', 84, 1550)
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'))
    if (!blob) return
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `MangaPilot-${data.year}-阅读报告.png`
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 10000)
  } finally {
    exporting.value = false
  }
}
onMounted(() => void load())
onActivated(() => void load())
</script>

<template>
  <div class="reading-stats">
    <div class="stats-head">
      <VSelect
        class="year-select"
        label="年份"
        :model-value="year"
        :items="years"
        density="compact"
        variant="outlined"
        hide-details
        @update:model-value="load"
      />
      <VSpacer />
      <VBtn
        v-if="stats && !empty"
        variant="tonal"
        prepend-icon="mdi-image-outline"
        :loading="exporting"
        @click="exportReport"
        >保存年度报告</VBtn
      >
    </div>
    <VProgressLinear v-if="loading" indeterminate aria-label="加载阅读统计" />
    <VAlert v-if="failed" type="error" variant="tonal"
      >统计加载失败。<VBtn variant="text" @click="load()">重试</VBtn></VAlert
    >
    <template v-if="stats">
      <p v-if="empty" class="mp-empty-bubble">这一年还没有阅读记录。统计从此版本开始累计，之前的阅读无法补算时长。</p>
      <template v-else>
        <dl class="stat-cards">
          <div v-for="[label, value] in cards" :key="label">
            <dt>{{ label }}</dt>
            <dd>{{ value }}</dd>
          </div>
        </dl>
        <section>
          <h3>每日阅读</h3>
          <div class="heatmap" role="img" :aria-label="`${stats.year} 年共阅读 ${stats.active_days} 天`">
            <span
              v-for="(cell, index) in heatmap"
              :key="cell?.date ?? `blank-${index}`"
              :class="cell ? `level-${cell.level}` : 'blank'"
              :title="cell?.label"
            />
          </div>
          <p class="stats-note">{{ [habit, busiestMonth].filter(Boolean).join('；') }}</p>
        </section>
        <section>
          <h3>每月时长</h3>
          <div class="months">
            <div v-for="(seconds, index) in stats.months" :key="index" :title="formatDuration(seconds)">
              <i :style="{ blockSize: `${(seconds / monthPeak) * 100}%` }" />
              <small>{{ monthNames[index] }}</small>
            </div>
          </div>
        </section>
        <section>
          <h3>读得最久的作品</h3>
          <ol class="ranking">
            <li v-for="row in stats.series" :key="row.title">
              <strong>{{ row.title }}</strong>
              <span
                >{{ formatDuration(row.seconds) }}{{ row.pages ? ` · ${row.pages} 页` : '' }} · {{ row.days }} 天</span
              >
            </li>
          </ol>
        </section>
      </template>
    </template>
  </div>
</template>

<style scoped>
.reading-stats {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
}
.stats-head {
  display: flex;
  align-items: center;
  gap: 12px;
}
.year-select {
  max-inline-size: 9rem;
}
.reading-stats h3 {
  margin: 0 0 10px;
  font-size: var(--mp-text-title);
  font-weight: 800;
}
.stat-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  margin: 0;
}
.stat-cards div {
  padding: 12px;
  border: 1px solid var(--mp-ink);
  background: var(--mp-tone-soft), var(--mp-paper);
}
.stat-cards dt {
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-caption);
}
.stat-cards dd {
  margin: 2px 0 0;
  font-size: var(--mp-text-title);
  font-variant-numeric: tabular-nums;
  font-weight: 800;
}
.heatmap {
  display: grid;
  grid-auto-columns: 12px;
  grid-auto-flow: column;
  grid-template-rows: repeat(7, 12px);
  gap: 3px;
  overflow-x: auto;
  padding-block-end: 8px;
}
.heatmap span {
  border: 1px solid var(--mp-ink-soft);
}
.heatmap .blank {
  border-color: transparent;
}
.heatmap .level-1 {
  background: color-mix(in srgb, var(--mp-ink) 22%, transparent);
}
.heatmap .level-2 {
  background: color-mix(in srgb, var(--mp-ink) 45%, transparent);
}
.heatmap .level-3 {
  background: color-mix(in srgb, var(--mp-ink) 70%, transparent);
}
.heatmap .level-4 {
  background: var(--mp-ink);
}
.stats-note {
  margin: 4px 0 0;
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-caption);
}
.months {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 6px;
  block-size: 150px;
}
.months div {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
}
.months i {
  inline-size: 70%;
  min-block-size: 1px;
  background: var(--mp-ink);
}
.months small {
  font-size: var(--mp-text-caption);
  white-space: nowrap;
}
.ranking {
  display: grid;
  gap: 8px;
  margin: 0;
  padding-inline-start: 1.6em;
}
.ranking strong {
  display: block;
  overflow-wrap: anywhere;
}
.ranking span {
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-caption);
  font-variant-numeric: tabular-nums;
}
@media (max-width: 600px) {
  .months small {
    transform: scale(0.8);
  }
}
</style>
