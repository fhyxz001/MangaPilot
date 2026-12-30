<script setup lang="ts">
import { ref, watch, onActivated } from 'vue'
import { social, readingStates, type Preference } from '@/api/mangaSocial'

/** 详情页按系列 ID 加载；阅读中心可直接传入已加载的偏好，避免卡片逐项请求。 */
const props = defineProps<{ seriesId: number; initial?: Preference }>()
const emit = defineEmits<{ changed: [preference: Preference] }>()
const current = ref<Preference>()
const open = ref(false)
const busy = ref(false)
const error = ref('')
const draft = ref<Preference>({ status: 'none', favorite: false, note: '', rating: 0 })
const states = Object.entries(readingStates).map(([value, title]) => ({ value, title }))
let version = 0
async function load() {
  const seq = ++version
  error.value = ''
  current.value = props.initial
  open.value = false
  busy.value = false
  if (current.value) return
  try {
    const result = await social.get(props.seriesId)
    if (seq === version) current.value = result
  } catch {
    if (seq === version) error.value = '加载失败，点击重试'
  }
}
watch(() => [props.seriesId, props.initial], load, { immediate: true })
onActivated(() => {
  if (current.value && !props.initial && !busy.value) void load()
})
function edit() {
  if (!current.value) return
  draft.value = { ...current.value }
  open.value = true
  error.value = ''
}
async function save(changes: Partial<Preference>) {
  if (busy.value) return
  const seq = version
  busy.value = true
  error.value = ''
  try {
    const result = await social.save(props.seriesId, changes)
    if (seq !== version) return
    current.value = result
    open.value = false
    emit('changed', result)
    window.dispatchEvent(new CustomEvent('manga-social-change', { detail: props.seriesId }))
  } catch {
    if (seq === version) error.value = '保存失败，请重试'
  } finally {
    if (seq === version) busy.value = false
  }
}
function saveDraft() {
  const { favorite, status, rating, note } = draft.value
  void save({ favorite, status, rating, note: note.trim() })
}
</script>
<template>
  <div class="d-inline-flex align-center flex-wrap gap-1" @click.stop>
    <template v-if="current">
      <VBtn
        variant="tonal"
        :size="initial ? 'small' : 'default'"
        :color="current.favorite ? 'error' : 'secondary'"
        :aria-pressed="current.favorite"
        :loading="busy"
        :prepend-icon="current.favorite ? 'mdi-heart' : 'mdi-heart-outline'"
        @click="save({ favorite: !current.favorite })"
        >{{ current.favorite ? '已收藏' : '收藏' }}</VBtn
      >
      <VBtn
        variant="text"
        :size="initial ? 'small' : 'default'"
        :disabled="busy"
        prepend-icon="mdi-bookmark-edit-outline"
        @click="edit"
        >{{ current.status === 'none' ? '阅读标记' : readingStates[current.status]
        }}{{ current.rating ? ` · ${current.rating} 分` : '' }}</VBtn
      >
    </template>
    <VBtn v-else variant="tonal" :loading="!error" @click="load">{{ error || '收藏' }}</VBtn>
    <small v-if="error && current && !open" class="text-error" role="alert">{{ error }}</small>
    <VDialog v-model="open" :persistent="busy" max-width="520">
      <VCard title="阅读标记">
        <VCardText>
          <VSwitch v-model="draft.favorite" color="error" label="加入我的收藏" hide-details />
          <VSelect
            v-model="draft.status"
            :items="states"
            label="系列状态"
            hint="标记系列状态不会修改单卷的实际阅读进度"
            persistent-hint
          />
          <div class="d-flex justify-space-between mt-5">
            <strong>我的评分</strong><span>{{ draft.rating ? `${draft.rating} / 10` : '暂未评分' }}</span>
          </div>
          <VSlider
            v-model="draft.rating"
            aria-label="评分，0 表示未评分"
            :min="0"
            :max="10"
            :step="1"
            color="primary"
            show-ticks="always"
            hide-details
          />
          <VTextarea
            v-model="draft.note"
            class="mt-4"
            label="阅读笔记"
            placeholder="记下喜欢的章节、台词或读后感…"
            :maxlength="2000"
            counter
            rows="4"
          />
          <VAlert v-if="error" type="error" variant="tonal">{{ error }}</VAlert>
        </VCardText>
        <VCardActions
          ><VSpacer /><VBtn :disabled="busy" @click="open = false">取消</VBtn
          ><VBtn color="primary" variant="flat" :loading="busy" @click="saveDraft">保存</VBtn></VCardActions
        >
      </VCard>
    </VDialog>
  </div>
</template>
