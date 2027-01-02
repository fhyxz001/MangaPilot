<script setup lang="ts">
/** 文字工具菜单和紧凑行菜单共享键盘、焦点和无障碍名称。 */
defineProps<{ label: string; compact?: boolean; wide?: boolean }>()
</script>

<template>
  <VMenu location="bottom end" :offset="6" max-height="75vh">
    <template #activator="{ props }">
      <VBtn
        v-if="compact"
        v-bind="props"
        icon="mdi-dots-horizontal"
        variant="text"
        size="small"
        :aria-label="label"
        :title="label"
        @click.stop
      />
      <VBtn v-else v-bind="props" variant="tonal" append-icon="mdi-chevron-down">{{ label }}</VBtn>
    </template>
    <VList density="compact" :min-width="wide ? undefined : 210" :class="{ 'wide-actions': wide }" :aria-label="label"
      ><slot
    /></VList>
  </VMenu>
</template>

<style scoped>
.wide-actions {
  inline-size: min(20rem, 100vw - 2rem);
  max-inline-size: 100%;
  /* 覆盖全局菜单的横向留白，把间距留给可点击的整行。 */
  padding-inline: 0 !important;
}
.wide-actions :deep(.v-list-item) {
  inline-size: 100%;
  padding-inline: 1.25rem;
}
.wide-actions :deep(.v-list-item-title) {
  white-space: normal;
  overflow-wrap: anywhere;
}
/* 分组小标题与条目左缘对齐，组间用细线隔开。 */
.wide-actions :deep(.v-list-subheader) {
  min-block-size: 0;
  padding: 0.5rem 1.25rem 0.25rem !important;
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
  font-weight: 700;
}
.wide-actions :deep(.v-list-subheader:not(:first-child)) {
  margin-block-start: 0.375rem;
  border-block-start: var(--mp-thin-border);
}
</style>
