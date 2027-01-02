<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getApiErrorMessage } from '@/api'
import { mangaSuwayomiApi as api } from '@/api/mangaSuwayomi'
import { useReaderTools } from '@/composables/useReaderTools'

const route = useRoute()
const router = useRouter()
const mangaId = computed(() => Number(route.query.mangaId || 0))
const chapterId = computed(() => Number(route.query.chapterId || 0))
const title = computed(() => String(route.query.title || '在线章节阅读'))
const pages = ref<{ index: number; url: string }[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const broken = ref(new Set<number>())
// 页首的工具栏占自己的位置，不遮挡图片，收起反而留白。
const atTop = ref(true)
let lastTop = 0
const { tools, showTools, toggleTools, stopTools, scrolled, toolsListeners } = useReaderTools({
  bars: '.reader-bar',
  held: () => loading.value || saving.value || !!error.value || atTop.value,
  bottomEdge: () => false,
})

async function loadPages() {
  const cid = chapterId.value
  if (!Number.isSafeInteger(cid) || cid <= 0) {
    error.value = '缺少有效的章节编号'
    return
  }
  loading.value = true
  error.value = ''
  broken.value.clear()
  try {
    const result = await api.getChapterPages(cid)
    pages.value = result.pages || []
    if (!pages.value.length) error.value = '本章暂无可读图片'
  } catch (err) {
    error.value = getApiErrorMessage(err) || '章节加载失败'
  } finally {
    loading.value = false
  }
}

function goBack() {
  if (typeof router.options.history.state.back === 'string' && router.options.history.state.back.includes('/manga/suwayomi/detail')) {
    router.back()
  } else if (mangaId.value > 0) {
    void router.replace({ path: '/manga/suwayomi/detail', query: { id: String(mangaId.value) } })
  } else {
    void router.replace('/manga/suwayomi?tab=library')
  }
}

async function finish() {
  if (!pages.value.length || saving.value) return
  saving.value = true
  error.value = ''
  try {
    await api.updateProgress(chapterId.value, {
      is_read: true,
      last_page_read: pages.value[pages.value.length - 1].index,
    })
    goBack()
  } catch (err) {
    error.value = getApiErrorMessage(err) || '阅读状态同步失败，请重试'
  } finally {
    saving.value = false
  }
}

function onScroll() {
  const top = Math.max(0, window.scrollY)
  atTop.value = top < 48
  // 本页没有提示条，往回滚动时直接显示工具栏。
  if (top < lastTop) showTools()
  lastTop = top
  scrolled(top)
}

function start() {
  window.addEventListener('scroll', onScroll, { passive: true })
  showTools()
}

function stop() {
  window.removeEventListener('scroll', onScroll)
  stopTools()
}

watch(chapterId, loadPages)
onMounted(loadPages)
onMounted(start)
onActivated(start)
onDeactivated(stop)
onBeforeUnmount(stop)
</script>

<template>
  <section class="suwayomi-reader" v-on="toolsListeners">
    <VToolbar density="compact" class="reader-bar" :class="{ tucked: !(tools || atTop) }">
      <VBtn icon="mdi-arrow-left" aria-label="返回漫画详情" @click="goBack" />
      <VToolbarTitle :title="title">{{ title }}</VToolbarTitle>
      <VBtn
        variant="tonal"
        color="primary"
        class="me-2"
        :disabled="!pages.length"
        :loading="saving"
        @click="finish"
        >读完并同步</VBtn
      >
    </VToolbar>
    <VAlert v-if="error" type="error" variant="tonal" density="compact" class="ma-3">
      {{ error }}
      <VBtn v-if="!pages.length" variant="text" size="small" @click="loadPages">重试</VBtn>
    </VAlert>
    <div v-if="loading" class="py-16 text-center"><VProgressCircular indeterminate /></div>
    <div v-else class="reader-pages">
      <div v-for="(page, i) in pages" :key="page.index">
        <div v-if="broken.has(page.index)" class="py-8 text-center">
          第 {{ i + 1 }} 页加载失败
          <VBtn variant="tonal" size="small" @click="broken.delete(page.index)">重试</VBtn>
        </div>
        <img
          v-else
          :src="page.url"
          :alt="`第 ${i + 1} 页`"
          :loading="i ? 'lazy' : 'eager'"
          @click="toggleTools"
          @error="broken.add(page.index)"
        />
      </div>
      <div v-if="pages.length" class="text-center py-6">
        <VBtn color="primary" :loading="saving" @click="finish">读完并同步</VBtn>
      </div>
    </div>
  </section>
</template>

<style scoped>
.suwayomi-reader {
  min-block-size: 100vh;
  background: var(--mp-muted);
}
.reader-bar {
  position: sticky;
  inset-block-start: 0;
  z-index: 2;
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}
/* 只做透明处理，键盘焦点进入时仍能重新唤出。 */
.reader-bar.tucked {
  opacity: 0;
  pointer-events: none;
  transform: translateY(-12px);
}
@media (prefers-reduced-motion: reduce) {
  .reader-bar {
    transition: none;
  }
}
.reader-pages {
  max-inline-size: 60rem;
  margin-inline: auto;
}
.reader-pages img {
  display: block;
  inline-size: 100%;
  min-block-size: 4rem;
}
</style>
