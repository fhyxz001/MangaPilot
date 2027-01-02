<script setup lang="ts">
import api from '@/api'

/** 空数组表示全库；执行后通知书架重新加载。 */
const props = withDefaults(defineProps<{ seriesIds?: number[]; hideTrigger?: boolean }>(), { seriesIds: () => [] })
defineExpose({ show })
const emit = defineEmits<{ changed: [] }>()

/** 服务端预览；执行请求只传模板和摘要，不回传文件路径。 */
interface Plan {
  token: string
  count: number
  expected: number
  rows: { id: number; source: string; target: string; reason: string; status: 'ready' | 'same' | 'blocked' }[]
}
interface Batch {
  batch: string
  created_at: number
  count: number
}
const open = ref(false)
const busy = ref(false)
const template = ref('{series} - {number_label}')
const folder = ref('')
const undo = ref('')
const history = ref<Batch[]>([])
const plan = ref<Plan>()
const error = ref('')
const success = ref('')
const page = ref(1)
const filter = ref('all')
const confirmed = ref(false)
const aiSuggestions = ref<Array<{ id: number; before: string; after: string }>>([])
const aiBusy = ref(false)
const presets = [
  '{series} - {number_label}',
  '{series} - 第{volume:02}卷',
  '{series} - 第{chapter:03}话',
  '[{author}] {series} {number_label}',
  '{original}',
]
const scope = computed(() => (props.seriesIds.length ? `已选 ${props.seriesIds.length} 部` : '全部漫画'))
const batches = computed(() =>
  history.value.map(b => ({
    value: b.batch,
    title: `${new Date(b.created_at * 1000).toLocaleString()} · ${b.count} 项 · ${b.batch.slice(0, 6)}`,
  })),
)
const payload = computed(() =>
  undo.value
    ? { undo: undo.value }
    : { series_ids: [...props.seriesIds], template: template.value, folder: folder.value },
)
const rows = computed(() => plan.value?.rows.filter(row => filter.value === 'all' || row.status === filter.value) ?? [])
const blocked = computed(() => plan.value?.rows.filter(r => r.status === 'blocked').length ?? 0)
const canRun = computed(
  () => plan.value && plan.value.count > 0 && (!undo.value || plan.value.count === plan.value.expected),
)
let revision = 0
function reset() {
  revision++
  plan.value = undefined
  confirmed.value = false
  aiSuggestions.value = []
  success.value = error.value = ''
  filter.value = 'all'
  page.value = 1
}
// 父页面刷新时可能传入内容相同的新数组，仅在实际范围或模板改变时作废预览。
watch(() => JSON.stringify(payload.value), reset, { flush: 'sync' })
watch(filter, () => {
  page.value = 1
})
async function loadHistory() {
  try {
    history.value = await api.get<Batch[]>('manga/rename/history', { feedback: 'silent' })
  } catch {
    history.value = []
    error.value = '撤销历史加载失败，请重新打开对话框。'
  }
}
function show() {
  undo.value = ''
  reset()
  open.value = true
  void loadHistory()
}
async function run(apply: boolean) {
  if (busy.value || (apply && (!canRun.value || !confirmed.value))) return
  const seq = revision
  const isUndo = !!undo.value
  busy.value = true
  error.value = success.value = ''
  confirmed.value = false
  try {
    if (!apply) {
      plan.value = undefined
      const result = await api.post<Plan>('manga/rename/preview', payload.value, {
        feedback: 'silent',
        timeout: 120000,
      })
      if (seq === revision) {
        plan.value = result
        page.value = 1
        filter.value = 'all'
      }
      return
    }
    const result = await api.post<{ count: number }>(
      'manga/rename/apply',
      { ...payload.value, token: plan.value?.token },
      { feedback: 'silent', timeout: 300000 },
    )
    undo.value = ''
    reset()
    success.value = `已${isUndo ? '撤销' : '整理'} ${result.count} 项，索引已同步。`
    emit('changed')
    await loadHistory()
  } catch (e) {
    plan.value = undefined
    error.value = (e instanceof Error ? e.message : '请求失败') + (apply ? '。请核对书架和撤销历史后再试。' : '')
    if (apply) await loadHistory()
  } finally {
    busy.value = false
  }
}
const confirmAi = ref(false)
async function suggestWithAi() {
  if (busy.value || aiBusy.value || !plan.value?.rows.length) return
  if (!confirmAi.value) {
    confirmAi.value = true
    return
  }
  confirmAi.value = false
  aiBusy.value = true
  error.value = ''
  try {
    const slice = plan.value.rows.slice((page.value - 1) * 30, page.value * 30)
    aiSuggestions.value = await api.post<Array<{ id: number; before: string; after: string }>>(
      'manga/health/ai/local-rename',
      {
        items: slice.map(row => ({
          id: row.id,
          name: row.source.split(/[\\/]/).pop() || row.source,
          type: 'file',
        })),
      },
      { feedback: 'silent', timeout: 60000 },
    )
    success.value = `已生成 ${aiSuggestions.value.length} 条 AI 命名建议，可参考上方模板或直接到「辅助识别」处理。`
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'AI 建议生成失败，请检查「设置 → AI 配置」'
  } finally {
    aiBusy.value = false
  }
}
</script>

<template>
  <VBtn v-if="!hideTrigger" variant="tonal" prepend-icon="mdi-file-edit-outline" @click="show">批量整理</VBtn>
  <VDialog v-model="open" max-width="1000" scrollable :persistent="busy">
    <VCard :loading="busy">
      <VCardTitle class="d-flex align-center flex-wrap gap-2">
        <span>智能重命名</span>
        <span class="text-caption text-medium-emphasis">{{ undo ? '整批撤销 · 不限当前选择' : scope }}</span>
        <VSpacer /><VBtn icon="mdi-close" variant="text" aria-label="关闭" :disabled="busy" @click="open = false" />
      </VCardTitle>
      <VCardText>
        <VSelect
          v-model="undo"
          :items="[{ title: '新建整理计划', value: '' }, ...batches]"
          label="操作 / 撤销历史（全库最近 20 批）"
          density="compact"
          :disabled="busy"
          hide-details
          class="mb-4"
        />
        <template v-if="!undo">
          <VCombobox
            v-model="template"
            :items="presets"
            label="文件名模板（自动保留扩展名）"
            density="comfortable"
            :disabled="busy"
            hide-details
            class="mb-3"
          />
          <VTextField
            v-model="folder"
            label="相对书库根目录（留空保持原目录）"
            placeholder="{author}/{series} ({year})"
            density="comfortable"
            :disabled="busy"
            hide-details
          />
          <p class="text-caption my-2">
            变量：{series} 系列、{title} 条目、{number_label} 卷话、{volume:02} 卷、{chapter:03} 话、{author}
            作者、{year} 年份、{translator} 汉化组、{original} 原文件名、{id} 编号
          </p>
        </template>
        <p class="text-caption text-medium-emphasis mb-3">
          {{
            undo
              ? '撤销会恢复整个批次的原路径，任一条目发生变化或冲突时暂停整批撤销。'
              : '仅整理普通文件及配套 XML，跳过下载源、未确认的保种文件、原始收藏与冲突项。需要磁盘支持硬链接。'
          }}
        </p>
        <div v-if="aiSuggestions.length" class="text-body-2 mb-3">
          <div class="font-weight-bold mb-1">AI 命名建议（仅供参考）</div>
          <div v-for="item in aiSuggestions" :key="item.id">
            {{ item.before }} → <strong>{{ item.after }}</strong>
          </div>
        </div>
        <VAlert v-if="error" type="error" variant="tonal" role="alert">{{ error }}</VAlert>
        <p v-if="success" class="text-body-2 mb-2">{{ success }}</p>
        <template v-if="plan">
          <VBtnToggle v-model="filter" mandatory variant="tonal" color="primary" density="compact" class="mb-2">
            <VBtn value="all" size="small">全部 {{ plan.rows.length }}</VBtn>
            <VBtn value="ready" size="small">可执行 {{ plan.count }}</VBtn>
            <VBtn value="blocked" size="small">冲突 / 保护 {{ blocked }}</VBtn>
          </VBtnToggle>
          <p v-if="!rows.length" class="text-medium-emphasis py-4">当前范围没有对应条目</p>
          <div v-for="row in rows.slice((page - 1) * 30, page * 30)" :key="row.id" class="rename-row">
            <div>
              <div class="text-medium-emphasis">{{ row.source }}</div>
              <div v-if="row.target" class="font-weight-medium">
                <VIcon size="16" icon="mdi-arrow-right" color="primary" /> {{ row.target }}
              </div>
            </div>
            <span
              :class="
                row.status === 'ready'
                  ? 'text-success'
                  : row.status === 'blocked'
                    ? 'text-warning'
                    : 'text-medium-emphasis'
              "
              >{{ row.reason }}</span
            >
          </div>
          <VPagination
            v-if="rows.length > 30"
            v-model="page"
            :length="Math.ceil(rows.length / 30)"
            :total-visible="5"
            density="compact"
          />
          <VAlert v-if="undo && plan.count !== plan.expected" type="warning" variant="tonal"
            >原批次 {{ plan.expected }} 项，仅 {{ plan.count }} 项通过检查。</VAlert
          >
        </template>
      </VCardText>
      <VCardActions class="flex-wrap px-4">
        <VCheckbox
          v-if="plan && canRun"
          v-model="confirmed"
          :disabled="busy"
          hide-details
          density="compact"
          :label="`确认${undo ? '撤销整批' : '整理' + scope}（${plan.count} 项）`"
        />
        <VSpacer />
        <VBtn
          v-if="plan && plan.rows.length && !undo"
          :variant="confirmAi ? 'flat' : 'tonal'"
          :color="confirmAi ? 'warning' : 'primary'"
          prepend-icon="mdi-creation"
          :loading="aiBusy"
          :disabled="busy || aiBusy"
          @click="suggestWithAi"
          >{{ confirmAi ? '确认发送前 30 个文件名给 AI？' : 'AI 建议' }}</VBtn
        >
        <VBtn v-if="confirmAi" variant="text" @click="confirmAi = false">取消</VBtn>
        <VBtn :disabled="busy || (!undo && !template?.trim())" @click="run(false)">预览检查</VBtn>
        <VBtn variant="flat" color="primary" :disabled="!confirmed || !canRun || busy" @click="run(true)">{{
          undo ? '执行撤销' : '执行整理'
        }}</VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>

<style scoped>
.rename-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(6rem, 26%);
  align-items: center;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.1);
  overflow-wrap: anywhere;
  font-size: var(--mp-text-body);
}
.rename-row > span {
  text-align: end;
}
@media (max-width: 560px) {
  .rename-row {
    grid-template-columns: 1fr;
    gap: 4px;
  }
  .rename-row > span {
    text-align: start;
  }
}
</style>
