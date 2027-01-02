<script setup lang="ts">
import type { SuwayomiManga } from '@/api/mangaSuwayomi'
import MangaCoverCard from './MangaCoverCard.vue'
import ShelfGrid from './ShelfGrid.vue'

/** 书架和检索使用同一封面布局，检索结果不假定已有章节统计。 */
const props = defineProps<{ items: SuwayomiManga[]; search?: boolean; loading: boolean; source?: string }>()
function subtitle(item: SuwayomiManga) {
  return props.search ? item.author || item.artist || props.source : item.source_name || item.author || '未知来源'
}
</script>

<template>
  <div :aria-busy="loading">
    <VProgressLinear v-if="loading && items.length" indeterminate color="primary" class="mb-2" />
    <ShelfGrid :loading="loading && !items.length" :label="search ? '检索结果' : '在线书架'">
      <MangaCoverCard
        v-for="item in items"
        :key="item.id"
        :title="item.title || '未命名漫画'"
        :subtitle="subtitle(item)"
        :cover="item.thumbnail_url"
        :to="{ path: '/manga/suwayomi/detail', query: { id: item.id } }"
      >
        <template v-if="search ? item.in_library : item.unread_count" #badges>
          <span class="mp-speech-badge num">{{ search ? '已追更' : `${item.unread_count} 未读` }}</span>
        </template>
        <template v-if="search ? source && (item.author || item.artist) : item.download_count" #meta>
          <span class="num">{{ search ? source : `已下载 ${item.download_count} 章` }}</span>
        </template>
      </MangaCoverCard>
    </ShelfGrid>
  </div>
</template>
