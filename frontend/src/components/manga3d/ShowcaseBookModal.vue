<script setup lang="ts">
import { generateFrontCoverCanvas } from './coverArt'
import { MANGA_STATUS_TEXT, type ShelfBookData } from './types'

const props = defineProps<{
  book: ShelfBookData | null
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'open-library'): void
}>()

const previewCanvasRef = ref<HTMLCanvasElement | null>(null)

const statusMeta = computed(() => {
  if (!props.book) return MANGA_STATUS_TEXT.unknown
  return MANGA_STATUS_TEXT[props.book.status] || MANGA_STATUS_TEXT.unknown
})

function drawPreview() {
  const book = props.book
  const canvas = previewCanvasRef.value
  if (!book || !canvas || book.coverUrl) return
  const src = generateFrontCoverCanvas(book)
  canvas.width = src.width
  canvas.height = src.height
  const ctx = canvas.getContext('2d')
  ctx?.drawImage(src, 0, 0)
}

watch(
  () => props.book,
  async () => {
    await nextTick()
    drawPreview()
  },
  { immediate: true },
)
</script>

<template>
  <Teleport to="body">
    <Transition name="book-modal-fade">
      <div v-if="book" class="book-modal-backdrop" @click.self="emit('close')">
        <div
          class="book-modal-card"
          :style="{ '--modal-accent': book.accent }"
          role="dialog"
          aria-modal="true"
          :aria-label="book.title"
        >
          <button type="button" class="book-modal-close" aria-label="关闭预览" @click="emit('close')">
            <VIcon icon="mdi-close" size="20" />
          </button>

          <div class="book-modal-cover">
            <img v-if="book.coverUrl" :src="book.coverUrl" :alt="book.title" class="book-modal-cover__img" />
            <canvas v-else ref="previewCanvasRef" class="book-modal-cover__canvas" />
            <div class="book-modal-cover__glow" />
          </div>

          <div class="book-modal-body">
            <div class="book-modal-eyebrow">
              <span class="book-modal-badge">{{ book.isShowcase ? '典藏展示卷' : '馆藏系列' }}</span>
              <span
                class="book-modal-status"
                :style="{ color: statusMeta.color, borderColor: `${statusMeta.color}55` }"
              >
                {{ statusMeta.label }}
              </span>
              <span v-if="book.rating" class="book-modal-rating">★ {{ book.rating.toFixed(1) }}</span>
            </div>

            <h2 class="book-modal-title">{{ book.title }}</h2>
            <div v-if="book.subtitle" class="book-modal-subtitle">{{ book.subtitle }}</div>

            <div class="book-modal-meta">
              <span>著 · {{ book.author }}</span>
              <span class="dot">•</span>
              <span>{{ book.publisher }}</span>
              <template v-if="book.year">
                <span class="dot">•</span>
                <span>{{ book.year }}</span>
              </template>
              <span class="dot">•</span>
              <span>{{ book.itemCountLabel }}</span>
            </div>

            <p class="book-modal-summary">{{ book.summary }}</p>

            <div v-if="book.tags.length" class="book-modal-tags">
              <span v-for="tag in book.tags" :key="tag" class="book-modal-tag">{{ tag }}</span>
            </div>

            <div v-if="book.sampleChapters?.length" class="book-modal-chapters">
              <div class="book-modal-chapters__label">精选章节预览</div>
              <div class="book-modal-chapters__grid">
                <div v-for="ch in book.sampleChapters" :key="ch" class="book-modal-chapter">
                  <VIcon icon="mdi-book-open-page-variant-outline" size="15" />
                  <span>{{ ch }}</span>
                </div>
              </div>
            </div>

            <div class="book-modal-actions">
              <button type="button" class="book-modal-btn book-modal-btn--primary" @click="emit('open-library')">
                <VIcon icon="mdi-bookshelf" size="18" />
                <span>进入漫画书架导入馆藏</span>
              </button>
              <button type="button" class="book-modal-btn book-modal-btn--ghost" @click="emit('close')">
                继续浏览 3D 展厅
              </button>
            </div>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped lang="scss">
.book-modal-backdrop {
  position: fixed;
  z-index: 2600;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(5, 6, 12, 0.78);
  backdrop-filter: blur(18px);
  inset: 0;
  padding: 1.25rem;
}

.book-modal-card {
  position: relative;
  display: grid;
  gap: 2rem;
  grid-template-columns: minmax(210px, 270px) minmax(0, 1fr);
  max-block-size: min(90vh, 660px);
  max-inline-size: 860px;
  inline-size: 100%;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 24px;
  background: linear-gradient(155deg, rgba(20, 22, 34, 0.96), rgba(9, 10, 18, 0.98));
  box-shadow:
    0 40px 100px rgba(0, 0, 0, 0.7),
    0 0 60px color-mix(in srgb, var(--modal-accent) 22%, transparent);
  color: #f4f4f6;
  overflow-y: auto;
  padding: 2rem;
}

.book-modal-close {
  position: absolute;
  display: grid;
  place-items: center;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.06);
  block-size: 36px;
  color: #f4f4f6;
  cursor: pointer;
  inline-size: 36px;
  inset-block-start: 16px;
  inset-inline-end: 16px;
  transition: background 0.2s ease, transform 0.2s ease;
}

.book-modal-close:hover {
  background: rgba(255, 255, 255, 0.16);
  transform: scale(1.06);
}

.book-modal-cover {
  position: relative;
  align-self: center;
  aspect-ratio: 600 / 860;
  border-radius: 12px;
  box-shadow: 0 24px 54px rgba(0, 0, 0, 0.65);
  overflow: hidden;
  transform: perspective(900px) rotateY(8deg);
}

.book-modal-cover__img,
.book-modal-cover__canvas {
  display: block;
  block-size: 100%;
  inline-size: 100%;
  object-fit: cover;
}

.book-modal-cover__glow {
  position: absolute;
  background: linear-gradient(125deg, rgba(255, 255, 255, 0.22) 0%, transparent 45%);
  inset: 0;
  pointer-events: none;
}

.book-modal-body {
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-inline-size: 0;
}

.book-modal-eyebrow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-block-end: 12px;
}

.book-modal-badge {
  border-radius: 999px;
  background: color-mix(in srgb, var(--modal-accent) 22%, transparent);
  border: 1px solid color-mix(in srgb, var(--modal-accent) 55%, transparent);
  color: var(--modal-accent);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  padding: 3px 10px;
}

.book-modal-status {
  border: 1px solid;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  padding: 3px 10px;
}

.book-modal-rating {
  color: #fbbf24;
  font-size: 13px;
  font-weight: 800;
}

.book-modal-title {
  color: #f8fafc !important;
  font-size: clamp(1.7rem, 3vw, 2.3rem);
  font-weight: 900;
  letter-spacing: -0.02em;
  line-height: 1.15;
  margin: 0;
}

.book-modal-subtitle {
  color: rgba(244, 244, 246, 0.72) !important;
  font-size: 0.95rem;
  margin-block-start: 4px;
}

.book-modal-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: rgba(244, 244, 246, 0.72);
  font-size: 0.84rem;
  margin-block: 14px 16px;
}

.book-modal-meta .dot {
  opacity: 0.35;
}

.book-modal-summary {
  color: rgba(244, 244, 246, 0.85);
  font-size: 0.94rem;
  line-height: 1.7;
  margin: 0 0 16px;
}

.book-modal-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-block-end: 18px;
}

.book-modal-tag {
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.05);
  color: rgba(244, 244, 246, 0.82);
  font-size: 12px;
  padding: 4px 11px;
}

.book-modal-chapters {
  margin-block-end: 22px;
}

.book-modal-chapters__label {
  color: rgba(244, 244, 246, 0.52);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  margin-block-end: 8px;
}

.book-modal-chapters__grid {
  display: grid;
  gap: 8px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.book-modal-chapter {
  display: flex;
  align-items: center;
  gap: 6px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.035);
  color: rgba(244, 244, 246, 0.84);
  font-size: 12px;
  padding: 8px 10px;
}

.book-modal-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.book-modal-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  cursor: pointer;
  font-size: 0.86rem;
  font-weight: 700;
  padding: 10px 18px;
  transition: transform 0.2s ease, opacity 0.2s ease, background 0.2s ease;
}

.book-modal-btn:hover {
  transform: translateY(-1px);
}

.book-modal-btn--primary {
  background: var(--modal-accent);
  color: #09090b;
}

.book-modal-btn--ghost {
  border-color: rgba(255, 255, 255, 0.16);
  background: rgba(255, 255, 255, 0.05);
  color: #f4f4f6;
}

.book-modal-fade-enter-active,
.book-modal-fade-leave-active {
  transition: opacity 0.24s ease;
}

.book-modal-fade-enter-from,
.book-modal-fade-leave-to {
  opacity: 0;
}

@media (max-width: 720px) {
  .book-modal-card {
    gap: 1.25rem;
    grid-template-columns: 1fr;
    padding: 1.4rem;
  }

  .book-modal-cover {
    justify-self: center;
    max-inline-size: 200px;
    transform: none;
  }

  .book-modal-chapters__grid {
    grid-template-columns: 1fr;
  }
}
</style>
