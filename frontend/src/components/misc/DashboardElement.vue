<script setup lang="ts">
import { h, resolveComponent } from 'vue'
import { DashboardItem } from '@/api/types'

type DashboardComponentLoader = () => Promise<any>

const DashboardSkeleton = {
  setup() {
    const SkeletonLoader = resolveComponent('VSkeletonLoader')
    return () => h(SkeletonLoader, { type: 'card' })
  },
}

const asyncDashboardOptions = { loadingComponent: DashboardSkeleton }

// MangaPilot 仪表盘骨架：仅 Analytics/系统本地注册表（media 五项与插件远程组件已删）。
const builtInDashboardComponentLoaders: Record<string, DashboardComponentLoader> = {
  storage: () => import('@/views/dashboard/AnalyticsStorage.vue'),
  weeklyOverview: () => import('@/views/dashboard/AnalyticsWeeklyOverview.vue'),
  speed: () => import('@/views/dashboard/AnalyticsSpeed.vue'),
  scheduler: () => import('@/views/dashboard/AnalyticsScheduler.vue'),
  cpu: () => import('@/views/dashboard/AnalyticsCpu.vue'),
  memory: () => import('@/views/dashboard/AnalyticsMemory.vue'),
  network: () => import('@/views/dashboard/AnalyticsNetwork.vue'),
  quickActions: () => import('@/views/dashboard/DashboardQuickActions.vue'),
  systemInfo: () => import('@/views/dashboard/DashboardSystemInfo.vue'),
}

const builtInDashboardComponentPromises = new Map<string, Promise<any>>()

function loadBuiltInDashboardComponent(id: string) {
  const loader = builtInDashboardComponentLoaders[id]
  if (!loader) return Promise.resolve()
  let loadPromise = builtInDashboardComponentPromises.get(id)
  if (!loadPromise) {
    loadPromise = loader().catch(error => {
      builtInDashboardComponentPromises.delete(id)
      throw error
    })
    builtInDashboardComponentPromises.set(id, loadPromise)
  }
  return loadPromise
}

function createAsyncDashboardComponent(id: string) {
  return defineAsyncComponent({ loader: () => loadBuiltInDashboardComponent(id), ...asyncDashboardOptions })
}

const AnalyticsStorage = createAsyncDashboardComponent('storage')
const AnalyticsWeeklyOverview = createAsyncDashboardComponent('weeklyOverview')
const AnalyticsSpeed = createAsyncDashboardComponent('speed')
const AnalyticsScheduler = createAsyncDashboardComponent('scheduler')
const AnalyticsCpu = createAsyncDashboardComponent('cpu')
const AnalyticsMemory = createAsyncDashboardComponent('memory')
const AnalyticsNetwork = createAsyncDashboardComponent('network')
const DashboardQuickActions = createAsyncDashboardComponent('quickActions')
const DashboardSystemInfo = createAsyncDashboardComponent('systemInfo')

const props = defineProps({
  config: Object as PropType<DashboardItem>,
  refreshStatus: Boolean,
  allowRefresh: { type: Boolean, default: true },
})

const emit = defineEmits(['update:refreshStatus', 'loaded'])
const isDashboardElementLoaded = ref(false)
let isDashboardElementUnmounted = false
let dashboardLoadGeneration = 0

function isBuiltInDashboardElement() {
  return !!props.config?.id && !!builtInDashboardComponentLoaders[props.config.id]
}

function emitDashboardElementLoaded() {
  if (isDashboardElementLoaded.value || isDashboardElementUnmounted) return
  isDashboardElementLoaded.value = true
  emit('loaded')
}

async function waitForDashboardElementLoaded(generation: number) {
  if (isDashboardElementLoaded.value) return
  try {
    if (isBuiltInDashboardElement() && props.config?.id) await loadBuiltInDashboardComponent(props.config.id)
    await nextTick()
  } catch (error) {
    console.error(error)
  } finally {
    if (generation === dashboardLoadGeneration) emitDashboardElementLoaded()
  }
}

watch(
  () => props.config?.id,
  () => {
    const generation = ++dashboardLoadGeneration
    void waitForDashboardElementLoaded(generation)
  },
  { immediate: true },
)

onUnmounted(() => {
  isDashboardElementUnmounted = true
  emit('update:refreshStatus', false)
})
</script>
<template>
  <AnalyticsStorage v-if="config?.id === 'storage'" />
  <AnalyticsWeeklyOverview v-else-if="config?.id === 'weeklyOverview'" :allow-refresh="props.allowRefresh" />
  <AnalyticsSpeed v-else-if="config?.id === 'speed'" :allowRefresh="props.allowRefresh" />
  <AnalyticsScheduler v-else-if="config?.id === 'scheduler'" :allowRefresh="props.allowRefresh" />
  <AnalyticsCpu v-else-if="config?.id === 'cpu'" :allowRefresh="props.allowRefresh" />
  <AnalyticsMemory v-else-if="config?.id === 'memory'" :allowRefresh="props.allowRefresh" />
  <AnalyticsNetwork v-else-if="config?.id === 'network'" :allowRefresh="props.allowRefresh" />
  <DashboardQuickActions v-else-if="config?.id === 'quickActions'" />
  <DashboardSystemInfo v-else-if="config?.id === 'systemInfo'" :allow-refresh="props.allowRefresh" />
</template>
