<script setup lang="ts">
import { formatBytes } from '@/api/manga'
import { listOffline, offlineSupported, removeOffline, type OfflineBook } from '@/utils/offlineBooks'

/** 只读取本机存储，断网时也能列出并打开已下载的卷。 */
const books = ref<OfflineBook[]>([])
const loading = ref(false)
const error = ref('')
const usage = ref('')
const removing = ref('')
const total = computed(() => books.value.reduce((sum, item) => sum + item.bytes, 0))
/** 非 HTTPS 访问时浏览器不会启用 Service Worker，关闭页面后无法再次离线打开。 */
const secure = window.isSecureContext
const sourceNames: Record<string, string> = { '115': '115 云书架', 'doujin': '同人志', 'suwayomi': '在线漫画' }

async function load() {
  loading.value = true
  error.value = ''
  try {
    books.value = await listOffline()
    const space = await navigator.storage?.estimate?.()
    usage.value = space?.quota ? `此网站可用空间约 ${formatBytes(space.quota - (space.usage ?? 0))}` : ''
  } catch {
    error.value = '无法读取离线存储，请检查浏览器是否处于无痕模式。'
  } finally {
    loading.value = false
  }
}
function link(item: OfflineBook) {
  return { path: '/manga/reader', query: { id: item.book.id, source: item.cloud?.source, cid: item.cloud?.cid } }
}
function progress(item: OfflineBook) {
  return item.book.finished ? '已读完' : `读至 ${item.book.page} / ${item.book.total} 页`
}
async function remove(item: OfflineBook) {
  if (removing.value !== item.key) {
    removing.value = item.key
    return
  }
  removing.value = ''
  try {
    await removeOffline(item.key)
    books.value = books.value.filter(row => row.key !== item.key)
  } catch {
    error.value = '删除失败，请重试。'
  }
}
onMounted(load)
onActivated(load)
</script>

<template>
  <div class="offline-shelf">
    <VAlert v-if="!offlineSupported()" type="warning" variant="tonal">此浏览器不支持离线存储。</VAlert>
    <VAlert v-else-if="!secure" type="info" variant="tonal">
      当前通过 HTTP 访问。已下载的漫画在页面打开期间可断网阅读；要在断网后重新打开，请改用 HTTPS 访问并安装到桌面。
    </VAlert>
    <VAlert v-if="error" type="error" variant="tonal">{{ error }}</VAlert>
    <VProgressLinear v-if="loading && !books.length" indeterminate aria-label="读取已下载的漫画" />
    <p v-if="books.length" class="offline-note">
      共 {{ books.length }} 卷 · {{ formatBytes(total) }}<template v-if="usage"> · {{ usage }}</template>
    </p>
    <div v-else-if="!loading && !error" class="offline-empty">
      <p class="mp-empty-bubble">还没有下载漫画。打开任意一卷，在「目录与设置」中点击「下载本卷」。</p>
    </div>
    <ul v-if="books.length" class="offline-list">
      <li v-for="item in books" :key="item.key">
        <RouterLink :to="link(item)" class="offline-link">
          <strong>{{ item.book.series || item.book.title }}</strong>
          <span>
            {{
              [
                item.book.series ? item.book.title : '',
                sourceNames[item.cloud?.source ?? ''],
                progress(item),
                formatBytes(item.bytes),
              ]
                .filter(Boolean)
                .join(' · ')
            }}
          </span>
        </RouterLink>
        <VBtn size="small" :variant="removing === item.key ? 'flat' : 'text'" color="error" @click="remove(item)">{{
          removing === item.key ? '确认删除？' : '删除'
        }}</VBtn>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.offline-shelf {
  display: grid;
  gap: 14px;
}
.offline-note {
  margin: 0;
  color: var(--mp-muted-fg);
  font-variant-numeric: tabular-nums;
}
.offline-empty {
  display: grid;
  justify-items: center;
  padding: 32px 12px;
  background: var(--mp-tone-soft);
}
.offline-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.offline-list li {
  display: flex;
  align-items: center;
  gap: 10px;
  border-block-start: 1px dashed var(--mp-ink-soft);
}
.offline-link {
  display: grid;
  flex: 1;
  min-inline-size: 0;
  gap: 2px;
  padding-block: 12px;
  color: inherit;
  overflow-wrap: anywhere;
  text-decoration: none;
}
.offline-link:is(:hover, :focus-visible) strong {
  text-decoration: underline;
}
.offline-link span {
  color: var(--mp-muted-fg);
  font-size: var(--mp-text-caption);
}
</style>
