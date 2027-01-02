<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { getApiErrorMessage } from '@/api'
import { formatBytes } from '@/api/manga'
import {
  formatCharacters,
  nextNovel,
  novelApi,
  novelDetailRoute,
  novelReaderRoute,
  type NovelBook,
  type NovelSeriesDetail,
} from '@/api/novel'
import MoreActions from '@/components/manga/MoreActions.vue'
import NovelEditDialog from '@/components/novel/NovelEditDialog.vue'

const route = useRoute()
const router = useRouter()
const name = computed(() => (typeof route.query.name === 'string' ? route.query.name : ''))
const series = shallowRef<NovelSeriesDetail>()
const loading = ref(false)
const error = ref('')
const notice = ref('')
const editing = ref<NovelBook>()
const renaming = ref(false)
const target = ref('')
const busy = ref(false)
const expanded = ref(false)
const resume = computed(() => nextNovel(series.value?.books ?? []))
/** 简介较长时默认折叠，避免把书籍列表推到很下面。 */
const long = computed(() => (series.value?.description.length ?? 0) > 160)
let sequence = 0

async function load() {
  const current = ++sequence
  error.value = ''
  if (!name.value) {
    series.value = undefined
    error.value = '缺少系列名称，请从书架重新进入。'
    return
  }
  loading.value = true
  try {
    const result = await novelApi.detail(name.value)
    if (current === sequence) series.value = result
  } catch (cause) {
    if (current !== sequence) return
    series.value = undefined
    error.value = getApiErrorMessage(cause) || '无法读取系列详情，请重试。'
  } finally {
    if (current === sequence) loading.value = false
  }
}
/** 改名或移动书籍后，当前系列可能已不存在，跟随到新的系列。 */
async function follow(next: string) {
  if (next === name.value) return load()
  await router.replace(novelDetailRoute(next))
}
async function saved(next: string) {
  const only = series.value?.books.length === 1
  editing.value = undefined
  await (only ? follow(next) : load())
}
async function run(action: () => Promise<unknown>, failure: string) {
  if (busy.value) return
  busy.value = true
  notice.value = ''
  try {
    await action()
  } catch (cause) {
    notice.value = getApiErrorMessage(cause) || failure
  } finally {
    busy.value = false
  }
}
function toggleFavorite() {
  const current = series.value
  if (!current) return
  void run(async () => {
    const { favorite } = await novelApi.favorite(current.name, !current.favorite)
    series.value = { ...current, favorite }
  }, '收藏失败，请重试')
}
function rename() {
  const next = target.value.trim()
  const current = series.value
  if (!current || !next) return
  void run(async () => {
    const result = await novelApi.rename(current.name, next)
    renaming.value = false
    await follow(result.name)
  }, '改名失败，请重试')
}
function mark(book: NovelBook, finished: boolean) {
  void run(async () => {
    await novelApi.finish(book.id, finished)
    await load()
  }, '修改阅读状态失败，请重试')
}
function openRename() {
  target.value = series.value?.name ?? ''
  renaming.value = true
}
function goBack() {
  const previous = router.options.history.state.back
  if (typeof previous === 'string' && /^\/novel(?:\?|$)/.test(previous)) router.back()
  else void router.push('/novel')
}
function status(book: NovelBook) {
  if (book.finished) return '已读完'
  return book.last_read_at ? `读到 ${book.percent}%` : '未读'
}
watch(name, load)
onMounted(load)
</script>

<template>
  <section class="novel-detail">
    <VBtn variant="text" prepend-icon="mdi-arrow-left" class="mb-2" @click="goBack">返回轻小说</VBtn>
    <VProgressLinear v-if="loading && !series" indeterminate aria-label="读取系列详情" />
    <VAlert v-else-if="error" type="error" variant="tonal"
      >{{ error }}<VBtn v-if="name" variant="text" @click="load">重试</VBtn></VAlert
    >
    <template v-if="series">
      <header class="intro">
        <div class="mp-cover-frame intro-cover">
          <VImg v-if="series.cover_url" :src="series.cover_url" alt="" cover width="100%" height="100%" />
          <div v-else class="intro-blank"><VIcon icon="mdi-book-open-variant" size="44" /></div>
        </div>
        <div class="intro-text">
          <h1>{{ series.name }}</h1>
          <p class="facts">
            {{
              [
                series.author,
                series.publisher,
                `${series.volumes} 本`,
                formatCharacters(series.characters),
                series.finished ? `已读 ${series.finished} 本` : '',
              ]
                .filter(Boolean)
                .join(' · ')
            }}
          </p>
          <div class="actions">
            <VBtn
              v-if="resume"
              color="primary"
              prepend-icon="mdi-book-open-page-variant"
              :to="novelReaderRoute(resume.book.id, resume.restart)"
              >{{ resume.label }}</VBtn
            >
            <VBtn
              variant="tonal"
              :aria-pressed="series.favorite"
              :prepend-icon="series.favorite ? 'mdi-heart' : 'mdi-heart-outline'"
              :disabled="busy"
              @click="toggleFavorite"
              >{{ series.favorite ? '已收藏' : '收藏' }}</VBtn
            >
            <VBtn variant="text" prepend-icon="mdi-pencil-outline" @click="openRename">系列改名</VBtn>
          </div>
          <p v-if="resume && resume.label !== '开始阅读'" class="facts">{{ resume.book.title }}</p>
          <div v-if="series.tags.length" class="tags">
            <RouterLink v-for="tag in series.tags" :key="tag" :to="{ path: '/novel', query: { q: tag } }">{{
              tag
            }}</RouterLink>
          </div>
          <template v-if="series.description">
            <p class="description" :class="{ folded: long && !expanded }">{{ series.description }}</p>
            <VBtn v-if="long" size="small" variant="text" @click="expanded = !expanded">{{
              expanded ? '收起简介' : '展开简介'
            }}</VBtn>
          </template>
        </div>
      </header>
      <VAlert v-if="notice" type="error" variant="tonal" density="compact" class="my-3">{{ notice }}</VAlert>
      <h2>全部书籍</h2>
      <ol class="books">
        <li v-for="book in series.books" :key="book.id">
          <img v-if="book.cover_url" :src="book.cover_url" alt="" loading="lazy" />
          <span v-else class="book-blank"><VIcon icon="mdi-book-open-variant" size="20" /></span>
          <span class="book-text">
            <strong v-if="book.error">{{ book.title }}</strong>
            <RouterLink v-else :to="novelReaderRoute(book.id)">{{ book.title }}</RouterLink>
            <small v-if="book.error" class="text-error">{{ book.error }}</small>
            <small v-else>{{
              [
                status(book),
                `${book.chapters} 章`,
                formatCharacters(book.characters),
                formatBytes(book.file_size),
              ].join(' · ')
            }}</small>
          </span>
          <div class="book-actions">
            <MoreActions compact :label="`${book.title} 的操作`">
              <VListItem
                v-if="!book.error"
                :title="book.finished ? '标为未读' : '标为已读'"
                prepend-icon="mdi-book-check-outline"
                :disabled="busy"
                @click="mark(book, !book.finished)"
              />
              <VListItem title="修改信息" prepend-icon="mdi-pencil-outline" @click="editing = book" />
              <VListItem
                title="下载原文件"
                prepend-icon="mdi-download-outline"
                :href="novelApi.fileUrl(book.id)"
                target="_blank"
              />
            </MoreActions>
          </div>
        </li>
      </ol>
    </template>

    <NovelEditDialog :book="editing" @close="editing = undefined" @saved="saved" />
    <VDialog v-model="renaming" max-width="460">
      <VCard>
        <VCardTitle>系列改名</VCardTitle>
        <VCardText>
          <VTextField v-model="target" label="系列名称" maxlength="300" density="compact" hide-details />
          <p class="facts mt-3 mb-0">改成已有系列的名称会把两个系列合并。以后扫描到的新卷也归入新名称。</p>
        </VCardText>
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" @click="renaming = false">取消</VBtn>
          <VBtn color="primary" variant="flat" :disabled="!target.trim()" :loading="busy" @click="rename">保存</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </section>
</template>

<style scoped>
.novel-detail {
  max-inline-size: 980px;
  margin-inline: auto;
  padding: 16px;
}
.intro {
  display: flex;
  flex-wrap: wrap;
  gap: 22px;
}
.intro-cover {
  flex: none;
  inline-size: 178px;
  block-size: fit-content;
}
.intro-blank,
.book-blank {
  display: grid;
  place-items: center;
  background: var(--mp-tone);
  color: var(--mp-ink-muted);
}
.intro-blank {
  block-size: 100%;
}
.intro-text {
  display: grid;
  flex: 1 1 300px;
  align-content: start;
  justify-items: start;
  gap: 10px;
  min-inline-size: 0;
}
h1 {
  font-size: var(--mp-text-page-title);
  overflow-wrap: anywhere;
}
h2 {
  margin-block: 26px 6px;
  font-size: var(--mp-text-title);
  font-weight: 800;
}
.facts {
  margin: 0;
  color: var(--mp-ink-muted);
  overflow-wrap: anywhere;
}
.actions,
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.tags a {
  padding: 2px 8px;
  border: 1px solid var(--mp-ink-soft);
  color: inherit;
  font-size: var(--mp-text-caption);
  text-decoration: none;
}
.tags a:is(:hover, :focus-visible) {
  background: var(--mp-ink);
  color: var(--mp-paper);
}
.description {
  margin: 0;
  overflow-wrap: anywhere;
  white-space: pre-line;
}
.description.folded {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
  overflow: hidden;
}
.books {
  margin: 0;
  padding: 0;
  list-style: none;
}
.books li {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  padding-block: 9px;
  border-block-start: 1px dashed var(--mp-ink-soft);
}
.books li > :is(img, .book-blank) {
  flex: none;
  inline-size: 44px;
  block-size: 62px;
  object-fit: cover;
}
.book-text {
  display: grid;
  flex: 1;
  gap: 2px;
  min-inline-size: 0;
  overflow-wrap: anywhere;
}
.book-text small {
  color: var(--mp-ink-muted);
  font-variant-numeric: tabular-nums;
}
.book-text a {
  color: inherit;
  font-weight: 700;
  text-decoration: none;
}
/* 书名链接铺满整行，操作菜单叠在它上面。 */
.book-text a::after {
  content: '';
  position: absolute;
  inset: 0;
}
.book-text a:is(:hover, :focus-visible) {
  text-decoration: underline;
}
.book-actions {
  position: relative;
  z-index: 1;
}
@media (max-width: 600px) {
  .novel-detail {
    padding: 8px;
  }
  .intro-cover {
    inline-size: 120px;
  }
  .intro-text {
    flex-basis: 190px;
  }
}
</style>
