<script setup lang="ts">
const props = withDefaults(
  defineProps<{
    /** 装饰模式不重复暴露图像语义，适用于已有外层可访问名称的复合标识。 */
    decorative?: boolean
    /** 兼容旧属性，黑白漫画风不渲染彩色节日挂件。 */
    showHolidayAccessory?: boolean
  }>(),
  {
    decorative: false,
    showHolidayAccessory: false,
  },
)
</script>

<template>
  <span
    class="theme-logo-mark"
    :role="props.decorative ? undefined : 'img'"
    :aria-label="props.decorative ? undefined : 'MangaPilot'"
    :aria-hidden="props.decorative || undefined"
  >
    <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M58 8L6 29.5L26.5 36.5L58 8Z" class="plane-light" stroke="currentColor" stroke-width="4" stroke-linejoin="round" />
      <path d="M58 8L37 56L26.5 36.5L58 8Z" class="plane-shade" stroke="currentColor" stroke-width="4" stroke-linejoin="round" />
      <path d="M26.5 36.5L24.5 52L35.5 41.5" fill="currentColor" stroke="currentColor" stroke-width="3.2" stroke-linejoin="round" />
      <path d="M26.5 36.5L58 8" stroke="currentColor" stroke-width="3" stroke-linecap="round" />
    </svg>
  </span>
</template>

<style scoped lang="scss">
.theme-logo-mark {
  position: relative;
  display: inline-block;
  flex: none;
  overflow: visible;
  block-size: 1.9rem;
  inline-size: 1.9rem;
  color: var(--mp-ink, #111111);
}

.theme-logo-mark svg {
  display: block;
  block-size: 100%;
  inline-size: 100%;
}

.plane-light {
  fill: var(--mp-paper, #ffffff);
}

.plane-shade {
  fill: rgba(128, 128, 128, 0.25);
}
</style>
