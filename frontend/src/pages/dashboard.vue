<script setup lang="ts">
import { mangaApi, type MangaSeries } from '@/api/manga'
import { mangaU115Api, type U115IndexSeries } from '@/api/mangaU115'
import {
  mapSeriesToShelfBook,
  mapU115IndexToShelfBook,
  type ShelfBookData,
  type ShelfLayoutMode,
  type ShelfSource,
  type StageMood,
  type WavePreset,
} from '@/components/manga3d/types'
import { globalLoadingStateManager } from '@/utils/loadingStateManager'

import MangaDashboardView from '@/views/dashboard/MangaDashboardView.vue'

const MangaShelf3D = defineAsyncComponent(() => import('@/components/manga3d/MangaShelf3D.vue'))
const ClassicDashboardView = defineAsyncComponent(() => import('@/views/dashboard/ClassicDashboardView.vue'))

const router = useRouter()

const STAGE_MOOD_KEY = 'mp-3d-stage-mood-v2'
const LAYOUT_MODE_KEY = 'mp-3d-layout-mode'
const WAVE_PRESET_KEY = 'mp-3d-wave-preset'
const SOURCE_KEY = 'mp-3d-source'

function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const val = localStorage.getItem(key)
    if (val && (allowed as readonly string[]).includes(val)) return val as T
  } catch {
    // 忽略隐私模式读取失败
  }
  return fallback
}

const viewMode = ref<'library' | '3d' | 'classic'>('library')
const isTheater = ref(false)
const isStagePaused = ref(false)

const layoutMode = ref<ShelfLayoutMode>(readStored(LAYOUT_MODE_KEY, ['gallery', 'spine', 'arc'], 'gallery'))
const shelfSource = ref<ShelfSource>(readStored(SOURCE_KEY, ['local', '115'], 'local'))
const stageMood = ref<StageMood>(readStored(STAGE_MOOD_KEY, ['obsidian', 'alabaster'], 'alabaster'))
const wavePreset = ref<WavePreset>(readStored(WAVE_PRESET_KEY, ['gentle', 'dramatic', 'surge'], 'dramatic'))

const hoveredBook = ref<ShelfBookData | null>(null)

const librarySeries = ref<MangaSeries[]>([])
const cloudSeries = ref<U115IndexSeries[]>([])
const displayBooks = computed(() =>
  shelfSource.value === '115'
    ? cloudSeries.value.map(mapU115IndexToShelfBook)
    : librarySeries.value.map(mapSeriesToShelfBook),
)
const libraryLoading = ref(false)
const libraryFailed = ref(false)
let requestId = 0

const sourceOptions: Array<{ value: ShelfSource; label: string; icon: string }> = [
  { value: 'local', label: '本地', icon: 'mdi-bookshelf' },
  { value: '115', label: '115 云', icon: 'mdi-cloud-outline' },
]

const layoutOptions: Array<{ value: ShelfLayoutMode; label: string; icon: string }> = [
  { value: 'gallery', label: '展廊', icon: 'mdi-view-carousel-outline' },
  { value: 'spine', label: '书脊', icon: 'mdi-bookshelf' },
  { value: 'arc', label: '弧形', icon: 'mdi-panorama-horizontal-outline' },
]

watch(layoutMode, val => {
  try {
    localStorage.setItem(LAYOUT_MODE_KEY, val)
  } catch {
    // ignore
  }
})

watch(stageMood, val => {
  try {
    localStorage.setItem(STAGE_MOOD_KEY, val)
  } catch {
    // ignore
  }
})

watch(shelfSource, val => {
  try {
    localStorage.setItem(SOURCE_KEY, val)
  } catch {
    // ignore
  }
  if (viewMode.value === '3d') void loadMangaLibrary()
})

function showShelf() {
  viewMode.value = '3d'
  void loadMangaLibrary()
}

async function loadMangaLibrary() {
  // 从详情页返回或重新进入展厅时，只显示最新一次请求对应的馆藏。
  const request = ++requestId
  libraryLoading.value = true
  libraryFailed.value = false
  hoveredBook.value = null
  try {
    if (shelfSource.value === '115') {
      const res = await mangaU115Api.listIndexSeries({ page: 1, count: 48, sort: 'updated_at' })
      if (!Array.isArray(res.items)) throw new Error('115 索引响应不完整')
      if (request === requestId) cloudSeries.value = res.items
    } else {
      const seriesRes = await mangaApi.listSeries({ page: 1, count: 24, sort: 'updated_at' })
      if (!Array.isArray(seriesRes.items)) throw new Error('书架响应不完整')
      if (request === requestId) librarySeries.value = seriesRes.items
    }
  } catch {
    if (request === requestId) libraryFailed.value = true
  } finally {
    if (request === requestId) libraryLoading.value = false
  }
}

function handleHoverChange(book: ShelfBookData | null) {
  hoveredBook.value = book
}

async function handleSelectBook(book: ShelfBookData) {
  if (book.source === '115') {
    if (book.cloudBookId && book.cloudCid) {
      await router.push({
        path: '/manga/reader',
        query: { id: String(book.cloudBookId), source: '115', cid: book.cloudCid },
      })
      return
    }
    await router.push('/manga/115')
    return
  }
  try {
    const detail = await mangaApi.getSeriesDetail(book.seriesId)
    const readable = detail.items.find(item => !item.missing && !item.is_corrupt && item.availability === 'available')
    if (readable) {
      await router.push({ path: '/manga/reader', query: { id: String(readable.id) } })
      return
    }
  } catch {
    // 无详情或无可读卷时回退到详情页
  }
  await router.push({ path: '/manga/detail', query: { id: String(book.seriesId) } })
}

function toggleMood() {
  stageMood.value = stageMood.value === 'obsidian' ? 'alabaster' : 'obsidian'
}

function toggleTheater() {
  isTheater.value = !isTheater.value
}

function openDashboard() {
  isTheater.value = false
  viewMode.value = 'library'
}

function openLibrary() {
  isTheater.value = false
  router.push(shelfSource.value === '115' ? '/manga/115' : '/manga')
}

function handleGlobalKeydown(e: KeyboardEvent) {
  if (viewMode.value !== '3d' || isStagePaused.value) return
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return

  if (e.key === 'Escape') {
    isTheater.value = false
  } else if (e.key === 'f' || e.key === 'F') {
    if (
      !e.ctrlKey &&
      !e.metaKey &&
      !e.altKey &&
      displayBooks.value.length &&
      !libraryLoading.value &&
      !libraryFailed.value
    ) {
      isTheater.value = !isTheater.value
    }
  }
}

onMounted(() => {
  globalLoadingStateManager.setLoadingState('dashboard-initial-content', false)
  window.addEventListener('keydown', handleGlobalKeydown)
})

onActivated(() => {
  isStagePaused.value = false
  if (viewMode.value === '3d') void loadMangaLibrary()
})

onDeactivated(() => {
  isStagePaused.value = true
  isTheater.value = false
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleGlobalKeydown)
})
</script>

<template>
  <div class="mp-home-root">
    <!-- 全屏时移出带变换的应用布局，避免侧栏和顶栏成为 fixed 的定位参照。 -->
    <Teleport v-if="viewMode === '3d'" to="body" :disabled="!isTheater">
      <section
        class="manga-hero-stage"
        :class="[`manga-hero-stage--${stageMood}`, { 'manga-hero-stage--theater': isTheater }]"
      >
        <VCard v-if="libraryLoading || libraryFailed || !displayBooks.length" class="shelf-status">
          <div role="status">
            <VProgressCircular v-if="libraryLoading" indeterminate color="primary" />
            <VIcon v-else :icon="libraryFailed ? 'mdi-alert-circle-outline' : 'mdi-bookshelf'" size="40" />
            <h2 class="text-h6 mt-3">
              {{
                libraryLoading
                  ? '正在加载书架…'
                  : libraryFailed
                    ? '书架加载失败'
                    : shelfSource === '115'
                      ? '115 云书架索引暂无漫画'
                      : '书架暂无漫画'
              }}
            </h2>
            <p v-if="!libraryLoading && !libraryFailed" class="text-body-2 text-medium-emphasis mt-1">
              {{
                shelfSource === '115'
                  ? '前往 115 云书架配置漫画目录并建立索引后，即可在这里零请求流畅浏览。'
                  : '在本地书架扫描漫画目录后，即可在这里浏览。'
              }}
            </p>
          </div>
          <div class="d-flex flex-wrap justify-center gap-2">
            <VBtn variant="text" @click="openDashboard">返回看板</VBtn>
            <VBtn
              v-if="shelfSource === '115'"
              variant="outlined"
              @click="shelfSource = 'local'"
              >切换本地书架</VBtn
            >
            <VBtn
              v-else
              variant="outlined"
              @click="shelfSource = '115'"
              >切换 115 云书架</VBtn
            >
            <VBtn v-if="libraryFailed" color="primary" @click="loadMangaLibrary">重试</VBtn>
            <VBtn v-else-if="!libraryLoading" color="primary" @click="openLibrary">
              {{ shelfSource === '115' ? '前往 115 云书架' : '前往本地书架' }}
            </VBtn>
          </div>
        </VCard>
        <template v-else>
          <div class="manga-hero-stage__canvas-wrap">
            <MangaShelf3D
              :key="shelfSource"
              :books="displayBooks"
              :layout-mode="layoutMode"
              :stage-mood="stageMood"
              :wave-preset="wavePreset"
              :paused="isStagePaused"
              @hover-change="handleHoverChange"
              @select="handleSelectBook"
            />
          </div>

          <!-- 极简底部悬浮控制条 -->
          <div class="shelf-floating-bar">
            <div class="shelf-floating-bar__info">
              <Transition name="spotlight-swap" mode="out-in">
                <button
                  v-if="hoveredBook"
                  :key="hoveredBook.id"
                  type="button"
                  class="shelf-caption-pill"
                  @click="handleSelectBook(hoveredBook)"
                >
                  <span class="shelf-caption-vol num">{{ hoveredBook.volumeLabel }}</span>
                  <span class="shelf-caption-title">{{ hoveredBook.title }}</span>
                  <span class="shelf-caption-author">{{ hoveredBook.author }}</span>
                  <span v-if="hoveredBook.rating" class="shelf-caption-rating num"
                    >★ {{ hoveredBook.rating.toFixed(1) }}</span
                  >
                </button>
                <div v-else key="idle" class="shelf-caption-pill">
                  <VIcon icon="mdi-gesture-swipe-horizontal" size="15" />
                  <span>左右拖动浏览 · 点击查看详情</span>
                </div>
              </Transition>
            </div>

            <div class="shelf-floating-bar__controls">
              <div class="dock-segment" role="group" aria-label="书架来源">
                <button
                  v-for="opt in sourceOptions"
                  :key="opt.value"
                  type="button"
                  class="dock-btn"
                  :aria-pressed="shelfSource === opt.value"
                  @click="shelfSource = opt.value"
                >
                  <VIcon :icon="opt.icon" size="14" />
                  <span>{{ opt.label }}</span>
                </button>
              </div>

              <div class="dock-segment" role="group" aria-label="书架布局">
                <button
                  v-for="opt in layoutOptions"
                  :key="opt.value"
                  type="button"
                  class="dock-btn"
                  :aria-pressed="layoutMode === opt.value"
                  @click="layoutMode = opt.value"
                >
                  <VIcon :icon="opt.icon" size="14" />
                  <span>{{ opt.label }}</span>
                </button>
              </div>

              <button
                type="button"
                class="hud-icon-btn"
                :title="stageMood === 'alabaster' ? '切换暗夜胡桃木' : '切换暖白橡木'"
                @click="toggleMood"
              >
                <VIcon :icon="stageMood === 'alabaster' ? 'mdi-weather-night' : 'mdi-white-balance-sunny'" size="16" />
              </button>

              <button
                type="button"
                class="hud-icon-btn"
                :title="isTheater ? '退出全屏 (Esc)' : '全屏沉浸模式 (F)'"
                :aria-pressed="isTheater"
                @click="toggleTheater"
              >
                <VIcon :icon="isTheater ? 'mdi-fullscreen-exit' : 'mdi-fullscreen'" size="16" />
              </button>

              <button type="button" class="hud-pill" aria-label="书架" @click="openLibrary">
                <VIcon icon="mdi-bookshelf" size="14" />
                <span>书架</span>
              </button>

              <button type="button" class="hud-pill" aria-label="看板" @click="openDashboard">
                <VIcon icon="mdi-view-dashboard-outline" size="14" />
                <span>看板</span>
              </button>
            </div>
          </div>
        </template>
      </section>
    </Teleport>

    <MangaDashboardView v-else-if="viewMode === 'library'" @shelf="showShelf" @system="viewMode = 'classic'" />
    <div v-else class="classic-dashboard-wrap">
      <div class="classic-dashboard-banner">
        <button type="button" class="classic-back-btn" @click="openDashboard">
          <VIcon icon="mdi-arrow-left" size="18" />
          <span>返回漫画看板</span>
        </button>
      </div>
      <ClassicDashboardView />
    </div>
  </div>
</template>

<style scoped lang="scss">
.mp-home-root,
.classic-dashboard-wrap {
  inline-size: 100%;
}

.manga-hero-stage {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--mp-border);
  border-radius: 20px;
  block-size: calc(100svh - 6.8rem);
  min-block-size: min(520px, 86svh);
  container-type: inline-size;
  color: var(--mp-fg);
}

.manga-hero-stage--theater {
  position: fixed;
  z-index: 2200;
  border: 0;
  border-radius: 0;
  block-size: 100svh;
  inline-size: 100vw;
  inset: 0;
}

.manga-hero-stage__canvas-wrap {
  position: absolute;
  inset: 0;
}

.shelf-status {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  block-size: 100%;
  padding: 1rem;
  text-align: center;
  gap: 1.25rem;
}

.shelf-floating-bar {
  position: absolute;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  inset-block-end: max(1.25rem, env(safe-area-inset-bottom));
  inset-inline: clamp(1rem, 2.4cqi, 2rem);
  pointer-events: none;
}

.shelf-floating-bar__info {
  min-inline-size: 0;
}

.shelf-floating-bar__controls,
.shelf-caption-pill,
.classic-back-btn {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  border: 1px solid var(--mp-border);
  border-radius: 16px;
  background: rgba(var(--mp-popover-rgb), 0.94);
  color: var(--mp-fg);
  font-size: var(--mp-text-subbody);
  font-weight: 500;
  pointer-events: auto;
}

.shelf-caption-pill,
.classic-back-btn {
  max-inline-size: 100%;
  min-block-size: 46px;
  padding-inline: 1rem;
}

.shelf-floating-bar__controls {
  flex: none;
  gap: 2px;
  padding: 4px;
}

.dock-segment {
  display: flex;
  gap: 2px;
  border-inline-end: 1px solid var(--mp-border);
  margin-inline-end: 4px;
  padding-inline-end: 6px;
}

.dock-btn,
.hud-icon-btn,
.hud-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  border-radius: 12px;
  block-size: 36px;
  color: inherit;
  font-weight: 600;
  min-inline-size: 36px;
  padding-inline: 10px;
  white-space: nowrap;
  transition:
    background-color 0.2s ease,
    color 0.2s ease;
}

.manga-hero-stage button:focus-visible {
  outline: 2px solid var(--mp-ring);
  outline-offset: 1px;
}

.dock-btn:hover,
.hud-icon-btn:hover,
.hud-pill:hover {
  background: var(--mp-border);
}

.dock-btn[aria-pressed='true'] {
  background: var(--mp-fg);
  color: rgb(var(--mp-popover-rgb));
}

.shelf-caption-title,
.shelf-caption-author {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.shelf-caption-title {
  font-weight: 700;
}

.shelf-caption-author {
  max-inline-size: 11em;
}

.shelf-caption-vol,
.shelf-caption-author,
.shelf-caption-rating {
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-caption);
  white-space: nowrap;
}

.spotlight-swap-enter-active,
.spotlight-swap-leave-active {
  transition: opacity 0.12s ease;
}

.spotlight-swap-enter-from,
.spotlight-swap-leave-to {
  opacity: 0;
}

.classic-dashboard-banner {
  display: flex;
  justify-content: flex-end;
  margin-block-end: 0.75rem;
}

@media (max-width: 900px) {
  .manga-hero-stage:not(.manga-hero-stage--theater) {
    block-size: calc(100svh - 8.2rem);
    border-radius: 16px;
  }
}

@container (width < 790px) {
  .shelf-floating-bar {
    flex-direction: column;
    gap: 8px;
    inset-inline: 6px;
    inset-block-end: max(12px, env(safe-area-inset-bottom));
  }

  .shelf-floating-bar__info {
    max-inline-size: 100%;
  }

  .shelf-caption-pill {
    min-block-size: 36px;
    font-size: var(--mp-text-caption);
  }
}

@container (width < 515px) {
  .hud-pill span,
  .dock-btn :deep(.v-icon),
  .shelf-caption-author {
    display: none;
  }

  .dock-btn,
  .hud-icon-btn,
  .hud-pill {
    font-size: var(--mp-text-caption);
    min-inline-size: clamp(31px, 10.6cqi, 38px);
    padding-inline: clamp(3px, 1.6cqi, 8px);
  }

  .dock-segment {
    margin-inline-end: 0;
    padding-inline-end: 2px;
  }
}

@container (width < 315px) {
  .shelf-floating-bar__controls {
    gap: 0;
  }
  .dock-btn,
  .hud-icon-btn,
  .hud-pill {
    min-inline-size: 9.8cqi;
    padding-inline: 2px;
  }
}

@media (max-height: 560px) {
  .shelf-floating-bar__info {
    display: none;
  }
  .shelf-floating-bar {
    justify-content: center;
    inset-block-end: 6px;
  }
}
</style>
