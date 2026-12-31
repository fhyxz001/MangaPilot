<script setup lang="ts">
import type { SuwayomiManga } from '@/api/mangaSuwayomi'

/** 书架和检索使用同一封面布局，检索结果不假定已有章节统计。 */
defineProps<{ items: SuwayomiManga[]; search?: boolean; loading: boolean; source?: string }>()
const emit = defineEmits<{ select: [book: SuwayomiManga] }>()
</script>

<template>
  <div>
    <VProgressLinear v-if="loading && items.length" indeterminate color="primary" class="mb-2" />
    <div class="book-grid" :aria-busy="loading">
      <template v-if="loading && !items.length">
        <div v-for="n in 12" :key="n" class="book skel-book" aria-hidden="true">
          <div class="cover mp-cover-frame loading-cover" />
          <div class="skel-line skel-line--title" />
          <div class="skel-line skel-line--meta" />
        </div>
      </template>
    <button
      v-for="item in items"
      :key="item.id"
      type="button"
      class="book"
      :title="item.title"
      :aria-label="`查看 ${item.title} 的章节`"
      @click="emit('select', item)"
    >
      <div class="cover mp-cover-frame">
        <VIcon class="cover-fallback" icon="mdi-book-open-page-variant-outline" size="36" />
        <VImg
          v-if="item.thumbnail_url"
          :key="item.thumbnail_url"
          :src="item.thumbnail_url"
          height="100%"
          width="100%"
          cover
          alt=""
        />
        <span v-if="search && item.in_library" class="badge"><VIcon icon="mdi-check" size="small" />已追更</span>
        <span v-else-if="!search && item.unread_count" class="badge num">{{ item.unread_count }} 未读</span>
      </div>
      <span class="book-title text-body-2 font-weight-bold">{{ item.title || '未命名漫画' }}</span>
      <span v-if="search && (item.author || item.artist) && source" class="text-truncate text-caption">{{
        source
      }}</span>
      <span class="meta text-caption text-medium-emphasis">
        <span class="text-truncate">{{
          search ? item.author || item.artist || source : item.source_name || item.author || '未知来源'
        }}</span>
        <span
          v-if="!search && item.download_count"
          class="num flex-shrink-0"
          :title="`已下载 ${item.download_count} 章`"
          ><VIcon icon="mdi-download-outline" size="small" />{{ item.download_count }}</span
        >
      </span>
    </button>
    </div>
  </div>
</template>

<style scoped>
.book-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 10rem), 1fr));
  gap: 1.25rem 1rem;
  align-items: start;
}
.book {
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  text-align: start;
  color: var(--mp-ink);
}
.book:focus-visible {
  outline: 2px solid var(--mp-ink);
  outline-offset: 0.2rem;
}
.cover {
  position: relative;
  width: 100%;
}
.loading-cover {
  background: var(--mp-tone-soft);
}
.skel-book {
  pointer-events: none;
}
.skel-line {
  background: var(--mp-tone-soft);
  border-radius: 2px;
}
.skel-line--title {
  margin-block: 0.5rem 0.25rem;
  block-size: 2.7em;
}
.skel-line--meta {
  block-size: 0.9rem;
  inline-size: 62%;
}
.cover-fallback {
  position: absolute;
  inset: 0;
  margin: auto;
  color: var(--mp-ink-muted);
}
.badge {
  position: absolute;
  inset: 0.5rem auto auto 0.5rem;
  display: flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.2rem 0.5rem;
  border: 1px solid var(--mp-paper);
  background: var(--mp-ink);
  color: var(--mp-paper);
  font-size: var(--mp-text-caption);
  font-weight: 700;
}
.badge::after {
  content: '';
  position: absolute;
  inset: 100% auto auto 0.45rem;
  border-block-start: 0.4rem solid var(--mp-ink);
  border-inline-end: 0.45rem solid transparent;
}
.book-title {
  margin-block: 0.5rem 0.15rem;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
  line-height: 1.35;
  min-block-size: 2.7em;
}
.book:is(:hover, :focus-visible) .book-title {
  text-decoration: underline;
  text-underline-offset: 0.15em;
}
.meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.25rem;
}
@media (max-width: 36rem) {
  .book-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 1rem 0.75rem;
  }
}
</style>
