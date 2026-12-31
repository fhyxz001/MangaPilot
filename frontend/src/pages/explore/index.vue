<script setup lang="ts">
import { useRouter } from 'vue-router'
import { useExploreSettings } from '@/composables/useExploreSettings'
import { exploreApi, type ExploreComic } from '@/api/manga'
import { getApiErrorMessage } from '@/api'

const router = useRouter()

const items = ref<ExploreComic[]>([])
const loading = ref(false)
const error = ref('')
const page = ref(1)
const totalPages = ref(1)
const loaded = ref(false)

const { cookieConfigured, cookieValue, refreshCookie } = useExploreSettings(true)
const cookieDialog = ref(false)
const showCookie = ref(false)
const savingCookie = ref(false)
const cookieError = ref('')

interface ExploreFilters {
  category: string
  region: string
  status: string
  sort: string
  lang: string
  size: string
  color: boolean
  hd: boolean
}

const defaultFilters: ExploreFilters = {
  category: '',
  region: 'all',
  status: 'all',
  sort: 'sortpoint',
  lang: 'all',
  size: 'all',
  color: false,
  hd: false,
}

const filters = reactive<ExploreFilters>({ ...defaultFilters })

const categoryOptions = [
  { label: '幽默', value: '幽默' },
  { label: '爱情', value: '愛情' },
  { label: '竞技', value: '競技' },
  { label: '热血', value: '熱血' },
  { label: '格斗', value: '格鬥' },
  { label: '冒险', value: '冒險' },
  { label: '恐怖', value: '恐怖' },
  { label: '生存', value: '生存' },
  { label: '悬疑', value: '懸疑' },
  { label: '侦探', value: '偵探' },
  { label: '历史', value: '歷史' },
  { label: '战争', value: '戰爭' },
  { label: '生活', value: '生活' },
  { label: '励志', value: '勵志' },
  { label: '校園', value: '校園' },
  { label: '职场', value: '職場' },
  { label: '美食', value: '美食' },
  { label: '音乐舞蹈', value: '音樂' },
  { label: '机战', value: '機戰' },
  { label: '科幻', value: '科幻' },
  { label: '魔幻', value: '魔幻' },
  { label: '魔法', value: '魔法' },
  { label: '奇幻', value: '奇幻' },
  { label: '神鬼', value: '神鬼' },
  { label: '武侠', value: '武俠' },
  { label: '仙侠', value: '仙俠' },
  { label: '治愈', value: '治癒' },
  { label: '萌系', value: '萌系' },
  { label: '宅系', value: '宅系' },
  { label: '青年', value: '青年' },
  { label: '少年', value: '少年' },
  { label: '少女', value: '少女' },
  { label: '后宮', value: '後宮' },
  { label: '百合', value: '百合' },
  { label: '伪娘', value: '偽娘' },
  { label: '性转换', value: '性轉' },
  { label: 'ＴＬ', value: '青戀' },
  { label: '耽美', value: '耽美' },
  { label: '转生', value: '轉生' },
  { label: '穿越', value: '穿越' },
  { label: '童话', value: '童話' },
  { label: '东方', value: '東方' },
  { label: '四格', value: '四格' },
  { label: '绘本', value: '繪本' },
  { label: '艺术', value: '藝術' },
  { label: '杂志', value: '雜誌' },
  { label: '轻小说改编', value: '輕改' },
  { label: '连环画', value: '連環畫' },
]

type OptionFilterKey = 'lang' | 'region' | 'size' | 'status' | 'sort'

interface FilterGroup {
  key: OptionFilterKey
  label: string
  options: { label: string; value: string }[]
}

const langOptions = [
  { label: '全部', value: 'all' },
  { label: '中文', value: 'chn' },
  { label: '繁体', value: 'cht' },
  { label: '简体', value: 'chs' },
  { label: '日语', value: 'jpn' },
  { label: '英文', value: 'eng' },
  { label: '其他', value: 'oth' },
]

const regionOptions = [
  { label: '全部', value: 'all' },
  { label: '日本', value: '日本' },
  { label: '欧美', value: '歐美' },
  { label: '港台', value: '港臺' },
  { label: '大陆', value: '大陸' },
  { label: '韩国', value: '韓國' },
]

const sizeOptions = [
  { label: '全部', value: 'all' },
  { label: '短篇', value: 's' },
  { label: '中篇', value: 'm' },
  { label: '长篇', value: 'l' },
]

const statusOptions = [
  { label: '全部', value: 'all' },
  { label: '完结', value: '完結' },
  { label: '连载', value: '連載' },
]

const sortOptions = [
  { label: '综合排序', value: 'sortpoint' },
  { label: '评价排名', value: 'score' },
  { label: '热度排序', value: 'count_push' },
  { label: '最近热門', value: 'count_rise' },
  { label: '随机列表', value: 'random' },
  { label: '最近收录', value: 'newadd' },
  { label: '最近更新', value: 'lastupdate' },
]

const rowLanguageRegion: FilterGroup[] = [
  { key: 'lang', label: '语言', options: langOptions },
  { key: 'region', label: '地区', options: regionOptions },
]

const rowSizeStatus: FilterGroup[] = [
  { key: 'size', label: '篇幅', options: sizeOptions },
  { key: 'status', label: '状态', options: statusOptions },
]

const moreFilters = ref(false)
const advancedGroups = [...rowLanguageRegion, ...rowSizeStatus]
const activeFilters = computed(() =>
  [
    ...advancedGroups.map(
      group => group.options.find(option => option.value !== 'all' && option.value === filters[group.key])?.label,
    ),
    filters.color && '彩色',
    filters.hd && '高清',
  ].filter(Boolean),
)
const hasActiveFilters = computed(() =>
  Boolean(activeFilters.value.length || filters.category || filters.sort !== defaultFilters.sort),
)
const settingsFailed = ref(false)
const connecting = ref(true)

let loadSeq = 0

function coverSrc(url?: string | null): string {
  if (!url) return ''
  return url.startsWith('/api/') ? url : exploreApi.imageUrl(url)
}

async function connect() {
  connecting.value = true
  settingsFailed.value = false
  try {
    await refreshCookie()
  } catch {
    settingsFailed.value = true
    return
  } finally {
    connecting.value = false
  }
  await loadList()
}

async function loadList() {
  if (!cookieConfigured.value) {
    error.value = ''
    loaded.value = true
    return
  }
  loading.value = true
  error.value = ''
  const seq = ++loadSeq
  try {
    const data = await exploreApi.list({ page: page.value, ...filters })
    if (seq !== loadSeq) return
    items.value = data.items || []
    totalPages.value = Math.max(1, data.total_pages || 1)
    page.value = data.current_page || page.value
    loaded.value = true
  } catch (cause) {
    if (seq !== loadSeq) return
    error.value = getApiErrorMessage(cause) || '加载探索内容失败，请检查网络或站点登录状态。'
    items.value = []
    loaded.value = true
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function applyFilterChange() {
  page.value = 1
  items.value = []
  loadList()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function resetFilters() {
  if (!hasActiveFilters.value) return
  Object.assign(filters, defaultFilters)
  applyFilterChange()
}

function goPage(target: number) {
  if (loading.value || target < 1 || target > totalPages.value || target === page.value) return
  page.value = target
  loadList()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function openCookieDialog() {
  cookieError.value = ''
  showCookie.value = false
  cookieDialog.value = true
}

async function saveCookie() {
  savingCookie.value = true
  cookieError.value = ''
  try {
    await refreshCookie(true)
    cookieDialog.value = false
    page.value = 1
    await loadList()
  } catch (cause) {
    cookieError.value = getApiErrorMessage(cause) || '保存 Cookie 失败，请稍后重试'
  } finally {
    savingCookie.value = false
  }
}

function formatScore(score?: number | null): string {
  if (score === null || score === undefined || Number.isNaN(Number(score))) return ''
  return Number(score).toFixed(1)
}

onMounted(connect)
</script>

<template>
  <div class="explore-page">
    <header class="explore-header">
      <h1 class="text-h5 font-weight-bold">探索</h1>
      <VBtn v-if="cookieConfigured" variant="text" prepend-icon="mdi-cog-outline" @click="openCookieDialog"
        >连接设置</VBtn
      >
    </header>
    <VProgressLinear v-if="connecting" indeterminate aria-label="读取站点设置" />
    <VAlert v-else-if="settingsFailed" type="warning" variant="tonal">
      无法读取站点设置。<VBtn variant="text" @click="connect">重试</VBtn>
    </VAlert>
    <VCard v-else-if="!cookieConfigured" variant="outlined" class="explore-empty">
      <div class="explore-empty__icon"><VIcon icon="mdi-book-open-page-variant" size="42" /></div>
      <h2 class="text-h6 mb-2">发现新漫画</h2>
      <p class="text-body-2 text-medium-emphasis mb-5">连接 kzz.moe 后，即可按题材浏览漫画、查看热门榜和最近更新。</p>
      <VBtn color="primary" variant="flat" @click="openCookieDialog">连接站点</VBtn>
    </VCard>
    <template v-else>
      <VCard variant="outlined" class="explore-filters">
        <div class="filter-bar">
          <VSelect
            v-model="filters.category"
            label="题材"
            :items="[{ label: '全部题材', value: '' }, ...categoryOptions]"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="filters.sort"
            label="排序"
            :items="sortOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VBtn variant="tonal" :aria-expanded="moreFilters" @click="moreFilters = !moreFilters">{{
            moreFilters ? '收起筛选' : '更多筛选'
          }}</VBtn>
          <VBtn v-if="hasActiveFilters" variant="text" @click="resetFilters">重置筛选</VBtn>
        </div>
        <div v-if="moreFilters" class="filter-bar mt-4">
          <VSelect
            v-for="group in advancedGroups"
            :key="group.key"
            v-model="filters[group.key]"
            :label="group.label"
            :items="group.options"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VCheckbox
            v-model="filters.color"
            label="彩色"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VCheckbox
            v-model="filters.hd"
            label="高清"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
        </div>
        <p v-else-if="activeFilters.length" class="mt-2 text-caption text-medium-emphasis">
          已选：{{ activeFilters.join(' · ') }}
        </p>
      </VCard>
      <VAlert v-if="error" type="warning" variant="tonal">
        {{ error }} <VBtn variant="text" @click="loadList">重试</VBtn>
        <VBtn variant="text" @click="openCookieDialog">更新登录信息</VBtn>
      </VAlert>
      <VProgressLinear v-if="loading && items.length" indeterminate color="primary" class="mb-3" />
      <div v-else-if="loading && !items.length" class="explore-grid" aria-label="加载探索列表">
        <div v-for="n in 12" :key="n" class="explore-card explore-skeleton-card">
          <div class="explore-cover mp-cover-frame explore-skeleton-box" />
          <div class="explore-meta">
            <div class="explore-skeleton-line explore-skeleton-line--title" />
            <div class="explore-skeleton-line explore-skeleton-line--author" />
          </div>
        </div>
      </div>

      <div v-else-if="!items.length && loaded" class="explore-empty" role="status">
        <span class="mp-empty-bubble">{{ hasActiveFilters ? '没有符合筛选条件的漫画' : '站点暂时没有返回漫画' }}</span>
        <VBtn v-if="hasActiveFilters" class="mt-5" variant="outlined" @click="resetFilters">重置筛选</VBtn>
      </div>

      <div v-else class="explore-grid">
        <RouterLink
          v-for="item in items"
          :key="item.comic_id"
          class="explore-card"
          :to="{ path: '/explore/detail', query: { id: item.comic_id } }"
        >
          <div class="explore-cover mp-cover-frame">
            <VImg v-if="coverSrc(item.cover_url)" :src="coverSrc(item.cover_url)" :alt="item.title" cover>
              <template #placeholder>
                <div class="cover-fallback"><VIcon icon="mdi-image-loading-outline" size="34" /></div>
              </template>
              <template #error>
                <div class="cover-fallback"><VIcon icon="mdi-image-off-outline" size="34" /></div>
              </template>
            </VImg>
            <div v-else class="cover-fallback">
              <VIcon icon="mdi-book-open-page-variant-outline" size="40" />
            </div>
            <div v-if="formatScore(item.score)" class="explore-score">
              <VIcon icon="mdi-star" size="14" color="inherit" />
              {{ formatScore(item.score) }}
            </div>
            <div v-if="item.status || item.language" class="explore-badges">
              <span v-if="item.status" class="explore-badge">{{ item.status }}</span>
              <span v-if="item.language" class="explore-badge">{{ item.language }}</span>
            </div>
          </div>
          <div class="explore-meta">
            <div class="explore-title" :title="item.title">{{ item.title }}</div>
            <div class="explore-author">{{ item.authors?.[0] || '未知作者' }}</div>
          </div>
        </RouterLink>
      </div>

      <div v-if="items.length" class="explore-pager">
        <VBtn
          variant="tonal"
          size="small"
          prepend-icon="mdi-chevron-left"
          :disabled="page <= 1 || loading"
          @click="goPage(page - 1)"
        >
          上一页
        </VBtn>
        <span class="text-body-2 text-medium-emphasis">第 {{ page }} / {{ totalPages }} 页</span>
        <VBtn
          variant="tonal"
          size="small"
          append-icon="mdi-chevron-right"
          :disabled="page >= totalPages || loading"
          @click="goPage(page + 1)"
        >
          下一页
        </VBtn>
      </div>
    </template>

    <VDialog v-model="cookieDialog" max-width="680">
      <VCard>
        <VCardTitle class="text-h6">kzz.moe Cookie 设置</VCardTitle>
        <VCardText>
          <p class="text-body-2 text-medium-emphasis mb-3">
            登录 kzz.moe 后，打开浏览器开发者工具（F12）→ Network，选择任意页面请求，复制请求头中的完整 Cookie
            值粘贴到下方。
          </p>
          <VTextarea
            v-model="cookieValue"
            label="Cookie"
            placeholder="VOLSESS=...; VLIBSID=..."
            rows="5"
            auto-grow
            variant="outlined"
            :type="showCookie ? 'text' : 'password'"
          />
          <VCheckbox v-model="showCookie" label="显示 Cookie 内容" density="compact" hide-details class="mt-2" />
          <div class="text-caption text-medium-emphasis mt-2">
            Cookie 仅保存在本机配置中，用于访问 kzz.moe 获取探索列表与漫画详情。
          </div>
          <VAlert v-if="cookieError" type="error" variant="tonal" density="compact" class="mt-3">
            {{ cookieError }}
          </VAlert>
        </VCardText>
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" :disabled="savingCookie" @click="cookieDialog = false">取消</VBtn>
          <VBtn color="primary" variant="flat" :loading="savingCookie" @click="saveCookie">保存</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </div>
</template>

<style scoped>
.explore-page {
  padding-block-end: 2rem;
}

.explore-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
  margin-block-end: 1.25rem;
}

.explore-filters {
  padding: 0.85rem 1rem;
  margin-block-end: 1.25rem;
  border-block: var(--mp-frame-border);
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.filter-bar :deep(.v-select) {
  flex: 1 1 148px;
  min-width: 0;
}
.filter-bar :deep(.v-checkbox) {
  flex: 0 0 auto;
}
@media (max-width: 600px) {
  .filter-bar {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
}

.explore-empty {
  background: var(--mp-tone-soft) var(--mp-paper) !important;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 3.5rem 1.5rem;
}

.explore-empty__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  inline-size: 4.5rem;
  block-size: 4.5rem;
  border: var(--mp-frame-border);
  margin-block-end: 1rem;
  color: rgb(var(--v-theme-primary));
  background: var(--mp-tone);
}

.explore-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
  gap: 1.25rem 1rem;
}

.explore-card {
  display: flex;
  flex-direction: column;
  color: inherit;
  text-decoration: none;
  cursor: pointer;
  outline: none;
  transition: transform 0.18s ease;
}

.explore-skeleton-card {
  cursor: default;
}

.explore-skeleton-box {
  background: var(--mp-tone-soft);
}

.explore-skeleton-line {
  border-radius: 3px;
  background: var(--mp-tone-soft);
}

.explore-skeleton-line--title {
  block-size: 2.7em;
}

.explore-skeleton-line--author {
  margin-block-start: 0.35rem;
  block-size: 0.9rem;
  inline-size: 62%;
}

.explore-card:hover,
.explore-card:focus-visible {
  transform: translateY(-2px);
}

.explore-card:focus-visible .explore-cover {
  box-shadow: 0 0 0 2px rgb(var(--v-theme-primary));
}

.explore-cover {
  position: relative;
  inline-size: 100%;
}

.explore-cover :deep(.v-img) {
  inline-size: 100%;
  block-size: 100%;
  transition: transform 0.25s ease;
}

.explore-card:hover .explore-cover :deep(.v-img) {
  transform: scale(1.04);
}

.cover-fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  inline-size: 100%;
  block-size: 100%;
  color: rgba(var(--v-theme-on-surface), 0.45);
  background: rgba(var(--v-border-color), var(--v-border-opacity));
}

.explore-score {
  position: absolute;
  inset-block-start: 0.5rem;
  inset-inline-start: 0.5rem;
  display: inline-flex;
  align-items: center;
  gap: 0.15rem;
  padding: 0.15rem 0.4rem;
  border: 1px solid white;
  font-size: 0.75rem;
  font-weight: 600;
  color: #fff;
  background: rgba(0, 0, 0, 0.66);
  backdrop-filter: blur(4px);
}

.explore-badges {
  position: absolute;
  inset-inline: 0.4rem;
  inset-block-end: 0.4rem;
  display: flex;
  gap: 0.3rem;
  flex-wrap: wrap;
}

.explore-badge {
  padding: 0.1rem 0.4rem;
  border: 1px solid white;
  font-size: 0.68rem;
  line-height: 1.4;
  color: #fff;
  background: rgba(0, 0, 0, 0.62);
  backdrop-filter: blur(4px);
}

.explore-meta {
  padding-block-start: 0.55rem;
}

.explore-title {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  font-size: 0.9rem;
  font-weight: 600;
  line-height: 1.35;
  min-block-size: 2.7em;
}

.explore-author {
  margin-block-start: 0.2rem;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: 0.78rem;
  color: rgba(var(--v-theme-on-surface), 0.62);
}

.explore-pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 1rem;
  margin-block-start: 2rem;
}

.explore-skeleton {
  overflow: hidden;
}

@media (max-width: 600px) {
  .explore-grid {
    grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
    gap: 1rem 0.75rem;
  }
}
</style>
