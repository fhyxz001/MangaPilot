<script lang="ts" setup>
import { useRoute } from 'vue-router'
import { getSettingTabs } from '@/router/i18n-menu'
import { useDynamicHeaderTab } from '@/composables/useDynamicHeaderTab'

const { t } = useI18n()
const route = useRoute()

const settingTabs = computed(() => getSettingTabs(t))

// 只索引设置名称，不读取表单值，也不提前加载尚未访问的设置面板。
const topics: Record<string, string> = {
  system: '基础设置、下载器、qBittorrent、API 令牌、Bangumi',
  library:
    '目录、轻小说、115、扫描、封面、刮削、归档、标签、路径映射、命名模板、Bangumi、AniList、进度同步、备份、恢复',
  doujin: 'E-Hentai、标签翻译、刮削',
  ai: '模型、服务地址、API Key',
  mcp: '客户端、令牌权限、调用记录',
  reading: '阅读器、翻页、阅读偏好',
  site: '站点、Cookie',
  search: '资源搜索、搜索规则、筛选',
}
const categoryOptions = computed(() =>
  settingTabs.value.map(({ title, tab, icon }) => ({
    title,
    value: tab,
    props: { prependIcon: icon, subtitle: topics[tab] },
  })),
)

// 设置页的每个大类都很重，按标签页拆包，避免进入设置时一次性下载全部配置面板。
const AccountSettingSystem = defineAsyncComponent(() => import('@/views/setting/AccountSettingSystem.vue'))
const LibrarySettings = defineAsyncComponent(() => import('@/views/setting/LibrarySettings.vue'))
const AiSettings = defineAsyncComponent(() => import('@/views/setting/AiSettings.vue'))
const DoujinEhSettings = defineAsyncComponent(() => import('@/components/manga/DoujinEhSettings.vue'))
const MangaMcpSettings = defineAsyncComponent(() => import('@/components/manga/MangaMcpSettings.vue'))
const ReadingSettings = defineAsyncComponent(() => import('@/views/setting/ReadingSettings.vue'))
const AccountSettingSite = defineAsyncComponent(() => import('@/views/setting/AccountSettingSite.vue'))
const AccountSettingSearch = defineAsyncComponent(() => import('@/views/setting/AccountSettingSearch.vue'))

const visitedTabs = ref(new Set<string>())

const settingTabComponents = [
  { value: 'system', component: AccountSettingSystem },
  { value: 'library', component: LibrarySettings },
  { value: 'doujin', component: DoujinEhSettings },
  { value: 'ai', component: AiSettings },
  { value: 'mcp', component: MangaMcpSettings },
  { value: 'reading', component: ReadingSettings },
  { value: 'site', component: AccountSettingSite },
  { value: 'search', component: AccountSettingSearch },
]
const settingTabValues = new Set(settingTabComponents.map(item => item.value))

/** 从路由查询参数提取一个存在于当前设置页的标签值。 */
function validRouteTab(value: unknown): string | null {
  const tab = Array.isArray(value) ? value[0] : value
  return typeof tab === 'string' && settingTabValues.has(tab) ? tab : null
}

const activeTab = ref(validRouteTab(route.query.tab) || settingTabComponents[0].value)

/** 记录已访问标签，保留重型设置面板的状态并避免首次加载全部面板。 */
function markTabVisited(tab: string) {
  if (!tab) return

  const nextTabs = new Set(visitedTabs.value)
  nextTabs.add(tab)
  visitedTabs.value = nextTabs
}

// 使用动态标签页
const { registerHeaderTab } = useDynamicHeaderTab()

// 注册动态标签页
registerHeaderTab({
  items: settingTabs,
  modelValue: activeTab,
})

watch(activeTab, markTabVisited, { immediate: true })
const router = useRouter()
watch(activeTab, tab => {
  if (route.path === '/setting' && route.query.tab !== tab) {
    void router.replace({ query: { ...route.query, tab } })
  }
})
watch(
  () => (route.path === '/setting' ? route.query.tab : undefined),
  value => {
    const nextTab = validRouteTab(value)
    if (nextTab && nextTab !== activeTab.value) activeTab.value = nextTab
  },
  { immediate: true },
)
</script>

<template>
  <div class="settings-page">
    <header class="settings-heading">
      <h1 class="text-h5 font-weight-bold">{{ settingTabs.find(item => item.tab === activeTab)?.title }}</h1>
      <VAutocomplete
        aria-label="查找设置分类"
        placeholder="查找设置，如下载器、扫描"
        :items="categoryOptions"
        :filter-keys="['title', 'props.subtitle']"
        :model-value="null"
        auto-select-first
        hide-details
        density="compact"
        variant="outlined"
        prepend-inner-icon="mdi-magnify"
        no-data-text="未找到相关分类，请尝试其他关键词"
        @update:model-value="
          (value: string | null) => {
            if (value) activeTab = value
          }
        "
      />
    </header>
    <VWindow v-model="activeTab" class="settings-content-window disable-tab-transition" :touch="false">
      <VWindowItem v-for="item in settingTabComponents" :key="item.value" :value="item.value">
        <div>
          <component :is="item.component" v-if="visitedTabs.has(item.value)" :active="activeTab === item.value" />
        </div>
      </VWindowItem>
    </VWindow>
  </div>
</template>

<style scoped>
.settings-heading {
  display: grid;
  grid-template-columns: 1fr minmax(265px, 380px);
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
.settings-page .settings-content-window {
  overflow: clip;
}
@media (max-width: 700px) {
  .settings-heading {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }
}
</style>
