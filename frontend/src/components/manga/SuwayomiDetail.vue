<script setup lang="ts">
import { computed, onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import { getApiErrorMessage } from '@/api'
import { mangaSuwayomiApi as api, type SuwayomiChapter, type SuwayomiManga } from '@/api/mangaSuwayomi'
import MoreActions from './MoreActions.vue'

/** 父页负责队列快照；详情只在服务端确认操作后通知父页同步。 */
const props = defineProps<{ queuedIds: number[] }>()
const emit = defineEmits<{
  follow: [id: number, inLibrary: boolean]
  progress: [mangaId: number, unreadDelta: number]
  queued: [chapterId: number]
}>()

const visible = ref(false)
const manga = ref<SuwayomiManga>()
const chapters = ref<SuwayomiChapter[]>([])
const loading = ref(false)
const failed = ref(false)
const notice = ref('')
const following = ref(false)
const saving = ref(new Set<number>())
const sending = ref(new Set<number>())
const submitted = ref(new Set<number>())
const queued = computed(() => new Set([...props.queuedIds, ...submitted.value]))
const search = ref('')
const filter = ref<'all' | 'unread' | 'read' | 'downloaded'>('all')
const filtered = computed(() => {
  const term = search.value.trim().toLowerCase()
  return chapters.value.filter(ch => {
    if (filter.value === 'unread' && ch.is_read) return false
    if (filter.value === 'read' && !ch.is_read) return false
    if (filter.value === 'downloaded' && !ch.is_downloaded) return false
    return !term || `${ch.name} ${ch.chapter_number ?? ''} ${ch.scanlator ?? ''}`.toLowerCase().includes(term)
  })
})

const reading = ref(false)
const chapter = ref<SuwayomiChapter>()
const pages = ref<{ index: number; url: string }[]>([])
const fetching = ref(false)
const readerError = ref('')
const broken = ref(new Set<number>())
// 详情和阅读器分别失效；关闭阅读器不会打断当前漫画的其他操作。
let session = 0
let reader = 0

function closeReader() {
  reader++
  reading.value = false
  chapter.value = undefined
  pages.value = []
  broken.value.clear()
  readerError.value = ''
  fetching.value = false
}

function close() {
  session++
  closeReader()
  visible.value = false
  manga.value = undefined
  chapters.value = []
  following.value = false
  saving.value.clear()
  sending.value.clear()
  submitted.value.clear()
}
onBeforeUnmount(close)
onDeactivated(close)

// 队列快照接管后不再保留本地占位；取消排队后允许再下载。
watch(
  () => [...props.queuedIds],
  ids => {
    for (const id of ids) submitted.value.delete(id)
  },
)

function feedback(text: string, error = false) {
  notice.value = text
  failed.value = error
}

async function load(refresh: boolean) {
  if (!manga.value || following.value || saving.value.size || sending.value.size) return
  const seq = ++session
  loading.value = true
  feedback('')
  try {
    const result = await api.getManga(manga.value.id, refresh)
    if (session !== seq) return
    manga.value = { ...result.manga }
    chapters.value = result.chapters || []
    if (refresh) {
      submitted.value.clear()
      feedback('章节已刷新')
    }
  } catch (err) {
    if (session === seq) feedback(getApiErrorMessage(err) || '章节加载失败，请重试', true)
  } finally {
    if (session === seq) loading.value = false
  }
}

/** 打开新漫画时不直接修改父页的列表对象。 */
function open(book: SuwayomiManga) {
  close()
  manga.value = { ...book }
  filter.value = 'all'
  search.value = ''
  visible.value = true
  void load(false)
}
defineExpose({ open })

async function toggleFollow() {
  const book = manga.value
  if (!book || loading.value || following.value) return
  const seq = session
  following.value = true
  try {
    const result = await api.toggleLibrary(book.id, !book.in_library)
    if (session !== seq) return
    book.in_library = result.in_library
    emit('follow', book.id, result.in_library)
    feedback(result.in_library ? '已加入追更书架' : '已移出追更书架')
  } catch (err) {
    if (session === seq) feedback(getApiErrorMessage(err) || '更新追更状态失败', true)
  } finally {
    if (session === seq) following.value = false
  }
}

async function enqueue(ch: SuwayomiChapter) {
  if (loading.value || ch.is_downloaded || queued.value.has(ch.id) || sending.value.has(ch.id)) return
  const seq = session
  sending.value.add(ch.id)
  try {
    await api.enqueueDownloads([ch.id])
    if (session !== seq) return
    if (!props.queuedIds.includes(ch.id)) submitted.value.add(ch.id)
    emit('queued', ch.id)
    feedback('已加入下载队列')
  } catch (err) {
    if (session === seq) feedback(getApiErrorMessage(err) || '加入下载队列失败', true)
  } finally {
    if (session === seq) sending.value.delete(ch.id)
  }
}

async function read(ch: SuwayomiChapter) {
  if (loading.value || saving.value.has(ch.id)) return
  closeReader()
  const seq = reader
  chapter.value = ch
  reading.value = true
  fetching.value = true
  try {
    const result = await api.getChapterPages(ch.id)
    if (seq !== reader) return
    pages.value = result.pages || []
    if (!pages.value.length) readerError.value = '本章暂无可读图片'
  } catch (err) {
    if (seq === reader) readerError.value = getApiErrorMessage(err) || '章节加载失败'
  } finally {
    if (seq === reader) fetching.value = false
  }
}

function imageError(page: { index: number; url: string }) {
  if (pages.value.includes(page)) broken.value.add(page.index)
}

async function sync(ch: SuwayomiChapter, finish = false) {
  const book = manga.value
  if (!book || loading.value || saving.value.has(ch.id) || (finish && !pages.value.length)) return
  const seq = session
  const view = reader
  const next = finish || !ch.is_read
  saving.value.add(ch.id)
  if (finish) readerError.value = ''
  try {
    const result = await api.updateProgress(ch.id, {
      is_read: next,
      ...(finish ? { last_page_read: pages.value[pages.value.length - 1].index } : {}),
    })
    if (session !== seq) return
    if (result.is_read !== next) throw new Error('服务端尚未确认阅读状态，请重试')
    const delta = Number(ch.is_read) - Number(result.is_read)
    ch.is_read = result.is_read
    ch.last_page_read = result.last_page_read
    book.unread_count = Math.max(0, book.unread_count + delta)
    emit('progress', book.id, delta)
    if (finish && view === reader) closeReader()
    feedback(next ? '已同步已读状态' : '已标记为未读')
  } catch (err) {
    if (session !== seq) return
    const message = getApiErrorMessage(err) || '阅读状态同步失败，请重试'
    if (finish && view === reader) readerError.value = message
    else feedback(message, true)
  } finally {
    if (session === seq) saving.value.delete(ch.id)
  }
}
</script>

<template>
  <VDialog :model-value="visible" max-width="820" scrollable @update:model-value="!$event && close()">
    <VCard v-if="manga" :key="manga.id">
      <VCardTitle class="d-flex align-center gap-2">
        <span class="book-title flex-grow-1">{{ manga.title }}</span>
        <VBtn icon="mdi-close" variant="text" aria-label="关闭漫画详情" @click="close" />
      </VCardTitle>
      <div class="d-flex align-center flex-wrap gap-2 px-4 py-3">
        <VBtn
          :color="manga.in_library ? 'default' : 'primary'"
          :variant="manga.in_library ? 'tonal' : 'flat'"
          :loading="following"
          :disabled="loading"
          @click="toggleFollow"
          >{{ manga.in_library ? '移出书架' : '加入追更' }}</VBtn
        >
        <VBtn
          variant="text"
          prepend-icon="mdi-refresh"
          :loading="loading"
          :disabled="following || !!saving.size || !!sending.size"
          @click="load(true)"
          >刷新章节</VBtn
        >
      </div>
      <VAlert
        v-if="notice"
        :type="failed ? 'error' : 'success'"
        variant="tonal"
        density="compact"
        class="detail-feedback mx-4 mb-2 text-break"
        closable
        @click:close="notice = ''"
        >{{ notice }}</VAlert
      >
      <VCardText class="pt-0">
        <div class="text-body-2 font-weight-bold text-break">
          {{ [manga.author, manga.source_name].filter(Boolean).join(' · ') }}
        </div>
        <details v-if="manga.description" class="my-2 text-body-2">
          <summary class="cursor-pointer">作品简介</summary>
          <p class="text-break mt-2">{{ manga.description }}</p>
        </details>
        <VProgressLinear v-if="loading" indeterminate color="primary" class="my-4" />
        <template v-else-if="chapters.length">
          <VTextField
            v-model="search"
            placeholder="搜索章节、话数或翻译组"
            aria-label="搜索章节"
            hide-details
            density="compact"
            prepend-inner-icon="mdi-magnify"
            class="mt-3"
          />
          <VTabs v-model="filter" color="primary" density="compact" show-arrows class="my-2">
            <VTab value="all">全部</VTab><VTab value="unread">未读</VTab><VTab value="read">已读</VTab
            ><VTab value="downloaded">已下载</VTab>
          </VTabs>
          <div v-if="!filtered.length" class="py-6 text-center">
            <span class="mp-empty-bubble">没有符合条件的章节</span>
          </div>
          <div v-for="ch in filtered" :key="ch.id" class="chapter" :class="{ unread: !ch.is_read }">
            <button
              class="chapter-link"
              type="button"
              :disabled="saving.has(ch.id)"
              :aria-label="`阅读 ${ch.name}`"
              @click="read(ch)"
            >
              <span class="text-body-2" :class="ch.is_read ? 'text-medium-emphasis' : 'font-weight-bold'">{{
                ch.name
              }}</span>
              <span class="d-block text-caption text-medium-emphasis num">{{
                [
                  ch.is_read ? '已读' : '未读',
                  ch.is_downloaded ? '已下载' : queued.has(ch.id) ? '已排队' : sending.has(ch.id) ? '提交中' : '',
                  ch.page_count ? `${ch.page_count} 页` : '',
                  ch.scanlator,
                ]
                  .filter(Boolean)
                  .join(' · ')
              }}</span>
            </button>
            <VBtn size="small" variant="tonal" color="primary" :disabled="saving.has(ch.id)" @click="read(ch)"
              >阅读</VBtn
            >
            <MoreActions compact :label="`${ch.name} 的操作`">
              <VListItem
                :title="ch.is_downloaded ? '已下载' : queued.has(ch.id) ? '已在下载队列' : '下载章节'"
                prepend-icon="mdi-download-outline"
                :disabled="ch.is_downloaded || queued.has(ch.id) || sending.has(ch.id)"
                @click="enqueue(ch)"
              />
              <VListItem
                :title="ch.is_read ? '标为未读' : '标为已读'"
                prepend-icon="mdi-book-check-outline"
                :disabled="saving.has(ch.id)"
                @click="sync(ch)"
              />
            </MoreActions>
          </div>
        </template>
        <div v-else class="text-center py-6 text-medium-emphasis">
          <span class="mp-empty-bubble">{{ failed ? '未能获取章节' : '暂无章节，可尝试刷新章节' }}</span>
          <VBtn v-if="failed" variant="text" @click="load(false)">重试</VBtn>
        </div>
      </VCardText>
    </VCard>
  </VDialog>
  <VDialog :model-value="reading" fullscreen scrollable @update:model-value="!$event && closeReader()">
    <VCard v-if="chapter" :key="chapter.id">
      <VToolbar density="compact">
        <VBtn icon="mdi-close" aria-label="关闭阅读器" @click="closeReader" />
        <VToolbarTitle :title="chapter.name">{{ chapter.name }}</VToolbarTitle>
        <VBtn
          variant="tonal"
          color="primary"
          class="me-2"
          :disabled="!pages.length"
          :loading="saving.has(chapter.id)"
          @click="sync(chapter, true)"
          >读完并同步</VBtn
        >
      </VToolbar>
      <VAlert v-if="readerError" type="error" variant="tonal" density="compact"
        >{{ readerError }}<VBtn v-if="!pages.length" variant="text" @click="read(chapter)">重试</VBtn></VAlert
      >
      <VCardText class="reader-body pa-0">
        <div v-if="fetching" class="py-16 text-center"><VProgressCircular indeterminate /></div>
        <div v-else class="reader-pages">
          <div v-for="(page, i) in pages" :key="page.index">
            <div v-if="broken.has(page.index)" class="py-8 text-center">
              第 {{ i + 1 }} 页加载失败 <VBtn variant="tonal" @click="broken.delete(page.index)">重试</VBtn>
            </div>
            <img
              v-else
              :src="page.url"
              :alt="`第 ${i + 1} 页`"
              :loading="i ? 'lazy' : 'eager'"
              @error="imageError(page)"
            />
          </div>
          <div v-if="pages.length" class="text-center py-6">
            <VBtn color="primary" :loading="saving.has(chapter.id)" @click="sync(chapter, true)">读完并同步</VBtn>
          </div>
        </div>
      </VCardText>
    </VCard>
  </VDialog>
</template>

<style scoped>
.detail-feedback {
  flex: 0 0 auto;
  max-height: 16vh;
  overflow-y: auto;
}
.book-title,
.chapter-link {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: normal;
}
.book-title {
  max-height: 5rem;
  overflow-y: auto;
  font-weight: 800;
}
.chapter {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding-inline-start: 0.75rem;
  border-block-start: 1px dashed var(--mp-ink-soft);
}
.chapter.unread {
  box-shadow: inset 4px 0 var(--mp-ink);
}
.chapter:is(:hover, :focus-within) {
  background: var(--mp-tone-soft);
}
.chapter-link {
  text-align: start;
  flex: 1;
  padding-block: 0.75rem;
}
.chapter-link:hover {
  color: var(--mp-primary-fg);
}
.chapter-link:focus-visible {
  outline: 2px solid var(--mp-ring);
}
.reader-body {
  background: var(--mp-muted);
  overflow-y: auto;
}
.reader-pages {
  max-width: 60rem;
  margin-inline: auto;
}
.reader-pages img {
  display: block;
  width: 100%;
  min-height: 4rem;
}
</style>
