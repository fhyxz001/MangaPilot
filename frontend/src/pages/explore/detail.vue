<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import {
  exploreApi,
  type ExploreCategoryItem,
  type ExploreComicDetail,
  type ExploreRelationItem,
  type ExploreSource,
} from '@/api/manga'
import { getApiErrorMessage } from '@/api'

const route = useRoute()
const router = useRouter()

const comicId = computed(() => String(route.query.id || ''))
const source = computed<ExploreSource>(() => {
  const raw = Array.isArray(route.query.source) ? route.query.source[0] : route.query.source
  return raw === 'bangumi' || raw === 'anilist' ? raw : 'kzz'
})
const sourceLabel = computed(() => {
  if (source.value === 'bangumi') return 'Bangumi'
  if (source.value === 'anilist') return 'AniList'
  return 'kzz.moe'
})
const followOpen = ref(false)
const followKind = ref<'volume' | 'chapter'>('volume')
const followDownload = ref(false)
const following = ref(false)
const followError = ref('')
const followedSeries = ref<number>()

/** 书库中没有的作品会先建立系列，再按站点搜索规则检查资源。 */
async function follow() {
  if (following.value) return
  following.value = true
  followError.value = ''
  try {
    const result = await exploreApi.follow(
      comicId.value,
      { kind: followKind.value, download: followDownload.value },
      source.value,
    )
    followedSeries.value = result.series_id
    followOpen.value = false
  } catch (cause) {
    followError.value = getApiErrorMessage(cause) || '加入追更失败，请稍后重试'
  } finally {
    following.value = false
  }
}
const detail = ref<ExploreComicDetail | null>(null)
const loading = ref(false)
const error = ref('')

function coverSrc(url?: string | null): string {
  if (!url) return ''
  return url.startsWith('/api/') ? url : exploreApi.imageUrl(url)
}

function formatScore(score?: number | null): string {
  if (score === null || score === undefined || Number.isNaN(Number(score))) return ''
  return Number(score).toFixed(1)
}

function formatCount(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return ''
  return Number(value).toLocaleString('zh-CN')
}

const starFillPct = computed(() => {
  const score = detail.value?.score
  if (score === null || score === undefined || Number.isNaN(Number(score))) return 0
  return Math.min(100, Math.max(0, (Number(score) / 10) * 100))
})

const ratingBars = computed(() => {
  const rows = detail.value?.rating_distribution ?? []
  return rows.length ? [...rows].sort((a, b) => b.star - a.star) : []
})

const basicFacts = computed(() => {
  const d = detail.value
  if (!d) return []
  const items: Array<{ label: string; value: string }> = []
  if (d.status) items.push({ label: '状态', value: d.status })
  if (d.region) items.push({ label: '地区', value: d.region })
  if (d.language) items.push({ label: '语言', value: d.language })
  if (d.last_publish) items.push({ label: '最后出版', value: d.last_publish })
  if (d.last_update) items.push({ label: '更新', value: d.last_update })
  return items
})

const editionFacts = computed(() => {
  const d = detail.value
  if (!d) return []
  const items: Array<{ label: string; value: string }> = []
  if (d.publisher) items.push({ label: '版本', value: d.publisher })
  if (d.scanner) items.push({ label: '扫者', value: d.scanner })
  if (d.maintainer) items.push({ label: '维护者', value: d.maintainer })
  return items
})

const statItems = computed(() => {
  const d = detail.value
  if (!d) return []
  const items: Array<{ label: string; value: string }> = []
  if (d.subscribe_count != null) items.push({ label: '订阅', value: formatCount(d.subscribe_count) })
  if (d.favorite_count != null) items.push({ label: '收藏', value: formatCount(d.favorite_count) })
  if (d.read_count != null) items.push({ label: '读过', value: formatCount(d.read_count) })
  if (d.heat_score != null) items.push({ label: '热度', value: formatCount(d.heat_score) })
  return items
})

const categoryList = computed<ExploreCategoryItem[]>(() => {
  const d = detail.value
  if (!d) return []
  if (d.category_items?.length) return d.category_items
  return (d.categories ?? []).map(name => ({ name, count: null }))
})

async function loadDetail() {
  if (!comicId.value) {
    error.value = '缺少漫画 ID'
    return
  }
  loading.value = true
  error.value = ''
  try {
    detail.value = await exploreApi.detail(comicId.value, source.value)
  } catch (cause) {
    detail.value = null
    error.value =
      getApiErrorMessage(cause) ||
      (source.value === 'kzz' ? '加载漫画详情失败，请检查 Cookie 设置后重试' : '加载漫画详情失败，请检查网络后重试')
  } finally {
    loading.value = false
  }
}

function goBack() {
  router.push({ path: '/explore', query: { source: source.value } })
}

function openRelation(rel: ExploreRelationItem) {
  if (rel.explore_source) {
    void router.push({ path: '/explore/detail', query: { id: rel.id, source: rel.explore_source } })
  } else if (rel.url) {
    openSource(rel.url)
  }
}

function openSource(url?: string) {
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
}

function searchManga(keyword?: string) {
  const query = String(keyword ?? detail.value?.title ?? '').trim()
  if (!query) return
  router.push({ path: '/resource', query: { keyword: query } })
}

watch([comicId, source], () => {
  followedSeries.value = undefined
  followOpen.value = false
  loadDetail()
})

onMounted(loadDetail)
</script>

<template>
  <div class="explore-detail-page">
    <div class="detail-toolbar">
      <VBtn variant="text" prepend-icon="mdi-arrow-left" @click="goBack">返回探索</VBtn>
      <div class="detail-toolbar__actions">
        <VBtn
          v-if="followedSeries"
          variant="tonal"
          size="small"
          prepend-icon="mdi-check"
          :to="{ path: '/manga/detail', query: { id: followedSeries } }"
        >
          已追更，查看系列
        </VBtn>
        <VBtn
          v-else-if="detail?.title"
          color="primary"
          variant="tonal"
          size="small"
          prepend-icon="mdi-bell-outline"
          @click="followOpen = true"
        >
          一键追更
        </VBtn>
        <VBtn
          v-if="detail?.title"
          color="primary"
          variant="flat"
          size="small"
          prepend-icon="mdi-magnify"
          @click="searchManga()"
        >
          搜索该漫画资源
        </VBtn>
        <VBtn
          v-if="detail?.source_url"
          variant="tonal"
          size="small"
          prepend-icon="mdi-open-in-new"
          @click="openSource(detail.source_url)"
        >
          在 {{ sourceLabel }} 查看
        </VBtn>
      </div>
    </div>

    <!-- 与真实三栏头部及简介等高的骨架屏 -->
    <VCard v-if="loading" class="detail-card" variant="outlined" aria-label="加载漫画详情">
      <div class="detail-hero">
        <div class="detail-cover mp-cover-frame detail-skel-block" />
        <div class="detail-info">
          <div class="detail-skel-line detail-skel-line--title mb-3" />
          <div class="detail-skel-line mb-3" style="inline-size: 60%" />
          <div class="detail-skel-line mb-3" style="inline-size: 36%" />
          <div class="detail-skel-line mb-3" style="inline-size: 78%" />
          <div class="detail-skel-line mb-3" style="inline-size: 66%" />
          <div class="detail-skel-line mb-3" style="inline-size: 56%" />
          <div class="detail-skel-line" style="inline-size: 50%" />
        </div>
        <div class="detail-score-card detail-score-card--skeleton">
          <div class="detail-skel-line detail-skel-line--score mb-3" />
          <div v-for="n in 5" :key="n" class="detail-skel-line mb-2" style="block-size: 0.65rem" />
        </div>
      </div>
      <VDivider />
      <div class="detail-section">
        <div class="detail-skel-line mb-2" />
        <div class="detail-skel-line mb-2" style="inline-size: 92%" />
        <div class="detail-skel-line" style="inline-size: 68%" />
      </div>
    </VCard>

    <VAlert v-else-if="error" type="error" variant="tonal" class="mb-4">
      <div class="d-flex align-center justify-space-between ga-4 flex-wrap">
        <span>{{ error }}</span>
        <VBtn size="small" variant="tonal" prepend-icon="mdi-refresh" @click="loadDetail">重试</VBtn>
      </div>
    </VAlert>

    <template v-else-if="detail">
      <VCard class="detail-card" variant="outlined">
        <div class="detail-hero">
          <div
            v-if="coverSrc(detail.cover_url)"
            class="detail-hero__backdrop"
            :style="{ backgroundImage: `url(${coverSrc(detail.cover_url)})` }"
            aria-hidden="true"
          />
          <div class="detail-hero__veil" aria-hidden="true" />

          <div class="detail-cover mp-cover-frame">
            <VImg v-if="coverSrc(detail.cover_url)" :src="coverSrc(detail.cover_url)" :alt="detail.title" cover>
              <template #placeholder>
                <div class="cover-fallback"><VIcon icon="mdi-image-loading-outline" size="40" /></div>
              </template>
              <template #error>
                <div class="cover-fallback"><VIcon icon="mdi-image-off-outline" size="40" /></div>
              </template>
            </VImg>
            <div v-else class="cover-fallback">
              <VIcon icon="mdi-book-open-page-variant-outline" size="48" />
            </div>
          </div>

          <div class="detail-info">
            <div class="detail-title-row">
              <h1 class="detail-title">{{ detail.title || '未知标题' }}</h1>
              <span
                v-for="badge in detail.badges"
                :key="badge"
                class="detail-badge"
                :class="{
                  'detail-badge--age': badge === 'R15' || badge === 'R18',
                  'detail-badge--hd': badge === 'HD',
                }"
              >
                {{ badge }}
              </span>
            </div>

            <p v-if="detail.alt_titles?.length" class="detail-alt-titles">
              {{ detail.alt_titles.join('　') }}
            </p>

            <div class="detail-meta-line detail-author-line">
              <span class="meta-label">作者：</span>
              <template v-if="detail.authors?.length">
                <button
                  v-for="(author, idx) in detail.authors"
                  :key="`${author}-${idx}`"
                  type="button"
                  class="author-link"
                  @click="searchManga(author)"
                >
                  {{ author }}
                </button>
              </template>
              <span v-else class="meta-muted">未知作者</span>
            </div>

            <div v-if="basicFacts.length" class="detail-meta-line">
              <span v-for="fact in basicFacts" :key="fact.label" class="meta-pair">
                <span class="meta-label">{{ fact.label }}：</span>
                <span class="meta-value num">{{ fact.value }}</span>
              </span>
            </div>

            <div v-if="editionFacts.length" class="detail-meta-line">
              <span v-for="fact in editionFacts" :key="fact.label" class="meta-pair">
                <span class="meta-label">{{ fact.label }}：</span>
                <span class="meta-value">{{ fact.value }}</span>
              </span>
            </div>

            <div v-if="statItems.length" class="detail-meta-line detail-stats-line">
              <span v-for="stat in statItems" :key="stat.label" class="meta-pair">
                <span class="meta-label">{{ stat.label }}：</span>
                <span class="meta-value num">{{ stat.value }}</span>
              </span>
            </div>

            <div v-if="categoryList.length" class="detail-categories">
              <span class="meta-label">分类：</span>
              <div class="category-list">
                <span v-for="cat in categoryList" :key="cat.name" class="category-item">
                  <span>{{ cat.name }}</span>
                  <small v-if="cat.count != null" class="category-count num">({{ cat.count }})</small>
                </span>
              </div>
            </div>
          </div>

          <!-- 右侧评分与星级分布（仅展示站点真实返回的评分数据） -->
          <div v-if="detail.score != null || ratingBars.length" class="detail-score-card">
            <div class="score-head">
              <div v-if="detail.score != null" class="score-value num">
                <strong>{{ formatScore(detail.score) }}</strong>
                <span>分</span>
              </div>
              <div class="score-meta">
                <div v-if="detail.score != null" class="score-stars" :aria-label="`评分 ${formatScore(detail.score)} / 10`">
                  <span class="stars-bg" aria-hidden="true">★★★★★</span>
                  <span class="stars-fg" :style="{ width: `${starFillPct}%` }" aria-hidden="true">★★★★★</span>
                </div>
                <span v-if="detail.rating_count != null" class="score-count num">
                  {{ formatCount(detail.rating_count) }}人评价
                </span>
              </div>
            </div>

            <div v-if="ratingBars.length" class="score-bars">
              <div v-for="row in ratingBars" :key="row.star" class="score-bar-row">
                <span class="bar-label num">{{ row.star }} 星</span>
                <div class="bar-track" aria-hidden="true">
                  <span :style="{ width: `${Math.min(100, Math.max(0, row.percent))}%` }" />
                </div>
                <span class="bar-pct num">{{ Math.round(row.percent) }}%</span>
              </div>
            </div>
          </div>
        </div>

        <VDivider />

        <div class="detail-section">
          <p v-if="detail.description" class="detail-description">{{ detail.description }}</p>
          <p v-else class="text-body-2 text-medium-emphasis mb-0">暂无简介</p>
        </div>

        <template v-if="detail.relations?.length">
          <VDivider />
          <div class="detail-section">
            <h2 class="text-subtitle-1 font-weight-bold mb-3">关联作品</h2>
            <div class="d-flex flex-wrap gap-2">
              <VChip
                v-for="rel in detail.relations"
                :key="`${rel.id}-${rel.relation}`"
                variant="tonal"
                color="primary"
                class="cursor-pointer"
                :prepend-icon="rel.explore_source ? 'mdi-book-open-variant' : 'mdi-open-in-new'"
                @click="openRelation(rel)"
              >
                <span class="me-1 font-weight-bold">[{{ rel.relation }}]</span>
                <span>{{ rel.title }}</span>
                <span v-if="rel.type_label" class="ms-1 text-caption opacity-75">· {{ rel.type_label }}</span>
              </VChip>
            </div>
          </div>
        </template>
      </VCard>
    </template>

    <p v-else class="text-body-2 text-medium-emphasis pa-6 text-center">未找到漫画信息</p>

    <VDialog v-model="followOpen" max-width="460">
      <VCard>
        <VCardTitle>追更《{{ detail?.title }}》</VCardTitle>
        <VCardText>
          <p class="text-body-2 mb-4">
            加入后每 6 小时在已配置的站点搜索一次。书库中没有这部作品时会先建立系列，下载入库后自动归入。
          </p>
          <VSelect
            v-model="followKind"
            label="追更单位"
            :items="[
              { title: '单行本', value: 'volume' },
              { title: '连载话', value: 'chapter' },
            ]"
            density="compact"
            hide-details
          />
          <VSwitch
            v-model="followDownload"
            label="找到匹配资源后自动下载"
            color="warning"
            density="compact"
            hide-details
            class="mt-2"
          />
          <VAlert v-if="followError" type="error" variant="tonal" density="compact" class="mt-3">{{ followError }}</VAlert>
        </VCardText>
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" @click="followOpen = false">取消</VBtn>
          <VBtn color="primary" variant="flat" :loading="following" @click="follow">开始追更</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </div>
</template>

<style scoped>
.explore-detail-page {
  max-inline-size: 1180px;
  margin-inline: auto;
  padding-block-end: 2.5rem;
}

.detail-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-block-end: 1rem;
}

.detail-toolbar__actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.detail-card {
  border-radius: 1rem;
  overflow: hidden;
}

.detail-hero {
  position: relative;
  display: grid;
  grid-template-columns: 210px minmax(0, 1fr) 256px;
  gap: 1.5rem 1.75rem;
  align-items: start;
  padding: 1.75rem;
  overflow: hidden;
}

.detail-hero__backdrop {
  position: absolute;
  inset: -24px;
  background-size: cover;
  background-position: center;
  filter: blur(26px) saturate(1.15);
  opacity: 0.22;
  pointer-events: none;
}

.detail-hero__veil {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    90deg,
    rgba(var(--v-theme-surface), 0.72) 0%,
    rgba(var(--v-theme-surface), 0.62) 55%,
    rgba(var(--v-theme-surface), 0.8) 100%
  );
  pointer-events: none;
}

.detail-cover,
.detail-info,
.detail-score-card {
  position: relative;
  z-index: 1;
}

.detail-cover {
  inline-size: 210px;
  border-radius: 0.5rem;
  overflow: hidden;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.26);
}

.detail-cover :deep(.v-img) {
  inline-size: 100%;
  block-size: 100%;
}

.detail-info {
  min-inline-size: 0;
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
}

.detail-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}

.detail-title {
  margin: 0;
  font-size: clamp(var(--mp-text-display), 2.4vw, var(--mp-text-hero));
  font-weight: 700;
  line-height: 1.25;
}

.detail-badge {
  display: inline-flex;
  align-items: center;
  padding: 0.14rem 0.48rem;
  border-radius: 4px;
  font-size: var(--mp-text-caption);
  font-weight: 700;
  line-height: 1.3;
  color: #fff;
  background: #2f6db5;
}

.detail-badge--age {
  background: #c93c62;
}

.detail-badge--hd {
  background: #b51f5a;
}

.detail-alt-titles {
  margin: 0;
  font-size: var(--mp-text-body);
  line-height: 1.45;
  color: rgba(var(--v-theme-on-surface), 0.72);
}

.detail-meta-line {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.3rem 1.2rem;
  font-size: var(--mp-text-body);
  line-height: 1.6;
}

.detail-author-line {
  gap: 0.2rem 0.65rem;
}

.detail-stats-line {
  margin-top: 0.1rem;
}

.meta-pair {
  display: inline-flex;
  align-items: baseline;
}

.meta-label {
  color: rgba(var(--v-theme-on-surface), 0.62);
  flex-shrink: 0;
}

.meta-value {
  color: rgba(var(--v-theme-on-surface), 0.94);
  font-weight: 500;
}

.meta-muted {
  color: rgba(var(--v-theme-on-surface), 0.55);
}

.author-link {
  border: 0;
  background: transparent;
  padding: 0;
  font: inherit;
  color: rgb(var(--v-theme-primary));
  cursor: pointer;
  text-decoration: underline;
  text-decoration-color: rgba(var(--v-theme-primary), 0.35);
  text-underline-offset: 0.2em;
}

.author-link:hover,
.author-link:focus-visible {
  text-decoration-color: rgb(var(--v-theme-primary));
}

.detail-categories {
  display: flex;
  align-items: baseline;
  gap: 0.15rem;
  margin-top: 0.15rem;
  font-size: var(--mp-text-body);
}

.category-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem 0.9rem;
}

.category-item {
  display: inline-flex;
  align-items: baseline;
  gap: 0.18rem;
  color: rgba(var(--v-theme-on-surface), 0.9);
}

.category-count {
  font-size: var(--mp-text-caption);
  color: rgba(var(--v-theme-on-surface), 0.55);
}

/* 右侧评分面板 */
.detail-score-card {
  padding: 1rem 1.1rem;
  border-radius: 0.75rem;
  background: rgba(var(--v-theme-surface), 0.78);
  backdrop-filter: blur(8px);
}

.score-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.score-value {
  display: inline-flex;
  align-items: baseline;
  gap: 0.18rem;
  line-height: 1;
}

.score-value strong {
  font-size: var(--mp-text-hero);
  font-weight: 700;
  letter-spacing: -0.02em;
}

.score-value span {
  font-size: var(--mp-text-body);
  color: rgba(var(--v-theme-on-surface), 0.68);
}

.score-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 0.25rem;
}

.score-stars {
  position: relative;
  display: inline-block;
  font-size: var(--mp-text-body);
  line-height: 1;
  letter-spacing: 0.06em;
}

.stars-bg {
  color: rgba(var(--v-theme-on-surface), 0.2);
}

.stars-fg {
  position: absolute;
  inset-block: 0;
  inset-inline-start: 0;
  overflow: hidden;
  white-space: nowrap;
  color: #f59e0b;
}

.score-count {
  font-size: var(--mp-text-caption);
  color: rgba(var(--v-theme-on-surface), 0.68);
}

.score-bars {
  display: flex;
  flex-direction: column;
  gap: 0.42rem;
  margin-top: 0.85rem;
}

.score-bar-row {
  display: grid;
  grid-template-columns: 2.6rem minmax(0, 1fr) 2.5rem;
  align-items: center;
  gap: 0.45rem;
  font-size: var(--mp-text-caption);
}

.bar-label {
  color: rgba(var(--v-theme-on-surface), 0.72);
}

.bar-track {
  block-size: 0.72rem;
  border-radius: 3px;
  background: rgba(var(--v-theme-on-surface), 0.08);
  overflow: hidden;
}

.bar-track span {
  display: block;
  block-size: 100%;
  background: #f5a352;
  border-radius: inherit;
}

.bar-pct {
  text-align: end;
  color: rgba(var(--v-theme-on-surface), 0.72);
}

/* 简介区 */
.detail-section {
  padding: 1.6rem 1.75rem 1.8rem;
}

.detail-description {
  margin: 0;
  white-space: pre-wrap;
  line-height: 1.95;
  font-size: var(--mp-text-title);
  color: rgba(var(--v-theme-on-surface), 0.9);
}

/* 骨架屏 */
.detail-skel-block {
  background: var(--mp-tone-soft);
}

.detail-skel-line {
  block-size: 0.95rem;
  border-radius: 3px;
  background: var(--mp-tone-soft);
}

.detail-skel-line--title {
  block-size: 1.9rem;
  inline-size: 62%;
}

.detail-skel-line--score {
  block-size: 2rem;
  inline-size: 55%;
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

.num {
  font-variant-numeric: tabular-nums;
}

@media (max-width: 960px) {
  .detail-hero {
    grid-template-columns: 180px minmax(0, 1fr);
  }

  .detail-cover {
    inline-size: 180px;
  }

  .detail-score-card {
    grid-column: 1 / -1;
  }
}

@media (max-width: 680px) {
  .detail-hero {
    grid-template-columns: minmax(0, 1fr);
    justify-items: center;
    padding: 1.25rem;
  }

  .detail-cover {
    inline-size: 170px;
  }

  .detail-info,
  .detail-score-card {
    inline-size: 100%;
  }

  .detail-section {
    padding: 1.25rem;
  }
}
</style>
