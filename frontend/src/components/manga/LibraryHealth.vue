<script setup lang="ts">
import api from '@/api'

/** 统计按系列或未回收条目分别计算，一个对象可命中多项。 */
interface Report {
  counts: Record<string, number>
  rows: { id: number; title: string; series_id: number | null }[]
}
const checks = [
  ['cover', '缺少封面', 'series', 'collection', '管理封面'],
  ['metadata', '未绑定数据源', 'series', 'detail', '刮削匹配'],
  ['author', '缺少作者', 'series', 'detail', '编辑元数据'],
  ['empty', '无在库条目', 'series', 'detail', '查看系列'],
  ['corrupt', '损坏文件', 'items', 'quality', '质量检测'],
  ['duplicate', '疑似重复', 'items', 'quality', '对比版本'],
  ['missing', '缺失或待核验', 'items', 'review', '待整理中心'],
  ['unbound', '未归属系列', 'items', 'identify', '识别文件名'],
  ['number', '缺少卷话编号', 'items', 'identify', '识别编号'],
]
const active = ref(checks[0])
const page = ref(1)
const report = shallowRef<Report>()
const loading = ref(false)
const failed = ref(false)
const aiBusy = ref(false)
const aiSummary = ref('')
const aiError = ref('')
let seq = 0
async function refresh() {
  const request = ++seq
  loading.value = true
  failed.value = false
  try {
    const result = await api.get<Report>('manga/health', {
      params: { issue: active.value[0], page: page.value },
      feedback: 'silent',
    })
    if (request !== seq) return
    report.value = result
    const last = Math.max(1, Math.ceil(result.counts[active.value[0]] / 20))
    if (page.value > last) page.value = last
  } catch {
    if (request === seq) failed.value = true
  } finally {
    if (request === seq) loading.value = false
  }
}
function selectIssue(check: string[]) {
  active.value = check
  page.value = 1
  aiSummary.value = ''
  aiError.value = ''
}
async function reviewWithAi() {
  if (aiBusy.value || !report.value?.rows.length) return
  if (!window.confirm('将当前页的条目名称发送给已配置的 AI 模型进行核对分析（不上传文件内容），确认继续？')) return
  aiBusy.value = true
  aiSummary.value = ''
  aiError.value = ''
  try {
    const res = await api.post<{ summary: string }>(
      'manga/health/ai/review',
      { issue: active.value[0], titles: report.value.rows.map(r => r.title) },
      { feedback: 'silent', timeout: 60000 },
    )
    aiSummary.value = res.summary
  } catch (err) {
    aiError.value = err instanceof Error ? err.message : 'AI 核对失败，请检查「设置 → AI 配置」'
  } finally {
    aiBusy.value = false
  }
}
function link(row: Report['rows'][number]) {
  const tab = active.value[3]
  if (tab === 'review' || (!row.series_id && tab !== 'identify')) return { path: '/manga', query: { tab: 'review' } }
  if (tab === 'detail') return { path: '/manga/detail', query: { id: row.series_id } }
  return {
    path: '/manga/manage',
    query: { tab, ids: row.series_id || undefined, q: tab === 'identify' ? row.title : undefined },
  }
}
watch([active, page], refresh, { immediate: true })
</script>
<template>
  <VCard class="pa-4 pa-md-6" :loading="loading">
    <div class="d-flex align-center flex-wrap gap-2">
      <h2 class="text-h6">索引健康检查</h2>
      <span v-if="report" class="text-body-2 text-medium-emphasis"
        >{{ report.counts.series }} 部系列 · {{ report.counts.items }} 个条目</span
      >
      <VSpacer />
      <VBtn size="small" variant="text" prepend-icon="mdi-refresh" @click="refresh">重新检查</VBtn>
    </div>
    <p class="text-body-2 text-medium-emphasis mt-1 mb-4">
      按最近扫描结果统计，各类问题可能重叠。文件变动后请先到书架执行扫描。
    </p>
    <VAlert v-if="failed" type="error" variant="tonal">健康检查失败，请重新检查。</VAlert>
    <template v-else-if="report">
      <div class="checks">
        <button
          v-for="check in checks"
          :key="check[0]"
          :aria-pressed="active[0] === check[0]"
          @click="selectIssue(check)"
        >
          <span>{{ check[1] }}</span>
          <strong
            >{{ report.counts[check[0]].toLocaleString() }}
            <small>{{ check[2] === 'series' ? '部' : '项' }}</small></strong
          >
          <VProgressLinear
            height="4"
            rounded
            :model-value="(100 * report.counts[check[0]]) / (report.counts[check[2]] || 1)"
            :color="check[0] === 'corrupt' ? 'error' : 'primary'"
          />
        </button>
      </div>
      <div class="d-flex align-center flex-wrap gap-2 mt-6 mb-2">
        <h3 class="text-subtitle-1 font-weight-bold">{{ active[1] }} · {{ report.counts[active[0]] }}</h3>
        <VSpacer />
        <VBtn
          v-if="report.rows.length"
          size="small"
          variant="tonal"
          color="primary"
          prepend-icon="mdi-creation"
          :loading="aiBusy"
          :disabled="loading || aiBusy"
          @click="reviewWithAi"
          >AI 核对本页</VBtn
        >
      </div>
      <VAlert v-if="aiError" type="error" variant="tonal" class="mb-3">{{ aiError }}</VAlert>
      <VAlert v-if="aiSummary" type="info" variant="tonal" class="mb-3" style="white-space: pre-line">{{
        aiSummary
      }}</VAlert>
      <template v-if="!loading">
        <VAlert v-if="!report.rows.length" variant="tonal" type="success">此项没有待处理记录。</VAlert>
        <div v-for="row in report.rows" :key="row.id" class="line">
          <span class="text-caption text-medium-emphasis">#{{ row.id }}</span>
          <span class="text-truncate" :title="row.title">{{ row.title }}</span>
          <VBtn :to="link(row)" size="small" variant="tonal" color="primary">{{
            !row.series_id && active[3] !== 'identify' ? '待整理中心' : active[4]
          }}</VBtn>
        </div>
        <VPagination
          v-if="report.counts[active[0]] > 20"
          v-model="page"
          :length="Math.ceil(report.counts[active[0]] / 20)"
          :total-visible="5"
        />
      </template>
    </template>
  </VCard>
</template>
<style scoped>
.checks {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.checks button {
  display: grid;
  gap: 10px;
  padding: 16px;
  text-align: start;
  border-radius: 12px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.13);
}
.checks button:hover,
.checks button[aria-pressed='true'] {
  background: rgba(var(--v-theme-primary), 0.07);
  border-color: rgb(var(--v-theme-primary));
}
strong {
  font-size: 1.5rem;
  font-variant-numeric: tabular-nums;
}
small {
  font-size: 0.8rem;
  font-weight: 400;
}
.line {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 14px;
  align-items: center;
  padding: 10px 0;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.1);
}
@media (max-width: 600px) {
  .checks {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .checks button {
    padding: 12px;
  }
}
</style>
