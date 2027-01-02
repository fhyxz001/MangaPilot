<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'

/**
 * 全站书目共用的封面卡片。
 * 整张卡片由标题链接铺满，可用键盘聚焦、中键或新标签页打开；角落里的按钮叠在链接之上，不嵌套交互元素。
 * 插槽：badges（封面左上角标）、meta（作者下方的补充信息）、actions（右下角操作）。
 */
withDefaults(
  defineProps<{
    title: string
    subtitle?: string
    cover?: string | null
    /** 没有封面或封面加载失败时显示的图标。 */
    icon?: string
    /** 卡片的跳转目标。省略时渲染为按钮，由 open 事件处理。 */
    to?: RouteLocationRaw
    /** 封面底部的阅读进度，percent 取 0 至 100。 */
    progress?: { label: string; percent: number; finished?: boolean } | null
    /** 封面上的快捷操作，悬停或聚焦时出现，触屏设备收成常显图标。省略 to 时触发 action 事件。 */
    action?: { label: string; to?: RouteLocationRaw; icon?: string; disabled?: boolean } | null
    /** 文件不可用等情况：标题渲染为普通文字，整张卡片不可点。原因用 badges 插槽说明。 */
    disabled?: boolean
    /** 多选状态：点击整张卡片切换选中，不再跳转。 */
    picking?: boolean
    picked?: boolean
    /** 加载占位，不含任何可交互内容。 */
    skeleton?: boolean
  }>(),
  { icon: 'mdi-book-open-page-variant-outline' },
)
/** open 先于链接导航触发，供列表页保存滚动位置。 */
const emit = defineEmits<{ open: []; pick: []; action: [] }>()
</script>

<template>
  <div v-if="skeleton" class="cover-card" aria-hidden="true">
    <div class="mp-cover-frame cover-card__frame cover-card__bone" />
    <div class="cover-card__body">
      <div class="cover-card__bone cover-card__bone--title" />
      <div class="cover-card__bone cover-card__bone--line" />
    </div>
  </div>
  <article
    v-else
    class="cover-card"
    :class="{ 'cover-card--picked': picking && picked, 'cover-card--disabled': disabled && !picking }"
  >
    <div class="mp-cover-frame cover-card__frame">
      <VImg v-if="cover" :key="cover" :src="cover" alt="" cover width="100%" height="100%">
        <template #placeholder>
          <div class="cover-card__fallback"><VIcon :icon="icon" size="36" /></div>
        </template>
        <template #error>
          <div class="cover-card__fallback"><VIcon icon="mdi-image-off-outline" size="36" /></div>
        </template>
      </VImg>
      <div v-else class="cover-card__fallback"><VIcon :icon="icon" size="40" /></div>

      <div v-if="$slots.badges" class="cover-card__badges"><slot name="badges" /></div>
      <span v-if="picking" class="cover-card__check" aria-hidden="true">
        <VIcon :icon="picked ? 'mdi-checkbox-marked' : 'mdi-checkbox-blank-outline'" size="22" />
      </span>

      <div class="cover-card__foot">
        <template v-if="action && !picking && !disabled">
          <RouterLink v-if="action.to" class="cover-card__action" :to="action.to" :aria-label="`${action.label}：${title}`">
            <VIcon :icon="action.icon || 'mdi-book-open-page-variant'" size="18" /><span>{{ action.label }}</span>
          </RouterLink>
          <button
            v-else
            type="button"
            class="cover-card__action"
            :disabled="action.disabled"
            :aria-label="`${action.label}：${title}`"
            @click="emit('action')"
          >
            <VIcon :icon="action.icon || 'mdi-book-open-page-variant'" size="18" /><span>{{ action.label }}</span>
          </button>
        </template>
        <div v-if="progress" class="cover-card__progress">
          <span class="cover-card__progress-label num">
            <VIcon v-if="progress.finished" icon="mdi-check" size="14" />{{ progress.label }}
          </span>
          <div
            class="cover-card__track"
            role="progressbar"
            :aria-label="`${title} 阅读进度`"
            :aria-valuenow="progress.percent"
            aria-valuemin="0"
            aria-valuemax="100"
          >
            <span :style="{ width: `${progress.percent}%` }" />
          </div>
        </div>
      </div>
    </div>

    <div class="cover-card__body">
      <button
        v-if="picking"
        type="button"
        class="cover-card__link"
        :aria-pressed="Boolean(picked)"
        :aria-label="`选择 ${title}`"
        :title="title"
        @click="emit('pick')"
      >
        <span>{{ title }}</span>
      </button>
      <div v-else-if="disabled" class="cover-card__link" :title="title">
        <span>{{ title }}</span>
      </div>
      <RouterLink v-else-if="to" class="cover-card__link" :to="to" :title="title" @click.capture="emit('open')">
        <span>{{ title }}</span>
      </RouterLink>
      <button v-else type="button" class="cover-card__link" :title="title" @click="emit('open')">
        <span>{{ title }}</span>
      </button>
      <div v-if="subtitle" class="cover-card__subtitle" :title="subtitle">{{ subtitle }}</div>
      <div v-if="$slots.meta || $slots.actions" class="cover-card__meta">
        <div class="cover-card__meta-text"><slot name="meta" /></div>
        <div v-if="$slots.actions" class="cover-card__actions"><slot name="actions" /></div>
      </div>
    </div>
  </article>
</template>

<style scoped>
.cover-card {
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  min-inline-size: 0;
  block-size: 100%;
  color: var(--mp-ink);
}
.cover-card__frame {
  position: relative;
  inline-size: 100%;
}
.cover-card__fallback {
  display: grid;
  place-items: center;
  block-size: 100%;
  background: var(--mp-tone);
  color: var(--mp-ink-muted);
}
.cover-card__badges {
  position: absolute;
  inset: 6px 6px auto;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  pointer-events: none;
}
.cover-card__check {
  position: absolute;
  inset: 6px 6px auto auto;
  display: grid;
  place-items: center;
  inline-size: 30px;
  block-size: 30px;
  border: 1px solid var(--mp-ink);
  background: var(--mp-paper);
}
.cover-card--picked .cover-card__check {
  background: var(--mp-ink);
  color: var(--mp-paper);
}
.cover-card--picked .cover-card__frame {
  box-shadow:
    0 0 0 2px var(--mp-ink),
    4px 4px 0 var(--mp-ink);
}

/* 标题链接铺满整张卡片，其余可点元素以 z-index 叠在它上面。 */
.cover-card__link {
  display: block;
  inline-size: 100%;
  color: inherit;
  text-align: start;
  text-decoration: none;
}
.cover-card__link::after {
  content: '';
  position: absolute;
  z-index: 1;
  inset: 0;
}
.cover-card__link > span {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  min-block-size: 2.7em;
  overflow-wrap: anywhere;
  font-size: var(--mp-text-body);
  font-weight: 700;
  line-height: 1.35;
}
.cover-card:not(.cover-card--disabled):hover .cover-card__link > span {
  text-decoration: underline;
  text-underline-offset: 0.15em;
}
.cover-card--disabled .cover-card__link::after {
  content: none;
}
.cover-card--disabled .cover-card__frame :deep(.v-img) {
  opacity: 0.55;
}
.cover-card__link:focus-visible {
  outline: none;
}
.cover-card__link:focus-visible::after {
  outline: 2px solid var(--mp-ink);
  outline-offset: 3px;
}

.cover-card__foot {
  position: absolute;
  z-index: 2;
  inset: auto 0 0;
  display: flex;
  flex-direction: column;
  pointer-events: none;
}
.cover-card__action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  min-block-size: 38px;
  border-block-start: 1px solid var(--mp-paper);
  background: var(--mp-ink);
  color: var(--mp-paper) !important;
  font-size: var(--mp-text-subbody);
  font-weight: 700;
  text-decoration: none;
  opacity: 0;
  transform: translateY(4px);
  transition:
    opacity 140ms ease,
    transform 140ms ease;
  pointer-events: auto;
}
.cover-card__action:disabled {
  cursor: default;
}
.cover-card:is(:hover, :focus-within) .cover-card__action {
  opacity: 1;
  transform: none;
}
.cover-card:is(:hover, :focus-within) .cover-card__action:disabled {
  opacity: 0.5;
}
.cover-card__action:focus-visible {
  outline: 2px solid var(--mp-paper);
  outline-offset: -4px;
}
.cover-card__progress-label {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px 6px;
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-size: var(--mp-text-caption);
  font-weight: 700;
}
.cover-card__track {
  block-size: 6px;
  border-block-start: 1px solid var(--mp-ink);
  background: var(--mp-paper);
}
.cover-card__track > span {
  display: block;
  block-size: 100%;
  background: var(--mp-hatch-bar);
}

.cover-card__body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  padding-block: 0.5rem 0.25rem;
}
.cover-card__subtitle {
  overflow: hidden;
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cover-card__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.25rem;
  margin-block-start: auto;
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
}
.cover-card__meta-text {
  overflow: hidden;
  min-inline-size: 0;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cover-card__actions {
  position: relative;
  z-index: 2;
  display: flex;
  flex: none;
  align-items: center;
}

.cover-card__bone {
  background: var(--mp-tone-soft);
}
.cover-card__bone--title {
  block-size: calc(var(--mp-text-body) * 2.7);
}
.cover-card__bone--line {
  inline-size: 62%;
  block-size: 0.8rem;
  margin-block-start: 6px;
}

/* 触屏没有悬停：快捷操作收成右下角的常显图标，避免长期盖住封面。 */
@media (hover: none) {
  .cover-card__action {
    align-self: flex-end;
    inline-size: 44px;
    min-block-size: 44px;
    border: 1px solid var(--mp-paper);
    opacity: 1;
    transform: none;
  }
  .cover-card__action > span {
    display: none;
  }
  .cover-card__action:disabled {
    opacity: 0.5;
  }
}
@media (prefers-reduced-motion: reduce) {
  .cover-card__action {
    transition: none;
  }
}
</style>
