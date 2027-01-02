<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { useExploreSettings } from '@/composables/useExploreSettings'
import { exploreApi, type ExploreComic, type ExploreListParams, type ExploreSource } from '@/api/manga'
import { getApiErrorMessage } from '@/api'
import CoverSizeControl from '@/components/manga/CoverSizeControl.vue'
import MangaCoverCard from '@/components/manga/MangaCoverCard.vue'
import ShelfGrid from '@/components/manga/ShelfGrid.vue'
import ShelfPager from '@/components/manga/ShelfPager.vue'

const SOURCE_STORAGE_KEY = 'mp-explore-source-v1'
const VALID_SOURCES: ExploreSource[] = ['bangumi', 'anilist', 'kzz']

function parseSource(value: unknown): ExploreSource | null {
  const raw = Array.isArray(value) ? value[0] : value
  return VALID_SOURCES.includes(raw as ExploreSource) ? (raw as ExploreSource) : null
}

function readSavedSource(): ExploreSource | null {
  try {
    return parseSource(localStorage.getItem(SOURCE_STORAGE_KEY))
  } catch {
    return null
  }
}

function saveSource(source: ExploreSource) {
  try {
    localStorage.setItem(SOURCE_STORAGE_KEY, source)
  } catch {
    // 忽略浏览器存储异常。
  }
}

const route = useRoute()
const router = useRouter()

const activeSource = ref<ExploreSource>(parseSource(route.query.source) || readSavedSource() || 'bangumi')
const items = ref<ExploreComic[]>([])
const loading = ref(false)
const error = ref('')
const page = ref(1)
const totalPages = ref(1)
const loaded = ref(false)
const fromArchive = ref(false)

const { cookieConfigured, cookieValue, refreshCookie } = useExploreSettings(true)
const cookieDialog = ref(false)
const showCookie = ref(false)
const savingCookie = ref(false)
const cookieError = ref('')

// ==================== kzz.moe 筛选 ====================
interface KzzFilters {
  category: string
  region: string
  status: string
  sort: string
  lang: string
  size: string
  color: boolean
  hd: boolean
}

const defaultKzzFilters: KzzFilters = {
  category: '',
  region: 'all',
  status: 'all',
  sort: 'sortpoint',
  lang: 'all',
  size: 'all',
  color: false,
  hd: false,
}

const kzzFilters = reactive<KzzFilters>({ ...defaultKzzFilters })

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
  { label: '校园', value: '校園' },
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
  { label: '后宫', value: '後宮' },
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

type KzzOptionFilterKey = 'lang' | 'region' | 'size' | 'status' | 'sort'

interface FilterGroup {
  key: KzzOptionFilterKey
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
  { label: '最近热门', value: 'count_rise' },
  { label: '随机列表', value: 'random' },
  { label: '最近收录', value: 'newadd' },
  { label: '最近更新', value: 'lastupdate' },
]

const advancedGroups: FilterGroup[] = [
  { key: 'lang', label: '语言', options: langOptions },
  { key: 'region', label: '地区', options: regionOptions },
  { key: 'size', label: '篇幅', options: sizeOptions },
  { key: 'status', label: '状态', options: statusOptions },
]

const moreFilters = ref(false)

// ==================== Bangumi 排行筛选 ====================
const defaultBangumiFilters = {
  sort: 'rank',
  book_cat: '1001',
  category: '',
  year: '',
}
const bangumiFilters = reactive({ ...defaultBangumiFilters })

const bangumiSortOptions = [
  { label: '综合排行', value: 'rank' },
  { label: '评分最高', value: 'score' },
  { label: '热门收藏', value: 'heat' },
  { label: '最新出版', value: 'date' },
]

const bangumiBookCatOptions = [
  { label: '漫画', value: '1001' },
  { label: '画集', value: '1003' },
  { label: '轻小说 / 小说', value: '1002' },
  { label: '全部书籍', value: 'all' },
]

const bangumiTagOptions = [
  { label: '全部题材', value: '' },
  { label: '恋爱', value: '恋爱' },
  { label: '奇幻', value: '奇幻' },
  { label: '科幻', value: '科幻' },
  { label: '悬疑', value: '悬疑' },
  { label: '日常', value: '日常' },
  { label: '搞笑', value: '搞笑' },
  { label: '校园', value: '校园' },
  { label: '冒险', value: '冒险' },
  { label: '战斗', value: '战斗' },
  { label: '治愈', value: '治愈' },
  { label: '百合', value: '百合' },
  { label: '耽美', value: '耽美' },
  { label: '推理', value: '推理' },
  { label: '恐怖', value: '恐怖' },
  { label: '历史', value: '历史' },
  { label: '运动', value: '运动' },
  { label: '美食', value: '美食' },
  { label: '职场', value: '职场' },
  { label: '轻改', value: '轻改' },
]

const currentYear = new Date().getFullYear()
const bangumiYearOptions = [
  { label: '全部年份', value: '' },
  ...Array.from({ length: 12 }, (_, idx) => {
    const y = String(currentYear - idx)
    return { label: `${y} 年`, value: y }
  }),
]

// ==================== AniList 热门筛选 ====================
const defaultAnilistFilters = {
  sort: 'trending',
  category: '',
  region: 'all',
  status: 'all',
}
const anilistFilters = reactive({ ...defaultAnilistFilters })

const anilistSortOptions = [
  { label: '近期热门', value: 'trending' },
  { label: '历史人气', value: 'popularity' },
  { label: '评分排行', value: 'score' },
  { label: '最多收藏', value: 'favourites' },
  { label: '最新连载', value: 'newest' },
]

const anilistGenreOptions = [
  { label: '全部题材', value: '' },
  { label: '动作 Action', value: 'Action' },
  { label: '冒险 Adventure', value: 'Adventure' },
  { label: '喜剧 Comedy', value: 'Comedy' },
  { label: '剧情 Drama', value: 'Drama' },
  { label: '奇幻 Fantasy', value: 'Fantasy' },
  { label: '恐怖 Horror', value: 'Horror' },
  { label: '悬疑 Mystery', value: 'Mystery' },
  { label: '心理 Psychological', value: 'Psychological' },
  { label: '恋爱 Romance', value: 'Romance' },
  { label: '科幻 Sci-Fi', value: 'Sci-Fi' },
  { label: '日常 Slice of Life', value: 'Slice of Life' },
  { label: '运动 Sports', value: 'Sports' },
  { label: '超自然 Supernatural', value: 'Supernatural' },
  { label: '惊悚 Thriller', value: 'Thriller' },
]

const anilistRegionOptions = [
  { label: '全部地区', value: 'all' },
  { label: '日本漫画', value: 'JP' },
  { label: '韩国漫画', value: 'KR' },
  { label: '中国大陆', value: 'CN' },
  { label: '中国台湾', value: 'TW' },
]

const anilistStatusOptions = [
  { label: '全部状态', value: 'all' },
  { label: '连载中', value: 'RELEASING' },
  { label: '已完结', value: 'FINISHED' },
  { label: '休刊', value: 'HIATUS' },
  { label: '未发布', value: 'NOT_YET_RELEASED' },
]

const activeKzzFilters = computed(() =>
  [
    ...advancedGroups.map(
      group => group.options.find(option => option.value !== 'all' && option.value === kzzFilters[group.key])?.label,
    ),
    kzzFilters.color && '彩色',
    kzzFilters.hd && '高清',
  ].filter(Boolean),
)

const hasActiveFilters = computed(() => {
  if (activeSource.value === 'bangumi') {
    return (
      bangumiFilters.sort !== defaultBangumiFilters.sort ||
      bangumiFilters.book_cat !== defaultBangumiFilters.book_cat ||
      Boolean(bangumiFilters.category || bangumiFilters.year)
    )
  }
  if (activeSource.value === 'anilist') {
    return (
      anilistFilters.sort !== defaultAnilistFilters.sort ||
      Boolean(anilistFilters.category) ||
      anilistFilters.region !== 'all' ||
      anilistFilters.status !== 'all'
    )
  }
  return Boolean(activeKzzFilters.value.length || kzzFilters.category || kzzFilters.sort !== defaultKzzFilters.sort)
})

const settingsFailed = ref(false)
const connecting = ref(true)
let loadSeq = 0

function coverSrc(url?: string | null): string {
  if (!url) return ''
  return url.startsWith('/api/') ? url : exploreApi.imageUrl(url)
}

function buildParams(): ExploreListParams {
  if (activeSource.value === 'bangumi') {
    return {
      source: 'bangumi',
      page: page.value,
      sort: bangumiFilters.sort,
      book_cat: bangumiFilters.book_cat,
      category: bangumiFilters.category,
      year: bangumiFilters.year,
    }
  }
  if (activeSource.value === 'anilist') {
    return {
      source: 'anilist',
      page: page.value,
      sort: anilistFilters.sort,
      category: anilistFilters.category,
      region: anilistFilters.region,
      status: anilistFilters.status,
    }
  }
  return {
    source: 'kzz',
    page: page.value,
    ...kzzFilters,
  }
}

async function connect() {
  connecting.value = true
  settingsFailed.value = false
  try {
    await refreshCookie()
    // 首次未指定来源时，若已配置 kzz Cookie 则沿用 kzz，否则直接进入 Bangumi 排行免配置浏览。
    if (!parseSource(route.query.source) && !readSavedSource()) {
      activeSource.value = cookieConfigured.value ? 'kzz' : 'bangumi'
    }
  } catch {
    if (activeSource.value === 'kzz') {
      settingsFailed.value = true
      return
    }
  } finally {
    connecting.value = false
  }
  await loadList()
}

async function loadList() {
  if (activeSource.value === 'kzz' && !cookieConfigured.value) {
    error.value = ''
    items.value = []
    fromArchive.value = false
    loaded.value = true
    return
  }
  loading.value = true
  error.value = ''
  fromArchive.value = false
  const seq = ++loadSeq
  try {
    const data = await exploreApi.list(buildParams())
    if (seq !== loadSeq) return
    items.value = data.items || []
    totalPages.value = Math.max(1, data.total_pages || 1)
    page.value = data.current_page || page.value
    fromArchive.value = Boolean(data.from_archive)
    loaded.value = true
  } catch (cause) {
    if (seq !== loadSeq) return
    error.value =
      getApiErrorMessage(cause) ||
      (activeSource.value === 'kzz'
        ? '加载探索内容失败，请检查网络或站点登录状态。'
        : '加载榜单失败，请检查网络或代理设置后重试。')
    items.value = []
    loaded.value = true
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function switchSource(next: ExploreSource) {
  if (!next || next === activeSource.value) return
  activeSource.value = next
  saveSource(next)
  page.value = 1
  items.value = []
  error.value = ''
  fromArchive.value = false
  if (route.query.source !== next) {
    void router.replace({ query: { ...route.query, source: next } })
  }
  void loadList()
}

function applyFilterChange() {
  page.value = 1
  items.value = []
  void loadList()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function resetFilters() {
  if (!hasActiveFilters.value) return
  if (activeSource.value === 'bangumi') Object.assign(bangumiFilters, defaultBangumiFilters)
  else if (activeSource.value === 'anilist') Object.assign(anilistFilters, defaultAnilistFilters)
  else Object.assign(kzzFilters, defaultKzzFilters)
  applyFilterChange()
}

function goPage(target: number) {
  if (loading.value || target < 1 || target > totalPages.value || target === page.value) return
  page.value = target
  void loadList()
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
    if (activeSource.value === 'kzz') await loadList()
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

watch(
  () => route.query.source,
  val => {
    const parsed = parseSource(val)
    if (parsed && parsed !== activeSource.value) {
      activeSource.value = parsed
      saveSource(parsed)
      page.value = 1
      items.value = []
      void loadList()
    }
  },
)

onMounted(connect)
</script>

<template>
  <div class="explore-page">
    <header class="explore-header">
      <div class="d-flex flex-wrap align-center gap-3">
        <h1 class="text-h5 font-weight-bold">探索</h1>
        <VBtnToggle
          :model-value="activeSource"
          mandatory
          density="compact"
          color="primary"
          variant="outlined"
          divided
          @update:model-value="switchSource"
        >
          <VBtn value="bangumi" prepend-icon="mdi-trophy-outline">Bangumi 排行</VBtn>
          <VBtn value="anilist" prepend-icon="mdi-fire">AniList 热门</VBtn>
          <VBtn value="kzz" prepend-icon="mdi-book-open-page-variant-outline">kzz.moe</VBtn>
        </VBtnToggle>
      </div>
      <div class="d-flex flex-wrap align-center gap-3">
        <CoverSizeControl />
        <VBtn
          v-if="activeSource === 'kzz'"
          variant="text"
          prepend-icon="mdi-cog-outline"
          @click="openCookieDialog"
        >
          连接设置
        </VBtn>
      </div>
    </header>

    <VProgressLinear v-if="connecting" indeterminate aria-label="读取探索配置" />
    <VAlert v-else-if="activeSource === 'kzz' && settingsFailed" type="warning" variant="tonal">
      无法读取 kzz.moe 站点设置。<VBtn variant="text" @click="connect">重试</VBtn>
    </VAlert>
    <VCard v-else-if="activeSource === 'kzz' && !cookieConfigured" variant="outlined" class="explore-empty">
      <div class="explore-empty__icon"><VIcon icon="mdi-book-open-page-variant" size="42" /></div>
      <h2 class="text-h6 mb-2">连接 kzz.moe</h2>
      <p class="text-body-2 text-medium-emphasis mb-5">
        配置 kzz.moe Cookie 后即可浏览该站分类与热门榜，或直接切换到上方的「Bangumi 排行」与「AniList 热门」免配置探索。
      </p>
      <div class="d-flex flex-wrap justify-center gap-2">
        <VBtn color="primary" variant="flat" @click="openCookieDialog">连接站点</VBtn>
        <VBtn variant="tonal" @click="switchSource('bangumi')">看 Bangumi 排行</VBtn>
        <VBtn variant="tonal" @click="switchSource('anilist')">看 AniList 热门</VBtn>
      </div>
    </VCard>

    <template v-else>
      <!-- Bangumi 排行筛选 -->
      <VCard v-if="activeSource === 'bangumi'" variant="outlined" class="explore-filters">
        <div class="filter-bar">
          <VSelect
            v-model="bangumiFilters.sort"
            label="榜单"
            :items="bangumiSortOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="bangumiFilters.book_cat"
            label="类别"
            :items="bangumiBookCatOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="bangumiFilters.category"
            label="题材标签"
            :items="bangumiTagOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="bangumiFilters.year"
            label="年份"
            :items="bangumiYearOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VBtn v-if="hasActiveFilters" variant="text" @click="resetFilters">重置筛选</VBtn>
        </div>
      </VCard>

      <!-- AniList 热门筛选 -->
      <VCard v-else-if="activeSource === 'anilist'" variant="outlined" class="explore-filters">
        <div class="filter-bar">
          <VSelect
            v-model="anilistFilters.sort"
            label="榜单"
            :items="anilistSortOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="anilistFilters.category"
            label="题材"
            :items="anilistGenreOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="anilistFilters.region"
            label="地区"
            :items="anilistRegionOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="anilistFilters.status"
            label="状态"
            :items="anilistStatusOptions"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VBtn v-if="hasActiveFilters" variant="text" @click="resetFilters">重置筛选</VBtn>
        </div>
      </VCard>

      <!-- kzz.moe 筛选 -->
      <VCard v-else variant="outlined" class="explore-filters">
        <div class="filter-bar">
          <VSelect
            v-model="kzzFilters.category"
            label="题材"
            :items="[{ label: '全部题材', value: '' }, ...categoryOptions]"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VSelect
            v-model="kzzFilters.sort"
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
            v-model="kzzFilters[group.key]"
            :label="group.label"
            :items="group.options"
            item-title="label"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VCheckbox
            v-model="kzzFilters.color"
            label="彩色"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
          <VCheckbox
            v-model="kzzFilters.hd"
            label="高清"
            density="compact"
            hide-details
            @update:model-value="applyFilterChange"
          />
        </div>
        <p v-else-if="activeKzzFilters.length" class="mt-2 text-caption text-medium-emphasis">
          已选：{{ activeKzzFilters.join(' · ') }}
        </p>
      </VCard>

      <VAlert v-if="fromArchive" type="info" variant="tonal" density="compact" class="mb-3">
        Bangumi 在线接口暂时不可用，当前正在浏览本地 Bangumi Archive 离线排行数据。
      </VAlert>

      <VAlert v-if="error" type="warning" variant="tonal" class="mb-3">
        {{ error }}
        <VBtn variant="text" @click="loadList">重试</VBtn>
        <VBtn v-if="activeSource === 'kzz'" variant="text" @click="openCookieDialog">更新登录信息</VBtn>
      </VAlert>

      <VProgressLinear
        v-if="loading && items.length"
        indeterminate
        color="primary"
        class="mb-3"
        aria-label="正在加载探索列表"
      />
      <ShelfGrid v-if="loading && !items.length" loading label="探索列表" />

      <div v-else-if="!items.length && loaded && !error" class="explore-empty" role="status">
        <span class="mp-empty-bubble">{{ hasActiveFilters ? '没有符合筛选条件的漫画' : '数据源暂时没有返回漫画' }}</span>
        <VBtn v-if="hasActiveFilters" class="mt-5" variant="outlined" @click="resetFilters">重置筛选</VBtn>
      </div>

      <template v-else-if="items.length">
        <ShelfGrid label="探索列表">
          <MangaCoverCard
            v-for="item in items"
            :key="`${activeSource}-${item.comic_id}`"
            :title="item.title"
            :subtitle="item.authors?.join(' / ') || (item.last_update || '未知作者')"
            :cover="coverSrc(item.cover_url)"
            :to="{ path: '/explore/detail', query: { id: item.comic_id, source: activeSource } }"
          >
            <template #badges>
              <span v-if="item.rank" class="mp-speech-badge num">#{{ item.rank }}</span>
              <span v-if="formatScore(item.score)" class="mp-speech-badge num">★ {{ formatScore(item.score) }}</span>
              <span v-if="item.status" class="mp-speech-badge">{{ item.status }}</span>
              <span v-if="item.language && activeSource === 'kzz'" class="mp-speech-badge">{{ item.language }}</span>
            </template>
          </MangaCoverCard>
        </ShelfGrid>
        <ShelfPager
          :model-value="page"
          :length="totalPages"
          :disabled="loading"
          label="探索列表分页"
          @update:model-value="goPage"
        />
      </template>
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
</style>
