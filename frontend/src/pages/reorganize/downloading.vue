<script setup lang="ts">
import api from '@/api'
import type { DownloaderConf } from '@/api/types'
import { useUserStore } from '@/stores'
import DownloadingListView from '@/views/reorganize/DownloadingListView.vue'
import NoDataFound from '@/components/states/NoDataFound.vue'
import { useI18n } from 'vue-i18n'
import { useDynamicHeaderTab } from '@/composables/useDynamicHeaderTab'
import { useKeepAliveRefresh } from '@/composables/useKeepAliveRefresh'
import { useDynamicButton } from '@/composables/useDynamicButton'
import { usePWA } from '@/composables/usePWA'
import { openSharedDialog } from '@/composables/useSharedDialog'

const DownloadHistoryDialog = defineAsyncComponent(() => import('@/components/dialog/DownloadHistoryDialog.vue'))

// 国际化
const { t } = useI18n()

const route = useRoute()
const user = useUserStore()
const { appMode } = usePWA()
const activeTab = ref<string>((route.query.tab as string) || '')

function openDownloadHistoryDialog() {
  openSharedDialog(DownloadHistoryDialog, {}, {}, { closeOn: ['close'] })
}

useDynamicButton({
  icon: 'mdi-history',
  onClick: openDownloadHistoryDialog,
  permission: 'manage',
  show: computed(() => appMode.value),
})

// 下载器
const downloaders = ref<DownloaderConf[]>([])
const loading = ref(true)
const failed = ref(false)

// 下载器字典
const downloaderItems = computed(() => {
  return downloaders.value.map(item => ({
    title: item.name,
    tab: item.name,
  }))
})

// 使用动态标签页
const { registerHeaderTab } = useDynamicHeaderTab()
registerHeaderTab({
  items: downloaderItems,
  modelValue: activeTab,
})

// 调用API查询下载器设置
async function loadDownloaderSetting() {
  loading.value = true
  failed.value = false
  try {
    downloaders.value = await api.get('download/clients')
    if (!downloaders.value.some(item => item.name === activeTab.value))
      activeTab.value = downloaders.value[0]?.name ?? ''
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadDownloaderSetting()
})

useKeepAliveRefresh(async () => {
  await loadDownloaderSetting()
})
</script>

<template>
  <header class="d-flex align-center justify-space-between flex-wrap gap-2 mb-4" data-native-page-heading>
    <h1 class="text-h5 font-weight-bold">下载管理</h1>
    <VBtn v-if="!appMode" variant="text" prepend-icon="mdi-history" @click="openDownloadHistoryDialog">下载历史</VBtn>
  </header>
  <VAlert v-if="failed" type="warning" variant="tonal" class="mb-3">
    无法读取下载器配置。<VBtn variant="text" @click="loadDownloaderSetting">{{ t('common.retry') }}</VBtn>
  </VAlert>
  <VProgressLinear v-if="loading && !downloaders.length" indeterminate aria-label="读取下载器" />
  <div v-if="downloaders.length > 0" class="downloading-page">
    <VWindow v-model="activeTab" class="disable-tab-transition" :touch="false">
      <VWindowItem v-for="item in downloaders" :key="item.name" :value="item.name">
        <div>
          <DownloadingListView :name="item.name" :type="item.type" :active="activeTab === item.name" />
        </div>
      </VWindowItem>
    </VWindow>
  </div>
  <NoDataFound
    v-else-if="!loading && !failed"
    icon="mdi-download-outline"
    :error-title="t('downloading.noDownloader')"
    :error-description="user.superUser ? t('downloading.configureDownloader') : '请联系管理员配置下载器。'"
  >
    <template v-if="user.superUser" #button>
      <VBtn color="primary" to="/setting?tab=system">配置下载器</VBtn>
    </template>
  </NoDataFound>
</template>

<style lang="scss" scoped>
.downloading-page {
  padding-block-end: var(--app-fab-clearance);
}
</style>
