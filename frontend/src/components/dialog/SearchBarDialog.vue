<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter, type RouteLocationRaw } from 'vue-router'
import { mangaApi } from '@/api/manga'
import { mangaU115Api } from '@/api/mangaU115'
import { getNavMenus, getSettingTabs } from '@/router/i18n-menu'
import { useGlobalSettingsStore, useUserStore } from '@/stores'
import {
  buildUserPermissionContext,
  filterItemsByPermission,
  hasFeaturePermission,
  hasPermission,
  PERMISSION_FEATURE,
} from '@/utils/permission'
import type { NativePanelSource } from '@/native/registry'
import { nativePanelId } from '@/native/panel'

/** 顶栏与原生面板共享查询及权限；只有网页端显示触发按钮。 */
const props = withDefaults(defineProps<{ modelValue: boolean; showActivator?: boolean }>(), { showActivator: false })
const emit = defineEmits<{ close: []; 'update:modelValue': [open: boolean] }>()
const { t } = useI18n()
const router = useRouter()
const user = useUserStore()
const permissions = computed(() => buildUserPermissionContext(user.superUser, user.permissions))
const canManage = computed(() => hasPermission(permissions.value, 'manage'))
const canSearch = computed(() => hasFeaturePermission(permissions.value, PERMISSION_FEATURE.SEARCH_RESOURCE, 'search'))
const dialog = computed({ get: () => props.modelValue, set: val => emit('update:modelValue', val) })
const searchWord = ref('')
const keyword = computed(() => searchWord.value.trim())
const input = ref<HTMLInputElement>()
const composing = ref(false)
const historyKey = computed(() => `mp-search-history:${user.userID}`)
const history = ref<string[]>([])
const active = ref('')

function readHistory() {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(historyKey.value) || '[]')
    history.value = Array.isArray(raw) ? raw.filter(value => typeof value === 'string' && value.trim()).slice(0, 6) : []
  } catch {
    history.value = []
  }
}
function saveHistory(word = '') {
  history.value = word ? [word, ...history.value.filter(item => item !== word)].slice(0, 6) : []
  try {
    if (word) localStorage.setItem(historyKey.value, JSON.stringify(history.value))
    else localStorage.removeItem(historyKey.value)
  } catch {
    // 隐私浏览器禁止写入时仍允许搜索和跳转。
  }
}
function closeSearch() {
  dialog.value = false
  emit('close')
  searchWord.value = ''
}
function focusSearchInput() {
  void nextTick(() => input.value?.focus())
}
function setKeyword(word: string) {
  searchWord.value = word
  focusSearchInput()
}
function navigate(to: RouteLocationRaw, remember = true) {
  if (remember && keyword.value) saveHistory(keyword.value)
  closeSearch()
  void router.push(to)
}
function searchResource() {
  if (canSearch.value && keyword.value) navigate({ path: '/resource', query: { keyword: keyword.value } })
}

/** 唯一标识不依赖结果下标，避免异步插入分组时改变已经选中的条目。 */
interface Entry {
  id: string
  title: string
  subtitle?: string
  cover?: string | null
  icon?: string
  invoke: () => void
}
const local = ref<Entry[]>([])
const cloud = ref<Entry[]>([])
const localStatus = ref('')
const cloudStatus = ref('')
const loading = '搜索中…'
watch(
  [dialog, historyKey],
  () => {
    searchWord.value = ''
    composing.value = false
    active.value = ''
    if (dialog.value) readHistory()
  },
  { immediate: true },
)

// 两个请求只读取本机索引，互不阻塞；改词、关闭或权限变化后丢弃过期结果。
watch(
  [keyword, canManage, composing, historyKey],
  ([q, allowed, typing], _, onCleanup) => {
    active.value = ''
    local.value = []
    cloud.value = []
    localStatus.value = cloudStatus.value = ''
    if (!q || !allowed || typing) return
    let valid = true
    localStatus.value = cloudStatus.value = loading
    const timer = setTimeout(() => {
      const params = { q, page: 1, count: 5 }
      void mangaApi
        .listSeries(params)
        .then(({ items }) => {
          if (!valid) return
          local.value = items.map(book => ({
            id: `local-${book.id}`,
            title: book.title_zh || book.title,
            subtitle: [book.authors?.join(' / '), `${book.item_count} 卷/话`].filter(Boolean).join(' · '),
            cover: book.cover_url,
            icon: 'mdi-book-open-outline',
            invoke: () => navigate({ path: '/manga/detail', query: { id: book.id } }),
          }))
          localStatus.value = items.length ? '' : '没有匹配的漫画'
        })
        .catch(() => {
          if (valid) localStatus.value = '本地书架暂时不可用'
        })
      void mangaU115Api
        .listIndexSeries(params)
        .then(({ items }) => {
          if (!valid) return
          cloud.value = items.map(book => ({
            id: `cloud-${book.id}`,
            title: book.title,
            subtitle: [book.author, book.root_name, `${book.book_count} 卷/话`].filter(Boolean).join(' · '),
            icon: 'mdi-cloud-outline',
            invoke: () => navigate({ path: '/manga/115', query: { series: book.id } }),
          }))
          cloudStatus.value = items.length ? '' : '索引中没有匹配的漫画'
        })
        .catch(() => {
          if (valid) cloudStatus.value = '115 索引暂时不可用'
        })
    }, 260)
    onCleanup(() => {
      valid = false
      clearTimeout(timer)
    })
  },
  { flush: 'sync' },
)

const menus = computed(() => {
  const visible = filterItemsByPermission(
    getNavMenus(t, useGlobalSettingsStore().get('DOUJIN_GLOBAL_ENABLED') !== false),
    permissions.value,
  )
  const entries: Entry[] = []
  function add(title: string, to: string, icon?: string) {
    if (!title.toLowerCase().includes(keyword.value.toLowerCase())) return
    entries.push({ id: nativePanelId('menu', to), title, icon, invoke: () => navigate(to, false) })
  }
  for (const menu of visible) {
    if (typeof menu.to === 'string') add(menu.title, menu.to, menu.icon as string)
  }
  if (visible.some(menu => menu.to === '/setting')) {
    for (const tab of filterItemsByPermission(getSettingTabs(t), permissions.value)) {
      add(tab.title, `/setting?tab=${tab.tab}`, tab.icon)
    }
  }
  return entries
})
const groups = computed(() => {
  const sections: Array<{ id: string; title: string; items: Entry[]; status?: string }> = []
  if (!keyword.value && history.value.length) {
    const items = history.value.map(word => ({
      id: nativePanelId('recent', word),
      title: word,
      icon: 'mdi-history',
      invoke: () => setKeyword(word),
    }))
    sections.push({ id: 'recent', title: '最近搜索', items })
  }
  if (keyword.value && canManage.value) {
    sections.push(
      { id: 'local', title: '本地书架', items: local.value, status: localStatus.value },
      { id: 'cloud', title: '115 云书架', items: cloud.value, status: cloudStatus.value },
    )
  }
  if (keyword.value) {
    const items: Entry[] = []
    if (canSearch.value)
      items.push({
        id: 'resource',
        title: `搜索在线资源「${keyword.value}」`,
        icon: 'mdi-magnify',
        invoke: searchResource,
      })
    if (canManage.value)
      items.push({
        id: 'tracking',
        title: `在追更中心检索「${keyword.value}」`,
        icon: 'mdi-book-sync-outline',
        invoke: () => navigate({ path: '/manga/suwayomi', query: { q: keyword.value } }),
      })
    if (items.length) sections.push({ id: 'online', title: '在线检索', items })
  }
  if (menus.value.length) sections.push({ id: 'menus', title: '页面导航', items: menus.value })
  return sections
})
const options = computed(() => groups.value.flatMap(group => group.items))
function keydown(event: KeyboardEvent) {
  if (event.isComposing || composing.value || event.keyCode === 229) return
  const list = options.value
  const index = list.findIndex(item => item.id === active.value)
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    closeSearch()
  } else if (event.key === 'Enter') {
    event.preventDefault()
    if (event.ctrlKey || event.metaKey) searchResource()
    else if (index >= 0) list[index].invoke()
    // 直接回车仅进入书架或菜单，不把尚未匹配的输入自动发送到站点。
    else if (localStatus.value !== loading && cloudStatus.value !== loading) {
      const first = local.value[0] ?? cloud.value[0] ?? (keyword.value && menus.value[0])
      if (first) first.invoke()
    }
  } else if (list.length && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
    event.preventDefault()
    const next = event.key === 'ArrowDown' ? index + 1 : index <= 0 ? list.length - 1 : index - 1
    active.value = list[next % list.length].id
    document.getElementById(`mp-search-${active.value}`)?.scrollIntoView?.({ block: 'nearest' })
  }
}
function nativePanel(): NativePanelSource {
  return {
    title: t('common.search'),
    sections: groups.value,
    onOpen: readHistory,
    onQuery: text => {
      searchWord.value = text
    },
  }
}
defineExpose({ focusSearchInput, nativePanel, nativeSearchPage: nativePanel })
</script>

<template>
  <button
    v-if="showActivator"
    type="button"
    class="search-desktop-activator"
    aria-label="全局搜索"
    title="全局搜索 (Ctrl + K)"
    @click="dialog = true"
  >
    <VIcon icon="mdi-magnify" size="21" /><span>搜索漫画、作者或菜单</span><kbd>Ctrl K</kbd>
  </button>
  <VDialog v-model="dialog" max-width="40rem" aria-label="全局搜索" @after-enter="focusSearchInput">
    <VCard class="search-dialog">
      <div class="search-field">
        <VIcon icon="mdi-magnify" />
        <input
          ref="input"
          v-model="searchWord"
          role="combobox"
          aria-controls="mp-search-results"
          aria-expanded="true"
          :aria-activedescendant="active ? `mp-search-${active}` : undefined"
          aria-label="搜索漫画、作者或菜单"
          placeholder="搜索漫画、作者或菜单"
          autocomplete="off"
          maxlength="150"
          @keydown="keydown"
          @compositionstart="composing = true"
          @compositionend="composing = false"
        />
        <button v-if="searchWord" type="button" aria-label="清空输入" @click="setKeyword('')">
          <VIcon icon="mdi-close-circle-outline" />
        </button>
        <button type="button" @click="closeSearch">取消</button>
      </div>
      <div v-if="!keyword && history.length" class="clear-history">
        <button type="button" @click="saveHistory()">清空最近搜索</button>
      </div>
      <div id="mp-search-results" role="listbox" aria-label="搜索结果" class="search-results">
        <section v-for="group in groups" :key="group.id" role="group" :aria-label="group.title">
          <h3>{{ group.title }}</h3>
          <p v-if="group.status" role="status">{{ group.status }}</p>
          <button
            v-for="item in group.items"
            :id="`mp-search-${item.id}`"
            :key="item.id"
            type="button"
            role="option"
            :aria-selected="item.id === active"
            @click="item.invoke()"
          >
            <img v-if="item.cover" :src="item.cover" alt="" />
            <VIcon v-else :icon="item.icon || 'mdi-menu'" size="21" />
            <span
              ><strong>{{ item.title }}</strong
              ><small v-if="item.subtitle">{{ item.subtitle }}</small></span
            >
            <VIcon icon="mdi-chevron-right" size="18" />
          </button>
        </section>
        <p v-if="!groups.length" role="status">没有匹配的页面</p>
      </div>
      <footer>↑ ↓ 选择 · Enter 打开 <span v-if="canSearch">· Ctrl + Enter 搜索在线资源</span> · Esc 关闭</footer>
    </VCard>
  </VDialog>
</template>

<style scoped lang="scss">
.search-desktop-activator,
.search-field,
.search-results button {
  display: flex;
  align-items: center;
  gap: 10px;
  text-align: start;
}
.search-desktop-activator {
  padding: 0 10px;
  block-size: 36px;
  border: 1px solid var(--mp-ink);
  background: var(--mp-tone-soft) var(--mp-paper);
  font-size: var(--mp-text-body);
  min-inline-size: 0;
  span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  kbd {
    white-space: nowrap;
    padding: 1px 5px;
    background: var(--mp-ink);
    color: var(--mp-paper);
  }
}
.search-dialog.v-card {
  display: flex;
  flex-direction: column;
  max-block-size: min(80dvh, 44rem);
  overflow: hidden;
}
.search-field {
  padding-inline: 14px;
  min-block-size: 56px;
  border-bottom: var(--mp-frame-border);
  input {
    flex: 1;
    min-inline-size: 0;
    font-size: var(--mp-text-title);
    color: inherit;
    outline: 0;
  }
  button {
    min-height: 44px;
    min-width: 36px;
  }
}
.search-results {
  overflow-y: auto;
  overscroll-behavior: contain;
  h3 {
    background: var(--mp-tone);
    padding: 6px 16px;
    font-size: var(--mp-text-subbody);
    font-weight: 800;
  }
  p {
    padding: 10px 16px;
    font-size: var(--mp-text-body);
    color: var(--mp-ink-muted);
    margin: 0;
  }
  button {
    width: 100%;
    padding: 7px 16px;
    min-height: 44px;
    border-bottom: var(--mp-thin-border);
    &:hover,
    &:focus-visible {
      background: var(--mp-tone-soft) var(--mp-paper-alt);
    }
    &[aria-selected='true'] {
      background: var(--mp-ink);
      color: var(--mp-paper);
    }
    span {
      flex: 1;
      min-width: 0;
    }
    strong,
    small {
      display: block;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    strong {
      font-weight: 600;
    }
    img {
      width: 30px;
      height: 45px;
      object-fit: cover;
      border: 1px solid currentColor;
    }
  }
}
.clear-history,
footer {
  padding: 8px 16px;
  font-size: var(--mp-text-subbody);
  color: var(--mp-ink-muted);
}
.clear-history {
  text-align: end;
  button {
    text-decoration: underline;
  }
}
footer {
  border-top: var(--mp-thin-border);
}
@media (max-width: 760px) {
  .search-desktop-activator {
    padding: 0;
    justify-content: center;
    flex: 0 0 44px;
    block-size: 44px;
    background: none;
    border: 0;
  }
  .search-desktop-activator :is(span, kbd),
  footer {
    display: none;
  }
  .search-field {
    gap: 5px;
    padding-inline: 9px;
  }
}
</style>
