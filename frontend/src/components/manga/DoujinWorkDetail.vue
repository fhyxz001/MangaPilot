<script setup lang="ts">
import { doujinApi, type WorkUpdate } from '@/api/doujin'
import { enqueueEh, useEhTags } from '@/api/doujinEh'
import { readerApi, type ReaderBook } from '@/api/mangaReader'
import { exactTag, type Tag, type Work } from './doujin'

const props = defineProps<{ work: Work; isPage?: boolean }>()
const emit = defineEmits<{ close: []; search: [q: string]; refresh: []; read: [work: Work] }>()
const current = ref(props.work)
const progress = ref<ReaderBook>()
let progressEdited = false
const readable = computed(() => current.value.availability === 'available' && !current.value.is_corrupt)
const page = computed(() => progress.value?.page ?? current.value.page ?? 0)
const finished = computed(() => progress.value?.finished ?? current.value.finished)
const { formatTag } = useEhTags()
const editing = ref(false)
const busy = ref(false)
const ready = ref(false)
const error = ref('')
const queued = ref(false)
const title = ref('')
const tags = ref<Tag[]>([])
const namespace = ref('artist')
const value = ref('')
const sources: Record<string, string> = { filename: '文件名', scrape: '刮削', manual: '手动' }
const duplicate = computed(() => tags.value.some(t => t.namespace === namespace.value && t.value === value.value))
const canAdd = computed(
  () => !!namespace.value && !!value.value && !duplicate.value && !/[\s:"]/u.test(namespace.value),
)
const originals = computed(() => current.value.originals?.filter(o => /^https:\/\/bgm\.tv\/subject\/\d+$/.test(o.url)))

onMounted(async () => {
  const id = props.work.id
  if (readable.value) {
    void readerApi
      .book(id, { source: 'doujin' })
      .then(book => {
        if (!progressEdited) progress.value = book
      })
      .catch(() => {
        /* 索引中的进度仍可用 */
      })
  }
  try {
    current.value = { ...props.work, ...(await doujinApi.detail(id)), cover_url: props.work.cover_url }
  } catch {
    error.value = '详情加载失败，仍可阅读。请重新打开详情后编辑。'
    return
  }
  ready.value = true
})

function edit() {
  title.value = current.value.title
  tags.value = current.value.tags?.map(({ namespace, value }) => ({ namespace, value })) ?? []
  value.value = ''
  editing.value = true
}
function add() {
  if (!canAdd.value) return
  tags.value.push({ namespace: namespace.value, value: value.value })
  value.value = ''
}
async function update(change: WorkUpdate) {
  busy.value = true
  error.value = ''
  try {
    const updated = await doujinApi.update(current.value.id, change)
    current.value = { ...current.value, ...updated, cover_url: props.work.cover_url }
    if (change.finished !== undefined) {
      progressEdited = true
      progress.value = undefined
    }
    editing.value = false
    emit('refresh')
  } catch {
    error.value = '保存失败，请检查输入后重试。'
  } finally {
    busy.value = false
  }
}
function save() {
  if (!title.value || (value.value && !canAdd.value)) return
  add()
  const change: WorkUpdate = {}
  if (title.value !== current.value.title) change.title = title.value
  const existing = current.value.tags?.map(({ namespace, value }) => ({ namespace, value })) ?? []
  if (JSON.stringify(tags.value) !== JSON.stringify(existing)) change.tags = tags.value
  if (!Object.keys(change).length) editing.value = false
  else void update(change)
}
async function scrape() {
  busy.value = true
  error.value = ''
  try {
    await enqueueEh([current.value.id])
    queued.value = true
  } catch {
    error.value = '未能加入刮削队列。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <VCard class="pa-5 detail">
    <VBtn
      v-if="!isPage"
      class="close"
      aria-label="关闭"
      icon="mdi-close"
      variant="text"
      size="small"
      @click="emit('close')"
    />
    <div class="overview">
      <div class="mp-cover-frame cover-box">
        <img v-if="current.cover_url" :src="current.cover_url" :alt="current.title" />
        <VIcon v-else icon="mdi-book-open-page-variant-outline" size="42" />
      </div>
      <div>
        <h2>{{ current.title }}</h2>
        <p>{{ current.author }} · {{ current.page_count }} 页 · {{ (current.file_size / 1048576).toFixed(1) }} MB</p>
        <p v-if="current.rating != null">评分 {{ current.rating }}</p>
        <p v-if="!readable">{{ current.is_corrupt ? '文件损坏' : '文件暂不可用' }}</p>
        <p v-else-if="finished || page > 1">{{ finished ? '已读完' : `读至第 ${page} 页` }}</p>
        <VBtn data-read color="primary" :disabled="!readable" @click="emit('read', current)">{{
          page > 1 ? '继续阅读' : '开始阅读'
        }}</VBtn>
      </div>
    </div>
    <p class="text-caption">{{ current.file_path }}</p>
    <VAlert v-if="error" type="warning" variant="tonal">{{ error }}</VAlert>
    <template v-if="!editing">
      <div class="row">
        <VBtn
          data-favorite
          :aria-pressed="!!current.favorite"
          :disabled="busy || !ready"
          variant="tonal"
          @click="update({ favorite: !current.favorite })"
          >{{ current.favorite ? '取消收藏' : '收藏' }}</VBtn
        >
        <VBtn :disabled="busy || !ready" variant="tonal" @click="update({ finished: !finished })">{{
          finished ? '标为未读' : '标为已读'
        }}</VBtn>
        <VBtn data-edit :disabled="busy || !ready" variant="text" @click="edit">编辑信息</VBtn>
        <VBtn :disabled="busy || queued" variant="text" @click="scrape">{{ queued ? '已加入队列' : '单本刮削' }}</VBtn>
      </div>
      <p v-if="current.title_source">
        标题来源：{{ sources[current.title_source] ?? current.title_source
        }}{{ current.title_locked ? ' · 已锁定' : '' }}
      </p>
      <div class="row">
        <VChip
          v-for="tag in current.tags"
          :key="exactTag(tag.namespace, tag.value)"
          :title="`${tag.namespace}:${tag.value} · ${sources[tag.source ?? ''] ?? ''}`"
          :prepend-icon="tag.locked ? 'mdi-lock-outline' : undefined"
          @click="emit('search', exactTag(tag.namespace, tag.value))"
          >{{ tag.namespace }}:{{ formatTag(tag.namespace, tag.value) }}</VChip
        >
      </div>
      <p v-if="current.tags?.some(t => t.namespace === 'parody')" class="text-caption">
        点击 parody 标签查看同原作作品。
      </p>
      <a v-for="o in originals" :key="o.id" :href="o.url" target="_blank" rel="noopener noreferrer"
        >Bangumi 原作 · {{ o.title }} ↗</a
      >
    </template>
    <form v-else @submit.prevent="save">
      <p class="text-caption">仅修改索引，手动修改的标题和标签命名空间将锁定，后续扫描及刮削不会覆盖。</p>
      <VTextField v-model.trim="title" label="作品标题" required density="compact" />
      <div class="row">
        <VChip
          v-for="(tag, i) in tags"
          :key="exactTag(tag.namespace, tag.value)"
          closable
          @click:close="tags.splice(i, 1)"
          >{{ tag.namespace }}:{{ tag.value }}</VChip
        >
      </div>
      <div class="row">
        <VTextField v-model.trim="namespace" label="命名空间" density="compact" hide-details />
        <VTextField v-model.trim="value" label="原文标签" density="compact" hide-details @keydown.enter.prevent="add" />
        <VBtn variant="tonal" :disabled="!canAdd" @click="add">添加</VBtn>
      </div>
      <p v-if="value && !canAdd" role="alert">{{ duplicate ? '标签已存在' : '请填写有效命名空间' }}</p>
      <VBtn :loading="busy" color="primary" type="submit" :disabled="!title || (!!value && !canAdd)">保存修改</VBtn>
      <VBtn :disabled="busy" variant="text" @click="editing = false">取消</VBtn>
    </form>
  </VCard>
</template>

<style scoped>
.detail {
  overflow-wrap: anywhere;
}
.overview,
.row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-block: 12px;
}
.overview {
  gap: 20px;
  padding-inline-end: 16px;
}
.overview > div:not(.cover-box) {
  flex: 1 1 160px;
  min-inline-size: 0;
}
.cover-box {
  flex: 0 0 156px;
  inline-size: 156px;
  display: grid;
  place-items: center;
  background: var(--mp-tone-soft);
}
.cover-box img {
  inline-size: 100%;
  block-size: 100%;
  object-fit: cover;
}
.row :deep(.v-input) {
  flex: 1 1 130px;
}
.detail .close {
  position: absolute;
  inset-block-start: 4px;
  inset-inline-end: 4px;
}
p,
a {
  display: block;
  margin-block: 10px;
}
h2 {
  font-size: var(--mp-text-page-title);
}
</style>
