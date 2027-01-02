<script setup lang="ts">
import { getApiErrorMessage } from '@/api'
import { novelApi, type NovelBookmark, type NovelReaderBook, type NovelSearchHit } from '@/api/novel'
import { fonts, ranges, themes, type NovelPanelTab, type NovelPreferences } from './novelPreferences'

/** 阅读器侧栏：目录、书签、书内搜索和排版设置。跳转与保存均由阅读器处理。 */
const props = defineProps<{
  book: NovelReaderBook
  chapter: number
  bookmarks: NovelBookmark[]
  preferences: NovelPreferences
}>()
const tab = defineModel<NovelPanelTab>('tab', { required: true })
const emit = defineEmits<{
  close: []
  jump: [chapter: number, anchor: string]
  mark: [bookmark: NovelBookmark]
  remove: [bookmark: NovelBookmark]
  hit: [query: string, hit: NovelSearchHit]
  prefer: [change: Partial<NovelPreferences>]
}>()
const tabs: { value: NovelPanelTab; title: string }[] = [
  { value: 'toc', title: '目录' },
  { value: 'marks', title: '书签' },
  { value: 'search', title: '搜索' },
  { value: 'settings', title: '设置' },
]
const sliders: { key: keyof typeof ranges; title: string; unit: string }[] = [
  { key: 'size', title: '字号', unit: '' },
  { key: 'leading', title: '行距', unit: '%' },
  { key: 'spacing', title: '段距', unit: '%' },
  { key: 'width', title: '每栏宽度', unit: '' },
]
const body = ref<HTMLElement>()
const keyword = ref('')
/** 当前结果对应的关键词，修改输入框后仍能正确定位已有结果。 */
const searched = ref('')
const hits = shallowRef<NovelSearchHit[]>([])
const truncated = ref(false)
const searching = ref(false)
const searchError = ref('')

/** 同一章可能有多个小节，只标记其中第一条。 */
const currentEntry = computed(() => props.book.toc.findIndex(entry => entry.chapter === props.chapter))

async function search() {
  const q = keyword.value.trim()
  if (!q || searching.value) return
  searching.value = true
  searchError.value = ''
  try {
    const result = await novelApi.search(props.book.id, q)
    searched.value = q
    hits.value = result.items
    truncated.value = result.truncated
  } catch (cause) {
    searchError.value = getApiErrorMessage(cause) || '搜索失败，请重试'
  } finally {
    searching.value = false
  }
}
async function showCurrent() {
  if (tab.value !== 'toc') return
  await nextTick()
  body.value?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'center' })
}
function adjust(key: keyof typeof ranges, event: Event) {
  const change: Partial<NovelPreferences> = {}
  change[key] = Number((event.target as HTMLInputElement).value)
  emit('prefer', change)
}
watch(tab, showCurrent, { immediate: true, flush: 'post' })
onMounted(showCurrent)
</script>

<template>
  <aside class="novel-panel" aria-label="目录与设置">
    <header>
      <nav aria-label="侧栏分类">
        <button
          v-for="item in tabs"
          :key="item.value"
          type="button"
          :aria-pressed="tab === item.value"
          @click="tab = item.value"
        >
          {{ item.title }}
        </button>
      </nav>
      <button type="button" title="关闭侧栏" @click="emit('close')"><VIcon icon="mdi-close" /></button>
    </header>
    <div ref="body" class="body">
      <ol v-if="tab === 'toc'" class="list">
        <li v-for="(entry, index) in book.toc" :key="index">
          <button
            type="button"
            :aria-current="index === currentEntry ? 'true' : undefined"
            :style="{ paddingInlineStart: `${10 + Math.min(entry.level, 4) * 16}px` }"
            @click="emit('jump', entry.chapter, entry.anchor)"
          >
            {{ entry.title }}
          </button>
        </li>
      </ol>

      <template v-else-if="tab === 'marks'">
        <p v-if="!bookmarks.length" class="hint">还没有书签。阅读时按 B 键，或点击顶栏的书签按钮添加。</p>
        <ol v-else class="list">
          <li v-for="mark in bookmarks" :key="mark.id" class="mark">
            <button type="button" @click="emit('mark', mark)">
              <strong>{{ book.chapters[mark.chapter - 1]?.title ?? '未知章节' }}</strong>
              <span>{{ mark.excerpt }}</span>
            </button>
            <button type="button" title="删除书签" @click="emit('remove', mark)">
              <VIcon icon="mdi-delete-outline" />
            </button>
          </li>
        </ol>
      </template>

      <template v-else-if="tab === 'search'">
        <form class="search" @submit.prevent="search">
          <input v-model="keyword" type="search" maxlength="60" placeholder="在本书中查找" aria-label="在本书中查找" />
          <button type="submit" :disabled="!keyword.trim() || searching">{{ searching ? '查找中' : '查找' }}</button>
        </form>
        <p v-if="searchError" class="hint" role="alert">{{ searchError }}</p>
        <p v-else-if="searched && !searching" class="hint" role="status">
          {{ hits.length ? `找到 ${hits.length} 处${truncated ? '，仅显示前面的结果' : ''}` : `没有找到“${searched}”` }}
        </p>
        <ol class="list">
          <li v-for="(hit, index) in hits" :key="index">
            <button type="button" @click="emit('hit', searched, hit)">
              <strong>{{ hit.title }}</strong>
              <span
                >{{ hit.before }}<mark>{{ hit.match }}</mark
                >{{ hit.after }}</span
              >
            </button>
          </li>
        </ol>
      </template>

      <div v-else class="settings">
        <fieldset>
          <legend>翻页方式</legend>
          <div class="choices">
            <button
              type="button"
              :aria-pressed="preferences.layout === 'page'"
              @click="emit('prefer', { layout: 'page' })"
            >
              左右翻页
            </button>
            <button
              type="button"
              :aria-pressed="preferences.layout === 'scroll'"
              @click="emit('prefer', { layout: 'scroll' })"
            >
              上下滚动
            </button>
          </div>
        </fieldset>
        <fieldset>
          <legend>背景</legend>
          <div class="choices">
            <button
              v-for="theme in themes"
              :key="theme.value"
              type="button"
              class="swatch"
              :aria-pressed="preferences.theme === theme.value"
              :style="{ background: theme.background, color: theme.color }"
              @click="emit('prefer', { theme: theme.value })"
            >
              {{ theme.title }}
            </button>
          </div>
        </fieldset>
        <fieldset>
          <legend>字体</legend>
          <div class="choices">
            <button
              v-for="font in fonts"
              :key="font.value"
              type="button"
              :aria-pressed="preferences.font === font.value"
              :style="{ fontFamily: font.family }"
              @click="emit('prefer', { font: font.value })"
            >
              {{ font.title }}
            </button>
          </div>
        </fieldset>
        <label v-for="slider in sliders" :key="slider.key">
          <span>{{ slider.title }} {{ preferences[slider.key] }}{{ slider.unit }}</span>
          <input
            type="range"
            :min="ranges[slider.key].min"
            :max="ranges[slider.key].max"
            :step="ranges[slider.key].step"
            :value="preferences[slider.key]"
            @input="adjust(slider.key, $event)"
          />
        </label>
        <label>
          <span>段首缩进</span>
          <input
            type="checkbox"
            :checked="preferences.indent"
            @change="emit('prefer', { indent: !preferences.indent })"
          />
        </label>
        <label>
          <span>两端对齐</span>
          <input
            type="checkbox"
            :checked="preferences.justify"
            @change="emit('prefer', { justify: !preferences.justify })"
          />
        </label>
        <p class="hint">宽屏左右翻页时自动显示双栏。← → 或空格翻页，T 目录，B 书签，F 全屏。</p>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.novel-panel {
  position: absolute;
  z-index: 4;
  inset: 0 0 0 auto;
  display: flex;
  flex-direction: column;
  inline-size: min(380px, 100%);
  padding-block-start: env(safe-area-inset-top);
  border-inline-start: 2px solid #f5f5f5;
  background: #111;
  color: #f5f5f5;
  font-size: var(--mp-text-body);
}
header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px;
  border-block-end: 1.5px solid #f5f5f5;
}
nav {
  display: flex;
  gap: 2px;
}
.body {
  flex: 1;
  overflow: auto;
  padding: 10px 10px calc(28px + env(safe-area-inset-bottom));
  overscroll-behavior: contain;
}
button {
  min-inline-size: 42px;
  min-block-size: 42px;
  padding: 6px 10px;
  border-radius: 2px;
  color: inherit;
}
button:is(:hover, :focus-visible):enabled,
[aria-pressed='true'],
[aria-current='true'] {
  background: #f5f5f5;
  color: #111;
}
button:disabled {
  opacity: 0.45;
}
.list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.list button {
  inline-size: 100%;
  text-align: start;
  overflow-wrap: anywhere;
}
.list strong,
.list span {
  display: block;
}
.list span {
  opacity: 0.78;
}
.mark {
  display: flex;
  align-items: center;
  border-block-end: 1px dashed #666;
}
.mark button:last-child {
  flex: none;
  inline-size: auto;
}
mark {
  background: #f5d94e;
  color: #111;
}
.search {
  display: flex;
  gap: 8px;
}
.search input {
  flex: 1;
  min-inline-size: 0;
  padding: 9px;
  border: 1px solid #bbb;
  background: #222;
  color: #fff;
}
.search button {
  border: 1px solid currentColor;
}
.hint {
  margin-block: 12px;
  color: #ccc;
  font-size: var(--mp-text-caption);
}
.settings {
  display: grid;
  gap: 18px;
  padding-inline: 6px;
}
fieldset {
  padding: 0;
  border: 0;
}
legend {
  margin-block-end: 6px;
}
.choices {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.choices button {
  border: 1px solid #888;
}
/* 色块本身就是预览，选中状态用外框表示，不改变底色。 */
.choices .swatch[aria-pressed='true'] {
  outline: 2px solid #f5f5f5;
  outline-offset: 2px;
}
.settings label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-block-size: 40px;
}
.settings input {
  accent-color: #fff;
}
.settings input[type='range'] {
  flex: 0 1 190px;
  min-inline-size: 0;
}
.settings input[type='checkbox'] {
  appearance: auto;
  inline-size: 20px;
  block-size: 20px;
}
</style>
