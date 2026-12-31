<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import { mangaApi } from '@/api/manga'
import { mangaU115Api } from '@/api/mangaU115'
import { readerApi } from '@/api/mangaReader'
import { useUserStore } from '@/stores'
import { buildUserPermissionContext, hasItemPermission, PERMISSION_FEATURE } from '@/utils/permission'
import { cloudVolumes, localVolumes, readingRoute, resumeVolume, type PreviewVolume } from './bookPreview'
import { generateFrontCoverCanvas, generateBackCoverCanvas, generateSpineCanvas } from './coverArt'
import type { ShelfBookData, StageMood } from './types'

const props = defineProps<{ book: ShelfBookData; instant: boolean; pinned: boolean; mood: StageMood }>()
const emit = defineEmits<{ close: []; navigate: [to: RouteLocationRaw]; step: [dir: -1 | 1]; pin: [] }>()
const user = useUserStore()
const canSearch = computed(() =>
  hasItemPermission(
    { permission: 'search', feature: PERMISSION_FEATURE.SEARCH_RESOURCE },
    buildUserPermissionContext(user.superUser, user.permissions),
  ),
)
const volumes = shallowRef<PreviewVolume[]>([])
const latest = ref<number>()
const gaps = ref<string[]>([])
const loading = ref(false)
const problem = ref('')
const isLocal = computed(() => props.book.source === 'local')
const primary = computed(() => resumeVolume(volumes.value, latest.value))
const expanded = ref(false)
const list = ref<HTMLElement>()
const dialog = ref<HTMLElement>()
const turn = ref(22)
const zoom = ref(1)
const dragging = ref(false)
const cloudKey = computed(() => `mp-3d-last:${user.userName}:${props.book.id}`)
let generation = 0
let dragOrigin = 0
let dragAngle = 0
function startTurn(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  dragging.value = true
  dragOrigin = event.clientX
  dragAngle = turn.value
}
function drag(event: PointerEvent) {
  if (dragging.value && event.isPrimary) turn.value = dragAngle + (event.clientX - dragOrigin) * 0.85
}
function scale(step: number) {
  zoom.value = Math.min(1.5, Math.max(0.75, zoom.value + step))
}
function resetView() {
  turn.value = 22
  zoom.value = 1
}
const vJacket = {
  mounted(face: HTMLElement, { value }: { value: 'front' | 'back' | 'spine' }) {
    const draw = { front: generateFrontCoverCanvas, back: generateBackCoverCanvas, spine: generateSpineCanvas }[value]
    face.prepend(draw(props.book))
  },
}
function read(volume: PreviewVolume) {
  if (volume.disabled || !volume.id || loading.value) return
  if (props.book.source === '115') {
    if (!volume.cid) return
    try {
      sessionStorage.setItem(cloudKey.value, `${volume.cid}:${volume.id}`)
    } catch {
      /* 隐私模式不阻止阅读 */
    }
  }
  emit('navigate', readingRoute(props.book, volume))
}
async function selectVolumes() {
  expanded.value = !expanded.value
  if (!expanded.value) return
  await nextTick()
  const current = list.value?.querySelector<HTMLElement>('[aria-current=true]')
  current?.focus({ preventScroll: true })
  current?.scrollIntoView({ block: 'nearest' })
}
async function load() {
  // 切换作品或收起预览后，旧请求不能触发跳转、覆盖目录或影响新书的加载状态。
  const id = ++generation
  const book = props.book
  loading.value = true
  problem.value = ''
  latest.value = undefined
  gaps.value = []
  volumes.value = []
  try {
    if (book.source === 'doujin') {
      if (book.doujinId) {
        volumes.value = [
          { id: book.doujinId, title: book.title, note: book.volumeLabel, finished: book.progress === 1 },
        ]
        if (book.progress) latest.value = book.doujinId
      }
    } else if (book.source === '115') {
      let previous: string | null = null
      try {
        previous = sessionStorage.getItem(cloudKey.value)
      } catch {
        /* 使用首卷 */
      }
      const data = await mangaU115Api.getIndexSeriesDetail(book.seriesId)
      if (generation !== id) return
      volumes.value = cloudVolumes(data.items, previous)
      latest.value = volumes.value.find(v => `${v.cid}:${v.id}` === previous)?.id
    } else {
      const [detail, progress] = await Promise.all([
        mangaApi.getSeriesDetail(book.seriesId),
        readerApi.progress([book.seriesId]).catch(() => null),
      ])
      if (generation !== id) return
      const series = progress?.[book.seriesId]
      volumes.value = localVolumes(detail.items, series)
      latest.value = series?.latest.id
      gaps.value = [
        ...(detail.gaps?.volumes || []).map(v => `第${v}卷`),
        ...(detail.gaps?.chapters || []).map(v => `第${v}话`),
      ]
      if (!progress) problem.value = '读取进度失败，可重试或手动选卷。'
    }
  } catch {
    if (generation !== id) return
    problem.value = '暂时无法加载卷册。'
  } finally {
    if (generation === id) loading.value = false
  }
  if (props.instant && !problem.value && primary.value.volume) read(primary.value.volume)
}
watch(
  () => props.book.id,
  () => {
    resetView()
    dragging.value = false
    expanded.value = false
    void load()
    void nextTick(() => dialog.value?.focus({ preventScroll: true }))
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  generation++
})
</script>

<template>
  <div
    ref="dialog"
    class="preview"
    :class="{ light: mood === 'alabaster' }"
    role="dialog"
    aria-modal="true"
    :aria-label="book.title"
    tabindex="-1"
    @click.self="emit('close')"
    @wheel.stop
  >
    <div v-if="instant && loading" role="status">正在定位阅读进度… <button @click="emit('close')">取消</button></div>
    <div v-else :key="book.id" class="sheet">
      <header>
        <button @click="emit('close')">← 放回书架</button>
        <button class="pin" :aria-pressed="pinned" @click="emit('pin')">
          {{ pinned ? '★ 已精选' : '☆ 加入精选' }}
        </button>
        <button aria-label="上一本" @click="emit('step', -1)">‹</button>
        <button aria-label="下一本" @click="emit('step', 1)">›</button>
      </header>
      <div class="content">
        <div class="display">
          <div
            class="stage"
            :class="{ dragging }"
            aria-hidden="true"
            @pointerdown="startTurn"
            @pointermove="drag"
            @lostpointercapture="dragging = false"
            @wheel.prevent="scale($event.deltaY < 0 ? 0.1 : -0.1)"
            @dblclick="resetView"
          >
            <div class="model" :style="{ transform: `scale(${zoom}) rotateY(${turn}deg)` }">
              <div v-jacket="'front'" class="face front">
                <img
                  v-if="book.coverUrl"
                  alt=""
                  :src="book.coverUrl"
                  draggable="false"
                  @error="($event.target as HTMLImageElement).hidden = true"
                />
              </div>
              <div v-jacket="'back'" class="face back" />
              <div v-jacket="'spine'" class="face spine" />
              <div class="face pages" />
            </div>
          </div>
          <div class="controls">
            <button aria-label="缩小" @click="scale(-0.15)">−</button>
            <button @click="turn += 90">旋转书籍</button>
            <button aria-label="放大" @click="scale(0.15)">＋</button>
          </div>
        </div>
        <section>
          <div class="kicker">
            {{ book.publisher }}<span v-if="book.rating"> · ★ {{ book.rating }}</span>
          </div>
          <h2>{{ book.title }}</h2>
          <p class="muted">{{ book.author }} · {{ book.volumeLabel }}</p>
          <p v-if="book.summary && book.summary !== book.title && !expanded" class="summary">{{ book.summary }}</p>
          <p v-if="loading" role="status">正在加载卷册…</p>
          <template v-else>
            <p v-if="problem" role="alert">{{ problem }}<button @click="load">重试</button></p>
            <p v-else-if="!primary.volume">暂无可读卷册</p>
            <div v-if="primary.volume && book.source !== 'doujin'" class="position">
              {{ primary.volume.title }} · {{ primary.volume.note }}
            </div>
            <progress v-if="book.progress" aria-label="阅读进度" :value="book.progress" max="1" />
            <div class="actions">
              <button v-if="primary.volume" class="read" @click="read(primary.volume)">{{ primary.label }}</button>
              <button
                v-if="book.source !== 'doujin' && volumes.length"
                :aria-expanded="expanded"
                @click="selectVolumes"
              >
                {{ expanded ? '收起卷册' : `选卷 · ${volumes.length}` }}
              </button>
              <button v-if="isLocal" @click="emit('navigate', { path: '/manga/detail', query: { id: book.seriesId } })">
                查看详情
              </button>
              <button v-if="book.source === '115' && !primary.volume" @click="emit('navigate', { path: '/manga/115' })">
                打开云书架
              </button>
            </div>
            <div v-if="gaps.length" class="gaps">
              缺卷话：<template v-if="canSearch"
                ><button
                  v-for="gap in gaps"
                  :key="gap"
                  @click="emit('navigate', { path: '/resource', query: { keyword: `${book.title} ${gap}` } })"
                >
                  搜索{{ gap }}
                </button></template
              ><span v-else>{{ gaps.join('、') }}</span>
            </div>
            <div v-if="expanded" ref="list" class="volumes">
              <button
                v-for="v in volumes"
                :key="`${v.cid}:${v.id}`"
                :aria-current="primary.volume === v"
                :disabled="v.disabled"
                @click="read(v)"
              >
                <span>{{ v.title }}</span
                ><small>{{ v.note }}</small>
              </button>
            </div>
          </template>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.preview {
  --ink: #fff7e9;
  --tone: #edc48c;
  --sheet: #211c18;
  --line: #ffffff24;
  position: absolute;
  inset: 0;
  z-index: 10;
  display: grid;
  place-items: center;
  overflow: auto;
  overscroll-behavior: contain;
  background: #090604af;
  backdrop-filter: blur(9px);
  color: var(--ink);
  outline: none;
  padding: max(12px, env(safe-area-inset-top)) 12px max(12px, env(safe-area-inset-bottom));
}
.light {
  --ink: #352a20;
  --tone: #8d531c;
  --sheet: #fff9ec;
  --line: #43362629;
}
.sheet {
  width: min(900px, 100%);
  min-width: 0;
  background: var(--sheet);
  border: 1px solid var(--line);
  border-radius: 20px;
  box-shadow: 0 24px 90px #0006;
  overflow: hidden;
}
header,
.actions,
.controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
header {
  padding: 12px 18px;
  border-bottom: 1px solid var(--line);
}
button {
  color: inherit;
  font-size: 14px;
  min-width: 42px;
  min-height: 42px;
  padding: 6px 12px;
  border-radius: 10px;
  cursor: pointer;
}
button:hover,
button:focus-visible,
button[aria-current='true'] {
  background: var(--line);
}
button:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.pin {
  margin-left: auto;
  color: var(--tone);
}
header button[aria-label] {
  font-size: 24px;
  line-height: 1;
}
.content {
  display: grid;
  grid-template-columns: 46% minmax(0, 1fr);
  align-items: center;
}
.display {
  background: radial-gradient(ellipse at center, var(--line), transparent 68%);
  padding-block: 20px;
}
.stage {
  height: clamp(280px, 54vh, 460px);
  display: grid;
  place-items: center;
  perspective: 1200px;
  touch-action: pan-y;
  cursor: grab;
  user-select: none;
}
.dragging {
  cursor: grabbing;
}
.model {
  width: min(56%, 34vh);
  aspect-ratio: 600/860;
  position: relative;
  transform-style: preserve-3d;
  transition: transform 0.25s ease-out;
  animation: lift 0.52s cubic-bezier(0.2, 0.78, 0.26, 1) both;
  --depth: min(2vw, 2.6vh);
}
.dragging .model {
  transition: none;
}
.face {
  position: absolute;
  inset: 0;
  backface-visibility: hidden;
  pointer-events: none;
  background: #d8c3a4;
}
.face :deep(canvas),
.face img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.front {
  transform: translateZ(var(--depth));
  box-shadow: 2px 14px 30px #0004;
}
.front::after {
  content: '';
  position: absolute;
  inset: 0;
  background:
    linear-gradient(90deg, #0004, transparent 4%, #0002 5%, transparent 6%),
    linear-gradient(130deg, #fff3, transparent 55%);
}
.back {
  transform: rotateY(180deg) translateZ(var(--depth));
}
.spine,
.pages {
  width: calc(var(--depth) * 2);
  transform-origin: left;
  transform: translateZ(calc(-1 * var(--depth))) rotateY(-90deg);
}
.pages {
  left: 100%;
  transform: translateZ(var(--depth)) rotateY(90deg);
  background: repeating-linear-gradient(90deg, #ddcdb2, #f8edda 2px);
}
.controls {
  justify-content: center;
  color: var(--tone);
}
section {
  padding: 24px 30px 24px 12px;
  overflow-wrap: anywhere;
  font-size: 14px;
  line-height: 1.65;
  animation: appear 0.35s 0.15s both;
}
h2 {
  font-size: clamp(20px, 2.3vw, 32px);
  line-height: 1.35;
  margin: 8px 0;
  color: inherit;
}
.kicker,
.position {
  color: var(--tone);
}
.muted,
.summary,
small {
  opacity: 0.75;
}
.summary {
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 16px 0;
}
.position {
  margin-top: 18px;
}
progress {
  width: 100%;
  height: 6px;
  accent-color: var(--tone);
}
.actions {
  margin-top: 16px;
}
.actions button,
.gaps button {
  border: 1px solid var(--line);
}
.actions .read {
  background: var(--tone);
  color: var(--sheet);
  font-weight: 700;
}
.gaps,
.volumes {
  margin-top: 14px;
  overflow: auto;
  max-height: 24vh;
  overscroll-behavior: contain;
}
.gaps {
  max-height: 12vh;
}
.gaps button {
  margin: 2px;
  font-size: 13px;
}
.volumes button {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  text-align: left;
}
small {
  flex-shrink: 0;
}
@keyframes lift {
  from {
    transform: translateY(12%) scale(0.58) rotateY(80deg);
    opacity: 0.2;
  }
  to {
    opacity: 1;
  }
}
@keyframes appear {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@media (max-width: 680px) {
  .content {
    grid-template-columns: minmax(0, 1fr);
  }
  header {
    padding: 6px;
    gap: 2px;
  }
  button {
    padding: 6px 9px;
    font-size: 13px;
    min-width: 36px;
  }
  .display {
    padding: 8px 0 0;
  }
  .stage {
    height: clamp(165px, 31vh, 290px);
  }
  .model {
    width: min(36%, 18vh);
    --depth: 1.6vh;
  }
  section {
    padding: 10px 18px 20px;
  }
  .summary {
    -webkit-line-clamp: 2;
    margin: 8px 0;
  }
  .position {
    margin-top: 10px;
  }
  .actions {
    gap: 6px;
    margin-top: 10px;
  }
  .sheet {
    border-radius: 14px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .model,
  section {
    animation: none;
    transition: none;
  }
}
</style>
