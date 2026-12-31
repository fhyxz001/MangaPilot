<script lang="ts" setup>
import { useRoute } from 'vue-router'
import { getSettingTabs } from '@/router/i18n-menu'
import { useDynamicHeaderTab } from '@/composables/useDynamicHeaderTab'

const { t } = useI18n()
const route = useRoute()

const settingTabs = computed(() => getSettingTabs(t))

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

// 注册动态标签页
onMounted(() => {
  // 无效的深链参数不能让设置页停留在空白 VWindow。
  if (!settingTabValues.has(activeTab.value) && settingTabs.value.length > 0) {
    activeTab.value = settingTabs.value[0].tab
  }
  markTabVisited(activeTab.value)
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
  <div>
    <VWindow v-model="activeTab" class="settings-content-window disable-tab-transition" :touch="false">
      <VWindowItem v-for="item in settingTabComponents" :key="item.value" :value="item.value">
        <div>
          <component :is="item.component" v-if="visitedTabs.has(item.value)" :active="activeTab === item.value" />
        </div>
      </VWindowItem>
    </VWindow>
  </div>
</template>
