<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import MangaFollow from '@/components/manga/MangaFollow.vue'
import BatchRename from '@/components/manga/BatchRename.vue'

const route = useRoute()
// 每个管理面板按需加载，只有支持范围的操作才携带选中系列。
const sections = [
  {
    id: 'health',
    icon: 'mdi-heart-pulse',
    name: '书库健康',
    view: defineAsyncComponent(() => import('@/components/manga/LibraryHealth.vue')),
  },
  {
    id: 'reading',
    icon: 'mdi-book-heart-outline',
    name: '阅读与收藏',
    view: defineAsyncComponent(() => import('@/components/manga/ReadingHub.vue')),
  },
  {
    id: 'updates',
    icon: 'mdi-calendar-month-outline',
    name: '更新日历',
    view: defineAsyncComponent(() => import('@/components/manga/UpdatesHub.vue')),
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
      <h1 class="text-h5 font-weight-bold">漫画管理</h1>
      <VSpacer />
      <MangaFollow />
      <BatchRename v-if="ids === undefined || ids.length" :series-ids="ids" />
      <VBtn color="primary" prepend-icon="mdi-bookshelf" to="/manga">我的书架</VBtn>
    </header>
    <nav aria-label="管理分类">
      <RouterLink
        v-for="s in sections"
        :key="s.id"
        :to="{ path: '/manga/manage', query: { tab: s.id, ids: route.query.ids } }"
        :aria-current="section.id === s.id ? 'page' : undefined"
      >
        <VIcon :icon="s.icon" size="20" />{{ s.name }}
      </RouterLink>
    </nav>
    <VAlert v-if="ids && !ids.length" type="warning" variant="tonal"
      >选择范围无效，请返回书架重新选择最多 500 部漫画。</VAlert
    >
    <template v-else>
      <div v-if="ids" class="d-flex align-center flex-wrap gap-2">
        <VChip color="primary" prepend-icon="mdi-checkbox-marked-circle-outline">已选 {{ ids.length }} 部</VChip>
        <span class="text-body-2">{{
          scoped ? '当前面板使用所选系列' : '当前面板展示全库，保留所选系列用于批量操作'
        }}</span>
        <VBtn size="small" variant="text" :to="{ path: '/manga/manage', query: { tab: section.id } }">清除选择</VBtn>
        <VBtn v-if="ids.length === 1" size="small" variant="text" :to="{ path: '/manga/detail', query: { id: ids[0] } }"
          >返回系列详情</VBtn
        >
      </div>
      <Suspense :key="section.id + String(route.query.ids)">
        <component :is="section.view" v-bind="panelProps" />
        <template #fallback><VProgressLinear indeterminate aria-label="加载管理面板" /></template>
      </Suspense>
    </template>
  </section>
</template>

<style scoped>
.management {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
}
nav {
  display: flex;
  flex-wrap: wrap;
  padding: 6px;
  gap: 4px;
  background: rgb(var(--v-theme-surface));
  border: 1px solid rgba(var(--v-theme-on-surface), 0.09);
  border-radius: 14px;
}
nav a {
  display: flex;
  flex: 1 0 auto;
  align-items: center;
  justify-content: center;
  gap: 7px;
  color: inherit;
  font-size: 0.9rem;
  padding: 12px;
  border-radius: 10px;
}
nav a:hover,
nav a:focus-visible {
  background: rgba(var(--v-theme-primary), 0.07);
}
nav a[aria-current] {
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.12);
  font-weight: 700;
}
@media (max-width: 600px) {
  nav a {
    flex: 1 0 40%;
    padding: 9px;
  }
}
</style>
