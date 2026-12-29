<script setup lang="ts">
import { mangaApi, type MangaSeries, type MangaStats } from '@/api/manga'
import MangaShelf3D from '@/components/manga3d/MangaShelf3D.vue'
import ShowcaseBookModal from '@/components/manga3d/ShowcaseBookModal.vue'
import { SHOWCASE_MANGA_BOOKS } from '@/components/manga3d/coverArt'
import {
  MANGA_STATUS_TEXT,
  mapSeriesToShelfBook,
  type ShelfBookData,
  type ShelfLayoutMode,
  type ShelfSourceMode,
  type StageMood,
  type WavePreset,
} from '@/components/manga3d/types'
import { globalLoadingStateManager } from '@/utils/loadingStateManager'

const ClassicDashboardView = defineAsyncComponent(() => import('@/views/dashboard/ClassicDashboardView.vue'))

const router = useRouter()

const STAGE_MOOD_KEY = 'mp-3d-stage-mood-v2'
const LAYOUT_MODE_KEY = 'mp-3d-layout-mode'
const WAVE_PRESET_KEY = 'mp-3d-wave-preset'

function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const val = localStorage.getItem(key)
    if (val && (allowed as readonly string[]).includes(val)) return val as T
  } catch {
    // 忽略隐私模式读取失败
  }
  return fallback
}

const viewMode = ref<'3d' | 'classic'>('3d')
const isTheater = ref(false)
const isStagePaused = ref(false)

const layoutMode = ref<ShelfLayoutMode>(readStored(LAYOUT_MODE_KEY, ['gallery', 'spine', 'arc'], 'gallery'))
const stageMood = ref<StageMood>(readStored(STAGE_MOOD_KEY, ['obsidian', 'alabaster'], 'alabaster'))
const wavePreset = ref<WavePreset>(readStored(WAVE_PRESET_KEY, ['gentle', 'dramatic', 'surge'], 'dramatic'))
const sourceMode = ref<ShelfSourceMode>('auto')

const shelfRef = ref<InstanceType<typeof MangaShelf3D> | null>(null)
const hoveredBook = ref<ShelfBookData | null>(null)
const hoveredIndex = ref<number | null>(null)
const selectedShowcaseBook = ref<ShelfBookData | null>(null)
const activeAccent = ref<string>(SHOWCASE_MANGA_BOOKS[6]?.accent || '#8d51f9')

const librarySeries = ref<MangaSeries[]>([])
const mangaStats = ref<MangaStats | null>(null)
const libraryLoaded = ref(false)

const hasRealLibrary = computed(() => librarySeries.value.length > 0)

const usingLibrary = computed(() => {
  if (sourceMode.value === 'library') return hasRealLibrary.value
  if (sourceMode.value === 'showcase') return false
  return librarySeries.value.length >= 5
})

const displayBooks = computed<ShelfBookData[]>(() => {
  if (usingLibrary.value) {
    return librarySeries.value.map((series, idx) => mapSeriesToShelfBook(series, idx))
  }
  return SHOWCASE_MANGA_BOOKS
})

const hoveredStatusMeta = computed(() => {
  if (!hoveredBook.value) return MANGA_STATUS_TEXT.unknown
  return MANGA_STATUS_TEXT[hoveredBook.value.status] || MANGA_STATUS_TEXT.unknown
})

const layoutOptions: Array<{ value: ShelfLayoutMode; label: string; icon: string }> = [
  { value: 'gallery', label: '展廊', icon: 'mdi-view-carousel-outline' },
  { value: 'spine', label: '书脊', icon: 'mdi-bookshelf' },
  { value: 'arc', label: '弧形', icon: 'mdi-panorama-horizontal-outline' },
]

const waveOptions: Array<{ value: WavePreset; label: string }> = [
  { value: 'gentle', label: '轻柔' },
  { value: 'dramatic', label: '标准' },
  { value: 'surge', label: '澎湃' },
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

watch(wavePreset, val => {
  try {
    localStorage.setItem(WAVE_PRESET_KEY, val)
  } catch {
    // ignore
  }
})

async function loadMangaLibrary() {
  try {
    const [seriesRes, statsRes] = await Promise.all([
      mangaApi.listSeries({ page: 1, count: 24, sort: 'updated_at' }),
      mangaApi.getStats(),
    ])
    librarySeries.value = seriesRes.items || []
    mangaStats.value = statsRes || null
  } catch {
    // 后端未配置漫画或离线时静默保留典藏示例
  } finally {
    libraryLoaded.value = true
  }
}

function handleHoverChange(book: ShelfBookData | null, index: number | null) {
  hoveredBook.value = book
  hoveredIndex.value = index
}

function handleSelectBook(book: ShelfBookData) {
  if (!book.isShowcase && book.seriesId) {
    router.push({ path: '/manga/detail', query: { id: String(book.seriesId) } })
    return
  }
  selectedShowcaseBook.value = book
}

function handleAccentChange(accent: string) {
  activeAccent.value = accent
}

function toggleMood() {
  stageMood.value = stageMood.value === 'obsidian' ? 'alabaster' : 'obsidian'
}

function toggleTheater() {
  isTheater.value = !isTheater.value
}

function toggleSource() {
  if (!hasRealLibrary.value) return
  sourceMode.value = usingLibrary.value ? 'showcase' : 'library'
  hoveredBook.value = null
  hoveredIndex.value = null
}

function openLibrary() {
  selectedShowcaseBook.value = null
  isTheater.value = false
  router.push('/manga')
}

function handleGlobalKeydown(e: KeyboardEvent) {
  if (viewMode.value !== '3d' || isStagePaused.value) return
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return

  if (e.key === 'Escape') {
    if (selectedShowcaseBook.value) {
      selectedShowcaseBook.value = null
    } else if (isTheater.value) {
      isTheater.value = false
    }
  } else if (e.key === 'f' || e.key === 'F') {
    if (!e.ctrlKey && !e.metaKey && !e.altKey) {
      isTheater.value = !isTheater.value
    }
  }
}

onMounted(() => {
  // 立即释放首屏启动门控，确保 3D 展厅首帧顺畅呈现
  globalLoadingStateManager.setLoadingState('dashboard-initial-content', false)
  void loadMangaLibrary()
  window.addEventListener('keydown', handleGlobalKeydown)
})

onActivated(() => {
  isStagePaused.value = false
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
    <!-- 3D 漫画展厅首页 -->
    <section
      v-if="viewMode === '3d'"
      class="manga-hero-stage"
      :class="[
        `manga-hero-stage--${stageMood}`,
        { 'manga-hero-stage--theater': isTheater },
      ]"
      :style="{ '--stage-accent': activeAccent }"
    >
      <!-- 全幅纯净 3D 交互画布 -->
      <div class="manga-hero-stage__canvas-wrap">
        <MangaShelf3D
          ref="shelfRef"
          :books="displayBooks"
          :layout-mode="layoutMode"
          :stage-mood="stageMood"
          :wave-preset="wavePreset"
          :paused="isStagePaused || Boolean(selectedShowcaseBook)"
          @hover-change="handleHoverChange"
          @select="handleSelectBook"
          @accent-change="handleAccentChange"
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
              class="shelf-caption-pill shelf-caption-pill--active"
              @click="handleSelectBook(hoveredBook)"
            >
              <span class="shelf-caption-dot" />
              <span class="shelf-caption-vol">{{ hoveredBook.volumeLabel }}</span>
              <span class="shelf-caption-title">{{ hoveredBook.title }}</span>
              <span class="shelf-caption-author">{{ hoveredBook.author }}</span>
              <span v-if="hoveredBook.rating" class="shelf-caption-rating">★ {{ hoveredBook.rating.toFixed(1) }}</span>
            </button>
            <div v-else key="idle" class="shelf-caption-pill">
              <VIcon icon="mdi-gesture-swipe-horizontal" size="15" />
              <span>左键拖拽无限书列 · 悬停翻阅 · 点击查看</span>
            </div>
          </Transition>
        </div>

        <div class="shelf-floating-bar__controls">
          <div class="dock-segment" role="group" aria-label="书架布局">
            <button
              v-for="opt in layoutOptions"
              :key="opt.value"
              type="button"
              class="dock-btn dock-btn--compact"
              :class="{ 'is-active': layoutMode === opt.value }"
              @click="layoutMode = opt.value"
            >
              <VIcon :icon="opt.icon" size="14" />
              <span>{{ opt.label }}</span>
            </button>
          </div>

          <button
            v-if="hasRealLibrary"
            type="button"
            class="hud-icon-btn"
            :title="usingLibrary ? '切换到典藏示例' : '切换到我的书架'"
            @click="toggleSource"
          >
            <VIcon :icon="usingLibrary ? 'mdi-auto-fix' : 'mdi-book-multiple-outline'" size="16" />
          </button>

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
            title="全屏沉浸模式 (F)"
            @click="toggleTheater"
          >
            <VIcon :icon="isTheater ? 'mdi-fullscreen-exit' : 'mdi-fullscreen'" size="16" />
          </button>

          <button type="button" class="hud-pill" @click="openLibrary">
            <VIcon icon="mdi-bookshelf" size="14" />
            <span>书架</span>
          </button>

          <button type="button" class="hud-pill" @click="viewMode = 'classic'">
            <VIcon icon="mdi-view-dashboard-outline" size="14" />
            <span>看板</span>
          </button>
        </div>
      </div>
    </section>

    <!-- 经典系统仪表盘视图 -->
    <div v-else class="classic-dashboard-wrap">
      <div class="classic-dashboard-banner">
        <button type="button" class="classic-back-btn" @click="viewMode = '3d'">
          <VIcon icon="mdi-cube-scan" size="18" />
          <span>返回 3D 浮光书列首页</span>
        </button>
      </div>
      <ClassicDashboardView />
    </div>

    <!-- 典藏示例详情预览弹窗 -->
    <ShowcaseBookModal
      :book="selectedShowcaseBook"
      @close="selectedShowcaseBook = null"
      @open-library="openLibrary"
    />
  </div>
</template>

<style scoped lang="scss">
.mp-home-root {
  inline-size: 100%;
}

.manga-hero-stage {
  position: relative;
  border-radius: 22px;
  block-size: calc(100svh - 6.8rem);
  inline-size: 100%;
  min-block-size: 560px;
  overflow: hidden;
  transition: border-color 0.35s ease;

  --hud-fg: #f4f5f8;
  --hud-muted: rgba(244, 245, 248, 0.66);
  --hud-surface: rgba(13, 15, 24, 0.62);
  --hud-border: rgba(255, 255, 255, 0.14);
  --hud-hover: rgba(255, 255, 255, 0.14);

  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 28px 80px rgba(0, 0, 0, 0.42);
}

.manga-hero-stage--alabaster {
  --hud-fg: #18181b;
  --hud-muted: rgba(24, 24, 27, 0.62);
  --hud-surface: rgba(255, 255, 255, 0.72);
  --hud-border: rgba(24, 24, 27, 0.12);
  --hud-hover: rgba(24, 24, 27, 0.08);

  border-color: rgba(24, 24, 27, 0.1);
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.12);
}

.manga-hero-stage--theater {
  position: fixed;
  z-index: 2200;
  border: 0;
  border-radius: 0;
  block-size: 100svh;
  inline-size: 100vw;
  inset: 0;
  min-block-size: 100svh;
}

.manga-hero-stage__canvas-wrap {
  position: absolute;
  inset: 0;
}

.stage-scrim {
  position: absolute;
  inset-inline: 0;
  pointer-events: none;
  z-index: 2;
}

.stage-scrim--top {
  block-size: 160px;
  inset-block-start: 0;
  background: linear-gradient(180deg, rgba(6, 7, 12, 0.56) 0%, transparent 100%);
}

.stage-scrim--bottom {
  block-size: 190px;
  inset-block-end: 0;
  background: linear-gradient(0deg, rgba(6, 7, 12, 0.72) 0%, transparent 100%);
}

.manga-hero-stage--alabaster .stage-scrim--top {
  background: linear-gradient(180deg, rgba(244, 244, 248, 0.72) 0%, transparent 100%);
}

.manga-hero-stage--alabaster .stage-scrim--bottom {
  background: linear-gradient(0deg, rgba(235, 237, 243, 0.82) 0%, transparent 100%);
}

.stage-hud-top {
  position: absolute;
  z-index: 5;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
  inset-block-start: 0;
  inset-inline: 0;
  padding: clamp(1rem, 2.2vw, 1.75rem) clamp(1rem, 2.5vw, 2rem);
  pointer-events: none;
}

.stage-brand {
  color: var(--hud-fg);
  pointer-events: none;
}

.stage-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--hud-muted);
  font-size: 0.6875rem;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.stage-dot {
  border-radius: 999px;
  background: var(--stage-accent);
  block-size: 7px;
  inline-size: 7px;
  transition: background-color 0.35s ease;
}

.stage-title {
  color: var(--hud-fg);
  font-size: clamp(1.4rem, 2.6vw, 2.05rem);
  font-weight: 900;
  letter-spacing: -0.025em;
  line-height: 1.12;
  margin: 6px 0 4px;
}

.stage-caption {
  color: var(--hud-muted);
  font-size: 0.8rem;
  margin: 0;
}

.stage-top-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  pointer-events: auto;
}

.hud-pill,
.hud-icon-btn,
.hud-step-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid var(--hud-border);
  border-radius: 999px;
  background: var(--hud-surface);
  backdrop-filter: blur(16px);
  color: var(--hud-fg);
  cursor: pointer;
  font-size: 0.78rem;
  font-weight: 600;
  transition:
    background-color 0.2s ease,
    border-color 0.25s ease,
    transform 0.2s ease,
    box-shadow 0.25s ease;
}

.hud-pill {
  padding: 8px 14px;
  white-space: nowrap;
}

.hud-pill:hover,
.hud-icon-btn:hover,
.hud-step-btn:hover {
  background: var(--hud-hover);
  transform: translateY(-1px);
}

.hud-pill--accent {
  border-color: color-mix(in srgb, var(--stage-accent) 42%, transparent);
  background: color-mix(in srgb, var(--stage-accent) 16%, var(--hud-surface));
}

.hud-pill--accent:hover {
  background: color-mix(in srgb, var(--stage-accent) 26%, var(--hud-surface));
}

.hud-icon-btn,
.hud-step-btn {
  block-size: 36px;
  inline-size: 36px;
  padding: 0;
}

.stage-hud-bottom {
  position: absolute;
  z-index: 5;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 1rem;
  inset-block-end: 0;
  inset-inline: 0;
  padding: clamp(1rem, 2.2vw, 1.6rem) clamp(1rem, 2.5vw, 2rem);
  pointer-events: none;
}

.stage-spotlight-slot {
  flex: 1 1 320px;
  max-inline-size: 520px;
  min-inline-size: 0;
  pointer-events: auto;
}

.spotlight-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 6px;
  border: 1px solid color-mix(in srgb, var(--stage-accent) 38%, var(--hud-border));
  border-radius: 18px;
  background: var(--hud-surface);
  backdrop-filter: blur(20px);
  box-shadow: 0 18px 46px rgba(0, 0, 0, 0.34);
  color: var(--hud-fg);
  cursor: pointer;
  inline-size: 100%;
  overflow: hidden;
  padding: 14px 18px 14px 22px;
  text-align: left;
  transition: transform 0.22s ease, border-color 0.25s ease;
}

.spotlight-card:hover {
  transform: translateY(-2px);
}

.spotlight-card__bar {
  position: absolute;
  background: var(--stage-accent);
  inline-size: 3px;
  inset-block: 14px;
  inset-inline-start: 0;
  border-radius: 0 3px 3px 0;
}

.spotlight-card__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 0.7rem;
  font-weight: 700;
}

.spotlight-card__vol {
  color: var(--stage-accent);
  letter-spacing: 0.06em;
}

.spotlight-card__status {
  border: 1px solid;
  border-radius: 999px;
  font-size: 0.65rem;
  padding: 1px 7px;
}

.spotlight-card__rating {
  color: #fbbf24;
}

.spotlight-card__index {
  color: var(--hud-muted);
  margin-inline-start: auto;
  font-variant-numeric: tabular-nums;
}

.spotlight-card__title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
}

.spotlight-card__title {
  font-size: 1.25rem;
  font-weight: 900;
  letter-spacing: -0.02em;
  line-height: 1.2;
}

.spotlight-card__subtitle {
  color: var(--hud-muted);
  font-size: 0.8rem;
}

.spotlight-card__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  color: var(--hud-muted);
  font-size: 0.76rem;
}

.spotlight-card__meta .sep {
  opacity: 0.4;
}

.spotlight-card__cta {
  color: var(--stage-accent);
  font-weight: 700;
}

.idle-guide {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  border: 1px solid var(--hud-border);
  border-radius: 999px;
  background: var(--hud-surface);
  backdrop-filter: blur(16px);
  color: var(--hud-fg);
  padding: 6px;
}

.idle-guide__text {
  display: flex;
  flex-direction: column;
  padding-inline: 4px;
}

.idle-guide__primary {
  font-size: 0.8rem;
  font-weight: 700;
  line-height: 1.25;
}

.idle-guide__sub {
  color: var(--hud-muted);
  font-size: 0.68rem;
  line-height: 1.25;
}

.stage-dock {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  pointer-events: auto;
}

.dock-segment {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  border: 1px solid var(--hud-border);
  border-radius: 999px;
  background: var(--hud-surface);
  backdrop-filter: blur(16px);
  padding: 3px;
}

.dock-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--hud-muted);
  cursor: pointer;
  font-size: 0.75rem;
  font-weight: 600;
  padding: 6px 12px;
  transition: background-color 0.2s ease, color 0.2s ease;
  white-space: nowrap;
}

.dock-btn--compact {
  padding: 6px 10px;
}

.dock-btn:hover {
  color: var(--hud-fg);
}

.dock-btn.is-active {
  background: var(--stage-accent);
  color: #09090b;
  font-weight: 800;
}

.classic-dashboard-wrap {
  inline-size: 100%;
}

.classic-dashboard-banner {
  display: flex;
  justify-content: flex-end;
  margin-block-end: 0.75rem;
}

.classic-back-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  border: 1px solid rgba(var(--v-theme-primary), 0.45);
  border-radius: 999px;
  background: rgba(var(--v-theme-primary), 0.14);
  color: rgb(var(--v-theme-primary));
  cursor: pointer;
  font-size: 0.82rem;
  font-weight: 700;
  padding: 8px 16px;
  transition: background-color 0.2s ease, transform 0.2s ease;
}

.classic-back-btn:hover {
  background: rgba(var(--v-theme-primary), 0.24);
  transform: translateY(-1px);
}

.shelf-floating-bar {
  position: absolute;
  z-index: 6;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  inset-block-end: 0;
  inset-inline: 0;
  padding: 1rem 1.25rem;
  pointer-events: none;
}

.shelf-floating-bar__info,
.shelf-floating-bar__controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  pointer-events: auto;
}

.shelf-caption-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--hud-border);
  border-radius: 999px;
  background: var(--hud-surface);
  backdrop-filter: blur(18px);
  color: var(--hud-muted);
  font-size: 0.78rem;
  font-weight: 600;
  padding: 8px 14px;
  transition:
    border-color 0.25s ease,
    transform 0.2s ease,
    color 0.2s ease;
}

.shelf-caption-pill--active {
  border-color: color-mix(in srgb, var(--stage-accent) 46%, var(--hud-border));
  color: var(--hud-fg);
  cursor: pointer;
}

.shelf-caption-pill--active:hover {
  transform: translateY(-1px);
}

.shelf-caption-dot {
  border-radius: 999px;
  background: var(--stage-accent);
  block-size: 7px;
  inline-size: 7px;
}

.shelf-caption-vol {
  color: var(--stage-accent);
  font-size: 0.72rem;
  font-weight: 800;
  letter-spacing: 0.05em;
}

.shelf-caption-title {
  color: var(--hud-fg);
  font-weight: 800;
}

.shelf-caption-author {
  color: var(--hud-muted);
  font-size: 0.74rem;
}

.shelf-caption-rating {
  color: #f59e0b;
  font-size: 0.74rem;
  font-weight: 800;
}

.spotlight-swap-enter-active,
.spotlight-swap-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.spotlight-swap-enter-from {
  opacity: 0;
  transform: translateY(6px);
}

.spotlight-swap-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

@media (max-width: 900px) {
  .manga-hero-stage {
    block-size: calc(100svh - 8.2rem);
    border-radius: 16px;
    min-block-size: 520px;
  }

  .stage-hud-bottom {
    flex-direction: column;
    align-items: stretch;
  }

  .stage-spotlight-slot {
    flex: none;
    max-inline-size: none;
  }

  .idle-guide {
    inline-size: 100%;
    justify-content: space-between;
  }

  .stage-dock {
    justify-content: flex-start;
  }
}
</style>
