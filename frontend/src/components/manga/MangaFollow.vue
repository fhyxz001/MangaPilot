<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import api from '@/api'
import { mangaSuwayomiApi, type SuwayomiManga } from '@/api/mangaSuwayomi'

/** 传系列 ID 时打开该系列，省略时列出全部已保存规则。 */
const props = defineProps<{ seriesId?: number; hideTrigger?: boolean }>()

/** 定时任务、站点检索和下载均须显式开启。 */
interface Rule {
  enabled: boolean
  search: boolean
  download: boolean
  kind: 'volume' | 'chapter'
  total: number
  hours: number
  keyword: string
  include: string
  /** 从已绑定的 Suwayomi 漫画检查并补齐，与站点搜索可同时开启。 */
  online: boolean
  suwayomi_id: number
  suwayomi_title: string
}

/** 当前本地库存与上次后台检查结果。 */
interface Follow {
  id: number
  title: string
  saved: boolean
  removed?: boolean
  rule: Rule
  owned: number
  maximum: number
  missing: number[]
  missing_count: number
  last?: number
  next?: number
  error?: string
  warning?: string
  published?: number
  task?: string
  added?: number
  hits: { number: number; title: string; site?: string }[]
  pending: Record<string, string>
}

const open = ref(false)
defineExpose({
  show: () => {
    open.value = true
  },
})
const rows = ref<Follow[]>([])
const busy = ref(false)
const error = ref('')
const editing = ref<number>()
const draft = ref<Rule>()
const reset = ref(false)
const selected = computed(() => rows.value.find(row => row.id === editing.value))
const taskNames: Record<string, string> = {
  queued: '排队中',
  running: '检查中',
  paused: '已暂停',
  pausing: '暂停中',
  cancelling: '取消中',
}
const date = (t?: number) => (t ? new Date(t * 1000).toLocaleString() : '—')
let timer: ReturnType<typeof setTimeout> | undefined
let sequence = 0

function edit(row: Follow) {
  draft.value = { ...row.rule }
  editing.value = row.id
  reset.value = false
  if (row.rule.online) void loadOnline()
}

const onlineBooks = ref<SuwayomiManga[]>([])
const onlineLoading = ref(false)
const onlineError = ref('')
/** 列表来自 Suwayomi 书架；已绑定但移出书架的漫画仍保留在选项中。 */
const onlineOptions = computed(() => {
  const rows = onlineBooks.value.map(book => ({
    value: book.id,
    title: [book.title, book.source_name].filter(Boolean).join(' · '),
  }))
  const bound = draft.value
  if (bound?.suwayomi_id && !rows.some(row => row.value === bound.suwayomi_id))
    rows.unshift({ value: bound.suwayomi_id, title: bound.suwayomi_title || `在线漫画 #${bound.suwayomi_id}` })
  return rows
})
async function loadOnline() {
  if (onlineLoading.value || onlineBooks.value.length) return
  onlineLoading.value = true
  onlineError.value = ''
  try {
    onlineBooks.value = (await mangaSuwayomiApi.listLibrary()).items
  } catch {
    onlineError.value = '无法读取 Suwayomi 书架，请先在追更中心完成连接设置。'
  } finally {
    onlineLoading.value = false
  }
}
function toggleOnline(enabled: unknown) {
  if (enabled) void loadOnline()
  else if (draft.value && !draft.value.search) draft.value.download = false
}
function bindOnline(id: unknown) {
  if (!draft.value) return
  draft.value.suwayomi_id = Number(id) || 0
  draft.value.suwayomi_title = onlineOptions.value.find(row => row.value === id)?.title ?? ''
}

async function load(initial = false) {
  clearTimeout(timer)
  const current = ++sequence
  if (initial) busy.value = true
  try {
    const data = await api.get<Follow[]>('manga/follow/list', {
      params: { series_id: props.seriesId },
      feedback: 'silent',
    })
    if (sequence !== current) return
    rows.value = data
    error.value = ''
    if (initial && props.seriesId && data[0] && !data[0].removed) edit(data[0])
    if (data.some(row => row.task && row.task !== 'paused')) timer = setTimeout(() => load(), 2500)
  } catch (e) {
    if (sequence === current) error.value = e instanceof Error ? e.message : '读取追更状态失败'
  } finally {
    if (sequence === current) busy.value = false
  }
}

const confirmAction = ref<string | null>(null)
async function change(row: Follow, action: 'save' | 'check' | 'remove') {
  if (busy.value) return
  if (action === 'remove') {
    const key = `remove-${row.id}`
    if (confirmAction.value !== key) {
      confirmAction.value = key
      return
    }
    confirmAction.value = null
  }
  if (action === 'save' && draft.value?.download && (!row.rule.download || reset.value)) {
    const key = `download-${row.id}`
    if (confirmAction.value !== key) {
      confirmAction.value = key
      return
    }
    confirmAction.value = null
  }
  clearTimeout(timer)
  const current = ++sequence
  busy.value = true
  const url = `manga/follow/${row.id}`
  try {
    if (action === 'save') await api.put(url, draft.value, { params: { reset: reset.value }, feedback: 'all' })
    if (action === 'remove') await api.delete(url, { feedback: 'all' })
    if (action === 'check') await api.post(`${url}/check`, {}, { feedback: 'all' })
    if (current !== sequence) return
    editing.value = undefined
    draft.value = undefined
    await load(Boolean(props.seriesId))
  } catch (e) {
    if (current === sequence) error.value = e instanceof Error ? e.message : '操作失败'
  } finally {
    if (current === sequence) busy.value = false
  }
}

function stop() {
  sequence++
  clearTimeout(timer)
}
watch([open, () => props.seriesId], () => {
  stop()
  rows.value = []
  draft.value = undefined
  editing.value = undefined
  error.value = ''
  if (open.value) void load(true)
})
onBeforeUnmount(stop)
</script>

<template>
  <VBtn v-if="!hideTrigger" prepend-icon="mdi-bell-outline" color="primary" variant="tonal" @click="open = true">
    {{ seriesId ? '缺卷与追更' : '本地追更管理' }}
  </VBtn>
  <VDialog v-model="open" max-width="820" scrollable>
    <VCard :loading="busy">
      <VCardTitle class="d-flex align-center">
        {{ seriesId ? '缺卷与追更' : `本地追更管理 · ${rows.length}` }}
        <VSpacer />
        <VBtn variant="text" icon="mdi-refresh" aria-label="刷新追更状态" :disabled="busy" @click="load()" />
        <VBtn variant="text" icon="mdi-close" aria-label="关闭" @click="open = false" />
      </VCardTitle>
      <VCardText>
        <VAlert v-if="error" type="error" variant="tonal" class="mb-3">{{ error }}</VAlert>
        <div v-if="!busy && !error && !rows.length" class="text-center py-8">
          <span class="mp-empty-bubble">暂无本地追更。打开本地漫画详情，点击「缺卷与追更」即可添加。</span>
          <div class="mt-5"><VBtn variant="tonal" to="/manga" @click="open = false">去本地书架</VBtn></div>
        </div>
        <section v-for="row in rows" :key="row.id" class="follow-row mb-4 pa-4">
          <div class="follow-header d-flex align-center flex-wrap ga-2">
            <strong class="text-h6 text-wrap">{{ row.title }}</strong>
            <VChip v-if="row.removed" size="small" color="warning">系列已移除</VChip>
            <VChip v-else-if="row.saved && !row.rule.enabled" size="small">仅手动</VChip>
            <span v-else-if="!row.saved" class="text-caption text-medium-emphasis">未添加</span>
            <span v-else class="text-caption text-medium-emphasis">每 {{ row.rule.hours }} 小时</span>
            <VChip v-if="row.task" size="small" color="info">{{ taskNames[row.task] || row.task }}</VChip>
            <VChip v-if="row.rule.download" size="small" color="warning">自动下载</VChip>
            <span v-else-if="row.rule.search || row.rule.online" class="text-caption text-medium-emphasis">仅搜索</span>
            <VChip v-if="row.rule.online" size="small">Suwayomi</VChip>
          </div>
          <template v-if="!row.removed">
            <div class="my-3">
              {{ row.rule.kind === 'volume' ? '单行本' : '连载话' }} · 已收录 {{ row.owned }} /
              {{ row.maximum || '未知' }}
              <span v-if="row.rule.total">（手动指定总数 {{ row.rule.total }}）</span>
              <span v-else-if="row.published">（元数据源 {{ row.published }}）</span>
              <span v-else>（按本地最大编号）</span>
              <VProgressLinear
                :model-value="row.maximum ? (row.owned / row.maximum) * 100 : 0"
                class="my-2"
                color="primary"
                :aria-label="`${row.title} 收录进度`"
                height="6"
              />
              <div v-if="row.missing_count" class="font-weight-bold">
                <VIcon icon="mdi-alert-circle-outline" size="18" />
                缺 {{ row.missing_count }} {{ row.rule.kind === 'volume' ? '卷' : '话' }}：{{ row.missing.join('、')
                }}{{ row.missing_count > row.missing.length ? '…' : '' }}
              </div>
              <div v-else class="text-medium-emphasis">
                {{ row.maximum ? '已知范围内无缺号' : '尚未识别到整数编号，可手动指定总数' }}
              </div>
            </div>
            <div v-if="row.saved" class="text-caption text-medium-emphasis">
              上次检查 {{ date(row.last) }} · 下次计划 {{ date(row.next) }}
            </div>
            <VAlert
              v-if="row.error || row.warning"
              class="mt-2"
              variant="tonal"
              :type="row.error ? 'error' : 'warning'"
              >{{ row.error || row.warning }}</VAlert
            >
            <div v-if="Object.keys(row.pending).length" class="d-flex ga-2 flex-wrap mt-2 text-caption text-medium-emphasis">
              <span v-for="(status, n) in row.pending" :key="n">#{{ n }} {{ status }}</span>
            </div>
            <details v-if="row.hits.length" class="mt-3">
              <summary>上次匹配 {{ row.hits.length }} 项（最多显示 20 项） · 新提交 {{ row.added || 0 }} 项</summary>
              <div v-for="hit in row.hits" :key="hit.number" class="text-body-2 mt-2">
                #{{ hit.number }} · {{ hit.site }} · {{ hit.title }}
              </div>
            </details>
            <p v-else-if="(row.rule.search || row.rule.online) && row.last && !row.error" class="text-caption mt-2">
              上次未发现符合规则的新资源
            </p>
          </template>
          <div class="d-flex ga-2 flex-wrap mt-3">
            <VBtn
              v-if="row.saved && !row.removed"
              size="small"
              variant="tonal"
              color="primary"
              :disabled="busy || !!row.task"
              @click="change(row, 'check')"
              >按已保存规则检查</VBtn
            >
            <VBtn v-if="editing !== row.id && !row.removed" size="small" variant="text" @click="edit(row)">设置</VBtn>
            <VBtn
              v-if="!row.removed"
              size="small"
              variant="text"
              :to="{ path: '/resource', query: { keyword: row.rule.keyword || row.title } }"
              @click="open = false"
              >查找资源</VBtn
            >
            <VBtn
              v-if="row.saved"
              size="small"
              :variant="confirmAction === `remove-${row.id}` ? 'flat' : 'text'"
              color="error"
              :disabled="busy"
              @click="change(row, 'remove')"
              >{{ confirmAction === `remove-${row.id}` ? '确认取消追更？' : '取消追更' }}</VBtn
            >
            <VBtn v-if="confirmAction === `remove-${row.id}`" size="small" variant="text" @click="confirmAction = null"
              >保留</VBtn
            >
          </div>
          <div v-if="draft && selected?.id === row.id" class="mt-4">
            <VDivider class="mb-4" />
            <div class="settings-grid">
              <VSelect
                v-model="draft.kind"
                density="compact"
                label="追更单位"
                :items="[
                  { title: '单行本', value: 'volume' },
                  { title: '连载话', value: 'chapter' },
                ]"
                hide-details
                @update:model-value="draft && (draft.total = 0)"
              />
              <VTextField
                v-model.number="draft.total"
                density="compact"
                type="number"
                label="总数 · 0 自动"
                min="0"
                max="10000"
                hide-details
              />
              <VTextField
                v-model.number="draft.hours"
                density="compact"
                type="number"
                label="检查间隔（小时）"
                min="1"
                max="168"
                hide-details
              />
            </div>
            <div class="d-flex flex-wrap ga-4 my-3">
              <VSwitch v-model="draft.enabled" label="定时检查" color="primary" density="compact" hide-details />
              <VSwitch
                v-model="draft.search"
                label="站点搜索补缺与新刊"
                color="primary"
                density="compact"
                hide-details
                @update:model-value="
                  v => {
                    if (!v && draft && !draft.online) draft.download = false
                  }
                "
              />
              <VSwitch
                v-model="draft.online"
                label="Suwayomi 在线源补缺"
                color="primary"
                density="compact"
                hide-details
                @update:model-value="toggleOnline"
              />
              <VSwitch
                v-model="draft.download"
                :disabled="!draft.search && !draft.online"
                label="自动下载"
                color="warning"
                density="compact"
                hide-details
              />
            </div>
            <template v-if="draft.online">
              <VAutocomplete
                :model-value="draft.suwayomi_id || null"
                :items="onlineOptions"
                :loading="onlineLoading"
                label="绑定的在线漫画"
                no-data-text="Suwayomi 书架中没有匹配的漫画"
                density="compact"
                hide-details
                class="mb-3"
                @update:model-value="bindOnline"
              />
              <p v-if="onlineError" class="text-error text-caption" role="alert">{{ onlineError }}</p>
              <VTextField
                v-if="!draft.search"
                v-model="draft.include"
                label="章节名或翻译组必须包含（可选）"
                density="compact"
                maxlength="80"
                hide-details
                class="mb-3"
              />
            </template>
            <template v-if="draft.search">
              <VTextField
                v-model="draft.keyword"
                label="检索书名（留空使用系列名）"
                density="compact"
                maxlength="180"
                hide-details
                class="mb-3"
              />
              <VTextField
                v-model="draft.include"
                label="标题必须包含（可选，如汉化组）"
                density="compact"
                maxlength="80"
                hide-details
                class="mb-3"
              />
            </template>
            <p class="text-caption text-medium-emphasis">
              定时器每 5 分钟检查到期规则。总数为 0 时，联网检查会尝试读取已绑定的 元数据源
              出版数据。仅匹配明确标号的单卷或单话，跳过合集。
            </p>
            <VAlert v-if="draft.download" type="warning" variant="tonal" density="compact" class="my-3"
              ><template v-if="draft.search"
                >手动和定时检查均会提交下载，每轮最多 3 项。使用入库指定或默认 qBittorrent
                的默认目录和首个入库标签；自动入库需另行开启。</template
              ><template v-if="draft.online"
                >在线源每轮最多下载 10 个缺少的章节，完成后直接入库并提醒，进度见任务中心。</template
              ></VAlert
            >
            <VCheckbox
              v-if="Object.keys(row.pending).length"
              v-model="reset"
              density="compact"
              hide-details
              label="已核对下载器，清空本系列提交记录以允许重试"
            />
            <VBtn
              class="mt-3"
              color="primary"
              :loading="busy"
              :disabled="
                (draft.online && !draft.suwayomi_id) ||
                !Number.isInteger(draft.hours) ||
                draft.hours < 1 ||
                draft.hours > 168 ||
                !Number.isInteger(draft.total) ||
                draft.total < 0 ||
                draft.total > 10000
              "
              @click="change(row, 'save')"
              >{{ row.saved ? '保存设置' : '添加追更' }}</VBtn
            >
          </div>
        </section>
      </VCardText>
    </VCard>
  </VDialog>
</template>

<style scoped>
.follow-row {
  border: 1px solid var(--mp-ink);
  background: var(--mp-paper);
  overflow-wrap: anywhere;
}
.follow-header {
  margin: -16px -16px 0;
  padding: 10px 16px;
  border-bottom: var(--mp-frame-border);
  background: var(--mp-tone-soft), var(--mp-paper-alt);
}
.settings-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
  gap: 12px;
}
summary {
  cursor: pointer;
  color: var(--mp-ink);
  padding-block: 6px;
  border-block: var(--mp-thin-border);
  font-weight: 700;
}
summary:hover,
summary:focus-visible {
  background: var(--mp-tone-soft), var(--mp-hover-bg);
}
</style>
