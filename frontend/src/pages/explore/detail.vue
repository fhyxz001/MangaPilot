<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { exploreApi, type ExploreComicDetail } from '@/api/manga'
import { getApiErrorMessage } from '@/api'

const route = useRoute()
const router = useRouter()

const comicId = computed(() => String(route.query.id || ''))
const detail = ref<ExploreComicDetail | null>(null)
const loading = ref(false)
const error = ref('')

function coverSrc(url?: string | null): string {
  if (!url) return ''
  return url.startsWith('/api/') ? url : exploreApi.imageUrl(url)
}

function formatScore(score?: number | null): string {
  if (score === null || score === undefined || Number.isNaN(Number(score))) return '暂无评分'
  return Number(score).toFixed(1)
}

async function loadDetail() {
  if (!comicId.value) {
    error.value = '缺少漫画 ID'
    return
  }
  loading.value = true
  error.value = ''
  try {
    detail.value = await exploreApi.detail(comicId.value)
  } catch (cause) {
    detail.value = null
    error.value = getApiErrorMessage(cause) || '加载漫画详情失败，请检查 Cookie 设置后重试'
  } finally {
    loading.value = false
  }
}

function goBack() {
  router.push('/explore')
}

function openSource(url?: string) {
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
}

function searchManga() {
  const keyword = String(detail.value?.title || '').trim()
  if (!keyword) return
  router.push({ path: '/resource', query: { keyword } })
}

watch(comicId, () => {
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
          v-if="detail?.title"
          color="primary"
          variant="flat"
          size="small"
          prepend-icon="mdi-magnify"
          @click="searchManga"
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
          在 kzz.moe 查看
        </VBtn>
      </div>
    </div>

    <VCard v-if="loading" class="detail-card" variant="outlined" aria-label="加载漫画详情">
      <div class="detail-hero">
        <div class="detail-cover mp-cover-frame detail-skel-block" />
        <div class="detail-info">
          <div class="detail-skel-line detail-skel-line--title mb-4" />
          <div class="detail-skel-line mb-3" style="inline-size: 55%" />
          <div class="detail-skel-line mb-3" style="inline-size: 40%" />
          <div class="detail-skel-line mb-3" style="inline-size: 48%" />
          <div class="detail-skel-line" style="inline-size: 70%" />
        </div>
      </div>
      <VDivider />
      <div class="detail-section">
        <div class="detail-skel-line mb-2" />
        <div class="detail-skel-line mb-2" style="inline-size: 88%" />
        <div class="detail-skel-line" style="inline-size: 62%" />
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
            <h1 class="text-h5 font-weight-bold mb-2">{{ detail.title || '未知标题' }}</h1>

            <p
              v-if="detail.status || detail.language || detail.region"
              class="text-body-2 text-medium-emphasis mb-4"
            >
              {{ [detail.status, detail.language, detail.region].filter(Boolean).join(' · ') }}
            </p>

            <div class="detail-field">
              <span class="detail-field__label">作者</span>
              <span class="detail-field__value">
                {{ detail.authors?.length ? detail.authors.join(' / ') : '未知作者' }}
              </span>
            </div>
            <div class="detail-field">
              <span class="detail-field__label">评分</span>
              <span class="detail-field__value">
                {{
                  detail.score !== null && detail.score !== undefined ? `${formatScore(detail.score)} 分` : '暂无评分'
                }}
              </span>
            </div>
            <div class="detail-field">
              <span class="detail-field__label">漫画 ID</span>
              <span class="detail-field__value">{{ detail.comic_id }}</span>
            </div>
            <div v-if="detail.categories?.length" class="detail-field">
              <span class="detail-field__label">分类</span>
              <span class="detail-field__value">{{ detail.categories.join(' / ') }}</span>
            </div>
          </div>
        </div>

        <VDivider />

        <div class="detail-section">
          <h2 class="text-subtitle-1 font-weight-bold mb-3">简介</h2>
          <p v-if="detail.description" class="detail-description">{{ detail.description }}</p>
          <p v-else class="text-body-2 text-medium-emphasis">暂无简介</p>
        </div>
      </VCard>
    </template>

    <p v-else class="text-body-2 text-medium-emphasis pa-6 text-center">未找到漫画信息</p>
  </div>
</template>

<style scoped>
.explore-detail-page {
  max-inline-size: 1080px;
  margin-inline: auto;
  padding-block-end: 2rem;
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
  display: flex;
  gap: 1.5rem;
  padding: 1.5rem;
}

.detail-cover {
  flex: 0 0 220px;
  inline-size: 220px;
  align-self: flex-start;
}

.detail-cover :deep(.v-img) {
  inline-size: 100%;
  block-size: 100%;
}

.detail-info {
  flex: 1;
  min-inline-size: 0;
}

.detail-skel-block {
  background: var(--mp-tone-soft);
}

.detail-skel-line {
  block-size: 0.95rem;
  border-radius: 3px;
  background: var(--mp-tone-soft);
}

.detail-skel-line--title {
  block-size: 1.85rem;
  inline-size: 62%;
}

.detail-field {
  display: flex;
  align-items: flex-start;
  gap: 0.75rem;
  padding-block: 0.35rem;
  font-size: 0.9rem;
}

.detail-field__label {
  flex: 0 0 4.5rem;
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.detail-field__value {
  flex: 1;
  min-inline-size: 0;
  word-break: break-word;
}

.detail-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
}

.detail-section {
  padding: 1.5rem;
}

.detail-description {
  white-space: pre-wrap;
  line-height: 1.75;
  font-size: 0.92rem;
  color: rgba(var(--v-theme-on-surface), 0.85);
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

@media (max-width: 720px) {
  .detail-hero {
    flex-direction: column;
    align-items: center;
    padding: 1.25rem;
  }

  .detail-cover {
    flex-basis: auto;
    inline-size: 180px;
  }

  .detail-info {
    inline-size: 100%;
  }
}
</style>
