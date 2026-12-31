<script setup lang="ts">
import { doujinApi } from '@/api/doujin'
import { exactTag, toWork, type Work } from '@/components/manga/doujin'
import { mangaApi, type MangaSeries } from '@/api/manga'
import { mangaU115Api, type U115IndexSeries } from '@/api/mangaU115'
import {
  mapSeriesToShelfBook,
  mapU115IndexToShelfBook,
  mapWorkToShelfBook,
  type ShelfBookData,
  type ShelfLayoutMode,
  type ShelfSource,
} from '@/components/manga3d/types'

const MangaShelf3D = defineAsyncComponent(() => import('@/components/manga3d/MangaShelf3D.vue'))

const props = defineProps<{ initialSource?: ShelfSource }>()
const emit = defineEmits<{ close: [] }>()
const router = useRouter()

const LAYOUT_MODE_KEY = 'mp-3d-layout-mode'
const SOURCE_KEY = 'mp-3d-source'
const layoutOptions: Array<{ value: ShelfLayoutMode; label: string; icon: string }> = [
  { value: 'gallery', label: '展廊', icon: 'mdi-view-carousel-outline' },
  { value: 'spine', label: '书脊', icon: 'mdi-bookshelf' },
  { value: 'arc', label: '弧形', icon: 'mdi-panorama-horizontal-outline' },
]
const sourceOptions: Array<{ value: ShelfSource; label: string; icon: string }> = [
  { value: 'local', label: '本地', icon: 'mdi-bookshelf' },
  { value: '115', label: '115 云', icon: 'mdi-cloud-outline' },
  { value: 'doujin', label: '同人志', icon: 'mdi-book-open-page-variant-outline' },
]

function readStoredLayout(): ShelfLayoutMode {
  try {
    const val = localStorage.getItem(LAYOUT_MODE_KEY)
    if (val === 'gallery' || val === 'spine' || val === 'arc') return val
  } catch {
    // 忽略隐私模式读取失败
  }
  return 'gallery'
}

function readStoredSource(): ShelfSource {
  if (props.initialSource) return props.initialSource
  try {
    const val = localStorage.getItem(SOURCE_KEY)
    if (val === 'local' || val === '115' || val === 'doujin') return val
  } catch {
    // 忽略隐私模式读取失败
  }
  return 'local'
}

const layoutMode = ref<ShelfLayoutMode>(readStoredLayout())
const shelfSource = ref<ShelfSource>(readStoredSource())

watch(layoutMode, val => {
  try {
    localStorage.setItem(LAYOUT_MODE_KEY, val)
  } catch {
    // 忽略隐私模式写入失败
  }
})

watch(
  shelfSource,
  val => {
    if (!props.initialSource) {
      try {
        localStorage.setItem(SOURCE_KEY, val)
      } catch {
        // 忽略隐私模式写入失败
      }
    }
    groups.value = []
    author.value = ''
    page.value = 1
  },
  { flush: 'sync' },
)

const loading = ref(false)
const opening = ref(false)
const failed = ref(false)
const series = ref<MangaSeries[]>([])
const cloudSeries = ref<U115IndexSeries[]>([])
const works = shallowRef<Work[]>([])
const groups = shallowRef<{ author: string; count: number }[]>([])
const total = ref(0)
const author = ref('')
const page = ref(1)
const pageSize = 24
const allCount = computed(() => groups.value.reduce((sum, group) => sum + group.count, 0))
const pages = computed(() => Math.ceil(total.value / pageSize))
watch(
  author,
  () => {
    page.value = 1
  },
  { flush: 'sync' },
)
watch([shelfSource, author, page], () => {
  hovered.value = null
  void load()
})
const books = computed(() => {
  if (shelfSource.value === 'doujin') {
    return works.value.map(mapWorkToShelfBook)
  }
  return shelfSource.value === '115'
    ? cloudSeries.value.map(mapU115IndexToShelfBook)
    : series.value.map(mapSeriesToShelfBook)
})
const hovered = ref<ShelfBookData | null>(null)
let reqId = 0

async function load() {
  const id = ++reqId
  loading.value = true
  failed.value = false
  try {
    if (shelfSource.value === 'doujin') {
      // 只取当前展示的 24 本，作者汇总不需要拉取每本的元数据和标签。
      const readable = 'pages:>0'
      const query = author.value ? `${readable} ${exactTag('author', author.value)}` : readable
      const [result, summary] = await Promise.all([
        doujinApi.listItems(page.value, query, 'title', pageSize),
        groups.value.length ? null : doujinApi.authors(readable),
      ])
      if (id !== reqId) return
      if (summary) groups.value = summary.authors
      total.value = result.total
      if (page.value > Math.max(1, pages.value)) {
        page.value = Math.max(1, pages.value)
        return
      }
      works.value = result.items.flatMap(item => {
        const work = toWork(item)
        return work && !work.is_corrupt && work.availability === 'available' ? [work] : []
      })
    } else if (shelfSource.value === '115') {
      const res = await mangaU115Api.listIndexSeries({ page: 1, count: 48, sort: 'updated_at' })
      if (!Array.isArray(res.items)) throw new Error('invalid')
      if (id === reqId) cloudSeries.value = res.items
    } else {
      const res = await mangaApi.listSeries({ page: 1, count: 48, sort: 'updated_at' })
      if (!Array.isArray(res.items)) throw new Error('invalid')
      if (id === reqId) series.value = res.items
    }
  } catch {
    if (id === reqId) failed.value = true
  } finally {
    if (id === reqId) loading.value = false
  }
}

/** 选书后直达阅读模式（115 来源读取索引直达阅读器，零列举请求）。 */
async function handleSelect(book: ShelfBookData) {
  if (opening.value || book.source !== shelfSource.value) return
  if (book.source === 'doujin') {
    if (book.doujinId == null) return
    emit('close')
    await router.push({ path: '/manga/reader', query: { id: String(book.doujinId), source: 'doujin' } })
    return
  }
  opening.value = true
  try {
    if (book.source === '115') {
      emit('close')
      if (book.cloudBookId && book.cloudCid) {
        await router.push({
          path: '/manga/reader',
          query: { id: String(book.cloudBookId), source: '115', cid: book.cloudCid },
        })
      } else {
        await router.push({ path: '/manga/115' })
      }
      return
    }
    const detail = await mangaApi.getSeriesDetail(book.seriesId)
    const readable = detail.items.find(item => !item.missing && !item.is_corrupt && item.availability === 'available')
    emit('close')
    if (readable) {
      await router.push({ path: '/manga/reader', query: { id: String(readable.id) } })
    } else {
      await router.push({ path: '/manga/detail', query: { id: String(book.seriesId) } })
    }
  } catch {
    emit('close')
    if (book.source === '115') {
      await router.push({ path: '/manga/115' })
    } else {
      await router.push({ path: '/manga/detail', query: { id: String(book.seriesId) } })
    }
  } finally {
    opening.value = false
  }
}

function openSourcePage() {
  emit('close')
  void router.push(shelfSource.value === 'doujin' ? '/manga/doujin' : '/manga/115')
}

function openSearch() {
  emit('close')
  void router.push(shelfSource.value === 'doujin' ? '/manga/doujin' : '/resource')
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') emit('close')
}

onMounted(() => {
  void load()
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  reqId++
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <div class="global-shelf-overlay" role="dialog" aria-modal="true" aria-label="全屏 3D 书架">
      <div v-if="loading || failed || !books.length" class="overlay-state">
        <p>
          {{
            loading
              ? '正在加载书架…'
              : failed
                ? '书架加载失败'
                : shelfSource === '115'
                  ? '115 本地索引暂无漫画，请先配置漫画目录并建立索引'
                  : shelfSource === 'doujin'
                    ? '暂无可阅读的同人志，请先扫描作品目录'
                    : '书架暂无漫画'
          }}
        </p>
        <div class="overlay-state-actions">
          <button type="button" class="overlay-pill" @click="emit('close')">退出</button>
          <button v-if="failed" type="button" class="overlay-pill" @click="load">重试</button>
          <button
            v-else-if="!loading && shelfSource !== 'local'"
            type="button"
            class="overlay-pill"
            @click="openSourcePage"
          >
            {{ shelfSource === 'doujin' ? '前往同人志书架' : '去配置 115 目录' }}
          </button>
        </div>
      </div>

      <MangaShelf3D
        v-else
        :key="shelfSource"
        :books="books"
        :layout-mode="layoutMode"
        stage-mood="obsidian"
        wave-preset="gentle"
        @hover-change="hovered = $event"
        @select="handleSelect"
      />

      <!-- 来源与布局独立切换，作者筛选仅作用于同人志。 -->
      <div class="overlay-controls">
        <button type="button" class="overlay-pill" @click="emit('close')">
          <VIcon icon="mdi-arrow-left" size="16" />
          <span>退出</span>
        </button>

        <div class="overlay-center-group">
          <div class="overlay-modes" role="group" aria-label="书架来源">
            <button
              v-for="opt in sourceOptions"
              :key="opt.value"
              type="button"
              class="overlay-mode-btn"
              :aria-pressed="shelfSource === opt.value"
              :disabled="opening"
              @click="shelfSource = opt.value"
            >
              <VIcon :icon="opt.icon" size="15" />
              <span>{{ opt.label }}</span>
            </button>
          </div>

          <div class="overlay-modes" role="group" aria-label="书架模式">
            <button
              v-for="opt in layoutOptions"
              :key="opt.value"
              type="button"
              class="overlay-mode-btn"
              :aria-pressed="layoutMode === opt.value"
              @click="layoutMode = opt.value"
            >
              <VIcon :icon="opt.icon" size="15" />
              <span>{{ opt.label }}</span>
            </button>
          </div>
          <div
            v-if="shelfSource === 'doujin' && !loading && !failed && groups.length"
            class="overlay-modes doujin-filter"
          >
            <select v-model="author" aria-label="筛选同人志作者">
              <option value="">全部作者 · {{ allCount }} 本</option>
              <option v-for="group in groups" :key="group.author" :value="group.author">
                {{ group.author }} · {{ group.count }} 本
              </option>
            </select>
            <template v-if="pages > 1">
              <button class="overlay-mode-btn" type="button" aria-label="上一页" :disabled="page === 1" @click="page--">
                ‹
              </button>
              <span aria-live="polite">{{ page }}/{{ pages }}</span>
              <button
                class="overlay-mode-btn"
                type="button"
                aria-label="下一页"
                :disabled="page === pages"
                @click="page++"
              >
                ›
              </button>
            </template>
          </div>
        </div>

        <button type="button" class="overlay-pill" @click="openSearch">
          <VIcon icon="mdi-magnify" size="16" />
          <span>搜索</span>
        </button>
      </div>

      <div v-if="hovered || opening" class="overlay-caption">
        {{ opening ? '正在进入阅读器…' : `${hovered?.title} · ${hovered?.volumeLabel}（点击直达阅读）` }}
      </div>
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
  padding-inline: 20px;
  text-align: center;
}
.overlay-state-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: center;
}
.overlay-controls {
  position: fixed;
  top: max(14px, env(safe-area-inset-top));
  inset-inline: 16px;
  z-index: 2510;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  pointer-events: none;
}
.overlay-center-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: center;
}
.overlay-pill,
.overlay-modes {
  pointer-events: auto;
  display: inline-flex;
  align-items: center;
  border: 2px solid #f2f2f2;
  border-radius: 999px;
  background: rgba(17, 17, 17, 0.92);
  color: #f2f2f2;
  box-shadow: 2px 2px 0 rgba(242, 242, 242, 0.45);
}
.overlay-pill {
  gap: 6px;
  padding: 7px 15px;
  font-size: 0.85rem;
  font-weight: 700;
  cursor: pointer;
}
.overlay-pill:hover {
  background: #f2f2f2;
  color: #111111;
}
.overlay-modes {
  padding: 3px;
  gap: 2px;
}
.overlay-mode-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  border-radius: 999px;
  color: #f2f2f2;
  font-size: 0.8rem;
  font-weight: 700;
  cursor: pointer;
}
.overlay-mode-btn:hover {
  background: rgba(242, 242, 242, 0.16);
}
.overlay-mode-btn[aria-pressed='true'] {
  background: #f2f2f2;
  color: #111111;
}
.doujin-filter {
  font-size: 0.8rem;
  font-variant-numeric: tabular-nums;
}
.doujin-filter select {
  appearance: auto;
  color-scheme: dark;
  background: #111;
  color: #fff;
  max-width: min(44vw, 14rem);
  padding-inline: 10px;
  height: 32px;
  border-radius: 999px;
  cursor: pointer;
}
.doujin-filter button {
  font-size: 1.25rem;
  line-height: 1;
  min-width: 34px;
}
.doujin-filter button:disabled {
  opacity: 0.4;
  cursor: default;
}
@media (max-width: 1024px) {
  .overlay-center-group {
    order: 1;
    width: 100%;
  }
  .overlay-mode-btn {
    min-height: 34px;
    padding-inline: 9px;
  }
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
