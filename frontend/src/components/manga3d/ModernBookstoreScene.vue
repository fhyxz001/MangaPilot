<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { generateFrontCoverCanvas } from './coverArt'
import { planModernBookstoreLayout, regions, type DisplayRegion } from './modernBookstore/layout'
import type { createInteraction, StoreView } from './modernBookstore/interaction'
import { createStoreScene } from './modernBookstore/scene'
import WallEditor from './modernBookstore/WallEditor.vue'
import type { Quality } from './shelfState'
import type { ShelfBookData, StageMood } from './types'

/** 复用全屏书架的选择、巡览和阅读器返回协议。 */
const props = withDefaults(
  defineProps<{
    books: ShelfBookData[]
    pinIds?: ReadonlySet<string>
    mood?: StageMood
    quality?: Quality
    focusId?: string
    initialView?: StoreView
    touring?: boolean
  }>(),
  { mood: 'alabaster', quality: 'standard', focusId: '' },
)
const emit = defineEmits<{
  'hover-change': [book: ShelfBookData | null]
  'open-spine': [book?: ShelfBookData]
  'open-wall': []
  'remember-view': [record: { id: string; view: StoreView }]
  select: [book: ShelfBookData]
}>()

const canvas = ref<HTMLCanvasElement>()
const editor = ref<InstanceType<typeof WallEditor>>()
const gallery = ref<HTMLElement>()
const fallback = ref(false)
const slots = computed(() => planModernBookstoreLayout(props.books, undefined, props.pinIds))
const sections = computed(() =>
  (Object.keys(regions) as DisplayRegion[])
    .map(region => ({
      region,
      books: slots.value.filter(slot => slot.region === region).map(slot => slot.book),
    }))
    .filter(section => section.books.length),
)
let scene: ReturnType<typeof createStoreScene> | undefined
let controls: ReturnType<typeof createInteraction> | undefined
let clicked = ''

function cleanup() {
  controls = undefined
  scene?.dispose()
  scene = undefined
}
function showFallback() {
  fallback.value = true
  cleanup()
  void nextTick(() => focus(props.focusId))
}
function select(book: ShelfBookData, view?: StoreView) {
  clicked = book.id
  if (view) emit('remember-view', { id: book.id, view })
  emit('select', book)
}
function focus(id: string) {
  if (!id) return
  if (controls) return controls.focus(id)
  const buttons = gallery.value?.querySelectorAll<HTMLButtonElement>('button')
  Array.from(buttons ?? [])
    .find(button => button.dataset.id === id)
    ?.scrollIntoView?.({ block: 'center' })
}
function build() {
  if (!canvas.value || !editor.value?.board || fallback.value) return
  try {
    scene ??= createStoreScene(
      canvas.value,
      editor.value.board,
      {
        hover: book => emit('hover-change', book),
        openSpine: book => emit('open-spine', book),
        openWall: () => {
          emit('open-wall')
          editor.value?.open()
        },
        select,
      },
      showFallback,
    )
    const saved = controls?.snapshot() ?? props.initialView
    controls = scene.rebuild(slots.value, props.quality, props.mood)
    if (saved && (saved.region === 'overview' || sections.value.some(s => s.region === saved.region)))
      controls.restore(saved)
    else focus(props.focusId)
  } catch {
    showFallback()
  }
}
onMounted(build)
watch([slots, () => props.quality, () => props.mood], build)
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
    <WallEditor v-if="!fallback" ref="editor" @refresh="scene?.refreshWall()" />
    <canvas
      v-if="!fallback"
      ref="canvas"
      class="showroom"
      aria-label="现代书店，点击后墙编辑贴纸，点击两侧书架进入书脊模式，点击展台靠近，点击地板返回全景，拖动旋转，滚轮或双指缩放"
    />
    <div v-else ref="gallery" class="gallery">
      <section v-for="section in sections" :key="section.region" :data-region="section.region">
        <h3>{{ regions[section.region] }}</h3>
        <div class="shelf">
          <button
            v-for="book in section.books"
            :key="book.id"
            :data-id="book.id"
            :class="{ current: focusId === book.id }"
            @mouseenter="emit('hover-change', book)"
            @mouseleave="emit('hover-change', null)"
            @focus="emit('hover-change', book)"
            @blur="emit('hover-change', null)"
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
  background: #f4f1ea;
  color: var(--ink, #403831);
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
button {
  color: inherit;
  cursor: pointer;
}
.gallery {
  position: absolute;
  inset: calc(var(--nav-top) + 3.25rem) 0 calc(6.5rem + env(safe-area-inset-bottom));
  color: #403831;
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
  font-size: 0.9rem;
  font-weight: 500;
}
.shelf {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(7rem, 100%), 1fr));
  gap: 1.25rem;
  padding: 0.8rem;
  border-bottom: 0.55rem solid #d7c09c;
  box-shadow: 0 8px 10px -8px #603f2759;
}
.shelf button {
  min-width: 0;
  text-align: start;
}
.cover {
  display: block;
  aspect-ratio: 0.68;
  overflow: hidden;
  background: #e4d9c6;
  box-shadow: 1px 3px 6px #43332040;
  margin-bottom: 0.5rem;
}
.cover :deep(img),
.cover :deep(canvas) {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.shelf button:is(:hover, :focus-visible, .current) .cover {
  outline: 2px solid #896a47;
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
