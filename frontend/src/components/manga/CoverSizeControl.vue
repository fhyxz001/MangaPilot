<script setup lang="ts">
import { useShelfDisplay } from './useShelfDisplay'

/** 封面大小滑块。设置保存在本机，所有使用 ShelfGrid 的页面共用。 */
const { coverSize, coverLabels } = useShelfDisplay()
</script>

<template>
  <label class="cover-size">
    封面
    <input
      v-model.number="coverSize"
      type="range"
      min="0"
      max="2"
      step="1"
      aria-label="封面大小"
      :aria-valuetext="coverLabels[coverSize]"
    />
    <span>{{ coverLabels[coverSize] }}</span>
  </label>
</template>

<style scoped>
.cover-size {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
  font-size: var(--mp-text-subbody);
  font-weight: 600;
}
.cover-size input {
  inline-size: clamp(60px, 14vw, 112px);
  min-block-size: 36px;
  accent-color: var(--mp-ink);
  cursor: pointer;
}
.cover-size span {
  min-inline-size: 2em;
}
</style>
