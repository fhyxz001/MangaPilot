<script setup lang="ts">
import { mangaApi, type MangaSeries } from '@/api/manga'
import { mapSeriesToShelfBook, type ShelfBookData } from '@/components/manga3d/types'

const MangaShelf3D = defineAsyncComponent(() => import('@/components/manga3d/MangaShelf3D.vue'))

const emit = defineEmits<{ close: [] }>()
const router = useRouter()

const loading = ref(false)
const failed = ref(false)
const series = ref<MangaSeries[]>([])
const books = computed(() => series.value.map(mapSeriesToShelfBook))
const hovered = ref<ShelfBookData | null>(null)
let reqId = 0

async function load() {
  const id = ++reqId
  loading.value = true
  failed.value = false
  try {
    const res = await mangaApi.listSeries({ page: 1, count: 48, sort: 'updated_at' })
    if (!Array.isArray(res.items)) throw new Error('invalid')
    if (id === reqId) series.value = res.items
  } catch {
    if (id === reqId) failed.value = true
  } finally {
    if (id === reqId) loading.value = false
  }
}

function handleSelect(book: ShelfBookData) {
  emit('close')
  void router.push({ path: '/manga/detail', query: { id: String(book.seriesId) } })
}

function openSearch() {
  emit('close')
  void router.push('/resource')
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') emit('close')
}

onMounted(() => {
  void load()
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <div class="global-shelf-overlay" role="dialog" aria-modal="true" aria-label="全屏 3D 书架">
      <div v-if="loading || failed || !books.length" class="overlay-state">
        <p>{{ loading ? '正在加载书架…' : failed ? '书架加载失败' : '书架暂无漫画' }}</p>
        <div class="overlay-state-actions">
          <VBtn variant="outlined" @click="emit('close')">退出</VBtn>
          <VBtn v-if="failed" variant="flat" @click="load">重试</VBtn>
        </div>
      </div>

      <MangaShelf3D
        v-else
        :books="books"
        layout-mode="spine"
        stage-mood="obsidian"
        wave-preset="gentle"
        @hover-change="hovered = $event"
        @select="handleSelect"
      />

      <!-- 极简悬浮控件：仅保留退出与搜索入口 -->
      <div class="overlay-controls">
        <button type="button" class="overlay-pill" @click="emit('close')">
          <VIcon icon="mdi-arrow-left" size="16" />
          <span>退出</span>
        </button>
        <button type="button" class="overlay-pill" @click="openSearch">
          <VIcon icon="mdi-magnify" size="16" />
          <span>搜索</span>
        </button>
      </div>

      <div v-if="hovered" class="overlay-caption">{{ hovered.title }} · {{ hovered.volumeLabel }}</div>
    </div>
  </Teleport>
</template>

<style scoped>
.global-shelf-overlay {
  position: fixed;
  inset: 0;
  z-index: 2500;
  background: #111111;
  color: #f2f2f2;
}
.overlay-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  gap: 14px;
  font-size: 1rem;
}
.overlay-state-actions {
  display: flex;
  gap: 10px;
}
.overlay-controls {
  position: fixed;
  top: max(14px, env(safe-area-inset-top));
  inset-inline: 16px;
  z-index: 2510;
  display: flex;
  justify-content: space-between;
  pointer-events: none;
}
.overlay-pill {
  pointer-events: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border: 2px solid #f2f2f2;
  border-radius: 999px;
  background: rgba(17, 17, 17, 0.9);
  color: #f2f2f2;
  font-size: 0.85rem;
  font-weight: 700;
  cursor: pointer;
  box-shadow: 2px 2px 0 rgba(242, 242, 242, 0.5);
}
.overlay-pill:hover {
  background: #f2f2f2;
  color: #111111;
}
.overlay-caption {
  position: fixed;
  bottom: max(18px, env(safe-area-inset-bottom));
  left: 50%;
  transform: translateX(-50%);
  z-index: 2510;
  padding: 6px 14px;
  border: 2px solid #f2f2f2;
  border-radius: 999px;
  background: rgba(17, 17, 17, 0.92);
  color: #f2f2f2;
  font-size: 0.82rem;
  font-weight: 700;
  pointer-events: none;
  max-width: 90vw;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
