<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue'
import { social, type ShelfEntry, type HistoryEntry } from '@/api/mangaSocial'
import { useRoute, useRouter } from 'vue-router'

const sections = [
  ['history', '阅读历史'],
  ['all', '我的书单'],
  ['recommend', '推荐'],
]
const statuses = [
  ['all', '全部标记'],
  ['want', '想读'],
  ['reading', '在读'],
  ['read', '已读'],
  ['paused', '暂停'],
  ['reread', '重读'],
  ['dropped', '弃读'],
]
const views = [...sections, ...statuses, ['opds', 'OPDS']]
const route = useRoute()
const router = useRouter()
const requestedView = () => views.find(([key]) => key === route.query.view)?.[0] ?? 'history'
const view = ref(requestedView())
const onShelf = computed(() => statuses.some(([key]) => key === view.value))
const page = ref(1)
const size = 24
const total = ref(0)
const pages = computed(() => Math.ceil(total.value / size))
const loading = ref(false)
const error = ref('')
const clearing = ref(false)
const confirmClearKey = ref<string | null>(null)
const entries = ref<(ShelfEntry | HistoryEntry)[]>([])
const enabled = ref(false)
const url = `${window.location.origin}/api/v1/manga/social/opds`
const copied = ref('')
let sequence = 0
let active = false
async function load(next = page.value) {
  const seq = ++sequence
  page.value = next
  loading.value = true
  error.value = ''
  try {
    const data = await social.list(view.value === 'opds' ? 'all' : view.value, next, size)
    if (seq !== sequence) return
    if (!Array.isArray(data?.items)) throw new Error('无效的阅读列表')
    enabled.value = data.opds_enabled
    total.value = data.total
    if (next > 1 && next > pages.value) {
      void load(Math.max(1, pages.value))
      return
    }
    entries.value = data.items
  } catch {
    if (seq === sequence) error.value = '加载失败，请检查服务连接后重试。'
  } finally {
    if (seq === sequence) loading.value = false
  }
}
function switchView(value: unknown) {
  if (view.value === value) return
  void router.replace({ query: { view: value === 'history' ? undefined : String(value) } })
}
function syncView() {
  if (!active || route.path !== '/manga/history' || requestedView() === view.value) return
  view.value = requestedView()
  entries.value = []
  total.value = 0
  void load(1)
}
watch(() => route.query.view, syncView)
function clearKey(item?: HistoryEntry) {
  return item ? `item-${item.id}-${item.created}` : 'all'
}
function openHistory(item: HistoryEntry) {
  if (!item.available) return
  void router.push({ path: '/manga/reader', query: { id: item.id, restart: item.finished ? '1' : undefined } })
}
async function clear(item?: HistoryEntry) {
  if (clearing.value) return
  const key = clearKey(item)
  if (confirmClearKey.value !== key) {
    confirmClearKey.value = key
    return
  }
  confirmClearKey.value = null
  clearing.value = true
  try {
    await social.clear(item)
    window.dispatchEvent(new Event('manga-social-change'))
  } catch {
    error.value = '清除阅读记录失败，请重试。'
  } finally {
    clearing.value = false
  }
}
function reload() {
  if (active) void load()
}
function start() {
  if (active) return
  active = true
  window.addEventListener('manga-social-change', reload)
  if (view.value === requestedView()) reload()
  else syncView()
}
function stop() {
  active = false
  sequence++
  window.removeEventListener('manga-social-change', reload)
}
onMounted(start)
onActivated(start)
onDeactivated(stop)
onBeforeUnmount(stop)
async function copyAddress() {
  try {
    await navigator.clipboard.writeText(url)
    copied.value = '地址已复制'
  } catch {
    copied.value = '请手动选中上方地址并复制'
  }
}
</script>
<template>
  <section class="reading-hub">
    <div class="d-flex align-center flex-wrap gap-2">
      <h1 class="text-h5 font-weight-bold">我的阅读</h1>
      <VSpacer />
      <VBtn variant="text" icon="mdi-refresh" aria-label="刷新阅读面板" :loading="loading" @click="reload" />
      <VBtn to="/manga" variant="tonal" prepend-icon="mdi-bookshelf">浏览书库</VBtn>
    </div>
    <VCard>
      <nav class="reading-sections" aria-label="阅读分类">
        <button
          v-for="[key, title] in sections"
          :key="key"
          type="button"
          :aria-current="(onShelf ? key === 'all' : view === key) ? 'page' : undefined"
          @click="switchView(key)"
        >
          {{ title }}
        </button>
      </nav>
      <VDivider />
      <VProgressLinear v-if="loading" indeterminate aria-label="加载阅读面板" />
      <VCardText>
        <VAlert v-if="error" type="error" variant="tonal"
          >{{ error }}<VBtn variant="text" @click="load()">重试</VBtn></VAlert
        >
        <div v-else-if="view === 'opds'" class="opds">
          <h3>
            在其他阅读器打开本地漫画
            <VChip size="small" :color="enabled ? 'success' : 'secondary'">{{ enabled ? '已启用' : '未启用' }}</VChip>
          </h3>
          <p>
            使用支持 OPDS-PSE 的阅读器可逐页阅读本地漫画和图片目录，无需下载整卷。普通 OPDS 阅读器可下载原始
            CBZ、ZIP、CBR、RAR、PDF 文件。目录不包含同人志和 115 云书架。
          </p>
          <VTextField
            label="OPDS 目录地址"
            :model-value="url"
            readonly
            append-inner-icon="mdi-content-copy"
            @click:append-inner="copyAddress"
            :hint="copied"
            :persistent-hint="Boolean(copied)"
          />
          <p>验证类型：HTTP Basic；用户名：<code>manga</code>；密码：独立 OPDS 令牌。也支持 Bearer 认证。</p>
          <p>
            部署时设置环境变量 <code>MANGAPILOT_OPDS_TOKEN</code> 为 32 至 256 位随机可打印 ASCII
            字符（无空格），重启后端生效。移除变量并重启即可关闭。
          </p>
          <VAlert type="info" variant="tonal"
            >令牌仅保护 OPDS 目录、逐页阅读和下载，请使用 HTTPS，避免将令牌放入地址或公开其他管理接口。</VAlert
          >
        </div>
        <template v-else>
          <div class="d-flex gap-2 flex-wrap align-center mb-4 text-medium-emphasis">
            <span v-if="view === 'recommend'">根据阅读足迹推荐的未读漫画</span>
            <span v-else-if="view === 'history'">最近阅读</span>
            <VSelect
              v-else
              class="status-select"
              label="阅读状态"
              :model-value="view"
              :items="statuses.map(([value, title]) => ({ title, value }))"
              density="compact"
              variant="outlined"
              hide-details
              @update:model-value="switchView"
            />
            <VSpacer />
            <span>{{ total }} {{ view === 'history' ? '条' : '部' }}</span>
            <template v-if="view === 'history' && total">
              <VBtn
                size="small"
                :variant="confirmClearKey === 'all' ? 'flat' : 'text'"
                color="error"
                :loading="clearing"
                @click="clear()"
                >{{ confirmClearKey === 'all' ? '确认清空？' : '清空历史' }}</VBtn
              >
              <VBtn v-if="confirmClearKey === 'all'" size="small" variant="text" @click="confirmClearKey = null"
                >取消</VBtn
              >
            </template>
          </div>
          <div v-if="!loading && !entries.length" class="reading-empty text-center pa-8">
            <VIcon icon="mdi-book-open-blank-variant" size="42" color="secondary" />
            <p class="mp-empty-bubble mt-3 mb-6">
              {{
                view === 'recommend' ? '暂无更多未读漫画' : view === 'history' ? '还没有阅读记录' : '这份书单还是空的'
              }}
            </p>
            <VBtn variant="tonal" color="primary" to="/manga">去书架挑一本</VBtn>
          </div>
          <div v-else class="shelf-grid">
            <article
              v-for="item in entries"
              :key="'created' in item ? `${item.id}-${item.created}` : item.id"
              class="book"
              :class="{ 'book--clickable': 'created' in item && item.available }"
              @click="'created' in item && openHistory(item)"
            >
              <RouterLink
                v-if="!('created' in item)"
                class="mp-cover-frame cover"
                :to="{ path: '/manga/detail', query: { id: item.id } }"
                :aria-label="item.title"
              >
                <VImg v-if="item.cover" :src="item.cover" cover width="100%" height="100%" />
                <VIcon v-else icon="mdi-book-open-outline" size="32" />
              </RouterLink>
              <div v-else class="mp-cover-frame cover">
                <VImg v-if="item.cover" :src="item.cover" cover width="100%" height="100%" />
                <VIcon v-else icon="mdi-book-open-outline" size="32" />
              </div>
              <div class="book-body">
                <template v-if="'created' in item">
                  <b class="text-truncate">{{ item.series || item.title }}</b>
                  <span v-if="item.series" class="text-truncate">{{ item.title }}</span>
                  <small>{{ new Date(item.updated * 1000).toLocaleString() }}</small>
                  <VProgressLinear
                    :model-value="(100 * item.page) / Math.max(1, item.total)"
                    color="primary"
                    :aria-label="`${item.title} 阅读进度`"
                  />
                  <small>{{ item.finished ? '已读完 · ' : '' }}{{ item.page }} / {{ item.total }} 页</small>
                  <div class="d-flex align-center gap-1" @click.stop>
                    <VBtn
                      v-if="item.available"
                      color="primary"
                      variant="tonal"
                      size="small"
                      :to="{ path: '/manga/reader', query: { id: item.id, restart: item.finished ? '1' : undefined } }"
                      >{{ item.finished ? '再次阅读' : '继续阅读' }}</VBtn
                    >
                    <small v-else>文件暂不可读</small>
                    <VSpacer />
                    <VBtn
                      v-if="confirmClearKey === clearKey(item)"
                      size="small"
                      color="error"
                      variant="flat"
                      :disabled="clearing"
                      @click="clear(item)"
                      >确认移除</VBtn
                    >
                    <VBtn
                      v-if="confirmClearKey === clearKey(item)"
                      size="small"
                      variant="text"
                      @click="confirmClearKey = null"
                      >取消</VBtn
                    >
                    <VBtn
                      v-else
                      size="small"
                      variant="text"
                      icon="mdi-close"
                      :disabled="clearing"
                      :aria-label="`清除${item.title}阅读进度`"
                      @click="clear(item)"
                    />
                  </div>
                </template>
                <template v-else>
                  <RouterLink class="book-title" :to="{ path: '/manga/detail', query: { id: item.id } }">{{
                    item.title
                  }}</RouterLink>
                  <small class="text-truncate">{{ item.authors.join(' / ') || '未知作者' }}</small>
                  <span v-if="item.reason" class="reason">{{ item.reason }}</span>
                  <span v-if="item.note" class="note">{{ item.note }}</span>
                </template>
              </div>
            </article>
          </div>
          <VPagination
            v-if="pages > 1"
            :model-value="page"
            :length="pages"
            class="mt-4"
            :total-visible="5"
            @update:model-value="load"
          />
        </template>
      </VCardText>
    </VCard>
    <button v-if="view !== 'opds'" type="button" class="external-reader" @click="switchView('opds')">
      外部阅读器 · OPDS <VIcon icon="mdi-chevron-right" size="16" />
    </button>
  </section>
</template>
<style scoped>
.reading-hub,
.opds {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}
.reading-empty {
  display: grid;
  justify-items: center;
  background: var(--mp-tone-soft);
}
.reading-sections {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.reading-sections button {
  min-height: 48px;
  font-size: 14px;
  color: var(--mp-muted-fg);
  border-bottom: 3px solid transparent;
}
.reading-sections button[aria-current] {
  color: rgb(var(--v-theme-primary));
  border-color: currentColor;
  font-weight: 700;
}
.external-reader {
  justify-self: end;
  color: var(--mp-muted-fg);
  font-size: 14px;
  min-height: 40px;
}
.status-select {
  max-inline-size: 10rem;
}
.book--clickable {
  cursor: pointer;
}
.shelf-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 335px), 1fr));
  gap: 14px;
}
.book {
  display: grid;
  grid-template-columns: min(31%, 108px) minmax(0, 1fr);
  gap: 14px;
  padding: 12px;
  border-block-start: var(--mp-frame-border);
  border-block-end: var(--mp-thin-border);
  position: relative;
}
.book:focus-within,
.book:hover {
  background: var(--mp-tone-soft);
}
.cover {
  display: grid;
  place-items: center;
  align-self: start;
  width: 100%;
  grid-template-rows: minmax(0, 1fr);
  grid-template-columns: minmax(0, 1fr);
  color: var(--mp-ink-muted);
}
.book-body {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.book-title {
  font-weight: 700;
  color: inherit;
  font-size: 1rem;
  line-height: 1.4;
}
.book-title:hover,
.reason {
  color: rgb(var(--v-theme-primary));
}
.book-body small,
.note {
  color: rgba(var(--v-theme-on-surface), 0.72);
  font-size: 0.8rem;
}
.note,
.reason,
.book-title {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.opds {
  max-width: 760px;
  padding-block: 10px;
  overflow-wrap: anywhere;
}
</style>
