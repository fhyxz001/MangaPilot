<script setup lang="ts">
/** 文字工具菜单和紧凑行菜单共享键盘、焦点和无障碍名称。 */
defineProps<{ label: string; compact?: boolean }>()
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
    <VList density="compact" min-width="210" :aria-label="label"><slot /></VList>
  </VMenu>
</template>
