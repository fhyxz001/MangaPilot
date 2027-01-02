<script setup lang="ts">
/** 两个书架共用导航，切换来源不改变各页的操作范围。 */
defineProps<{ cloud?: boolean; all?: boolean }>()
</script>

<template>
  <header class="shelf-heading d-flex flex-wrap align-center justify-space-between gap-3 mb-3">
    <nav class="shelf-switch" aria-label="书架来源">
      <RouterLink to="/manga/all" :aria-current="all ? 'page' : undefined">全部</RouterLink>
      <RouterLink to="/manga" :aria-current="!cloud && !all ? 'page' : undefined"
        ><VIcon icon="mdi-bookshelf" size="small" />本地书架</RouterLink
      >
      <RouterLink to="/manga/115" :aria-current="cloud ? 'page' : undefined"
        ><VIcon icon="mdi-cloud-outline" size="small" />115 云书架</RouterLink
      >
    </nav>
    <div class="d-flex align-center gap-2 flex-wrap"><slot /></div>
  </header>
</template>

<style scoped>
.shelf-switch {
  display: inline-flex;
  border: var(--mp-frame-border);
  background: var(--mp-paper);
}
.shelf-switch > * {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.4rem;
  padding: 0.6rem 0.9rem;
  min-height: 40px;
  white-space: nowrap;
  font-size: var(--mp-text-body);
  font-weight: 500;
  text-decoration: none;
  color: var(--mp-muted-fg);
}
.shelf-switch a:hover {
  background: var(--mp-tone);
}
.shelf-switch > a[aria-current='page'] {
  color: var(--mp-paper);
  background: var(--mp-ink);
  font-weight: 800;
}
@media (max-width: 36rem) {
  .shelf-heading > * {
    width: 100%;
    justify-content: space-between;
  }
  .shelf-switch > * {
    flex: 1 1 auto;
    gap: 0.2rem;
    font-size: var(--mp-text-subbody);
    padding-inline: 0.25rem;
  }
}
</style>
