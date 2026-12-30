<script setup lang="ts">
/** 两个书架共用导航，切换来源不改变各页的操作范围。 */
defineProps<{ cloud?: boolean }>()
</script>

<template>
  <header class="shelf-heading d-flex flex-wrap align-center justify-space-between gap-3 mb-3">
    <nav class="shelf-switch" aria-label="书架来源">
      <component
        :is="cloud ? 'RouterLink' : 'span'"
        :to="cloud ? '/manga' : undefined"
        :aria-current="!cloud ? 'page' : undefined"
        ><VIcon icon="mdi-bookshelf" size="small" />本地书架</component
      >
      <component
        :is="cloud ? 'span' : 'RouterLink'"
        :to="cloud ? undefined : '/manga/115'"
        :aria-current="cloud ? 'page' : undefined"
        ><VIcon icon="mdi-cloud-outline" size="small" />115 云书架</component
      >
    </nav>
    <div class="d-flex align-center gap-2 flex-wrap"><slot /></div>
  </header>
</template>

<style scoped>
.shelf-switch {
  display: inline-flex;
  padding: 0.25rem;
  border-radius: 1rem;
  background: var(--mp-muted);
}
.shelf-switch > * {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.4rem;
  padding: 0.6rem 0.9rem;
  border-radius: 0.75rem;
  font-size: var(--mp-text-body);
  font-weight: 500;
  text-decoration: none;
  color: var(--mp-muted-fg);
}
.shelf-switch > [aria-current],
.shelf-switch a:hover {
  color: var(--mp-primary-fg);
  background: var(--mp-card);
}
@media (max-width: 36rem) {
  .shelf-heading > * {
    width: 100%;
    justify-content: space-between;
  }
  .shelf-switch > * {
    flex: 1;
    padding-inline: 0.25rem;
  }
}
</style>
