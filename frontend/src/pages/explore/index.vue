<script setup lang="ts">
import { useRouter } from 'vue-router'
import { exploreApi, type ExploreComic } from '@/api/manga'
import { getApiErrorMessage } from '@/api'

const router = useRouter()

const items = ref<ExploreComic[]>([])
const loading = ref(false)
const error = ref('')
const page = ref(1)
const totalPages = ref(1)
const loaded = ref(false)

const cookieConfigured = ref(false)
const cookieDialog = ref(false)
const cookieValue = ref('')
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
  { label: '愛情', value: '愛情' },
  { label: '競技', value: '競技' },
  { label: '熱血', value: '熱血' },
  { label: '格鬥', value: '格鬥' },
  { label: '冒險', value: '冒險' },
  { label: '恐怖', value: '恐怖' },
  { label: '生存', value: '生存' },
  { label: '懸疑', value: '懸疑' },
  { label: '偵探', value: '偵探' },
  { label: '歷史', value: '歷史' },
  { label: '戰爭', value: '戰爭' },
  { label: '生活', value: '生活' },
  { label: '勵志', value: '勵志' },
  { label: '校園', value: '校園' },
  { label: '職場', value: '職場' },
  { label: '美食', value: '美食' },
  { label: '音樂舞蹈', value: '音樂' },
  { label: '機戰', value: '機戰' },
  { label: '科幻', value: '科幻' },
  { label: '魔幻', value: '魔幻' },
  { label: '魔法', value: '魔法' },
  { label: '奇幻', value: '奇幻' },
  { label: '神鬼', value: '神鬼' },
  { label: '武俠', value: '武俠' },
  { label: '仙俠', value: '仙俠' },
  { label: '治癒', value: '治癒' },
  { label: '萌系', value: '萌系' },
  { label: '宅系', value: '宅系' },
  { label: '青年', value: '青年' },
  { label: '少年', value: '少年' },
  { label: '少女', value: '少女' },
  { label: '後宮', value: '後宮' },
  { label: '百合', value: '百合' },
  { label: '偽娘', value: '偽娘' },
  { label: '性轉換', value: '性轉' },
  { label: 'ＴＬ', value: '青戀' },
  { label: '耽美', value: '耽美' },
  { label: '轉生', value: '轉生' },
  { label: '穿越', value: '穿越' },
  { label: '童話', value: '童話' },
  { label: '東方', value: '東方' },
  { label: '四格', value: '四格' },
  { label: '繪本', value: '繪本' },
  { label: '藝術', value: '藝術' },
  { label: '雜誌', value: '雜誌' },
  { label: '輕小說改編', value: '輕改' },
  { label: '連環畫', value: '連環畫' },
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
  { label: '繁體', value: 'cht' },
  { label: '简体', value: 'chs' },
  { label: '日語', value: 'jpn' },
  { label: '英文', value: 'eng' },
  { label: '其他', value: 'oth' },
]

const regionOptions = [
  { label: '全部', value: 'all' },
  { label: '日本', value: '日本' },
  { label: '歐美', value: '歐美' },
  { label: '港臺', value: '港臺' },
  { label: '大陸', value: '大陸' },
  { label: '韓國', value: '韓國' },
]

const sizeOptions = [
  { label: '全部', value: 'all' },
  { label: '短篇', value: 's' },
  { label: '中篇', value: 'm' },
  { label: '長篇', value: 'l' },
]

const statusOptions = [
  { label: '全部', value: 'all' },
  { label: '完結', value: '完結' },
  { label: '連載', value: '連載' },
]

const sortOptions = [
  { label: '綜合排序', value: 'sortpoint' },
  { label: '評價排名', value: 'score' },
  { label: '熱度排序', value: 'count_push' },
  { label: '最近熱門', value: 'count_rise' },
  { label: '隨機列表', value: 'random' },
  { label: '最近收錄', value: 'newadd' },
  { label: '最近更新', value: 'lastupdate' },
]

const rowLanguageRegion: FilterGroup[] = [
  { key: 'lang', label: '語言', options: langOptions },
  { key: 'region', label: '地區', options: regionOptions },
]

const rowSizeStatus: FilterGroup[] = [
  { key: 'size', label: '篇幅', options: sizeOptions },
  { key: 'status', label: '狀態', options: statusOptions },
]

const sortGroup: FilterGroup = { key: 'sort', label: '排序', options: sortOptions }

const hasActiveFilters = computed(() =>
  (Object.keys(defaultFilters) as (keyof ExploreFilters)[]).some(
    (key) => filters[key] !== defaultFilters[key],
  ),
)

let loadSeq = 0

function coverSrc(url?: string | null): string {
  if (!url) return ''
  return url.startsWith('/api/') ? url : exploreApi.imageUrl(url)
}

async function loadSettings() {
  try {
    const settings = await exploreApi.getSettings()
    cookieConfigured.value = !!settings.cookie_configured
    cookieValue.value = settings.cookie || ''
  } catch (cause) {
    cookieConfigured.value = false
  }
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
    error.value = getApiErrorMessage(cause) || '加载探索内容失败，请检查 Cookie 设置后重试'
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

function selectCategory(value: string) {
  if (filters.category === value) return
  filters.category = value
  applyFilterChange()
}

function selectOption(key: OptionFilterKey, value: string) {
  if (filters[key] === value) return
  filters[key] = value
  applyFilterChange()
}

function toggleTag(key: 'color' | 'hd') {
  filters[key] = !filters[key]
  applyFilterChange()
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
  cookieDialog.value = true
}

async function saveCookie() {
  savingCookie.value = true
  cookieError.value = ''
  try {
    const result = await exploreApi.saveSettings(cookieValue.value)
    cookieConfigured.value = !!result.cookie_configured
    cookieValue.value = result.cookie || cookieValue.value
    cookieDialog.value = false
    page.value = 1
    await loadList()
  } catch (cause) {
    cookieError.value = getApiErrorMessage(cause) || '保存 Cookie 失败，请稍后重试'
  } finally {
    savingCookie.value = false
  }
}

function openDetail(item: ExploreComic) {
  router.push({ path: '/explore/detail', query: { id: item.comic_id } })
}

function formatScore(score?: number | null): string {
  if (score === null || score === undefined || Number.isNaN(Number(score))) return ''
  return Number(score).toFixed(1)
}

onMounted(async () => {
  await loadSettings()
  await loadList()
})
</script>

<template>
  <div class="explore-page">
    <VAlert v-if="error" type="error" variant="tonal" class="mb-4" closable @click:close="error = ''">
      {{ error }}
    </VAlert>

    <VCard v-if="!cookieConfigured && loaded" variant="outlined" class="explore-empty">
      <div class="explore-empty__icon">
        <VIcon icon="mdi-cookie-outline" size="48" />
      </div>
      <h2 class="text-h6 mb-2">需要配置 kzz.moe Cookie</h2>
      <p class="text-body-2 text-medium-emphasis mb-5">
        登录 kzz.moe 后，从浏览器开发者工具中复制 Cookie 请求头并保存，即可浏览站点漫画与详情。
      </p>
      <VBtn color="primary" variant="flat" prepend-icon="mdi-cookie-cog" @click="openCookieDialog">
        配置 Cookie
      </VBtn>
    </VCard>

    <template v-else>
      <VCard variant="outlined" class="explore-filters">
        <div class="filter-row">
          <span class="filter-label">分類：</span>
          <div class="filter-options">
            <button
              type="button"
              class="filter-chip"
              :class="{ 'filter-chip--active': !filters.category }"
              @click="selectCategory('')"
            >
              全部
            </button>
            <button
              v-for="opt in categoryOptions"
              :key="opt.value"
              type="button"
              class="filter-chip"
              :class="{ 'filter-chip--active': filters.category === opt.value }"
              @click="selectCategory(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <div class="filter-row filter-row--groups">
          <div v-for="group in rowLanguageRegion" :key="group.key" class="filter-group">
            <span class="filter-label">{{ group.label }}：</span>
            <div class="filter-options">
              <button
                v-for="opt in group.options"
                :key="opt.value"
                type="button"
                class="filter-chip"
                :class="{ 'filter-chip--active': filters[group.key] === opt.value }"
                @click="selectOption(group.key, opt.value)"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>
        </div>

        <div class="filter-row filter-row--groups">
          <div v-for="group in rowSizeStatus" :key="group.key" class="filter-group">
            <span class="filter-label">{{ group.label }}：</span>
            <div class="filter-options">
              <button
                v-for="opt in group.options"
                :key="opt.value"
                type="button"
                class="filter-chip"
                :class="{ 'filter-chip--active': filters[group.key] === opt.value }"
                @click="selectOption(group.key, opt.value)"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>
          <div class="filter-group">
            <span class="filter-label">標籤：</span>
            <div class="filter-options">
              <button
                type="button"
                class="filter-chip"
                :class="{ 'filter-chip--active': filters.color }"
                @click="toggleTag('color')"
              >
                彩色
              </button>
              <button
                type="button"
                class="filter-chip"
                :class="{ 'filter-chip--active': filters.hd }"
                @click="toggleTag('hd')"
              >
                高清
              </button>
            </div>
          </div>
        </div>

        <div class="filter-row filter-row--groups filter-row--sort">
          <div class="filter-group">
            <span class="filter-label">{{ sortGroup.label }}：</span>
            <div class="filter-options">
              <button
                v-for="opt in sortGroup.options"
                :key="opt.value"
                type="button"
                class="filter-chip"
                :class="{ 'filter-chip--active': filters[sortGroup.key] === opt.value }"
                @click="selectOption(sortGroup.key, opt.value)"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>
          <button v-if="hasActiveFilters" type="button" class="filter-reset" @click="resetFilters">
            重置篩選
          </button>
        </div>
      </VCard>

      <div v-if="loading && !items.length" class="explore-grid">
        <div v-for="n in 12" :key="n" class="explore-skeleton">
          <VSkeletonLoader type="image, article" class="rounded-lg" />
        </div>
      </div>

      <VAlert v-else-if="!items.length && loaded" type="info" variant="tonal" class="mb-4">
        暂无漫画数据，请检查 Cookie 是否有效或稍后重试。
      </VAlert>

      <div v-else class="explore-grid">
        <article
          v-for="item in items"
          :key="item.comic_id"
          class="explore-card"
          tabindex="0"
          @click="openDetail(item)"
          @keydown.enter="openDetail(item)"
        >
          <div class="explore-cover">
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
              <VIcon icon="mdi-star" size="14" color="amber" />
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
        </article>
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
            登录 kzz.moe 后，打开浏览器开发者工具（F12）→ Network，选择任意页面请求，复制请求头中的完整 Cookie 值粘贴到下方。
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
          <div class="text-caption text-medium-emphasis mt-2">Cookie 仅保存在本机配置中，用于访问 kzz.moe 获取探索列表与漫画详情。</div>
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
  border-radius: 0.85rem;
}

.filter-row {
  display: flex;
  align-items: flex-start;
  gap: 0.3rem 0.9rem;
  flex-wrap: wrap;
  padding-block: 0.35rem;
}

.filter-row + .filter-row {
  border-block-start: 1px dashed rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.8));
}

.filter-row--groups {
  gap: 0.3rem 1.5rem;
}

.filter-row--sort {
  align-items: center;
}

.filter-group {
  display: flex;
  align-items: flex-start;
  gap: 0.35rem;
  flex-wrap: wrap;
  min-inline-size: 0;
}

.filter-label {
  flex: 0 0 auto;
  padding-block: 0.2rem;
  font-size: 0.8rem;
  font-weight: 700;
  white-space: nowrap;
  color: rgba(var(--v-theme-on-surface), 0.78);
}

.filter-options {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: 0.15rem 0.05rem;
  min-inline-size: 0;
}

.filter-chip {
  padding: 0.18rem 0.45rem;
  border: 0;
  border-radius: 0.35rem;
  background: transparent;
  cursor: pointer;
  font-size: 0.8rem;
  line-height: 1.5;
  color: rgba(var(--v-theme-on-surface), 0.72);
  transition:
    color 0.15s ease,
    background-color 0.15s ease;
}

.filter-chip:hover {
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
}

.filter-chip--active,
.filter-chip--active:hover {
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.14);
  font-weight: 700;
}

.filter-reset {
  margin-inline-start: auto;
  padding: 0.2rem 0.5rem;
  border: 0;
  border-radius: 0.35rem;
  background: transparent;
  cursor: pointer;
  font-size: 0.78rem;
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.filter-reset:hover {
  color: rgb(var(--v-theme-error));
  background: rgba(var(--v-theme-error), 0.08);
}

.explore-empty {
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
  border-radius: 1.25rem;
  margin-block-end: 1rem;
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.12);
}

.explore-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
  gap: 1.25rem 1rem;
}

.explore-card {
  display: flex;
  flex-direction: column;
  cursor: pointer;
  border-radius: 0.75rem;
  outline: none;
  transition: transform 0.18s ease;
}

.explore-card:hover,
.explore-card:focus-visible {
  transform: translateY(-4px);
}

.explore-card:focus-visible .explore-cover {
  box-shadow: 0 0 0 2px rgb(var(--v-theme-primary));
}

.explore-cover {
  position: relative;
  aspect-ratio: 3 / 4.2;
  inline-size: 100%;
  overflow: hidden;
  border-radius: 0.75rem;
  background: rgba(var(--v-border-color), var(--v-border-opacity));
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.12);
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
  border-radius: 999px;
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
  border-radius: 999px;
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
  border-radius: 0.75rem;
  overflow: hidden;
}

@media (max-width: 600px) {
  .explore-grid {
    grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
    gap: 1rem 0.75rem;
  }
}
</style>
