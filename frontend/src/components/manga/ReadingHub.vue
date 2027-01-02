<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue'
import { social, type ShelfEntry, type HistoryEntry } from '@/api/mangaSocial'
import { useRoute, useRouter } from 'vue-router'
import { useToast } from 'vue-toastification'
import MangaCoverCard from './MangaCoverCard.vue'
import OfflineShelf from './OfflineShelf.vue'
import ReadingStats from './ReadingStats.vue'
import ShelfGrid from './ShelfGrid.vue'
import ShelfPager from './ShelfPager.vue'

const sections = [
  ['history', '阅读历史'],
  ['all', '我的书单'],
  ['recommend', '推荐'],
  ['stats', '阅读统计'],
  ['offline', '已下载'],
]
/** 这些分类由独立组件读取自己的数据，已下载列表在断网时也要可用。 */
const standalone = new Set(['stats', 'offline'])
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
const toast = useToast()
const requestedView = () => views.find(([key]) => key === route.query.view)?.[0] ?? 'history'
const view = ref(requestedView())
const onShelf = computed(() => statuses.some(([key]) => key === view.value))
const listLabel = computed(() => (onShelf.value ? '我的书单' : view.value === 'recommend' ? '推荐漫画' : '阅读历史'))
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
  if (standalone.has(view.value)) {
    loading.value = false
    error.value = ''
    return
  }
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
function historyLink(item: HistoryEntry) {
  return { path: '/manga/reader', query: { id: item.id, restart: item.finished ? '1' : undefined } }
}
function historyProgress(item: HistoryEntry) {
  if (item.finished) return { label: '已读完', percent: 100, finished: true }
  const percent = Math.min(100, Math.round((100 * item.page) / Math.max(1, item.total)))
  return { label: `${item.page} / ${item.total} 页`, percent }
}
/** 今年的记录省略年份，更早的省略时刻，窄卡片里也能完整显示。 */
function readAt(updated: number) {
  const date = new Date(updated * 1000)
  return date.getFullYear() === new Date().getFullYear()
    ? date.toLocaleString(undefined, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
    : date.toLocaleDateString()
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
    toast.error('清除阅读记录失败，请重试。')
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
      <VProgressLinear
        v-if="loading && (entries.length || view === 'opds')"
        indeterminate
        aria-label="加载阅读面板"
      />
      <VCardText>
        <ReadingStats v-if="view === 'stats'" />
        <OfflineShelf v-else-if="view === 'offline'" />
        <VAlert v-else-if="error" type="error" variant="tonal"
          >{{ error }}<VBtn variant="text" @click="load()">重试</VBtn></VAlert
        >
        <div v-else-if="view === 'opds'" class="opds">
          <h3>
            在其他阅读器打开本地漫画
            <VChip size="small" :color="enabled ? 'success' : 'secondary'">{{ enabled ? '已启用' : '未启用' }}</VChip>
          </h3>
          <p>
            使用支持 OPDS-PSE 的阅读器可逐页阅读本地漫画和图片目录，无需下载整卷。普通 OPDS 阅读器可下载原始
            CBZ、ZIP、CBR、RAR、7Z、CB7、PDF、EPUB、MOBI、AZW3 文件。目录不包含同人志和 115 云书架。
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
            <span v-if="!loading || entries.length" class="num">{{ total }} {{ view === 'history' ? '条' : '部' }}</span>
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
          <template v-else>
            <ShelfGrid :loading="loading && !entries.length" :label="listLabel">
              <template v-for="item in entries" :key="'created' in item ? clearKey(item) : item.id">
                <MangaCoverCard
                  v-if="'created' in item"
                  :title="item.series || item.title"
                  :subtitle="item.series ? item.title : undefined"
                  :cover="item.cover"
                  :to="historyLink(item)"
                  :progress="historyProgress(item)"
                  :disabled="!item.available"
                >
                  <template v-if="!item.available" #badges>
                    <span class="mp-speech-badge">文件暂不可读</span>
                  </template>
                  <!-- 确认按钮需要整行宽度，此时让出阅读时间的位置。 -->
                  <template v-if="confirmClearKey !== clearKey(item)" #meta>
                    <span class="num">{{ readAt(item.updated) }}</span>
                  </template>
                  <template #actions>
                    <template v-if="confirmClearKey === clearKey(item)">
                      <VBtn
                        class="clear-btn"
                        size="small"
                        color="error"
                        variant="flat"
                        :disabled="clearing"
                        :aria-label="`确认移除${item.title}的阅读记录`"
                        @click="clear(item)"
                        >移除</VBtn
                      >
                      <VBtn class="clear-btn" size="small" variant="text" @click="confirmClearKey = null">取消</VBtn>
                    </template>
                    <VBtn
                      v-else
                      size="small"
                      variant="text"
                      icon="mdi-delete-outline"
                      :disabled="clearing"
                      :aria-label="`移除${item.title}的阅读记录`"
                      @click="clear(item)"
                    />
                  </template>
                </MangaCoverCard>
                <MangaCoverCard
                  v-else
                  :title="item.title"
                  :subtitle="item.authors.join(' / ') || '未知作者'"
                  :cover="item.cover"
                  :to="{ path: '/manga/detail', query: { id: item.id } }"
                >
                  <template v-if="item.reason || item.note" #meta>
                    <span v-if="item.reason" class="entry-note entry-note--reason">{{ item.reason }}</span>
                    <span v-if="item.note" class="entry-note">{{ item.note }}</span>
                  </template>
                </MangaCoverCard>
              </template>
            </ShelfGrid>
            <ShelfPager :model-value="page" :length="pages" :label="`${listLabel}分页`" @update:model-value="load" />
          </template>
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
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.reading-sections button {
  min-height: 48px;
  font-size: var(--mp-text-body);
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
  font-size: var(--mp-text-body);
  min-height: 40px;
}
.status-select {
  max-inline-size: 10rem;
}
.entry-note {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-height: 1.5;
  overflow-wrap: anywhere;
  white-space: normal;
}
.entry-note--reason {
  color: var(--mp-ink);
}
.clear-btn {
  min-inline-size: 0;
  padding-inline: 8px;
}
.opds {
  max-width: 760px;
  padding-block: 10px;
  overflow-wrap: anywhere;
}
</style>
