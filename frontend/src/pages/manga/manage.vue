<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BatchRename from '@/components/manga/BatchRename.vue'

const route = useRoute()
const router = useRouter()
// 每个管理面板按需加载，只有支持范围的操作才携带选中系列。
const sections = [
  {
    id: 'health',
    icon: 'mdi-heart-pulse',
    name: '待处理事项',
    view: defineAsyncComponent(() => import('@/components/manga/LibraryHealth.vue')),
  },
  {
    id: 'stats',
    icon: 'mdi-chart-line',
    name: '书库统计',
    view: defineAsyncComponent(() => import('@/views/dashboard/LibraryStats.vue')),
  },
  {
    id: 'collection',
    icon: 'mdi-image-edit-outline',
    name: '封面与备份',
    view: defineAsyncComponent(() => import('@/components/manga/CollectionTools.vue')),
  },
  {
    id: 'versions',
    icon: 'mdi-bookshelf',
    name: '版本与分类',
    view: defineAsyncComponent(() => import('@/components/manga/VersionHub.vue')),
  },
  {
    id: 'quality',
    icon: 'mdi-image-search-outline',
    name: '质量与空间',
    view: defineAsyncComponent(() => import('@/components/manga/QualityHub.vue')),
  },
  {
    id: 'identify',
    icon: 'mdi-auto-fix',
    name: '辅助识别',
    view: defineAsyncComponent(() => import('@/components/manga/IdentifyHub.vue')),
  },
]
const groups = [
  { name: '书库概览', tools: sections.filter(s => ['health', 'stats'].includes(s.id)) },
  { name: '管理工具', tools: sections.filter(s => !['health', 'stats'].includes(s.id)) },
]
const queues = [
  { tab: 'review', name: '待整理中心' },
  { tab: 'corrupt', name: '损坏文件' },
  { tab: 'duplicates', name: '重复文件' },
  { tab: 'tasks', name: '任务中心' },
]
function panelLink(tab: string) {
  return {
    path: '/manga/manage',
    query: { tab, ids: route.query.ids, q: tab === 'identify' ? route.query.q : undefined },
  }
}
function switchPanel(event: Event) {
  void router.push(panelLink((event.target as HTMLSelectElement).value))
}
const section = computed(() => sections.find(s => s.id === route.query.tab) ?? sections[0])
const scoped = computed(() => ['collection', 'identify', 'quality'].includes(section.value.id))
const ids = computed(() => {
  if (route.query.ids === undefined) return undefined
  const values = String(route.query.ids).split(',')
  if (values.length > 500 || values.some(v => !/^[1-9]\d{0,14}$/.test(v))) return []
  return [...new Set(values.map(Number))]
})
const panelProps = computed(() =>
  scoped.value ? { seriesIds: ids.value } : section.value.id === 'versions' ? { embedded: true } : {},
)
</script>

<template>
  <section class="management">
    <header class="d-flex flex-wrap align-center gap-2">
      <h1 class="text-h5 font-weight-bold">书库管理</h1>
      <VSpacer />
      <BatchRename v-if="ids === undefined || ids.length" :series-ids="ids" />
      <VBtn variant="text" prepend-icon="mdi-bookshelf" to="/manga">我的书架</VBtn>
    </header>
    <VAlert v-if="ids && !ids.length" type="warning" variant="tonal"
      >选择范围无效，请返回书架重新选择最多 500 部漫画。</VAlert
    >
    <template v-else>
      <div v-if="ids" class="selection-bar d-flex align-center flex-wrap gap-2">
        <VChip color="primary" prepend-icon="mdi-checkbox-marked-circle-outline">已选 {{ ids.length }} 部</VChip>
        <span class="text-body-2">{{
          scoped ? '当前面板使用所选系列' : '当前面板展示全库，保留所选系列用于批量操作'
        }}</span>
        <VBtn size="small" variant="text" :to="{ path: '/manga/manage', query: { ...route.query, ids: undefined } }"
          >清除选择</VBtn
        >
        <VBtn v-if="ids.length === 1" size="small" variant="text" :to="{ path: '/manga/detail', query: { id: ids[0] } }"
          >返回系列详情</VBtn
        >
      </div>
      <div class="workspace">
        <nav aria-label="管理分类">
          <div v-for="group in groups" :key="group.name">
            <h2 class="text-caption text-medium-emphasis">{{ group.name }}</h2>
            <RouterLink
              v-for="s in group.tools"
              :key="s.id"
              :to="panelLink(s.id)"
              :aria-current="section.id === s.id ? 'page' : undefined"
            >
              <VIcon :icon="s.icon" size="18" />{{ s.name }}
            </RouterLink>
          </div>
        </nav>
        <select class="panel-picker" aria-label="切换管理工具" :value="section.id" @change="switchPanel">
          <optgroup v-for="group in groups" :key="group.name" :label="group.name">
            <option v-for="s in group.tools" :key="s.id" :value="s.id">{{ s.name }}</option>
          </optgroup>
        </select>
        <div class="panel">
          <Suspense :key="JSON.stringify([section.id, route.query.ids, route.query.q])">
            <component :is="section.view" v-bind="panelProps" />
            <template #fallback><VProgressLinear indeterminate aria-label="加载管理面板" /></template>
          </Suspense>
          <div v-if="section.id === 'health'" class="d-flex flex-wrap align-center gap-2 mt-3">
            <span class="text-caption text-medium-emphasis">全库任务</span>
            <VBtn
              v-for="queue in queues"
              :key="queue.tab"
              size="small"
              variant="tonal"
              :to="{ path: '/manga', query: { tab: queue.tab } }"
              >{{ queue.name }}</VBtn
            >
          </div>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.management {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
}
.selection-bar {
  background: var(--mp-hatch-soft), var(--mp-paper);
  border-inline-start: 4px solid var(--mp-ink);
  padding: 8px 12px;
}
.workspace {
  display: grid;
  grid-template-columns: 172px minmax(0, 1fr);
  align-items: start;
  gap: 16px;
}
.panel-picker {
  display: none;
}
nav {
  padding: 8px;
  background: var(--mp-paper);
  border: var(--mp-frame-border);
}
nav h2 {
  padding: 8px 10px;
}
nav div + div {
  margin-top: 8px;
  border-top: 1px solid rgba(var(--v-border-color), 0.16);
}
nav a {
  display: flex;
  align-items: center;
  gap: 7px;
  color: inherit;
  font-size: 0.9rem;
  min-height: 44px;
  padding: 10px;
}
nav a:hover,
nav a:focus-visible {
  background: var(--mp-tone), var(--mp-hover-bg);
}
nav a[aria-current] {
  color: var(--mp-paper);
  background: var(--mp-ink);
  font-weight: 800;
}
@media (max-width: 959px) {
  nav {
    display: none;
  }
  .workspace {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
  .panel-picker {
    display: block;
    appearance: auto;
    color: inherit;
    background: rgb(var(--v-theme-surface));
    border: var(--mp-frame-border);
    padding: 8px 12px;
    min-height: 44px;
  }
}
</style>
