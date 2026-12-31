<script setup lang="ts">
import api from '@/api'
import { MANGA_STATUS_LABELS } from '@/api/manga'
import type { Condition, Rule } from './versionRules'

/** 对全库生效，手动应用的内容必须与最后的预览一致。 */
const props = defineProps<{ rules: Rule[] }>()
const emit = defineEmits<{ changed: [] }>()
interface Preview {
  count: number
  locked: number
  changed: number
  token: string
  rows: { id: number; title: string; tags: string[] }[]
}
const fields = [
  ['title', '书名或别名'],
  ['author', '作者'],
  ['tag', '已有标签'],
  ['status', '连载状态'],
  ['publisher', '出版社'],
  ['language', '版本语言'],
  ['edition', '版本名称'],
  ['format', '文件格式'],
  ['source', '元数据来源'],
  ['year', '年份'],
  ['rating', '评分'],
  ['size', '可读容量 (MB)'],
  ['count', '可读文件数'],
  ['completeness', '版本完整度 (%)'],
].map(([value, title]) => ({ value, title }))
const statuses = Object.entries(MANGA_STATUS_LABELS).map(([value, info]) => ({ value, title: info.label }))
const numeric = (c: Condition) => ['year', 'rating', 'size', 'count', 'completeness'].includes(c.field)
const exact = { value: 'eq', title: '等于' }
function operators(c: Condition) {
  if (c.field === 'status') return [exact]
  return numeric(c)
    ? [exact, { value: 'gte', title: '至少' }, { value: 'lte', title: '至多' }]
    : [exact, { value: 'contains', title: '包含' }]
}
function changeField(c: Condition, field: string) {
  c.field = field
  c.value = ''
  c.op = numeric(c) ? 'gte' : field === 'status' ? 'eq' : 'contains'
}
const root = 'manga/versions'
const quiet = { feedback: 'silent' as const, timeout: 120000 }
const draft = ref<Rule>()
const tags = ref('')
const error = ref('')
const message = ref('')
const busy = ref(false)
const preview = ref<Preview>()
const aiPrompt = ref('')
const aiBusy = ref(false)
const payload = computed(() =>
  draft.value
    ? {
        ...draft.value,
        tags: [
          ...new Set(
            tags.value
              .split(/[,，、\n]/)
              .map(t => t.trim())
              .filter(Boolean),
          ),
        ],
        conditions: draft.value.conditions.map(c => ({ ...c, value: String(c.value ?? '').trim() })),
      }
    : undefined,
)
const valid = computed(() => {
  const r = payload.value
  return (
    !!r &&
    r.name.trim() &&
    (r.tags.length || r.category.trim()) &&
    r.tags.length <= 20 &&
    r.tags.every(t => t.length <= 64) &&
    r.conditions.length > 0 &&
    r.conditions.every(c => c.value && (!numeric(c) || Number.isFinite(Number(c.value))))
  )
})
watch(
  payload,
  () => {
    preview.value = undefined
  },
  { deep: true, flush: 'sync' },
)
function edit(rule?: Rule) {
  error.value = message.value = ''
  tags.value = rule?.tags.join('，') || ''
  draft.value = rule
    ? JSON.parse(JSON.stringify(rule))
    : {
        id: '',
        revision: 0,
        name: '',
        mode: 'all',
        automatic: false,
        conditions: [{ field: 'status', op: 'eq', value: 'completed' }],
        category: '',
        tags: [],
      }
}
async function generateRuleWithAi() {
  const prompt = aiPrompt.value.trim()
  if (!prompt || aiBusy.value || !draft.value) return
  aiBusy.value = true
  error.value = message.value = ''
  try {
    const res = await api.post<{
      name: string
      mode: 'all' | 'any'
      category: string
      tags: string[]
      conditions: Condition[]
    }>('manga/health/ai/rule', { prompt }, { feedback: 'silent', timeout: 40000 })
    draft.value.name = res.name
    draft.value.mode = res.mode
    draft.value.category = res.category
    draft.value.conditions = res.conditions
    tags.value = (res.tags || []).join('，')
    message.value = 'AI 已生成规则草稿，请核对后预览或保存。'
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'AI 生成规则失败，请检查「设置 → AI 配置」'
  } finally {
    aiBusy.value = false
  }
}
const confirmRuleAction = ref<string | null>(null)
async function submit(action: 'save' | 'preview' | 'apply' | 'remove', rule = payload.value) {
  if (busy.value || !rule) return
  if (action === 'remove') {
    const key = `remove-${rule.id}`
    if (confirmRuleAction.value !== key) {
      confirmRuleAction.value = key
      return
    }
    confirmRuleAction.value = null
  }
  if (action === 'apply') {
    if (!preview.value) return
    if (confirmRuleAction.value !== 'apply') {
      confirmRuleAction.value = 'apply'
      return
    }
    confirmRuleAction.value = null
  }
  busy.value = true
  error.value = message.value = ''
  try {
    if (action === 'preview') {
      preview.value = undefined
      const res = await api.post<Preview>(`${root}/preview`, rule, quiet)
      if (rule === payload.value) preview.value = res
      return
    }
    if (action === 'remove') {
      await api.delete(`${root}/rules/${rule.id}`, { ...quiet, params: { revision: rule.revision } })
      message.value = '已删除规则'
    } else if (action === 'apply') {
      const res = await api.post<Preview>(`${root}/apply`, { rule, token: preview.value?.token }, quiet)
      message.value = `已更新 ${res.changed} 部，跳过 ${res.locked} 部锁定系列。可在系列修改历史中还原。`
    } else {
      await api.post(`${root}/rules`, rule, quiet)
      message.value = rule.automatic ? '已保存，将在自动任务触发时运行。' : '已保存为手动规则。'
      draft.value = undefined
    }
    emit('changed')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败，请重试'
  } finally {
    if (action !== 'preview') preview.value = undefined
    busy.value = false
  }
}
</script>

<template>
  <div class="mt-4">
    <VAlert v-if="error" variant="tonal" type="error" class="mb-3">{{ error }}</VAlert>
    <p v-if="message" class="text-body-2 mb-3">{{ message }}</p>
    <div class="row mb-4">
      <span class="text-body-2">作用范围：全库。只追加标签，不覆盖现有分类、锁定系列或磁盘文件。</span><VSpacer /><VBtn
        v-if="!draft"
        color="primary"
        prepend-icon="mdi-plus"
        @click="edit()"
        >新建规则</VBtn
      >
    </div>
    <template v-if="!draft">
      <p v-if="!props.rules.length" class="text-body-2 text-medium-emphasis">
        还没有分类规则。例：选择「已完结」且「评分至少 8」，添加分类「高分完结」。
      </p>
      <VCard v-for="r in props.rules" :key="r.id" class="pa-4 mb-3" variant="outlined">
        <div class="row">
          <strong>{{ r.name }}</strong
          ><VChip v-if="!r.automatic" size="small">仅手动</VChip
          ><VSpacer /><VBtn size="small" variant="tonal" :disabled="busy" @click="edit(r)">编辑与执行</VBtn
          ><VBtn
            size="small"
            color="error"
            :variant="confirmRuleAction === `remove-${r.id}` ? 'flat' : 'text'"
            :disabled="busy"
            @click="submit('remove', r)"
            >{{ confirmRuleAction === `remove-${r.id}` ? '确认删除？' : '删除' }}</VBtn
          >
          <VBtn
            v-if="confirmRuleAction === `remove-${r.id}`"
            size="small"
            variant="text"
            @click="confirmRuleAction = null"
            >取消</VBtn
          >
        </div>
        <div class="row mt-3 text-body-2 text-medium-emphasis">
          <span>{{ r.mode === 'all' ? '满足全部' : '满足任一' }} {{ r.conditions.length }} 项条件</span
          ><VIcon icon="mdi-arrow-right" /><span v-if="r.category" class="font-weight-medium">分类：{{ r.category }}</span
          ><span v-if="r.tags?.length">{{ r.tags.join(' · ') }}</span>
        </div>
      </VCard>
    </template>
    <VCard v-else variant="outlined" class="pa-4" :loading="busy">
      <div class="row mb-4">
        <VTextField
          v-model="aiPrompt"
          :disabled="busy || aiBusy"
          density="compact"
          hide-details
          maxlength="300"
          label="用一句话描述规则（可选）"
          placeholder="例如：2020 年后完结、评分至少 8 分的分类为「精品完结」"
          style="flex: 1; min-width: 220px"
          @keyup.enter="generateRuleWithAi"
        />
        <VBtn
          variant="tonal"
          color="primary"
          prepend-icon="mdi-creation"
          :loading="aiBusy"
          :disabled="!aiPrompt.trim() || busy || aiBusy"
          @click="generateRuleWithAi"
          >AI 生成规则</VBtn
        >
      </div>
      <div class="row">
        <VTextField v-model="draft.name" maxlength="80" label="规则名称" density="compact" hide-details /><VSwitch
          v-model="draft.automatic"
          color="primary"
          label="保存后自动执行"
          density="compact"
          hide-details
        />
      </div>
      <div class="row mt-4 mb-3">
        <b>当</b
        ><VBtnToggle v-model="draft.mode" mandatory density="compact" color="primary" variant="tonal"
          ><VBtn value="all">全部满足</VBtn><VBtn value="any">任一满足</VBtn></VBtnToggle
        >
      </div>
      <div v-for="(c, i) in draft.conditions" :key="i" class="condition mb-3">
        <VSelect
          :model-value="c.field"
          label="字段"
          :items="fields"
          density="compact"
          hide-details
          @update:model-value="changeField(c, $event)"
        />
        <VSelect v-model="c.op" label="比较" :items="operators(c)" density="compact" hide-details />
        <VSelect
          v-if="c.field === 'status'"
          v-model="c.value"
          label="状态"
          :items="statuses"
          density="compact"
          hide-details
        />
        <VTextField
          v-else
          v-model="c.value"
          :type="numeric(c) ? 'number' : 'text'"
          label="条件值"
          maxlength="100"
          density="compact"
          hide-details
        />
        <VBtn
          :disabled="draft.conditions.length === 1"
          icon="mdi-minus-circle-outline"
          size="small"
          aria-label="删除条件"
          variant="text"
          @click="draft.conditions.splice(i, 1)"
        />
      </div>
      <VBtn
        variant="text"
        color="primary"
        prepend-icon="mdi-plus"
        :disabled="draft.conditions.length >= 16"
        @click="draft.conditions.push({ field: 'tag', op: 'contains', value: '' })"
        >添加条件</VBtn
      >
      <p v-if="draft.conditions.some(c => c.field === 'completeness')" class="text-caption">
        完整度条件仅匹配版本组中已填写总数的系列。
      </p>
      <VDivider class="my-4" />
      <div class="row">
        <b>则</b
        ><VTextField
          v-model="draft.category"
          maxlength="50"
          label="分类名（生成「分类：名称」标签）"
          density="compact"
          hide-details
        /><VTextField v-model="tags" label="追加标签，以逗号分隔" density="compact" hide-details />
      </div>
      <div class="row mt-4">
        <VBtn variant="text" :disabled="busy" @click="draft = undefined">返回</VBtn><VSpacer />
        <VBtn :disabled="!valid || busy" variant="tonal" @click="submit('save')">保存规则</VBtn>
        <VBtn :disabled="!valid || busy" color="primary" @click="submit('preview')">预览本次条件</VBtn>
      </div>
      <template v-if="preview">
        <VDivider class="my-4" />
        <div class="row">
          <span
            >将更新 {{ preview.count }} 部，跳过锁定 {{ preview.locked }} 部{{
              preview.count > 100 ? '，展示前 100 部' : ''
            }}</span
          ><VSpacer /><VBtn :disabled="!preview.count || busy" color="primary" @click="submit('apply')"
            >执行一次（不保存规则）</VBtn
          >
        </div>
        <div class="preview">
          <div v-for="r in preview.rows" :key="r.id" class="row mt-2 text-body-2">
            <strong>{{ r.title }} · #{{ r.id }}</strong
            ><span class="text-medium-emphasis">{{ r.tags.map(tag => `+ ${tag}`).join(' · ') }}</span>
          </div>
        </div>
      </template>
    </VCard>
  </div>
</template>

<style scoped>
.row {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}
.row :deep(.v-text-field) {
  min-width: min(220px, 100%);
}
.condition {
  display: grid;
  grid-template-columns: 1fr 0.7fr 1.3fr auto;
  gap: 8px;
  align-items: center;
}
.preview {
  max-height: 300px;
  overflow: auto;
  overflow-wrap: anywhere;
}
@media (max-width: 720px) {
  .condition {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    border-inline-start: 2px solid var(--mp-ink);
    padding-inline-start: 8px;
  }
}
</style>
