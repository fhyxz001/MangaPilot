<script setup lang="ts">
/** 书目列表统一分页：只有一页时不显示；页码数量随容器宽度自动收放。 */
withDefaults(defineProps<{ length: number; disabled?: boolean; label?: string }>(), { label: '分页' })
const page = defineModel<number>({ required: true })
</script>

<template>
  <nav v-if="length > 1" class="shelf-pager" :aria-label="label">
    <VPagination v-model="page" class="shelf-pager__pages" :length="length" :disabled="disabled" density="comfortable" />
    <span class="shelf-pager__count num">第 {{ page }} / {{ length }} 页</span>
  </nav>
</template>

<style scoped>
.shelf-pager {
  display: grid;
  justify-items: center;
  gap: 4px;
  margin-block-start: 1.25rem;
}
.shelf-pager__pages {
  inline-size: min(100%, 34rem);
}
.shelf-pager__count {
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
}
</style>
