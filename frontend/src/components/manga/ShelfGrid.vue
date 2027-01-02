<script setup lang="ts">
import MangaCoverCard from './MangaCoverCard.vue'
import { useShelfDisplay } from './useShelfDisplay'

/** 书目网格：列宽跟随用户选择的封面大小；首次加载时用占位卡片撑起同样的版式。 */
withDefaults(defineProps<{ loading?: boolean; placeholders?: number; label?: string }>(), {
  placeholders: 12,
  label: '书目列表',
})
const { coverSize, coverSizes } = useShelfDisplay()
</script>

<template>
  <div
    class="shelf-grid"
    :class="`shelf-size-${coverSize}`"
    :style="{ '--cover-width': `${coverSizes[coverSize]}px` }"
    :aria-label="loading ? `正在加载${label}` : label"
    :aria-busy="Boolean(loading)"
    role="group"
  >
    <template v-if="loading">
      <MangaCoverCard v-for="n in placeholders" :key="n" title="" skeleton />
    </template>
    <slot v-else />
  </div>
</template>

<style scoped>
.shelf-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, var(--cover-width)), 1fr));
  gap: 16px 12px;
}
@media (max-width: 480px) {
  .shelf-size-1 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .shelf-size-0 {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px 6px;
  }
}
</style>
