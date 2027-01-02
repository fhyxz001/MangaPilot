<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getApiErrorMessage } from '@/api'
import { mangaSuwayomiApi as api, type SuwayomiChapter, type SuwayomiManga } from '@/api/mangaSuwayomi'
import MoreActions from '@/components/manga/MoreActions.vue'

const route = useRoute()
const router = useRouter()
const mangaId = computed(() => Number(route.query.id || 0))
const manga = ref<SuwayomiManga>()
const chapters = ref<SuwayomiChapter[]>([])
const queuedIds = ref<number[]>([])
const loading = ref(false)
const following = ref(false)
const failed = ref(false)
const notice = ref('')
const showDesc = ref(false)
const search = ref('')
const filter = ref<'all' | 'unread' | 'read' | 'downloaded'>('all')
const saving = ref(new Set<number>())
const sending = ref(new Set<number>())
const queued = computed(() => new Set(queuedIds.value))

const filtered = computed(() => {
  const term = search.value.trim().toLowerCase()
  return chapters.value.filter(ch => {
    if (filter.value === 'unread' && ch.is_read) return false
    if (filter.value === 'read' && !ch.is_read) return false
    if (filter.value === 'downloaded' && !ch.is_downloaded) return false
    return !term || `${ch.name} ${ch.chapter_number ?? ''} ${ch.scanlator ?? ''}`.toLowerCase().includes(term)
  })
})

function feedback(text: string, error = false) {
  notice.value = text
  failed.value = error
}

async function load(refresh = false) {
  const id = mangaId.value
  if (!Number.isSafeInteger(id) || id <= 0) {
    manga.value = undefined
    chapters.value = []
    feedback('缺少有效的漫画编号', true)
    return
  }
  loading.value = true
  feedback('')
  try {
    const [result, dl] = await Promise.all([
      api.getManga(id, refresh),
      api.getDownloads().catch(() => ({ queue: [] })),
    ])
    manga.value = { ...result.manga }
    chapters.value = result.chapters || []
    queuedIds.value = dl.queue.map(row => row.chapter_id)
    if (refresh) feedback('章节已刷新')
  } catch (err) {
    feedback(getApiErrorMessage(err) || '章节加载失败，请重试', true)
  } finally {
    loading.value = false
  }
}

function goBack() {
  const prev = router.options.history.state.back
  if (typeof prev === 'string' && /^\/(?:manga\/suwayomi|resource)(?:\?|#|$)/.test(prev)) router.back()
  else void router.push('/manga/suwayomi?tab=library')
}

async function toggleFollow() {
  const book = manga.value
  if (!book || loading.value || following.value) return
  following.value = true
  try {
    const result = await api.toggleLibrary(book.id, !book.in_library)
    book.in_library = result.in_library
    feedback(result.in_library ? '已加入追更书架' : '已移出追更书架')
  } catch (err) {
    feedback(getApiErrorMessage(err) || '更新追更状态失败', true)
  } finally {
    following.value = false
  }
}

async function enqueue(ch: SuwayomiChapter) {
  if (ch.is_downloaded || queued.value.has(ch.id) || sending.value.has(ch.id)) return
  sending.value.add(ch.id)
  try {
    await api.enqueueDownloads([ch.id])
    if (!queuedIds.value.includes(ch.id)) queuedIds.value.push(ch.id)
    feedback('已加入下载队列')
  } catch (err) {
    feedback(getApiErrorMessage(err) || '加入下载队列失败', true)
  } finally {
    sending.value.delete(ch.id)
  }
}

async function toggleRead(ch: SuwayomiChapter) {
  if (saving.value.has(ch.id)) return
  const next = !ch.is_read
  saving.value.add(ch.id)
  try {
    const result = await api.updateProgress(ch.id, { is_read: next })
    if (result.is_read !== next) throw new Error('服务端尚未确认阅读状态，请重试')
    const delta = Number(ch.is_read) - Number(result.is_read)
    ch.is_read = result.is_read
    ch.last_page_read = result.last_page_read
    if (manga.value) manga.value.unread_count = Math.max(0, manga.value.unread_count + delta)
    feedback(next ? '已同步已读状态' : '已标记为未读')
  } catch (err) {
    feedback(getApiErrorMessage(err) || '阅读状态同步失败，请重试', true)
  } finally {
    saving.value.delete(ch.id)
  }
}

function openChapter(ch: SuwayomiChapter) {
  if (!manga.value) return
  void router.push({
    path: '/manga/reader',
    query: { id: ch.id, source: 'suwayomi', cid: manga.value.id, restart: ch.is_read ? '1' : undefined },
  })
}

const localBusy = ref(false)
const localSeries = ref<number>()
/** 单次最多提交 200 章，按目录由旧到新取，避免先入库最新几章。 */
const IMPORT_LIMIT = 200
const confirmImport = ref(false)
const importable = computed(() => [...filtered.value].reverse().slice(0, IMPORT_LIMIT))
watch([search, filter, mangaId], () => {
  confirmImport.value = false
})

async function addLocally(action: () => Promise<{ series_id: number }>, message: string) {
  if (localBusy.value) return
  localBusy.value = true
  try {
    localSeries.value = (await action()).series_id
    feedback(message)
  } catch (err) {
    feedback(getApiErrorMessage(err) || '加入本地书库失败', true)
  } finally {
    localBusy.value = false
  }
}
function followLocally(kind: 'volume' | 'chapter') {
  const id = mangaId.value
  void addLocally(
    () => api.followLocally(id, { kind, download: true }),
    '已加入本地追更，缺少的章节会分批下载并入库',
  )
}
function importChapters(rows: SuwayomiChapter[]) {
  const id = mangaId.value
  void addLocally(
    () =>
      api.importChapters(
        id,
        rows.map(row => row.id),
      ),
    `已安排 ${rows.length} 章入库，进度见任务中心`,
  )
}
function importFiltered() {
  if (!confirmImport.value) {
    confirmImport.value = true
    return
  }
  confirmImport.value = false
  importChapters(importable.value)
}

watch(mangaId, () => {
  void load(false)
})
onMounted(() => {
  void load(false)
})
</script>

<template>
  <section class="suwayomi-detail-page pa-2 pa-md-4">
    <VBtn variant="text" prepend-icon="mdi-arrow-left" class="mb-3" @click="goBack">返回追更中心</VBtn>

    <VCard v-if="loading && !manga" class="pa-4 detail-skel" aria-label="加载在线漫画详情">
      <div class="detail-skel__cover mp-cover-frame" />
      <div class="detail-skel__info">
        <div class="detail-skel__line detail-skel__line--title" />
        <div class="detail-skel__line" style="inline-size: 55%" />
        <div class="detail-skel__line detail-skel__line--btn" />
      </div>
    </VCard>

    <VAlert v-else-if="failed && !manga" type="error" variant="tonal">
      {{ notice }}
      <VBtn variant="text" size="small" @click="load(false)">重试</VBtn>
    </VAlert>

    <VCard v-else-if="manga" class="pa-4">
      <div class="hero">
        <div class="mp-cover-frame hero-cover">
          <VImg v-if="manga.thumbnail_url" :src="manga.thumbnail_url" cover height="100%" />
          <VIcon v-else icon="mdi-book-open-page-variant-outline" size="42" />
        </div>
        <div class="hero-info">
          <h1 class="text-h5 font-weight-bold text-break">{{ manga.title }}</h1>
          <p class="text-body-2 text-medium-emphasis mt-1 mb-3">
            {{ [manga.author, manga.source_name].filter(Boolean).join(' · ') }}
          </p>
          <div class="d-flex align-center flex-wrap gap-2">
            <VBtn
              :color="manga.in_library ? 'default' : 'primary'"
              :variant="manga.in_library ? 'tonal' : 'flat'"
              :loading="following"
              :disabled="loading"
              @click="toggleFollow"
              >{{ manga.in_library ? '移出书架' : '加入追更' }}</VBtn
            >
            <VMenu>
              <template #activator="{ props: menu }">
                <VBtn v-bind="menu" variant="tonal" prepend-icon="mdi-bookshelf" :loading="localBusy">追更并入库</VBtn>
              </template>
              <VList density="compact">
                <VListItem
                  title="按话补齐"
                  subtitle="定时检查连载话，缺少的自动入库"
                  @click="followLocally('chapter')"
                />
                <VListItem title="按卷补齐" subtitle="只处理标明卷号的章节" @click="followLocally('volume')" />
              </VList>
            </VMenu>
            <VBtn v-if="localSeries" variant="text" :to="{ path: '/manga/detail', query: { id: localSeries } }"
              >查看本地系列</VBtn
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
          <div v-if="manga.description" class="mt-3">
            <VBtn size="small" variant="text" class="px-0" :aria-expanded="showDesc" @click="showDesc = !showDesc">
              {{ showDesc ? '收起简介' : '展开简介' }}
            </VBtn>
            <p v-if="showDesc" class="text-body-2 text-break mt-1 mb-0">{{ manga.description }}</p>
          </div>
        </div>
      </div>

      <p v-if="notice && !failed" class="text-caption text-medium-emphasis mt-3 mb-0">{{ notice }}</p>
      <VAlert v-if="notice && failed" type="error" variant="tonal" density="compact" class="mt-3">{{ notice }}</VAlert>

      <VDivider class="my-4" />
      <VProgressLinear v-if="loading" indeterminate color="primary" class="mb-3" />
      <template v-if="chapters.length">
        <VTextField
          v-model="search"
          placeholder="搜索章节、话数或翻译组"
          aria-label="搜索章节"
          hide-details
          density="compact"
          prepend-inner-icon="mdi-magnify"
        />
        <VTabs v-model="filter" color="primary" density="compact" show-arrows class="my-2">
          <VTab value="all">全部</VTab>
          <VTab value="unread">未读</VTab>
          <VTab value="read">已读</VTab>
          <VTab value="downloaded">已下载</VTab>
        </VTabs>
        <div v-if="importable.length" class="d-flex justify-end mb-2">
          <VBtn size="small" :variant="confirmImport ? 'flat' : 'text'" :disabled="localBusy" @click="importFiltered">{{
            confirmImport
              ? `确认下载 ${importable.length} 章到本地书库？`
              : filtered.length > IMPORT_LIMIT
                ? `将最早的 ${IMPORT_LIMIT} 章加入本地书库`
                : `将列出的 ${filtered.length} 章加入本地书库`
          }}</VBtn>
        </div>
        <div v-if="!filtered.length" class="py-6 text-center">
          <span class="mp-empty-bubble">没有符合条件的章节</span>
        </div>
        <div
          v-for="ch in filtered"
          :key="ch.id"
          class="chapter"
          :class="{ unread: !ch.is_read }"
          tabindex="0"
          @click="openChapter(ch)"
          @keydown.enter.self="openChapter(ch)"
        >
          <div class="chapter-link">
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
          </div>
          <VBtn
            size="small"
            variant="tonal"
            color="primary"
            :disabled="saving.has(ch.id)"
            @click.stop="openChapter(ch)"
            >阅读</VBtn
          >
          <div @click.stop>
            <MoreActions compact :label="`${ch.name} 的操作`">
              <VListItem
                :title="ch.is_downloaded ? '已下载' : queued.has(ch.id) ? '已在下载队列' : '下载到 Suwayomi'"
                prepend-icon="mdi-download-outline"
                :disabled="ch.is_downloaded || queued.has(ch.id) || sending.has(ch.id)"
                @click="enqueue(ch)"
              />
              <VListItem
                title="加入本地书库"
                prepend-icon="mdi-bookshelf"
                :disabled="localBusy"
                @click="importChapters([ch])"
              />
              <VListItem
                :title="ch.is_read ? '标为未读' : '标为已读'"
                prepend-icon="mdi-book-check-outline"
                :disabled="saving.has(ch.id)"
                @click="toggleRead(ch)"
              />
            </MoreActions>
          </div>
        </div>
      </template>
      <div v-else-if="!loading" class="text-center py-6 text-medium-emphasis">
        <span class="mp-empty-bubble">暂无章节，可尝试刷新章节</span>
      </div>
    </VCard>
  </section>
</template>

<style scoped>
.suwayomi-detail-page {
  max-inline-size: 980px;
  margin-inline: auto;
}
.hero,
.detail-skel {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
}
.hero-cover,
.detail-skel__cover {
  flex: 0 0 156px;
  inline-size: 156px;
  background: var(--mp-tone-soft);
}
.hero-info,
.detail-skel__info {
  flex: 1 1 220px;
  min-inline-size: 0;
}
.detail-skel__info {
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
  block-size: 1.8rem;
  inline-size: 68%;
}
.detail-skel__line--btn {
  block-size: 2.25rem;
  inline-size: 8.5rem;
}
.chapter {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding-inline-start: 0.75rem;
  border-block-start: 1px dashed var(--mp-ink-soft);
  cursor: pointer;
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
  min-inline-size: 0;
  padding-block: 0.75rem;
  overflow-wrap: anywhere;
}
</style>
