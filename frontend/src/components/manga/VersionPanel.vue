<script setup lang="ts">
import api from '@/api'
import { mangaApi, type MangaSeries } from '@/api/manga'
import ClassificationRules from './ClassificationRules.vue'

/** 每个版本绑定一个现有系列，不复制实体文件。 */
interface Member {
  series_id: number
  created: number
  label: string
  language: string
  kind: string
  total: number
  title: string
  owned?: number
  end?: number
  missing?: number[]
  missing_count?: number
  completeness?: number | null
  first?: number | null
}
interface Group {
  id: string
  name: string
  revision: number
  default_id: number
  members: Member[]
}
type Brief = Pick<MangaSeries, 'id' | 'title' | 'language'> & { created: number }
interface Overview {
  groups: Group[]
  current?: Brief
  rules: import('./versionRules').Rule[]
}
const props = defineProps<{ seriesId?: number }>()
const emit = defineEmits<{ changed: []; read: [id: number] }>()
const root = 'manga/versions'
const quiet = { feedback: 'silent' as const, timeout: 90000 }
const tab = ref('groups')
const data = ref<Overview>({ groups: [], rules: [] })
const draft = ref<Group>()
const query = ref('')
const hits = ref<MangaSeries[]>([])
const error = ref('')
const busy = ref(false)
const loaded = ref(false)
const searchDone = ref(false)
const active = ref<Member>()
const items = ref<{ id: number; title: string }[]>([])
const choice = ref<number>()
const filter = ref('')
const groups = computed(() =>
  data.value.groups.filter(g =>
    [g.name, ...g.members.map(m => `${m.title} ${m.language} ${m.label}`)].some(text =>
      text.toLowerCase().includes(filter.value.toLowerCase()),
    ),
  ),
)
const valid = computed(
  () =>
    draft.value &&
    draft.value.name.trim() &&
    draft.value.members.length >= 2 &&
    draft.value.members.every(
      m => m.language?.trim() && m.label?.trim() && Number.isInteger(+m.total) && +m.total >= 0 && +m.total <= 100000,
    ),
)
let epoch = 0
async function work(fn: () => Promise<void>) {
  const seq = ++epoch
  busy.value = true
  error.value = ''
  try {
    await fn()
  } catch (e) {
    if (seq === epoch) error.value = e instanceof Error ? e.message : '请求失败，请重试'
  } finally {
    if (seq === epoch) busy.value = false
  }
}
async function reload(changed = false) {
  const seq = epoch
  const res = await api.get<Overview>(`${root}/list`, { ...quiet, params: { series_id: props.seriesId } })
  if (seq !== epoch) return
  data.value = res
  loaded.value = true
  if (changed) emit('changed')
}
watch(
  () => props.seriesId,
  () => {
    active.value = draft.value = undefined
    loaded.value = false
    data.value = { groups: [], rules: [] }
    void work(() => reload())
  },
  { immediate: true },
)
function add(s: Brief) {
  const g = draft.value
  if (!g || g.members.some(m => m.series_id === s.id)) return
  g.members.push({
    series_id: s.id,
    created: s.created,
    title: s.title,
    label: '单行本',
    language: s.language || '未标注',
    kind: 'volume',
    total: 0,
  })
  if (!g.name) g.name = s.title
  if (!g.default_id) g.default_id = s.id
}
function edit(g?: Group) {
  error.value = ''
  active.value = undefined
  hits.value = []
  searchDone.value = false
  query.value = ''
  draft.value = g ? JSON.parse(JSON.stringify(g)) : { id: '', name: '', revision: 0, default_id: 0, members: [] }
  if (!g && data.value.current) add(data.value.current)
}
function detach(g: Group, id: number) {
  g.members = g.members.filter(m => m.series_id !== id)
  if (g.default_id === id) g.default_id = g.members[0]?.series_id || 0
}
function resetSearch() {
  hits.value = []
  searchDone.value = false
}
function search() {
  if (busy.value || !query.value?.trim()) return
  const term = query.value.trim()
  void work(async () => {
    const res = await mangaApi.listSeries({ q: term, count: 40, collapse_versions: false })
    if (query.value?.trim() === term) {
      hits.value = res.items
      searchDone.value = true
    }
  })
}
function save(g: Group) {
  void work(async () => {
    await api.post(`${root}/groups`, { ...g, members: g.members.map(m => ({ ...m, total: Number(m.total) })) }, quiet)
    draft.value = undefined
    await reload(true)
  })
}
const confirmDissolveId = ref<string | null>(null)
function dissolve(g: Group) {
  if (confirmDissolveId.value !== g.id) {
    confirmDissolveId.value = g.id
    return
  }
  confirmDissolveId.value = null
  void work(async () => {
    await api.delete(`${root}/groups/${g.id}`, { ...quiet, params: { revision: g.revision } })
    active.value = undefined
    await reload(true)
  })
}
function select(m: Member) {
  void work(async () => {
    const seq = epoch
    const list = await api.get<typeof items.value>(`${root}/items/${m.series_id}`, quiet)
    if (seq !== epoch) return
    items.value = list
    choice.value = list.find(row => row.id === m.first)?.id ?? list[0]?.id
    active.value = m
  })
}
</script>

<template>
  <section class="version-panel">
    <div class="line">
      <VTabs v-model="tab" color="primary" density="comfortable"
        ><VTab value="groups">版本分组 · {{ data.groups.length }}</VTab
        ><VTab value="rules">自动分类 · {{ data.rules.length }}</VTab></VTabs
      >
      <VSpacer />
      <VBtn
        icon="mdi-refresh"
        aria-label="刷新"
        variant="text"
        size="small"
        :loading="busy"
        @click="work(() => reload())"
      />
      <VBtn
        v-if="loaded && tab === 'groups' && !draft && (!seriesId || !data.groups.length)"
        color="primary"
        prepend-icon="mdi-plus"
        @click="edit()"
        >新建版本组</VBtn
      >
    </div>
    <VAlert v-if="error" type="error" variant="tonal" class="my-3">{{ error }}</VAlert>
    <VProgressLinear v-if="busy" indeterminate />
    <ClassificationRules v-if="tab === 'rules'" :rules="data.rules" @changed="work(() => reload(true))" />
    <template v-else-if="loaded">
      <p class="hint">把不同语言、出版社或汉化组的系列放在一起。仅关联索引，不移动文件；同一系列只能加入一组。</p>
      <VCard v-if="draft" variant="outlined" class="pa-4">
        <VTextField v-model="draft.name" label="分组名称" maxlength="80" density="compact" hide-details />
        <div class="line my-3">
          <VTextField
            v-model="query"
            density="compact"
            label="搜索要加入的系列（前 40 条）"
            hide-details
            @keyup.enter="search"
            @update:model-value="resetSearch"
          /><VBtn variant="tonal" :disabled="busy || !query?.trim()" @click="search">搜索</VBtn>
        </div>
        <div v-if="searchDone" class="results">
          <p v-if="!hits.length">没有匹配的系列</p>
          <VChip
            v-for="s in hits"
            :key="s.id"
            :disabled="draft.members.some(m => m.series_id === s.id)"
            class="mr-2 mb-2"
            prepend-icon="mdi-plus"
            @click="add({ id: s.id, title: s.title_zh || s.title, created: s.created_at, language: s.language })"
            >{{ s.title_zh || s.title }} · #{{ s.id }}</VChip
          >
        </div>
        <div v-for="m in draft.members" :key="m.series_id" class="section">
          <div class="line mb-3">
            <strong>{{ m.title }} · #{{ m.series_id }}</strong
            ><VSpacer /><VBtn
              size="small"
              :variant="draft.default_id === m.series_id ? 'flat' : 'text'"
              color="primary"
              @click="draft.default_id = m.series_id"
              >{{ draft.default_id === m.series_id ? '默认阅读' : '设为默认' }}</VBtn
            ><VBtn
              size="small"
              icon="mdi-close"
              aria-label="移出分组"
              variant="text"
              @click="detach(draft, m.series_id)"
            />
          </div>
          <div class="entry">
            <VTextField
              v-model="m.language"
              label="语言，如简中、ja"
              maxlength="32"
              density="compact"
              hide-details
            /><VTextField
              v-model="m.label"
              label="版本 / 汉化组"
              maxlength="80"
              density="compact"
              hide-details
            /><VSelect
              v-model="m.kind"
              :items="[
                { title: '卷', value: 'volume' },
                { title: '话', value: 'chapter' },
              ]"
              label="单位"
              density="compact"
              hide-details
            /><VTextField
              v-model.number="m.total"
              label="总数，0 为未知"
              type="number"
              min="0"
              max="100000"
              density="compact"
              hide-details
            />
          </div>
        </div>
        <div class="line mt-4">
          <small>至少关联两部系列</small><VSpacer /><VBtn variant="text" @click="draft = undefined">取消</VBtn
          ><VBtn color="primary" :disabled="busy || !valid" @click="save(draft)">保存分组</VBtn>
        </div>
      </VCard>
      <template v-else>
        <VTextField
          v-if="!seriesId && data.groups.length"
          v-model="filter"
          label="查找分组、语言或版本"
          density="compact"
          hide-details
        />
        <p v-if="!groups.length" class="text-body-2 text-medium-emphasis mt-3">{{
          data.groups.length ? '没有匹配的分组' : '尚未分组。新建版本组，选择各版的语言、统计单位和默认版本。'
        }}</p>
        <VCard v-for="g in groups" :key="g.id" variant="outlined" class="pa-4 my-3">
          <div class="line">
            <h3>{{ g.name }}</h3>
            <VSpacer /><VBtn variant="text" size="small" @click="edit(g)">编辑</VBtn
            ><VBtn
              :variant="confirmDissolveId === g.id ? 'flat' : 'text'"
              size="small"
              color="error"
              :disabled="busy"
              @click="dissolve(g)"
              >{{ confirmDissolveId === g.id ? '确认解散？' : '解散' }}</VBtn
            >
            <VBtn v-if="confirmDissolveId === g.id" variant="text" size="small" @click="confirmDissolveId = null"
              >取消</VBtn
            >
            <VBtn
              v-if="g.default_id"
              color="primary"
              :disabled="busy"
              @click="select(g.members.find(m => m.series_id === g.default_id)!)"
              >读默认版</VBtn
            >
          </div>
          <p v-if="g.members.length < 2" class="hint">部分系列已删除，请补充版本或解散分组。</p>
          <div v-for="m in g.members" :key="m.series_id" class="section">
            <div class="line">
              <span class="text-caption text-medium-emphasis">{{ m.language }}</span
              ><strong>{{ m.label }}</strong
              ><span>{{ m.title }}</span
              ><small>#{{ m.series_id }}</small
              ><VSpacer />
              <span v-if="g.default_id === m.series_id" class="text-caption font-weight-bold">默认阅读</span>
              <VBtn
                v-else
                variant="text"
                size="small"
                :disabled="busy || g.members.length < 2"
                @click="save({ ...g, default_id: m.series_id })"
                >设为默认</VBtn
              >
              <VBtn color="primary" variant="tonal" size="small" :disabled="busy" @click="select(m)">切换阅读</VBtn>
            </div>
            <div class="line my-2">
              <span>{{ m.owned }} / {{ m.total ? m.end : '?' }} {{ m.kind === 'volume' ? '卷' : '话' }}</span
              ><VProgressLinear
                v-if="m.completeness != null"
                style="flex: 1; min-width: 70px"
                height="6"
                rounded
                color="primary"
                :model-value="m.completeness"
              /><b>{{ m.completeness == null ? '总数未知' : `${m.completeness.toFixed(1)}%` }}</b>
            </div>
            <small v-if="m.missing_count"
              >缺 {{ m.missing_count }} 项：{{ m.missing?.join('、') }}{{ m.missing_count > 30 ? '…' : '' }}</small
            >
            <small v-else-if="!m.total">只检测已收录的正整数编号，不推测末卷。</small>
            <div v-if="active?.series_id === m.series_id" class="line mt-3">
              <template v-if="items.length"
                ><VAutocomplete
                  v-model="choice"
                  density="compact"
                  hide-details
                  :items="items"
                  item-value="id"
                  label="选择卷 / 话，自动恢复该卷阅读进度"
                /><VBtn color="primary" :disabled="!choice" @click="choice && emit('read', choice)"
                  >开始阅读</VBtn
                ></template
              >
              <span v-else>该版本暂无可阅读的条目。</span>
            </div>
          </div>
        </VCard>
      </template>
    </template>
  </section>
</template>

<style scoped>
.line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.entry {
  display: grid;
  gap: 10px;
  grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr));
}
.hint,
small {
  color: rgba(var(--v-theme-on-surface), 0.72);
  font-size: var(--mp-text-subbody);
}
.hint {
  margin: 16px 0;
}
.section {
  padding-top: 14px;
  margin-top: 14px;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.14);
}
.version-panel {
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.results {
  max-height: 170px;
  overflow: auto;
}
</style>
