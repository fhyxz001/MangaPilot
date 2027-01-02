<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { generateFrontCoverCanvas } from './coverArt'
import {
  planModernBookstoreLayout,
  regions,
  type BayOptions,
  type DisplayRegion,
} from './modernBookstore/layout'
import type { createInteraction, StoreView } from './modernBookstore/interaction'
import { createStoreScene } from './modernBookstore/scene'
import { createShelfRuntime } from './shelfRuntime'
import { useShelfRuntime } from './useShelfRuntime'
import WallEditor from './modernBookstore/WallEditor.vue'
import type { Place } from './modernBookstore/wallStickers'
import type { ExploreSort, Quality, StoreFinish } from './shelfState'
import type { ShelfBookData, ShelfLayoutMode, StageMood } from './types'

/** 复用全屏书架的选择、巡览和阅读器返回协议。 */
const props = withDefaults(
  defineProps<{
    books: ShelfBookData[]
    pinIds?: ReadonlySet<string>
    exploreBooks?: ShelfBookData[]
    exploreSort?: ExploreSort
    exploreLoading?: boolean
    featuredBooks?: ShelfBookData[]
    featuredTitle?: string
    categoryLabels?: string[]
    categoryRules?: string[]
    defaultBay?: number
    mood?: StageMood
    finish?: StoreFinish
    quality?: Quality
    still?: boolean
    sensitivity?: number
    walking?: boolean
    focusId?: string
    initialView?: StoreView
    touring?: boolean
    paused?: boolean
    /** 拿在手里的展品保留书位，侧柜中同名副本不受影响。 */
    heldId?: string
    /** 仅第一次挂载时由近景拉回，换页和切换画质均不重播。 */
    arriveFrom?: ShelfLayoutMode
  }>(),
  { mood: 'obsidian', quality: 'standard', focusId: '', still: false, sensitivity: 1, walking: false },
)
const emit = defineEmits<{
  'update:walking': [value: boolean]
  available: [value: boolean]
  'region-change': [region: StoreView['region']]
  hint: [text: string]
  quick: [book: ShelfBookData, coords: { x: number; y: number }]
  category: [index: number]
  'toggle-featured': []
  editing: [active: boolean]
  preview: [active: boolean]
  'wall-updated': []
  'hover-change': [book: ShelfBookData | null]
  'open-spine': [book?: ShelfBookData]
  'open-layout': [mode: 'gallery' | 'arc', book?: ShelfBookData]
  'open-explore': []
  'change-explore-sort': [sort: ExploreSort]
  'open-wall': []
  'remember-view': [record: { id: string; view: StoreView }]
  select: [book: ShelfBookData]
}>()

const runtime = useShelfRuntime(createShelfRuntime)
const host = ref<HTMLElement>()
const editor = ref<InstanceType<typeof WallEditor>>()
const gallery = ref<HTMLElement>()
const fallback = ref(false)
const editorPreviewing = ref(false)

const bayOptions = computed<BayOptions>(() => ({
  labels: props.categoryLabels,
  rules: props.categoryRules,
  defaultBay: props.defaultBay,
}))
const slots = computed(() =>
  planModernBookstoreLayout(props.books, undefined, props.pinIds, props.exploreBooks, props.featuredBooks),
)
const sections = computed(() =>
  (Object.keys(regions) as DisplayRegion[])
    .map(region => ({
      region,
      title: region === 'featured' ? props.featuredTitle || regions[region] : regions[region],
      books: slots.value.filter(slot => slot.region === region).map(slot => slot.book),
    }))
    .filter(section => section.books.length),
)
let scene: ReturnType<typeof createStoreScene> | undefined
let controls: ReturnType<typeof createInteraction> | undefined
let clicked = ''

/** 切换布局前由上层同步读取镜头；无 WebGL 时不覆盖已有的有效记录。 */
defineExpose({
  snapshot: () => controls?.snapshot(),
  openEditor: (place?: Place) => editor.value?.open(place),
  closeEditor: (): boolean => editor.value?.close() ?? false,
  reloadWall: () => editor.value?.reload(),
  bookOrigin(id: string) {
    if (controls) return controls.bookOrigin(id)
    return buttonFor(id)?.querySelector('.cover')?.getBoundingClientRect()
  },
  approach(mode: ShelfLayoutMode, id: string, done: (id?: string) => void) {
    if (props.paused) return
    return controls?.approach(mode, id, done)
  },
  go(region: StoreView['region']) {
    if (controls) return controls.go(region)
    gallery.value?.querySelector<HTMLElement>(`[data-region="${region}"]`)?.scrollIntoView?.({ block: 'start' })
  },
  goCategory: (index: number) => controls?.goCategory(index),
  back(): boolean {
    if (editor.value?.back()) return true
    if (controls?.back()) return true
    return false
  },
  focus,
})

function openDisplay(region: DisplayRegion) {
  if (region === 'island') {
    emit('open-explore')
    return
  }
  const books = sections.value.find(section => section.region === region)?.books
  // 精选会改变展台分布，不能直接用目录下标推断当前书的位置。
  const anchor = books?.find(book => book.id === props.focusId) ?? books?.[0]
  emit('open-layout', 'arc', anchor)
}

function cleanup() {
  controls = undefined
  scene?.dispose()
  scene = undefined
}
function showFallback() {
  fallback.value = true
  emit('available', false)
  cleanup()
  void nextTick(() => focus(props.focusId))
}
function select(book: ShelfBookData, view?: StoreView) {
  clicked = book.id
  if (view) emit('remember-view', { id: book.id, view })
  emit('select', book)
}
function onQuick(book: ShelfBookData, coords: { x: number; y: number }) {
  emit('quick', book, coords)
}
function onGalleryContextMenu(book: ShelfBookData, event: MouseEvent) {
  event.preventDefault()
  onQuick(book, { x: event.clientX, y: event.clientY })
}
function onEditorEditing(active: boolean) {
  emit('editing', active)
}
function onEditorPreview(active: boolean) {
  editorPreviewing.value = active
  scene?.setPreviewing(active)
  emit('preview', active)
}
function onWallRefresh() {
  scene?.refreshWall(editorPreviewing.value ? editor.value?.getDraftStandee() : editor.value?.getStandee())
  if (!editorPreviewing.value) emit('wall-updated')
}
function buttonFor(id: string) {
  const buttons = gallery.value?.querySelectorAll<HTMLButtonElement>('button')
  return Array.from(buttons ?? []).find(button => button.dataset.id === id)
}
function focus(id: string) {
  if (!id) return
  if (controls) return controls.focus(id)
  buttonFor(id)?.scrollIntoView?.({ block: 'center' })
}
function isValidSavedRegion(region: StoreView['region']) {
  return (
    region === 'overview' ||
    region === 'leftShelf' ||
    region === 'rightShelf' ||
    region === 'wall' ||
    region === 'standee' ||
    sections.value.some(s => s.region === region)
  )
}
function build() {
  if (!host.value || !editor.value?.board || fallback.value) return
  try {
    const initial = !scene
    scene ??= createStoreScene(
      runtime,
      host.value,
      editor.value.board,
      {
        hover: book => emit('hover-change', book),
        openSpine: book => emit('open-spine', book),
        openDisplay,
        openWall: () => {
          emit('open-wall')
          editor.value?.open('wall')
        },
        openStandee: () => {
          emit('open-wall')
          editor.value?.open('standee')
        },
        changeExploreSort: sort => emit('change-explore-sort', sort),
        onCategory: index => emit('category', index),
        onToggleFeatured: () => emit('toggle-featured'),
        onHint: text => emit('hint', text),
        onQuick,
        onRegionChange: region => emit('region-change', region),
        onWalkingChange: value => {
          if (value !== props.walking) emit('update:walking', value)
        },
        select,
      },
      showFallback,
      props.quality,
      props.paused,
    )
    const saved = controls?.snapshot() ?? props.initialView
    controls = scene.reconcile(
      slots.value,
      props.quality,
      props.mood,
      props.pinIds,
      props.finish,
      editorPreviewing.value ? editor.value.getDraftStandee() : editor.value.getStandee(),
      props.exploreSort,
      props.exploreLoading,
      bayOptions.value,
      props.featuredTitle,
      props.still,
      props.sensitivity,
      editorPreviewing.value,
      props.walking,
    )
    controls.hold(props.heldId)
    if (props.heldId) focus(props.heldId)
    else if (saved && isValidSavedRegion(saved.region)) controls.restore(saved)
    else focus(props.focusId)
    if (initial) {
      emit('available', true)
      if (props.arriveFrom && !props.paused) controls.arrive(props.arriveFrom, props.focusId)
    }
  } catch {
    showFallback()
  }
}
onMounted(build)
watch(
  [
    slots,
    () => props.quality,
    () => props.mood,
    () => props.finish,
    bayOptions,
    () => props.exploreBooks,
    () => props.exploreSort,
    () => props.exploreLoading,
  ],
  build,
)
watch(
  () => props.featuredTitle,
  title => scene?.updateFeaturedTitle(title ?? '继续阅读'),
)
watch(
  () => props.still,
  value => scene?.setStill(value),
)
watch(
  () => props.sensitivity,
  value => scene?.setSensitivity(value),
)
watch(
  () => props.walking,
  value => scene?.setWalking(value),
)
watch(
  () => props.heldId,
  id => {
    controls?.hold(id)
    if (!id) clicked = ''
  },
)
watch(
  () => props.paused,
  value => scene?.pause(value),
)
watch(
  () => props.focusId,
  id => {
    if (id !== clicked || props.touring) focus(id)
    clicked = ''
  },
  { flush: 'post' },
)
onBeforeUnmount(cleanup)

// DOM 书衣独立于 WebGL；进入视口才绘制缺图书衣或请求真实图片。
const pending = new Map<HTMLElement, () => void>()
const requests = new Map<HTMLElement, () => void>()
let observer: IntersectionObserver | undefined
const vCover = {
  mounted(el: HTMLElement, { value: book }: { value: ShelfBookData }) {
    function load() {
      observer?.unobserve(el)
      pending.delete(el)
      const image = new Image()
      const timeout = book.coverUrl ? window.setTimeout(print, 10000) : undefined
      function stop() {
        window.clearTimeout(timeout)
        image.onload = image.onerror = null
        requests.delete(el)
      }
      function print() {
        stop()
        image.removeAttribute('src')
        try {
          el.replaceChildren(generateFrontCoverCanvas(book, props.quality === 'low' ? 160 : 320))
        } catch {
          el.textContent = book.title
        }
      }
      if (!book.coverUrl) return print()
      image.alt = ''
      image.decoding = 'async'
      image.onerror = print
      image.onload = () => {
        stop()
        el.replaceChildren(image)
      }
      requests.set(el, () => {
        stop()
        image.removeAttribute('src')
      })
      image.src = book.coverUrl
    }
    if (typeof IntersectionObserver === 'undefined') return load()
    observer ??= new IntersectionObserver(
      entries => {
        for (const entry of entries) if (entry.isIntersecting) pending.get(entry.target as HTMLElement)?.()
      },
      { root: gallery.value, rootMargin: '180px' },
    )
    pending.set(el, load)
    observer.observe(el)
  },
  beforeUnmount(el: HTMLElement) {
    requests.get(el)?.()
    observer?.unobserve(el)
    pending.delete(el)
  },
}
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <div class="modern-store">
    <WallEditor
      v-if="!fallback"
      ref="editor"
      :mood="mood"
      @editing="onEditorEditing"
      @preview="onEditorPreview"
      @draft-standee="scene?.refreshWall($event)"
      @refresh="onWallRefresh"
    />
    <div
      v-if="!fallback"
      ref="host"
      class="showroom"
      role="group"
      aria-label="现代书店，点击书籍预览，右键或长按书籍打开快捷菜单，点击分类标牌查看分类，点击02铭牌切换继续阅读或个人精选，展台下方按键切换排序，点击书架、展台、后墙或立牌靠近查看，点击地板返回全景，拖动旋转，滚轮或双指缩放"
    />
    <div v-else ref="gallery" class="gallery">
      <section v-for="section in sections" :key="section.region" :data-region="section.region">
        <h3>
          <button type="button" @click="openDisplay(section.region)">
            {{ section.title }} · {{ section.region === 'island' ? '进入展廊' : '进入弧形' }} ›
          </button>
        </h3>
        <div class="shelf">
          <button
            v-for="book in section.books"
            :key="book.id"
            :data-id="book.id"
            :class="{ current: focusId === book.id, held: heldId === book.id }"
            @mouseenter="emit('hover-change', book)"
            @mouseleave="emit('hover-change', null)"
            @focus="emit('hover-change', book)"
            @blur="emit('hover-change', null)"
            @contextmenu="onGalleryContextMenu(book, $event)"
            @click="select(book)"
          >
            <span :key="book.coverUrl || book.title" v-cover="book" class="cover" aria-hidden="true" />
            <strong>{{ book.title }}</strong>
            <small>{{ book.author }} · {{ book.volumeLabel }}</small>
          </button>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.modern-store {
  --nav-top: max(0.75rem, env(safe-area-inset-top));
  position: absolute;
  inset: 0;
  /* 与夜间展厅背景同色，首帧到达前不闪白 */
  background: #1e232c;
  color: var(--ink, #f0f2f5);
}
.showroom {
  display: block;
  width: 100%;
  height: 100%;
  touch-action: none;
  cursor: grab;
}
.showroom:active {
  cursor: grabbing;
}
.held .cover {
  visibility: hidden;
}
button {
  color: inherit;
  cursor: pointer;
}
.gallery {
  position: absolute;
  inset: calc(var(--nav-top) + 3.25rem) 0 calc(6.5rem + env(safe-area-inset-bottom));
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0 6vw 2rem;
}
@media (min-width: 901px) {
  .gallery {
    display: grid;
    grid-template-columns: 2fr 1fr;
    align-items: start;
    gap: 2rem;
  }
  .gallery section:only-child {
    grid-column: 1 / -1;
  }
}
h3 {
  margin-block: 1rem;
  font-size: var(--mp-text-body);
  font-weight: 500;
}
.shelf {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(7rem, 100%), 1fr));
  gap: 1.25rem;
  padding: 0.8rem;
  border-bottom: 0.5rem solid #39424f;
  box-shadow:
    0 2px 0 #f2bd27,
    0 14px 16px -10px rgba(4, 7, 12, 0.7);
}
.shelf button {
  min-width: 0;
  text-align: start;
}
.cover {
  display: block;
  aspect-ratio: 0.68;
  overflow: hidden;
  border-radius: 2px;
  background: #2d3542;
  box-shadow: 0 4px 12px rgba(4, 7, 12, 0.42);
  margin-bottom: 0.5rem;
}
.cover :deep(img),
.cover :deep(canvas) {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.shelf button:is(:hover, :focus-visible, .current) .cover {
  outline: 2px solid var(--brass, #f2bd27);
  outline-offset: 3px;
}
strong,
small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (max-width: 900px) {
  .modern-store {
    --nav-top: calc(max(0.75rem, env(safe-area-inset-top)) + 3.25rem);
  }
}
</style>
