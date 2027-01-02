<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { FooterMoreGroup } from '@/utils/footerNavigation'

defineProps<{
  /** 未进入底栏的页面，已按权限过滤并分组。 */
  groups: FooterMoreGroup[]
  /** 当前路由归属的菜单路径，用于高亮。 */
  activePath?: string
}>()

// Esc、点遮罩和系统返回键关闭由 Vuetify 浮层处理，并经 v-model 回传。
const isOpen = defineModel<boolean>({ required: true })
const { t } = useI18n()
</script>

<template>
  <VBottomSheet v-model="isOpen" aria-labelledby="footer-more-sheet-title">
    <VCard class="footer-more-sheet">
      <header class="footer-more-sheet__header">
        <h2 id="footer-more-sheet-title" class="footer-more-sheet__title">{{ t('nav.more') }}</h2>
        <VDialogCloseBtn inner-class="footer-more-sheet__close" @click="isOpen = false" />
      </header>
      <nav class="footer-more-sheet__body" aria-labelledby="footer-more-sheet-title">
        <section v-for="group in groups" :key="group.title" class="footer-more-sheet__group">
          <h3 class="footer-more-sheet__group-title">{{ group.title }}</h3>
          <ul class="footer-more-sheet__list">
            <li v-for="item in group.items" :key="item.to">
              <!-- 点当前页不会触发路由变化，需要在点击时直接关闭。 -->
              <RouterLink
                :to="item.to"
                class="footer-more-sheet__link"
                :class="{ 'footer-more-sheet__link--active': item.to === activePath }"
                :aria-current="item.to === activePath ? 'page' : undefined"
                @click="isOpen = false"
              >
                <VIcon :icon="item.icon" size="22" />
                <span>{{ item.full_title || item.title }}</span>
              </RouterLink>
            </li>
          </ul>
        </section>
      </nav>
    </VCard>
  </VBottomSheet>
</template>

<style lang="scss" scoped>
// 底部安全区由全局 .v-bottom-sheet 卡片规则留白，这里只处理横屏时的左右安全区。
.footer-more-sheet__header,
.footer-more-sheet__body {
  padding-inline: max(1rem, env(safe-area-inset-left, 0px)) max(1rem, env(safe-area-inset-right, 0px));
}

.footer-more-sheet__header {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  border-block-end: 3px double var(--mp-ink);
  background: var(--mp-tone-soft) var(--mp-paper);
}

.footer-more-sheet__title {
  color: var(--mp-ink);
  font-size: var(--mp-text-heading);
  font-weight: 800;
  line-height: var(--mp-leading-tight);
}

// 关闭按钮自带留白，向外收一点让图标与列表右缘对齐。
.footer-more-sheet__close {
  margin-inline-end: -0.75rem;
}

.footer-more-sheet__body {
  flex: 1 1 auto;
  min-block-size: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding-block: 0.75rem 1rem;
}

.footer-more-sheet__group + .footer-more-sheet__group {
  margin-block-start: 0.875rem;
}

.footer-more-sheet__group-title {
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
  font-weight: 700;
  line-height: var(--mp-leading-normal);
  margin-block-end: 0.375rem;
}

.footer-more-sheet__list {
  display: grid;
  padding: 0;
  margin: 0;
  gap: 0.5rem;
  grid-template-columns: repeat(auto-fill, minmax(8.5rem, 1fr));
  list-style: none;
}

.footer-more-sheet__link {
  display: flex;
  align-items: center;
  border: 1px solid var(--mp-ink);
  background: var(--mp-paper);
  color: var(--mp-ink);
  font-size: var(--mp-text-body);
  font-weight: 600;
  gap: 0.625rem;
  line-height: var(--mp-leading-snug);
  min-block-size: 3rem;
  padding-block: 0.375rem;
  padding-inline: 0.75rem;
  text-decoration: none;

  // 列表区域可滚动，外扩的焦点框会被裁掉。
  &:focus-visible {
    outline-offset: -4px;
  }
}

@media (hover: hover) {
  .footer-more-sheet__link:hover {
    background: var(--mp-hatch-soft) var(--mp-paper);
  }
}

.footer-more-sheet__link.footer-more-sheet__link--active {
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-weight: 800;
}
</style>
