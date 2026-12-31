<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { doujinApi } from '@/api/doujin'
import DoujinWorkDetail from '@/components/manga/DoujinWorkDetail.vue'
import { toWork, type Work } from '@/components/manga/doujin'

const route = useRoute()
const router = useRouter()
const workId = computed(() => Number(route.query.id || 0))
const work = ref<Work>()
const loading = ref(false)
const error = ref('')

async function load() {
  const id = workId.value
  if (!Number.isSafeInteger(id) || id <= 0) {
    work.value = undefined
    error.value = '无效的作品编号'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const raw = await doujinApi.detail(id)
    work.value = toWork(raw) ?? {
      id: raw.id,
      title: raw.title || `作品 ${raw.id}`,
      author: raw.author || '未知作者',
      page_count: raw.page_count ?? 0,
      file_size: raw.file_size ?? 0,
      file_path: raw.file_path ?? '',
      availability: raw.availability ?? 'available',
      is_corrupt: raw.is_corrupt,
      cover_url: raw.cover_url?.startsWith('/api/') ? raw.cover_url : null,
      favorite: raw.favorite,
      finished: raw.finished,
      page: raw.page,
      rating: raw.rating,
      tags: raw.tags,
      title_source: raw.title_source,
      title_locked: raw.title_locked,
      originals: raw.originals,
      series_id: raw.series_id,
    }
  } catch {
    work.value = undefined
    error.value = '无法读取作品详情，请返回同人志书架后重试。'
  } finally {
    loading.value = false
  }
}

function goBack() {
  const prev = router.options.history.state.back
  if (typeof prev === 'string' && /^\/manga\/doujin(?:\?|#|$)/.test(prev)) router.back()
  else void router.push('/manga/doujin')
}

function onSearch(q: string) {
  void router.push({ path: '/manga/doujin', query: q ? { q } : undefined })
}

function onRead(target: Work) {
  if (target.availability !== 'available' || target.is_corrupt) return
  void router.push({ path: '/manga/reader', query: { id: String(target.id), source: 'doujin' } })
}

watch(workId, load)
onMounted(load)
</script>

<template>
  <section class="doujin-detail-page pa-2 pa-md-4">
    <VBtn variant="text" prepend-icon="mdi-arrow-left" class="mb-3" @click="goBack">返回同人志</VBtn>
    <VCard v-if="loading && !work" class="pa-5 detail-skel" aria-label="加载同人志详情">
      <div class="detail-skel__cover mp-cover-frame" />
      <div class="detail-skel__info">
        <div class="detail-skel__line detail-skel__line--title" />
        <div class="detail-skel__line" style="inline-size: 60%" />
        <div class="detail-skel__line" style="inline-size: 40%" />
        <div class="detail-skel__line detail-skel__line--btn" />
      </div>
    </VCard>
    <VAlert v-else-if="error" type="error" variant="tonal">
      {{ error }}
      <VBtn variant="text" size="small" @click="load">重试</VBtn>
    </VAlert>
    <DoujinWorkDetail
      v-else-if="work"
      :key="work.id"
      :work="work"
      is-page
      @close="goBack"
      @search="onSearch"
      @read="onRead"
      @refresh="load"
    />
  </section>
</template>

<style scoped>
.doujin-detail-page {
  max-inline-size: 860px;
  margin-inline: auto;
}
.detail-skel {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
}
.detail-skel__cover {
  inline-size: min(100%, 190px);
  background: var(--mp-tone-soft);
}
.detail-skel__info {
  flex: 1 1 200px;
  display: grid;
  gap: 12px;
  align-content: start;
}
.detail-skel__line {
  block-size: 0.95rem;
  border-radius: 3px;
  background: var(--mp-tone-soft);
}
.detail-skel__line--title {
  block-size: 1.75rem;
  inline-size: 72%;
}
.detail-skel__line--btn {
  block-size: 2.25rem;
  inline-size: 8rem;
}
</style>
