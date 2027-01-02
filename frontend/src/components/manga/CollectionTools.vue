<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import api from '@/api'
import { MANGA_STATUS_LABELS } from '@/api/manga'

/** 不传范围时管理全库，显式空数组代表未选择任何作品。 */
const props = defineProps<{ seriesIds?: number[] }>()
const emit = defineEmits<{ changed: [] }>()
type Series = {
  id: number
  title: string
  cover: string | null
  custom: boolean
  locked: boolean
  tags: string[]
  status: string
}
type Book = { id: number; name: string; pages: number }
type Archive = { content: string; sha256: string }
type HistoryRow = { batch: string; created: number; count: number; action: string }
type Change = { id: number; title: string; locked: boolean; diff: Record<string, [unknown, unknown]> }
type Plan = { token: string; rows: Change[]; skipped: string[]; created: number }
type Repair = { id: number; status: 'normal' | 'protected' | 'updated' | 'failed'; error?: string }
const root = 'manga/collection'
const quiet = { feedback: 'silent' as const, timeout: 120000 }
const tab = ref<'cover' | 'edit' | 'restore' | 'undo'>('cover')
const tabs = [
  ['cover', '封面管理', 'mdi-image-outline'],
  ['edit', '批量编辑', 'mdi-tag-multiple-outline'],
  ['restore', '备份与恢复', 'mdi-database-export-outline'],
  ['undo', '撤销记录', 'mdi-history'],
]
const catalog = shallowRef<Series[]>([])
const scope = computed(() => (props.seriesIds === undefined ? {} : { series_ids: props.seriesIds }))
const scopeKey = computed(() => JSON.stringify(scope.value))
const search = ref('')
const filter = ref('all')
const selected = ref<number[]>([])
const currentId = ref<number>()
const loading = ref(false)
const working = ref(false)
const busy = computed(() => loading.value || working.value)
const error = ref('')
const notice = ref('')
const bookError = ref('')
const versions = shallowRef<HistoryRow[]>([])
const batch = ref('')
const coverVersion = ref('')
const books = shallowRef<Book[]>([])
const bookId = ref<number>()
const page = ref(1)
const image = ref('')
const upload = ref<HTMLInputElement>()
const invalidPage = ref(false)
const current = computed(() => catalog.value.find(s => s.id === currentId.value))
const book = computed(() => books.value.find(s => s.id === bookId.value))
const thumb = computed(
  () =>
    image.value || (bookId.value && page.value > 0 ? `/api/v1/manga/reader/${bookId.value}/pages/${page.value}` : ''),
)
const visible = computed(() => {
  const q = (search.value || '').trim().toLowerCase()
  return catalog.value.filter(
    s =>
      (!q || s.title.toLowerCase().includes(q)) &&
      (filter.value === 'all' ||
        (filter.value === 'missing' && !s.cover) ||
        (filter.value === 'custom' && s.custom) ||
        (filter.value === 'locked' && s.locked)),
  )
})
const ids = computed(() => new Set(selected.value))
const lookup = computed(() => new Map(catalog.value.map(row => [row.id, row.title])))
const status = ref<string | null>(null)
const lock = ref<'keep' | 'lock' | 'unlock'>('keep')
const allowLocked = ref(false)
const tagText = ref('')
const tagMode = ref('add')
const backup = shallowRef<Archive>()
const plan = shallowRef<Plan>()
const checked = ref<number[]>([])
const confirmed = ref(false)
const previewPage = ref(1)
const stopped = ref(false)
const repairs = ref<Repair[]>([])
const repairing = ref(false)
const repaired = computed(() => repairs.value.filter(r => r.status === 'updated').length)
const failures = computed(() => repairs.value.filter(r => r.status === 'failed'))
const date = (n: number) => new Date(n * 1000).toLocaleString()
const fieldNames: Record<string, string> = {
  title: '原名',
  title_zh: '中文名',
  title_ja: '日文名',
  title_en: '英文名',
  tags: '标签',
  status: '连载状态',
  metadata_locked: '锁定',
  authors: '作者',
  circles: '社团',
  aliases: '别名',
  publisher: '出版社',
  rating: '评分',
  summary: '简介',
  year: '年份',
  language: '语言',
  metadata_source: '来源',
  metadata_id: '来源 ID',
  cover_path: '封面',
  scrape_status: '刮削状态',
  scrape_error: '刮削错误',
  next_retry_at: '下次重试',
}
function showValue(value: unknown) {
  if (typeof value === 'boolean') return value ? '锁定' : '未锁定'
  if (Array.isArray(value)) return value.join('、') || '—'
  return MANGA_STATUS_LABELS[String(value)]?.label ?? String(value ?? '—')
}
function resetPlan() {
  plan.value = undefined
  confirmed.value = false
  checked.value = []
  previewPage.value = 1
}
function clearUpload() {
  image.value = ''
  if (upload.value) upload.value.value = ''
}
let revision = 0
let detailRequest = 0
watch(thumb, () => {
  invalidPage.value = false
})
watch([selected, tab, tagMode, tagText, status, lock, allowLocked, backup, batch], resetPlan, {
  deep: true,
  flush: 'sync',
})
watch(tab, () => {
  error.value = notice.value = ''
  allowLocked.value = false
  clearUpload()
})
watch(
  checked,
  () => {
    confirmed.value = false
  },
  { deep: true, flush: 'sync' },
)
async function loadBooks() {
  const seq = ++detailRequest
  const id = currentId.value
  bookId.value = undefined
  page.value = 1
  books.value = []
  coverVersion.value = bookError.value = ''
  clearUpload()
  if (!id || tab.value !== 'cover') return
  try {
    const data = await api.get<{ version: string; items: Book[] }>(`${root}/cover/${id}`, quiet)
    if (seq !== detailRequest) return
    coverVersion.value = data.version
    books.value = data.items
    bookId.value = data.items[0]?.id
  } catch {
    if (seq === detailRequest) bookError.value = '卷册读取失败，请刷新。'
  }
}
watch([currentId, tab], loadBooks, { flush: 'sync' })
async function load(reset = false) {
  const seq = ++revision
  resetPlan()
  error.value = ''
  loading.value = true
  if (reset) {
    stopped.value = true
    catalog.value = []
    currentId.value = undefined
    selected.value = []
    versions.value = []
    batch.value = notice.value = search.value = ''
    filter.value = 'all'
    repairs.value = []
    backup.value = undefined
  }
  try {
    const [data, history] = await Promise.all([
      api.post<Series[]>(`${root}/series`, scope.value, quiet),
      api.post<HistoryRow[]>(`${root}/history`, scope.value, quiet),
    ])
    if (seq !== revision) return
    catalog.value = data
    versions.value = history
    if (reset) selected.value = props.seriesIds !== undefined || data.length === 1 ? data.map(s => s.id) : []
    else selected.value = selected.value.filter(id => lookup.value.has(id))
    if (!current.value) currentId.value = data[0]?.id
    else void loadBooks()
  } catch (e) {
    if (seq === revision) error.value = e instanceof Error ? e.message : '收藏工具读取失败'
  } finally {
    if (seq === revision) loading.value = false
  }
}
watch(scopeKey, () => load(true), { immediate: true })
onBeforeUnmount(() => {
  stopped.value = true
  revision++
  detailRequest++
})
async function run(task: () => Promise<void>) {
  if (busy.value) return
  working.value = true
  error.value = notice.value = ''
  try {
    await task()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败，请刷新后重试'
  } finally {
    working.value = false
  }
}
function changed(message: string) {
  notice.value = message
  emit('changed')
  return load()
}
function readImage(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  clearUpload()
  if (file.size > 10 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    error.value = '请选择 10 MB 以内的 JPG、PNG 或 WebP 图片'
    return
  }
  const seq = detailRequest
  const reader = new FileReader()
  reader.onload = () => {
    if (seq === detailRequest) {
      image.value = String(reader.result)
      error.value = ''
    }
  }
  reader.onerror = () => {
    error.value = '读取图片失败'
  }
  reader.readAsDataURL(file)
}
const confirmCoverReset = ref(false)
const confirmRepair = ref(false)
async function setCover(automatic: boolean) {
  if (!current.value || !coverVersion.value) return
  if (automatic) {
    if (!confirmCoverReset.value) {
      confirmCoverReset.value = true
      return
    }
    confirmCoverReset.value = false
  }
  const input = automatic
    ? { automatic: true }
    : image.value
      ? { image: image.value.split(',')[1] }
      : { item_id: bookId.value, page: Number(page.value) }
  await api.post(`${root}/cover`, { series_id: current.value.id, version: coverVersion.value, ...input }, quiet)
  await changed(automatic ? '已恢复自动封面' : '已保存自定义封面，自动修复将保留此图。')
}
async function repair() {
  const list = [...selected.value]
  if (!list.length) return
  if (!confirmRepair.value) {
    confirmRepair.value = true
    return
  }
  confirmRepair.value = false
  stopped.value = false
  repairing.value = true
  repairs.value = []
  try {
    for (let i = 0; i < list.length && !stopped.value; i += 5) {
      const result = await api.post<Repair[]>(
        `${root}/repair`,
        { series_ids: list.slice(i, i + 5) },
        { ...quiet, timeout: 300000 },
      )
      repairs.value.push(...result)
    }
    notice.value = `已检查 ${repairs.value.length} 部，修复 ${repaired.value} 部，失败 ${failures.value.length} 部，其余正常或受保护。`
  } finally {
    repairing.value = false
    if (repaired.value) await changed(notice.value)
  }
}
async function exportBackup() {
  const result = await api.post<Archive>(`${root}/backup`, { series_ids: selected.value }, quiet)
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([JSON.stringify(result)], { type: 'application/json' }))
  link.download = `MangaPilot-${selected.value.length}-${Date.now()}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 5000)
  notice.value = '已生成带 SHA-256 校验的元数据备份。'
}
async function readBackup(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  backup.value = undefined
  if (!file) return
  await run(async () => {
    if (file.size > 100 * 1024 * 1024) throw new Error('备份超过 100 MB，请分批处理')
    const data = JSON.parse(await file.text())
    if (typeof data?.content !== 'string' || typeof data.sha256 !== 'string')
      throw new Error('请选择 MangaPilot 导出的 JSON 备份')
    backup.value = { content: data.content, sha256: data.sha256 }
  })
}
const request = computed(() => ({
  action: tab.value,
  series_ids: selected.value,
  allow_locked: allowLocked.value,
  ...(tab.value === 'edit'
    ? {
        tags: (tagText.value || '')
          .split(/[,，、\n]/)
          .map(v => v.trim())
          .filter(Boolean),
        tag_mode: tagMode.value,
        status: status.value,
        locked: lock.value === 'keep' ? null : lock.value === 'lock',
      }
    : {}),
  ...(tab.value === 'undo' ? { batch: batch.value } : {}),
  ...(tab.value === 'restore' ? { backup: backup.value } : {}),
}))
async function preview() {
  resetPlan()
  const seq = revision
  const result = await api.post<Plan>(`${root}/preview`, request.value, quiet)
  if (seq !== revision) return
  plan.value = result
  checked.value = result.rows.map(row => row.id)
}
async function apply() {
  if (!plan.value || !checked.value.length || !confirmed.value) return
  const result = await api.post<{ count: number }>(
    `${root}/apply`,
    { ...request.value, token: plan.value.token, selected: checked.value },
    quiet,
  )
  await changed(`已更新 ${result.count} 部，操作前快照可在撤销记录中查看。`)
}
</script>

<template>
  <VCard class="collection-tools" :loading="busy">
    <div class="toolbar">
      <h2>收藏工具</h2>
      <span class="text-caption text-medium-emphasis"
        >{{ props.seriesIds === undefined ? '全库' : '指定范围' }} · {{ catalog.length }} 部</span
      >
      <VSpacer />
      <VBtn icon="mdi-refresh" title="刷新" aria-label="刷新收藏工具" variant="text" :disabled="busy" @click="load()" />
    </div>
    <VTabs v-model="tab" color="primary" show-arrows>
      <VTab v-for="[key, label, icon] in tabs" :key="key" :value="key" :prepend-icon="icon" :disabled="busy">{{
        label
      }}</VTab>
    </VTabs>
    <VDivider />
    <VAlert v-if="error" class="ma-3" type="error" variant="tonal" role="alert">{{ error }}</VAlert>
    <p v-if="notice" class="ma-3 text-body-2">{{ notice }}</p>
    <div v-if="!catalog.length" class="pa-6 text-center">
      {{ loading ? '正在读取系列…' : '当前范围没有可管理的系列' }}
    </div>
    <div v-else class="columns">
      <aside>
        <div class="toolbar pa-0">
          <strong>系列 · 已选 {{ selected.length }}</strong
          ><VSpacer /><VBtn size="small" variant="text" :disabled="busy" @click="selected = []">清空</VBtn>
        </div>
        <VTextField
          v-model="search"
          placeholder="按书名过滤"
          prepend-inner-icon="mdi-magnify"
          clearable
          density="compact"
          hide-details
        />
        <VSelect
          v-model="filter"
          :items="[
            { title: '全部系列', value: 'all' },
            { title: '缺少封面', value: 'missing' },
            { title: '自定义封面', value: 'custom' },
            { title: '元数据已锁定', value: 'locked' },
          ]"
          hide-details
          density="compact"
        />
        <VBtn
          variant="tonal"
          size="small"
          :disabled="busy || !visible.length"
          @click="selected = visible.map(s => s.id)"
          >仅选筛选结果（{{ visible.length }}）</VBtn
        >
        <VVirtualScroll :items="visible" height="300" :item-height="48">
          <template #default="{ item }">
            <div class="series-line" :class="{ focus: tab === 'cover' && currentId === item.id }">
              <VCheckboxBtn
                v-model="selected"
                :aria-label="`批量选择 ${item.title}`"
                :value="item.id"
                :disabled="busy"
                color="primary"
              />
              <button
                type="button"
                :disabled="busy"
                :title="item.title"
                @click="
                  tab === 'cover'
                    ? (currentId = item.id)
                    : (selected = ids.has(item.id) ? selected.filter(n => n !== item.id) : [...selected, item.id])
                "
              >
                <span class="text-truncate d-block">{{ item.title }}</span>
                <small
                  >#{{ item.id }} · {{ MANGA_STATUS_LABELS[item.status]?.label || item.status }}
                  {{ item.custom ? '· 自定义' : '' }} {{ item.locked ? '· 已锁定' : '' }}</small
                >
              </button>
            </div>
          </template>
        </VVirtualScroll>
      </aside>
      <section v-if="tab === 'cover' && current">
        <h3>{{ current.title }} <span v-if="current.custom" class="text-caption text-medium-emphasis">· 自定义保护</span></h3>
        <small>点击左侧书名切换当前系列。勾选框仅用于批量操作。</small>
        <VAlert v-if="bookError" type="warning" variant="tonal">{{ bookError }}</VAlert>
        <div class="covers">
          <figure>
            <img
              v-if="current.cover"
              :src="`/api/v1/manga/covers/${encodeURIComponent(current.cover)}`"
              alt="现有封面"
            /><span v-else>暂无封面</span>
            <figcaption>当前封面</figcaption>
          </figure>
          <figure>
            <img v-if="thumb && !invalidPage" :src="thumb" alt="新封面预览" @error="invalidPage = true" /><span
              v-else
              >{{ invalidPage ? '该页不可读' : '请选择图片' }}</span
            >
            <figcaption>{{ image ? '上传图片' : '卷册页面' }}</figcaption>
          </figure>
        </div>
        <div class="fields">
          <VSelect
            v-model="bookId"
            :items="books"
            item-value="id"
            item-title="name"
            label="卷册"
            density="compact"
            hide-details
            :disabled="!!image || busy"
            @update:model-value="page = 1"
          />
          <VTextField
            v-model.number="page"
            :label="`页码${book?.pages ? ' / ' + book.pages : ''}`"
            type="number"
            min="1"
            density="compact"
            hide-details
            :disabled="!!image || busy"
          />
        </div>
        <div class="actions">
          <input ref="upload" type="file" hidden accept="image/png,image/jpeg,image/webp" @change="readImage" />
          <VBtn variant="tonal" :disabled="busy" @click="image ? clearUpload() : upload?.click()">{{
            image ? '返回页面提取' : '上传图片'
          }}</VBtn>
          <VBtn
            color="primary"
            :disabled="busy || !coverVersion || !thumb || invalidPage"
            @click="run(() => setCover(false))"
            >设为自定义封面</VBtn
          >
          <VBtn
            :variant="confirmCoverReset ? 'flat' : 'text'"
            :color="confirmCoverReset ? 'warning' : undefined"
            :disabled="busy || !coverVersion || !books.length"
            @click="run(() => setCover(true))"
            >{{ confirmCoverReset ? '确认恢复自动封面？' : '恢复自动封面' }}</VBtn
          >
          <VBtn v-if="confirmCoverReset" variant="text" @click="confirmCoverReset = false">取消</VBtn>
        </div>
        <VDivider />
        <div class="actions">
          <VBtn
            v-if="!repairing"
            variant="tonal"
            color="primary"
            :disabled="busy || !selected.length"
            @click="run(repair)"
            >批量修复已选 {{ selected.length }} 部</VBtn
          >
          <VBtn v-else variant="text" @click="stopped = true"
            >本批后停止 · {{ repairs.length }} / {{ selected.length }}</VBtn
          >
          <small>仅补缺或损坏，跳过自定义和已锁定系列。</small>
        </div>
        <div v-if="failures.length" class="failures">
          <div v-for="r in failures" :key="r.id">{{ lookup.get(r.id) }}：{{ r.error }}</div>
        </div>
      </section>
      <section v-else>
        <template v-if="tab === 'edit'">
          <h3>编辑所选系列</h3>
          <div class="fields">
            <VSelect
              v-model="tagMode"
              label="标签操作"
              :items="[
                { title: '追加', value: 'add' },
                { title: '移除指定', value: 'remove' },
                { title: '全部替换', value: 'replace' },
              ]"
              density="compact"
              hide-details
              :disabled="busy"
            />
            <VTextField v-model="tagText" label="标签，用逗号分隔" hide-details density="compact" :disabled="busy" />
            <VSelect
              v-model="status"
              clearable
              label="连载状态（留空不变）"
              :items="Object.entries(MANGA_STATUS_LABELS).map(([value, item]) => ({ value, title: item.label }))"
              hide-details
              density="compact"
              :disabled="busy"
            />
            <VSelect
              v-model="lock"
              label="元数据锁定"
              :items="[
                { title: '保持原样', value: 'keep' },
                { title: '锁定', value: 'lock' },
                { title: '解除锁定', value: 'unlock' },
              ]"
              hide-details
              density="compact"
              :disabled="busy"
            />
          </div>
          <VAlert v-if="tagMode === 'replace' && !tagText?.trim()" type="warning" variant="tonal"
            >空白替换会清除全部标签。</VAlert
          >
          <small>仅更新系列索引，不改写压缩包；如需保留手动标签，请同时锁定。</small>
        </template>
        <template v-if="tab === 'restore'">
          <h3>元数据备份与恢复</h3>
          <small
            >备份书名、别名、作者、社团、标签、状态、出版信息、简介、评分、来源绑定和锁定状态。不含漫画文件、封面图片或阅读记录。</small
          >
          <div>
            <VBtn
              variant="tonal"
              color="primary"
              prepend-icon="mdi-download-outline"
              :disabled="busy || !selected.length"
              @click="run(exportBackup)"
              >导出所选 {{ selected.length }} 部</VBtn
            >
          </div>
          <VDivider />
          <label
            >选择备份 JSON<input
              type="file"
              accept=".json,application/json"
              class="d-block mt-2"
              :disabled="busy"
              @change="readBackup"
          /></label>
          <small
            >只恢复勾选范围内已存在的系列。优先核对 ID 与建档时间，再匹配唯一来源编号；提交前校验备份摘要和字段。</small
          >
        </template>
        <template v-if="tab === 'undo'">
          <h3>选择操作前快照</h3>
          <VSelect
            v-model="batch"
            label="最近 40 批"
            :items="versions.map(v => ({ value: v.batch, title: `${date(v.created)} · ${v.action} · ${v.count} 部` }))"
            :disabled="busy"
            hide-details
          />
          <small>仅可撤销勾选系列中操作后未再改动的记录。封面修复按每批 5 部分别撤销。</small>
        </template>
        <VCheckbox
          v-if="tab !== 'undo'"
          v-model="allowLocked"
          density="compact"
          label="允许更新已锁定系列的内容"
          hide-details
          :disabled="busy"
        />
        <div>
          <VBtn
            variant="tonal"
            color="primary"
            :disabled="busy || !selected.length || (tab === 'restore' && !backup) || (tab === 'undo' && !batch)"
            @click="run(preview)"
            >校验并预览</VBtn
          >
        </div>
        <template v-if="plan">
          <VDivider />
          <div v-if="plan.created" class="text-success">备份校验通过 · {{ date(plan.created) }}</div>
          <details v-if="plan.skipped.length">
            <summary>已跳过 {{ plan.skipped.length }} 部（锁定、范围外、未匹配或后续已修改）</summary>
            <small>{{ plan.skipped.slice(0, 100).join('、') }}</small>
          </details>
          <div class="actions">
            <strong>{{ plan.rows.length }} 部有变更</strong
            ><VBtn
              v-if="plan.rows.length"
              variant="text"
              size="small"
              :disabled="busy"
              @click="checked = checked.length ? [] : plan.rows.map(r => r.id)"
              >{{ checked.length ? '取消全选' : '全部选中' }}</VBtn
            >
          </div>
          <div v-for="row in plan.rows.slice((previewPage - 1) * 10, previewPage * 10)" :key="row.id" class="diff">
            <VCheckbox
              v-model="checked"
              :value="row.id"
              :label="row.title + (row.locked ? ' · 已锁定' : '')"
              :disabled="busy"
              density="compact"
              hide-details
            />
            <div v-for="(pair, key) in row.diff" :key="key" class="delta">
              <small>{{ fieldNames[key] || key }}</small
              ><span>{{ showValue(pair[0]) }}</span
              ><span>→</span><b>{{ showValue(pair[1]) }}</b>
            </div>
          </div>
          <VPagination
            v-if="plan.rows.length > 10"
            v-model="previewPage"
            :length="Math.ceil(plan.rows.length / 10)"
            :total-visible="5"
          />
          <template v-if="plan.rows.length">
            <VCheckbox
              v-model="confirmed"
              label="我已核对选中系列的变更，执行前保存快照"
              hide-details
              :disabled="busy || !checked.length"
            />
            <div>
              <VBtn color="primary" :disabled="busy || !confirmed || !checked.length" @click="run(apply)"
                >确认应用 {{ checked.length }} 部</VBtn
              >
            </div>
          </template>
        </template>
      </section>
    </div>
  </VCard>
</template>

<style scoped>
.collection-tools {
  container-type: inline-size;
  min-width: 0;
}
h2 {
  font-size: var(--mp-text-heading);
}
h3 {
  font-size: var(--mp-text-title);
}
.toolbar,
.actions,
.series-line {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.toolbar {
  padding: 10px 18px;
}
.columns {
  display: grid;
  grid-template-columns: minmax(220px, 28%) minmax(0, 1fr);
}
aside,
section {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px;
  min-width: 0;
  overflow-wrap: anywhere;
}
aside {
  background: rgba(var(--v-theme-on-surface), 0.035);
  gap: 9px;
}
.series-line {
  height: 48px;
  border-radius: 8px;
  flex-wrap: nowrap;
  gap: 2px;
}
.series-line button {
  flex: 1;
  min-width: 0;
  text-align: start;
  padding-inline-end: 4px;
  font-size: var(--mp-text-body);
}
.series-line:hover,
.focus {
  background: rgba(var(--v-theme-primary), 0.12);
}
small {
  color: rgba(var(--v-theme-on-surface), 0.72);
  font-size: var(--mp-text-subbody);
}
.fields,
.covers {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.covers {
  max-width: 440px;
}
figure {
  margin: 0;
  background: rgba(var(--v-theme-on-surface), 0.04);
  border-radius: 10px;
  overflow: hidden;
  text-align: center;
}
figure img,
figure span {
  width: 100%;
  height: clamp(130px, 32cqi, 240px);
  object-fit: contain;
  display: grid;
  place-items: center;
}
figcaption {
  font-size: var(--mp-text-subbody);
  padding: 6px;
}
.diff {
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  padding-block: 6px;
}
.delta {
  display: grid;
  grid-template-columns: 75px 1fr 12px 1fr;
  gap: 8px;
  padding-block: 5px;
  font-size: var(--mp-text-body);
}
.delta b {
  color: rgb(var(--v-theme-primary));
}
.failures {
  max-height: 140px;
  overflow: auto;
  font-size: var(--mp-text-body);
}
input {
  max-width: 100%;
}
@container (max-width:700px) {
  .columns {
    grid-template-columns: 100%;
  }
  aside :deep(.v-virtual-scroll) {
    max-height: 144px;
  }
  aside,
  section {
    padding: 12px;
  }
}
@container (max-width:420px) {
  .fields {
    grid-template-columns: 100%;
  }
  .delta {
    grid-template-columns: 1fr 12px 1fr;
  }
  .delta small {
    grid-column: 1/-1;
  }
}
</style>
