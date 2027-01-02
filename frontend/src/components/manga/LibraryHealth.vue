<script setup lang="ts">
import api from '@/api'
import { computed, ref, shallowRef, watch } from 'vue'

/** 统计按系列或未回收条目分别计算，一个对象可命中多项。 */
interface Report {
  counts: Record<string, number>
  rows: { id: number; title: string; series_id: number | null }[]
}
const checks = [
  ['corrupt', '损坏文件', 'items', 'corrupt', '查看损坏文件'],
  ['missing', '缺失或待核验', 'items', 'review', '待整理中心'],
  ['duplicate', '疑似重复', 'items', 'duplicates', '查看重复文件'],
  ['unbound', '未归属系列', 'items', 'identify', '识别文件名'],
  ['cover', '缺少封面', 'series', 'collection', '管理封面'],
  ['metadata', '未绑定数据源', 'series', 'detail', '刮削匹配'],
  ['author', '缺少作者', 'series', 'detail', '编辑元数据'],
  ['empty', '无在库条目', 'series', 'detail', '查看系列'],
  ['number', '缺少卷话编号', 'items', 'identify', '识别编号'],
]
const active = ref(checks[0])
const page = ref(1)
const report = shallowRef<Report>()
const pending = computed(() => checks.filter(check => (report.value?.counts[check[0]] ?? 0) > 0))
const loading = ref(false)
const failed = ref(false)
const aiBusy = ref(false)
const aiSummary = ref('')
const aiError = ref('')
const confirmAi = ref(false)
let seq = 0
async function refresh() {
  const request = ++seq
  loading.value = true
  failed.value = false
  aiSummary.value = ''
  aiError.value = ''
  try {
    const result = await api.get<Report>('manga/health', {
      params: { issue: active.value[0], page: page.value },
      feedback: 'silent',
    })
    if (request !== seq) return
    if (!result?.counts || !Array.isArray(result.rows)) throw new Error('无效的健康检查结果')
    report.value = result
    // 统计与分页共用接口，首个分类为空时只补取有问题的分类。
    if (!result.counts[active.value[0]] && pending.value.length) {
      selectIssue(pending.value[0])
      return
    }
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
}
async function reviewWithAi() {
  if (aiBusy.value || !report.value?.rows.length) return
  if (!confirmAi.value) {
    confirmAi.value = true
    return
  }
  confirmAi.value = false
  aiBusy.value = true
  const request = seq
  aiSummary.value = ''
  aiError.value = ''
  try {
    const res = await api.post<{ summary: string }>(
      'manga/health/ai/review',
      { issue: active.value[0], titles: report.value.rows.map(r => r.title) },
      { feedback: 'silent', timeout: 60000 },
    )
    if (request === seq) aiSummary.value = res.summary
  } catch (err) {
    if (request !== seq) return
    aiError.value = err instanceof Error ? err.message : 'AI 核对失败，请检查「设置 → AI 配置」'
  } finally {
    aiBusy.value = false
  }
}
function destination(row: Report['rows'][number]) {
  const tab = active.value[3]
  if (tab === 'corrupt' || tab === 'duplicates' || tab === 'identify') return tab
  return row.series_id ? tab : 'review'
}
function link(row: Report['rows'][number]) {
  const tab = destination(row)
  if (['review', 'corrupt', 'duplicates'].includes(tab)) return { path: '/manga', query: { tab } }
  if (tab === 'detail') return { path: '/manga/detail', query: { id: row.series_id } }
  return {
    path: '/manga/manage',
    query: { tab, ids: row.series_id || undefined, q: tab === 'identify' ? row.title : undefined },
  }
}
watch([active, page], refresh, { immediate: true })
</script>
<template>
  <VCard class="pa-3 pa-md-5" :loading="loading">
    <div class="d-flex align-center flex-wrap gap-2">
      <h2 class="text-h6">书库健康</h2>
      <VSpacer />
      <VBtn size="small" variant="text" prepend-icon="mdi-refresh" @click="refresh">重新检查</VBtn>
    </div>
    <VAlert v-if="failed" type="error" variant="tonal">健康检查失败，请重新检查。</VAlert>
    <template v-else-if="report">
      <div class="overview">
        <div>
          <strong>{{ report.counts.series?.toLocaleString() ?? '—' }}</strong
          >系列
        </div>
        <div>
          <strong>{{ report.counts.items?.toLocaleString() ?? '—' }}</strong
          >条目
        </div>
        <div>
          <strong :class="pending.length ? 'text-warning' : 'text-success'">{{ pending.length }}</strong
          >待处理类别
        </div>
      </div>
      <p class="text-caption text-medium-emphasis mb-3">依据最近一次扫描。文件变动后，请先在书架扫描。</p>
      <p v-if="!pending.length" class="text-body-2">{{
        report.counts.series || report.counts.items ? '检查完成，暂无待处理事项。' : '书库暂无内容，请先扫描书架目录。'
      }}</p>
      <template v-else>
        <div class="checks" role="group" aria-label="待处理事项">
          <button
            v-for="check in pending"
            type="button"
            :key="check[0]"
            :aria-pressed="active[0] === check[0]"
            @click="selectIssue(check)"
          >
            <span>{{ check[1] }}</span>
            <strong
              >{{ report.counts[check[0]].toLocaleString() }}
              <small>{{ check[2] === 'series' ? '部' : '项' }}</small></strong
            >
          </button>
        </div>
        <div class="d-flex align-center flex-wrap gap-2 mt-6 mb-2">
          <h3 class="text-subtitle-1 font-weight-bold">{{ active[1] }} · {{ report.counts[active[0]] }}</h3>
          <VSpacer />
          <VBtn
            v-if="!loading && report.rows.length"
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
        <p v-if="aiSummary" class="text-body-2 mb-3" style="white-space: pre-line">{{ aiSummary }}</p>
        <template v-if="!loading">
          <p v-if="!report.rows.length" class="text-body-2 text-medium-emphasis">此项没有待处理记录。</p>
          <div v-for="row in report.rows" :key="row.id" class="line">
            <span class="title"
              >{{ row.title }} <small class="text-medium-emphasis">#{{ row.id }}</small></span
            >
            <VBtn :to="link(row)" size="small" variant="tonal" color="primary">{{
              destination(row) === 'review' ? '待整理中心' : active[4]
            }}</VBtn>
          </div>
          <VPagination
            v-if="report.counts[active[0]] > 20"
            v-model="page"
            :length="Math.ceil(report.counts[active[0]] / 20)"
            :total-visible="3"
          />
        </template>
      </template>
    </template>
  </VCard>
</template>
<style scoped>
.overview,
.checks {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  font-size: var(--mp-text-body);
}
.overview {
  margin: 16px 0;
  text-align: center;
}
.overview div + div {
  border-inline-start: 1px solid rgba(var(--v-border-color), 0.18);
}
.overview strong {
  display: block;
  font-size: var(--mp-text-display);
  overflow-wrap: anywhere;
}
.checks {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 165px), 1fr));
}
.checks button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  padding: 10px;
  min-height: 44px;
  overflow-wrap: anywhere;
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
  font-variant-numeric: tabular-nums;
}
small {
  font-size: var(--mp-text-subbody);
  font-weight: 400;
}
.title {
  overflow-wrap: anywhere;
}
.line {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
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
    flex-direction: column;
    padding: 8px;
  }
}
</style>
