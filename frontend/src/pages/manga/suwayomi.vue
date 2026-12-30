<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getApiErrorMessage } from '@/api'
import {
  mangaSuwayomiApi as api,
  type SuwayomiCategory,
  type SuwayomiDownloadStatus,
  type SuwayomiManga,
  type SuwayomiSettings,
  type SuwayomiSettingsPayload,
  type SuwayomiSource,
} from '@/api/mangaSuwayomi'
import SuwayomiGrid from '@/components/manga/SuwayomiGrid.vue'
import MangaFollow from '@/components/manga/MangaFollow.vue'
import SuwayomiDetail from '@/components/manga/SuwayomiDetail.vue'
import SuwayomiQueue from '@/components/manga/SuwayomiQueue.vue'

const sections = [
  { id: 'library', title: '书架追更', icon: 'mdi-bookshelf' },
  { id: 'search', title: '在线检索', icon: 'mdi-magnify' },
  { id: 'downloads', title: '下载队列', icon: 'mdi-download-outline' },
  { id: 'settings', title: '连接设置', icon: 'mdi-cog-outline' },
] as const
type Section = (typeof sections)[number]['id']
const tab = ref<Section>('library')
const settings = ref<SuwayomiSettings>()
const enabled = computed(() => !!settings.value?.enabled)
const initializing = ref(true)
const initError = ref('')
const revision = ref(0)
const notice = ref<{ text: string; type: 'success' | 'info' | 'error'; section: Section }>()
function report(section: Section, text: string, type: 'success' | 'info' | 'error' = 'success') {
  notice.value = { section, text, type }
}
function message(err: unknown, fallback: string) {
  return getApiErrorMessage(err) || (err instanceof Error ? err.message : fallback)
}

const form = ref<SuwayomiSettingsPayload>({
  enabled: false,
  base_url: '',
  auth_mode: 'none',
  username: '',
  password: '',
  token: '',
  timeout: 15,
})
const saving = ref(false)
const testing = ref(false)
const busy = computed(() => saving.value || testing.value)
const invalidTimeout = computed(
  () => !Number.isFinite(form.value.timeout) || form.value.timeout < 2 || form.value.timeout > 120,
)
const invalidAddress = computed(() => !form.value.base_url?.trim())

const library = ref<SuwayomiManga[]>([])
const categories = ref<SuwayomiCategory[]>([])
const category = ref<number | null>(null)
const filter = ref('')
const unreadOnly = ref(false)
const loadingLibrary = ref(false)
const updating = ref(false)
const libraryError = ref('')
const unread = computed(() => library.value.filter(book => book.unread_count > 0).length)
const visibleBooks = computed(() => {
  const term = filter.value?.trim().toLowerCase()
  return library.value.filter(
    book =>
      (!unreadOnly.value || book.unread_count > 0) &&
      (!term ||
        [book.title, book.author, book.artist, book.source_name].some(field => field?.toLowerCase().includes(term))),
  )
})
function clearFilter() {
  filter.value = ''
  unreadOnly.value = false
}

const sources = ref<SuwayomiSource[]>([])
const sourceId = ref('')
const source = computed(() => sources.value.find(row => row.id === sourceId.value))
const sourceError = ref('')
const loadingSources = ref(false)
const mode = ref<'search' | 'popular' | 'latest'>('search')
const modes = computed(() => [
  { title: '关键词', value: 'search' },
  { title: '热门', value: 'popular' },
  ...(source.value?.supports_latest ? [{ title: '最新', value: 'latest' }] : []),
])
const query = ref('')
const searchPage = ref(0)
const hasNext = ref(false)
const results = ref<SuwayomiManga[]>([])
const searching = ref(false)
const searchError = ref('')
const retryPage = ref(1)
const searchPanel = ref<HTMLElement>()
const canSearch = computed(() => !!source.value && (mode.value !== 'search' || !!query.value?.trim()))
const queue = ref<InstanceType<typeof SuwayomiQueue>>()
const detail = ref<InstanceType<typeof SuwayomiDetail>>()
const queuedIds = ref<number[]>([])
function updateQueue(status: SuwayomiDownloadStatus) {
  queuedIds.value = status.queue.map(row => row.chapter_id)
}
function onQueued(id: number) {
  if (!queuedIds.value.includes(id)) queuedIds.value.push(id)
  void queue.value?.refresh()
}
function onFollow(id: number, followed: boolean) {
  for (const book of results.value) if (book.id === id) book.in_library = followed
  if (!followed) library.value = library.value.filter(book => book.id !== id)
  void loadLibrary()
}
function onProgress(id: number, delta: number) {
  for (const book of [...library.value, ...results.value])
    if (book.id === id) book.unread_count = Math.max(0, book.unread_count + delta)
}

// 分类、关键词或服务器切换后，迟到的旧请求不能覆盖新范围。
let librarySeq = 0
let searchSeq = 0
function resetSearch() {
  searchSeq++
  results.value = []
  searchPage.value = 0
  hasNext.value = false
  searching.value = false
  searchError.value = ''
}
watch([sourceId, mode, query], resetSearch, { flush: 'sync' })
watch(
  source,
  current => {
    if (mode.value === 'latest' && !current?.supports_latest) mode.value = 'search'
  },
  { flush: 'sync' },
)
watch(category, () => {
  clearFilter()
  library.value = []
  if (notice.value?.section === 'library') notice.value = undefined
  if (enabled.value) void loadLibrary()
})
async function loadLibrary() {
  if (!enabled.value) return
  const seq = ++librarySeq
  loadingLibrary.value = true
  libraryError.value = ''
  try {
    const data = await api.listLibrary(category.value)
    if (seq !== librarySeq) return
    categories.value = data.categories || []
    library.value = data.items || []
  } catch (err) {
    if (seq === librarySeq) libraryError.value = message(err, '书架加载失败')
  } finally {
    if (seq === librarySeq) loadingLibrary.value = false
  }
}
async function triggerLibraryUpdate() {
  if (!enabled.value || updating.value) return
  const scope = revision.value
  const selected = category.value
  updating.value = true
  notice.value = undefined
  try {
    const result = await api.updateLibrary(selected)
    if (scope !== revision.value || selected !== category.value) return
    report(
      'library',
      result.is_running ? '已提交检查，书架更新正在运行' : '已提交检查，当前没有运行中的更新任务',
      result.is_running ? 'success' : 'info',
    )
  } catch (err) {
    if (scope === revision.value && selected === category.value)
      report('library', message(err, '触发书架更新失败'), 'error')
  } finally {
    if (scope === revision.value) updating.value = false
  }
}
async function loadSources() {
  if (!enabled.value || loadingSources.value) return
  const scope = revision.value
  loadingSources.value = true
  sourceError.value = ''
  try {
    const data = await api.listSources()
    if (scope !== revision.value) return
    sources.value = data || []
    if (!source.value) sourceId.value = sources.value[0]?.id || ''
  } catch (err) {
    if (scope === revision.value) sourceError.value = message(err, '获取扩展源失败')
  } finally {
    if (scope === revision.value) loadingSources.value = false
  }
}
async function runSearch(page = 1) {
  if (!enabled.value || !canSearch.value || searching.value || loadingSources.value) return
  const seq = ++searchSeq
  searching.value = true
  searchError.value = ''
  retryPage.value = page
  try {
    const data = await api.search({
      source_id: sourceId.value,
      q: mode.value === 'search' ? query.value.trim() : '',
      page,
      mode: mode.value,
    })
    if (seq !== searchSeq) return
    results.value = data.items || []
    hasNext.value = data.has_next_page
    if (searchPage.value && tab.value === 'search') searchPanel.value?.scrollIntoView?.({ block: 'start' })
    searchPage.value = page
  } catch (err) {
    if (seq === searchSeq) searchError.value = message(err, '在线检索失败')
  } finally {
    if (seq === searchSeq) searching.value = false
  }
}

/** 服务配置变更后丢弃旧服务的分类、搜索结果、队列及详情。 */
function applySettings(data: SuwayomiSettings) {
  revision.value++
  librarySeq++
  settings.value = data
  form.value = {
    enabled: data.enabled,
    base_url: data.base_url || 'http://127.0.0.1:4567',
    auth_mode: data.auth_mode,
    username: data.username || '',
    password: '',
    token: '',
    timeout: data.timeout,
  }
  clearFilter()
  resetSearch()
  library.value = []
  categories.value = []
  sources.value = []
  sourceId.value = ''
  query.value = ''
  mode.value = 'search'
  queuedIds.value = []
  sourceError.value = libraryError.value = ''
  loadingLibrary.value = updating.value = loadingSources.value = false
  const reloadByCategory = category.value !== null
  category.value = null
  if (!data.enabled || route?.query.tab === 'settings') tab.value = 'settings'
  if (data.enabled) {
    if (!reloadByCategory) void loadLibrary()
    void loadSources()
  }
}
async function loadSettings() {
  initializing.value = true
  initError.value = ''
  try {
    applySettings(await api.getSettings())
  } catch (err) {
    initError.value = message(err, '读取配置失败')
  } finally {
    initializing.value = false
  }
}
async function saveSettings() {
  if (busy.value || invalidTimeout.value || (form.value.enabled && invalidAddress.value)) return
  saving.value = true
  try {
    applySettings(await api.saveSettings({ ...form.value }))
    report('settings', '配置已保存')
  } catch (err) {
    report('settings', message(err, '保存配置失败'), 'error')
  } finally {
    saving.value = false
  }
}
async function testConnection() {
  if (busy.value || invalidTimeout.value || invalidAddress.value) return
  testing.value = true
  try {
    const info = await api.testConnection({ ...form.value })
    report('settings', `连接成功（${info.name || 'Suwayomi'}${info.version ? ` ${info.version}` : ''}）`)
  } catch (err) {
    report('settings', message(err, '连接 Suwayomi 失败'), 'error')
  } finally {
    testing.value = false
  }
}
// 从全局搜索进入时预填关键词；选择来源并点击检索后才发起在线查询。
const route = useRoute()
watch([() => route?.query.q, enabled], ([q, ready]) => {
  if (!ready || typeof q !== 'string' || !q.trim()) return
  tab.value = 'search'
  mode.value = 'search'
  query.value = q.trim()
})
onMounted(loadSettings)
</script>

<template>
  <section class="tracking pa-2 pa-md-4" aria-label="Suwayomi 追更中心">
    <VCard class="mb-4">
      <div class="d-flex align-center justify-space-between flex-wrap gap-2 pa-4">
        <h1 class="text-h5 font-weight-bold">Suwayomi 追更中心</h1>
        <MangaFollow />
        <VChip
          v-if="settings"
          size="small"
          :color="enabled ? 'success' : 'secondary'"
          variant="tonal"
          :prepend-icon="enabled ? 'mdi-check-circle-outline' : 'mdi-power'"
          >{{ enabled ? '已启用' : '未启用' }}</VChip
        >
      </div>
      <nav class="sections" aria-label="追更中心导航">
        <button
          v-for="section in sections"
          :key="section.id"
          type="button"
          :aria-current="tab === section.id ? 'page' : undefined"
          :disabled="!enabled && section.id !== 'settings'"
          @click="tab = section.id"
        >
          <VIcon :icon="section.icon" size="small" />{{ section.title }}
          <span v-if="section.id === 'downloads' && queuedIds.length" class="num">{{ queuedIds.length }}</span>
        </button>
      </nav>
    </VCard>
    <VProgressLinear v-if="initializing" indeterminate aria-label="正在读取连接设置" />
    <VAlert v-else-if="initError" type="error" variant="tonal"
      >{{ initError }}<VBtn variant="text" @click="loadSettings">重试</VBtn></VAlert
    >
    <template v-else>
      <VAlert
        v-if="notice"
        v-show="notice.section === tab"
        :type="notice.type"
        role="status"
        variant="tonal"
        closable
        class="mb-3"
        @click:close="notice = undefined"
        >{{ notice.text }}</VAlert
      >
      <template v-if="enabled">
        <VCard v-if="tab === 'library'" class="pa-3 pa-md-4">
          <div class="library-tools">
            <VSelect
              v-model="category"
              :items="[{ id: null, name: '全部分类' }, ...categories]"
              item-title="name"
              item-value="id"
              label="分类"
              :mobile-layout="false"
              density="compact"
              hide-details
            />
            <VTextField
              v-model="filter"
              class="library-query"
              :mobile-layout="false"
              prepend-inner-icon="mdi-magnify"
              placeholder="筛选书名、作者或来源"
              aria-label="筛选书架"
              clearable
              density="compact"
              hide-details
            />
            <div class="d-flex align-center gap-1">
              <VBtn
                variant="text"
                icon="mdi-refresh"
                size="small"
                aria-label="刷新书架"
                title="刷新书架"
                :loading="loadingLibrary"
                @click="loadLibrary"
              />
              <VBtn
                color="primary"
                prepend-icon="mdi-cloud-sync-outline"
                :loading="updating"
                @click="triggerLibraryUpdate"
                >检查更新</VBtn
              >
            </div>
          </div>
          <div class="d-flex flex-wrap align-center justify-space-between gap-2 my-3">
            <span class="num text-caption text-medium-emphasis"
              >显示 {{ visibleBooks.length }} / {{ library.length }} 部</span
            >
            <VChip
              :aria-pressed="unreadOnly"
              :color="unreadOnly ? 'primary' : undefined"
              :prepend-icon="unreadOnly ? 'mdi-check' : 'mdi-book-open-outline'"
              size="small"
              @click="unreadOnly = !unreadOnly"
              >有未读 · {{ unread }}</VChip
            >
          </div>
          <VAlert v-if="libraryError" type="error" variant="tonal" class="mb-3"
            >{{ libraryError }}<VBtn variant="text" @click="loadLibrary">重试</VBtn></VAlert
          >
          <SuwayomiGrid
            v-if="visibleBooks.length || loadingLibrary"
            :items="visibleBooks"
            :loading="loadingLibrary"
            @select="detail?.open($event)"
          />
          <div v-else-if="!libraryError" class="empty">
            <VIcon icon="mdi-bookshelf" size="40" />
            <template v-if="library.length"
              ><span class="mp-empty-bubble">没有匹配的漫画</span
              ><VBtn variant="tonal" @click="clearFilter">清除筛选</VBtn></template
            >
            <template v-else-if="category !== null"
              ><span class="mp-empty-bubble">此分类暂无漫画</span
              ><VBtn variant="tonal" @click="category = null">查看全部分类</VBtn></template
            >
            <template v-else
              ><span class="mp-empty-bubble">追更书架还是空的</span
              ><VBtn color="primary" @click="tab = 'search'">去检索漫画</VBtn></template
            >
          </div>
        </VCard>
        <VCard v-if="tab === 'search'" class="pa-3 pa-md-4">
          <div ref="searchPanel" class="search-tools" :class="{ 'browse-mode': mode !== 'search' }">
            <VAutocomplete
              v-model="sourceId"
              :items="sources"
              :item-title="(s: SuwayomiSource) => (s.name ? [s.name, s.lang].filter(Boolean).join(' · ') : String(s))"
              item-value="id"
              :loading="loadingSources"
              :mobile-layout="false"
              label="扩展源"
              no-data-text="没有匹配的扩展源"
              density="compact"
              hide-details
            />
            <VBtn
              icon="mdi-refresh"
              variant="text"
              size="small"
              title="刷新扩展源"
              aria-label="刷新扩展源"
              :loading="loadingSources"
              @click="loadSources"
            />
            <VSelect
              v-model="mode"
              :items="modes"
              label="检索模式"
              :mobile-layout="false"
              density="compact"
              hide-details
            />
            <VTextField
              v-if="mode === 'search'"
              v-model="query"
              :mobile-layout="false"
              placeholder="输入漫画名"
              aria-label="搜索漫画名"
              clearable
              density="compact"
              hide-details
              @keyup.enter="runSearch()"
            />
            <VBtn
              color="primary"
              prepend-icon="mdi-magnify"
              :disabled="!canSearch || loadingSources"
              :loading="searching"
              @click="runSearch()"
              >检索</VBtn
            >
          </div>
          <VAlert v-if="sourceError" type="error" variant="tonal" class="mt-3"
            >{{ sourceError }}<VBtn variant="text" @click="loadSources">重试</VBtn></VAlert
          >
          <VAlert v-if="searchError" type="error" variant="tonal" class="mt-3"
            >{{ searchError }}<VBtn variant="text" @click="runSearch(retryPage)">重试</VBtn></VAlert
          >
          <SuwayomiGrid
            v-if="results.length || searching"
            class="mt-4"
            :items="results"
            search
            :source="source?.name"
            :loading="searching"
            @select="detail?.open($event)"
          />
          <div v-else-if="!sourceError && !searchError" class="empty">
            <VIcon icon="mdi-book-search-outline" size="40" />
            <span class="mp-empty-bubble">
              {{
                loadingSources
                  ? '正在加载扩展源…'
                  : !sources.length
                    ? '请在 Suwayomi 安装扩展，再刷新扩展源。'
                    : searchPage
                      ? '本页没有找到漫画'
                      : mode === 'search'
                        ? '选择扩展源，输入漫画名后检索。'
                        : '点击检索，浏览所选扩展源的漫画。'
              }}
            </span>
          </div>
          <div
            v-if="searchPage && (searchPage > 1 || hasNext)"
            class="d-flex flex-wrap align-center justify-center gap-3 mt-4"
          >
            <VBtn
              variant="tonal"
              size="small"
              :disabled="searchPage <= 1 || searching || loadingSources"
              @click="runSearch(searchPage - 1)"
              >上一页</VBtn
            >
            <span class="text-body-2 num">第 {{ searchPage }} 页</span>
            <VBtn
              variant="tonal"
              size="small"
              :disabled="!hasNext || searching || loadingSources"
              @click="runSearch(searchPage + 1)"
              >下一页</VBtn
            >
          </div>
        </VCard>
        <div v-show="tab === 'downloads'">
          <SuwayomiQueue
            ref="queue"
            :key="`queue-${revision}`"
            :enabled="enabled"
            :active="tab === 'downloads'"
            @updated="updateQueue"
          />
        </div>
        <SuwayomiDetail
          ref="detail"
          :key="`detail-${revision}`"
          :queued-ids="queuedIds"
          @queued="onQueued"
          @follow="onFollow"
          @progress="onProgress"
        />
      </template>
      <VCard v-show="tab === 'settings'" class="settings-panel mx-auto pa-4 pa-md-6">
        <VSwitch
          v-model="form.enabled"
          label="启用 Suwayomi-Server 对接"
          color="primary"
          hide-details
          :disabled="busy"
        />
        <p class="text-body-2 text-medium-emphasis mt-1 mb-4">
          填写 MangaPilot 后端可访问的服务地址。测试连接不会保存配置。
        </p>
        <div class="settings-grid">
          <VTextField
            v-model="form.base_url"
            class="full"
            :mobile-layout="false"
            :disabled="busy"
            label="服务地址"
            placeholder="http://127.0.0.1:4567"
            hide-details="auto"
            :error-messages="form.enabled && invalidAddress ? '请输入服务地址' : ''"
          />
          <VSelect
            v-model="form.auth_mode"
            :mobile-layout="false"
            :disabled="busy"
            :items="[
              { title: '无鉴权', value: 'none' },
              { title: '用户名和密码', value: 'basic' },
              { title: 'Bearer Token', value: 'bearer' },
            ]"
            label="鉴权方式"
            hide-details
          />
          <VTextField
            v-model.number="form.timeout"
            :mobile-layout="false"
            :disabled="busy"
            type="number"
            min="2"
            max="120"
            label="请求超时（秒）"
            hide-details="auto"
            :error-messages="invalidTimeout ? '请输入 2 到 120 秒' : ''"
          />
          <template v-if="form.auth_mode === 'basic'">
            <VTextField v-model="form.username" :mobile-layout="false" :disabled="busy" label="用户名" hide-details />
            <VTextField
              v-model="form.password"
              :mobile-layout="false"
              :disabled="busy"
              type="password"
              :label="settings?.password_configured ? '密码（留空保持不变）' : '密码'"
              hide-details
            />
          </template>
          <VTextField
            v-if="form.auth_mode === 'bearer'"
            v-model="form.token"
            class="full"
            :mobile-layout="false"
            :disabled="busy"
            type="password"
            :label="settings?.token_configured ? 'Bearer Token（留空保持不变）' : 'Bearer Token'"
            hide-details
          />
        </div>
        <div class="d-flex flex-wrap justify-end gap-2 mt-5">
          <VBtn
            variant="tonal"
            :loading="testing"
            :disabled="saving || invalidTimeout || invalidAddress"
            @click="testConnection"
            >测试连接</VBtn
          >
          <VBtn
            color="primary"
            :loading="saving"
            :disabled="testing || invalidTimeout || (form.enabled && invalidAddress)"
            @click="saveSettings"
            >保存配置</VBtn
          >
        </div>
      </VCard>
    </template>
  </section>
</template>

<style scoped>
.tracking {
  container-type: inline-size;
}
.sections {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border-block-start: var(--mp-frame-border);
}
.sections button {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  padding: 0.875rem 0.25rem;
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-body);
  border-inline-end: var(--mp-thin-border);
}
.sections button:not(:disabled, [aria-current]):hover {
  background: var(--mp-tone);
  color: var(--mp-ink);
}
.sections button[aria-current] {
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-weight: 800;
}
.sections button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.sections button:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -0.25rem;
}
.library-tools,
.search-tools,
.settings-grid {
  display: grid;
  gap: 0.75rem;
  align-items: center;
}
.library-tools,
.search-tools {
  padding-block-end: 0.75rem;
  border-block-end: 1px solid var(--mp-ink);
}
.library-tools {
  grid-template-columns: minmax(9rem, 1fr) minmax(12rem, 2fr) auto;
}
.search-tools {
  grid-template-columns: minmax(10rem, 1fr) auto 9rem minmax(10rem, 1.5fr) auto;
  scroll-margin-top: 5rem;
}
.search-tools.browse-mode {
  grid-template-columns: minmax(10rem, 1fr) auto 9rem auto;
}
.library-tools > *,
.search-tools > *,
.settings-grid > * {
  min-width: 0;
}
.settings-panel {
  max-width: 44rem;
}
.settings-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1.25rem;
  align-items: start;
}
.full {
  grid-column: 1/-1;
}
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1.375rem;
  background: var(--mp-tone-soft);
  padding: 3rem 0.5rem;
  text-align: center;
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-body);
}
@container (max-width: 46rem) {
  .library-tools {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0.5rem;
  }
  .library-query {
    grid-row: 2;
    grid-column: 1/-1;
  }
  .search-tools,
  .search-tools.browse-mode {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0.75rem 0.5rem;
  }
  .search-tools:not(.browse-mode) > :nth-child(3) {
    grid-column: 1/-1;
  }
}
@container (max-width: 33rem) {
  .sections button {
    flex-direction: column;
    gap: 0.25rem;
    font-size: var(--mp-text-caption);
    padding: 0.625rem 0.125rem;
  }
  .sections .num {
    display: none;
  }
  .settings-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@container (max-width: 22rem) {
  .library-tools {
    grid-template-columns: minmax(0, 1fr);
  }
  .library-tools > div:last-child {
    justify-content: space-between;
  }
}
</style>
