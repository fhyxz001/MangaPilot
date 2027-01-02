<script setup lang="ts">
/** 仅持久化筛选条件，不缓存系列 ID；每次打开书架都按全库当前状态重新查询。 */
type Filters = Record<string, string | number | boolean>
type Shelf = { name: string; filters: Filters }
const props = defineProps<{ filters: Filters; compact?: boolean }>()
const emit = defineEmits<{ apply: [filters: Filters] }>()
const storageKey = 'mangapilot.smart-shelves.v1'
const presets: Shelf[] = [
  { name: '近 7 天入库', filters: { added_days: 7 } },
  { name: '高分完结', filters: { status: 'completed', min_rating: 8, sort: 'rating' } },
  { name: '未匹配', filters: { metadata: 'unmatched' } },
  { name: '缺封面', filters: { no_cover: true } },
  { name: '重复或损坏文件', filters: { only_issues: true } },
  { name: '超过 1 GB', filters: { min_mb: 1024, sort: 'size' } },
]
const textFields = [
  ['author', '作者或社团'],
  ['tag', '标签'],
  ['publisher', '出版社'],
  ['translator', '汉化组'],
  ['language', '语言代码，如 ja、zh'],
]
const numberFields = [
  ['year_from', '出版年份从'],
  ['year_to', '出版年份至'],
  ['min_rating', '最低评分'],
  ['max_rating', '最高评分'],
  ['min_mb', '最小容量 (MB)'],
  ['max_mb', '最大容量 (MB)'],
  ['added_days', '最近入库天数'],
]
const metadata = [
  ['matched', '已匹配'],
  ['unmatched', '未匹配'],
  ['locked', '已锁定'],
  ['error', '刮削失败'],
  ['bangumi', 'Bangumi'],
  ['anilist', 'AniList'],
  ['mangadex', 'MangaDex'],
  ['mangaupdates', 'MangaUpdates'],
  ['kitsu', 'Kitsu'],
  ['comicinfo', 'ComicInfo'],
  ['manual', '人工编辑'],
].map(([value, title]) => ({ title, value }))
const saved = ref<Shelf[]>([])
const warning = ref('')
const expanded = ref(false)
const name = ref('')
const draft = ref<Filters>({})
const aiOpen = ref(false)
const aiPrompt = ref('')
const aiBusy = ref(false)
const aiError = ref('')
const allowed = new Set([
  'q',
  'status',
  'storage',
  'sort',
  'no_cover',
  'collapse_versions',
  'only_issues',
  'metadata',
  'file_format',
  ...[...textFields, ...numberFields].map(([key]) => key),
])
function normalize(filters: Filters): Filters {
  return Object.fromEntries(
    Object.entries(filters)
      .filter(
        ([key, value]) =>
          allowed.has(key) &&
          ((typeof value === 'string' &&
            value.trim() &&
            !(key === 'status' && value === 'all') &&
            !(key === 'sort' && value === 'updated_at')) ||
            (typeof value === 'number' && Number.isFinite(value)) ||
            value === true),
      )
      .sort(([a], [b]) => a.localeCompare(b)),
  )
}
function clean(data: unknown): Shelf[] {
  if (!Array.isArray(data)) return []
  return data
    .filter(s => typeof s?.name === 'string' && s.filters)
    .map(s => ({ name: s.name, filters: normalize(s.filters) }))
}
try {
  saved.value = clean(JSON.parse(localStorage.getItem(storageKey) || '[]'))
} catch {
  warning.value = '无法读取此浏览器的智能书架，仍可使用筛选。'
}
const root = 'manga/smart-shelves'
/** 本机副本用于首屏和断网，共享内容以服务端为准。 */
function cache(next: Shelf[]) {
  saved.value = next
  try {
    localStorage.setItem(storageKey, JSON.stringify(next))
  } catch {
    // 已保存到服务端，本机缓存失败不影响使用。
  }
}
async function upload(next: Shelf[]) {
  const api = (await import('@/api')).default
  await api.put(root, { shelves: next }, { feedback: 'silent' })
}
/** 每台设备首次同步时合并本机独有的书架，之后只采用服务端列表，删除才能在各设备生效。 */
async function pull() {
  const mergedKey = `${storageKey}.synced`
  try {
    const api = (await import('@/api')).default
    const remote = await api.get<{ saved: boolean; shelves: Shelf[] }>(root, { feedback: 'silent' })
    const shelves = clean(remote?.shelves)
    const names = new Set(shelves.map(s => s.name))
    const extra = localStorage.getItem(mergedKey) ? [] : saved.value.filter(s => !names.has(s.name))
    const next = [...shelves, ...extra]
    if (extra.length) await upload(next)
    cache(next)
    localStorage.setItem(mergedKey, '1')
  } catch {
    // 服务端暂不可用时继续使用本机副本。
  }
}
onMounted(pull)
/** 保存失败时保留原列表，避免各设备内容不一致。 */
async function persist(next: Shelf[]) {
  try {
    await upload(next)
    cache(next)
    warning.value = ''
    return true
  } catch {
    warning.value = '智能书架保存失败，请检查连接后重试。'
    return false
  }
}
const current = computed(() => normalize(props.filters))
const match = computed(() =>
  [...saved.value, ...presets].find(s => JSON.stringify(normalize(s.filters)) === JSON.stringify(current.value)),
)
const count = computed(
  () => Object.keys(current.value).filter(key => !['q', 'status', 'storage', 'sort'].includes(key)).length,
)
function toggle() {
  draft.value = { ...current.value }
  name.value = ''
  aiOpen.value = false
  expanded.value = !expanded.value
}
function toggleAi() {
  expanded.value = false
  aiOpen.value = !aiOpen.value
}
function apply(filters: Filters) {
  emit('apply', normalize(filters))
  expanded.value = false
  aiOpen.value = false
}
async function runAiSearch() {
  const prompt = aiPrompt.value.trim()
  if (!prompt || aiBusy.value) return
  aiBusy.value = true
  aiError.value = ''
  try {
    const api = (await import('@/api')).default
    const filters = await api.post<Filters>('manga/health/ai/filter', { prompt }, { feedback: 'silent', timeout: 40000 })
    const cleaned = normalize(filters || {})
    if (!Object.keys(cleaned).length) {
      aiError.value = '没有识别出有效筛选条件，请换个说法重试。'
      return
    }
    emit('apply', cleaned)
    aiOpen.value = false
  } catch (err) {
    aiError.value = err instanceof Error ? err.message : 'AI 搜书失败，请检查「设置 → AI 配置」'
  } finally {
    aiBusy.value = false
  }
}
const error = computed(() => {
  const f = normalize(draft.value)
  for (const [key, label] of numberFields) {
    if (f[key] == null) continue
    const n = Number(f[key])
    if (
      !Number.isFinite(n) ||
      n < 0 ||
      ((key === 'min_rating' || key === 'max_rating') && n > 10) ||
      ((key.startsWith('year') || key === 'added_days') && (!Number.isInteger(n) || n < 1))
    )
      return `请检查${label}`
  }
  if (f.min_rating != null && f.max_rating != null && Number(f.min_rating) > Number(f.max_rating))
    return '最低评分大于最高评分'
  if (Number(f.year_from) > Number(f.year_to)) return '起始年份大于截止年份'
  if (Number(f.min_mb) > Number(f.max_mb)) return '最小容量大于最大容量'
  return ''
})
async function submit(save: boolean) {
  if (error.value) return
  const filters = normalize({
    ...draft.value,
    q: props.filters.q,
    status: props.filters.status,
    storage: props.filters.storage,
    sort: props.filters.sort,
  })
  if (save) {
    const label = name.value.trim()
    if (!label || !(await persist([...saved.value.filter(s => s.name !== label), { name: label, filters }]))) return
  }
  apply(filters)
}
</script>

<template>
  <div :class="{ 'smart-shelves--compact': compact }">
    <div v-if="compact" class="d-flex align-center gap-2 flex-nowrap" style="flex: 0 0 auto">
      <VMenu>
        <template #activator="{ props: menuProps }">
          <VBtn
            v-bind="menuProps"
            variant="tonal"
            prepend-icon="mdi-bookshelf"
            append-icon="mdi-menu-down"
          >
            {{ match ? match.name : '预设书架' }}
          </VBtn>
        </template>
        <VList density="compact" min-width="180">
          <VListItem
            title="全部漫画"
            :active="!Object.keys(current).length"
            @click="apply({})"
          />
          <template v-if="saved.length">
            <VDivider class="my-1" />
            <VListItem
              v-for="s in saved"
              :key="`custom-${s.name}`"
              :title="s.name"
              :active="match?.name === s.name"
              prepend-icon="mdi-bookshelf"
              @click="apply(s.filters)"
            >
              <template #append>
                <VBtn
                  icon="mdi-close"
                  size="x-small"
                  variant="text"
                  aria-label="删除书架"
                  @click.stop="persist(saved.filter(item => item !== s))"
                />
              </template>
            </VListItem>
          </template>
          <VDivider class="my-1" />
          <VListItem
            v-for="s in presets"
            :key="s.name"
            :title="s.name"
            :active="match?.name === s.name"
            @click="apply(s.filters)"
          />
        </VList>
      </VMenu>
      <VBtn
        color="primary"
        :variant="expanded || count ? 'flat' : 'tonal'"
        prepend-icon="mdi-tune-variant"
        :aria-expanded="expanded"
        @click="toggle"
        >筛选{{ count ? ` · ${count}` : '' }}</VBtn
      >
      <VBtn
        :variant="aiOpen ? 'flat' : 'tonal'"
        color="primary"
        prepend-icon="mdi-creation"
        @click="toggleAi"
        >AI 搜书</VBtn
      >
    </div>
    <div v-else class="smart-track d-flex align-center gap-2">
      <VBtn
        color="primary"
        :variant="expanded || count ? 'flat' : 'tonal'"
        prepend-icon="mdi-tune-variant"
        :aria-expanded="expanded"
        @click="toggle"
        >高级筛选{{ count ? ` · ${count}` : '' }}</VBtn
      >
      <VBtn
        :variant="aiOpen ? 'flat' : 'tonal'"
        color="primary"
        prepend-icon="mdi-creation"
        @click="toggleAi"
        >AI 搜书</VBtn
      >
      <VChip
        :class="{ 'is-selected': !Object.keys(current).length }"
        :aria-pressed="!Object.keys(current).length"
        @click="apply({})"
        >全部漫画</VChip
      >
      <VChip
        v-for="s in saved"
        :key="`custom-${s.name}`"
        prepend-icon="mdi-bookshelf"
        :class="{ 'is-selected': match?.name === s.name }"
        :aria-pressed="match?.name === s.name"
        closable
        @click="apply(s.filters)"
        @click:close.stop="persist(saved.filter(item => item !== s))"
        >{{ s.name }}</VChip
      >
      <VChip
        v-for="s in presets"
        :key="s.name"
        :class="{ 'is-selected': match?.name === s.name }"
        :aria-pressed="match?.name === s.name"
        @click="apply(s.filters)"
        >{{ s.name }}</VChip
      >
    </div>
    <VAlert v-if="warning" class="mt-2 smart-shelves__panel" type="warning" variant="tonal">{{ warning }}</VAlert>
    <VCard v-if="aiOpen" class="pa-3 mt-2 smart-shelves__panel" variant="outlined">
      <form class="d-flex flex-wrap align-center gap-2" @submit.prevent="runAiSearch">
        <VTextField
          v-model="aiPrompt"
          label="用一句话描述想找的漫画"
          placeholder="例如：2020 年后完结、评分 8 以上、标签含科幻"
          density="compact"
          hide-details
          :disabled="aiBusy"
          style="min-width: 220px; flex: 1"
        />
        <VBtn type="submit" color="primary" :loading="aiBusy" :disabled="!aiPrompt.trim() || aiBusy" prepend-icon="mdi-creation"
          >生成筛选</VBtn
        >
      </form>
      <div v-if="aiError" role="alert" class="text-error text-body-2 mt-2">{{ aiError }}</div>
    </VCard>
    <VCard v-if="expanded" class="pa-4 mt-2 smart-shelves__panel" variant="outlined">
      <div class="fields">
        <VTextField
          v-for="[key, label] in textFields"
          :key="key"
          v-model="draft[key]"
          :label="label"
          clearable
          density="compact"
          hide-details
        />
        <VSelect v-model="draft.metadata" label="元数据" :items="metadata" density="compact" clearable hide-details />
        <VSelect
          v-model="draft.file_format"
          label="文件格式"
          :items="['cbz', 'zip', 'cbr', 'rar', '7z', 'cb7', 'pdf', 'epub', 'mobi', 'azw3', 'folder']"
          density="compact"
          clearable
          hide-details
        />
        <VTextField
          v-for="[key, label] in numberFields"
          :key="key"
          v-model="draft[key]"
          type="number"
          min="0"
          :step="key === 'min_rating' || key === 'max_rating' ? 0.1 : 1"
          :label="label"
          density="compact"
          hide-details
          clearable
        />
        <VCheckbox v-model="draft.only_issues" label="有重复或损坏文件" density="compact" hide-details />
        <VCheckbox v-model="draft.no_cover" label="没有封面" density="compact" hide-details />
        <VCheckbox v-model="draft.collapse_versions" label="只显示默认版本" density="compact" hide-details />
      </div>
      <VDivider class="my-4" />
      <div class="d-flex flex-wrap align-center gap-2">
        <VTextField
          v-model="name"
          maxlength="30"
          density="compact"
          style="min-width: 170px"
          label="智能书架名称（各设备共用）"
          hide-details
        />
        <VBtn variant="tonal" :disabled="!name.trim() || !!error" @click="submit(true)">{{
          saved.some(s => s.name === name.trim()) ? '更新同名书架' : '保存为书架'
        }}</VBtn>
        <VSpacer />
        <VBtn variant="text" @click="apply({})">重置全部</VBtn>
        <VBtn color="primary" :disabled="!!error" @click="submit(false)">应用筛选</VBtn>
      </div>
      <div v-if="error" role="alert" class="text-error mt-2">{{ error }}</div>
    </VCard>
  </div>
</template>

<style scoped>
.smart-shelves--compact {
  display: contents;
}
.smart-shelves__panel {
  flex: 0 0 100%;
  inline-size: 100%;
}
.smart-track {
  overflow-x: auto;
  padding: 0.25rem 0;
  scrollbar-width: thin;
}
.smart-track > * {
  flex-shrink: 0;
}
.smart-track > .v-chip:not(.is-selected):hover {
  background: var(--mp-tone-soft) !important;
}
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(176px, 100%), 1fr));
  gap: 14px;
}
</style>
