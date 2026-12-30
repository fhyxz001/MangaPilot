<script setup lang="ts">
import { availabilityLabels, mangaApi, type MangaItem } from '@/api/manga'
import SeriesBinding from './SeriesBinding.vue'

const emit = defineEmits<{ changed: [] }>()
const page = ref(1)
const total = ref(0)
const items = ref<MangaItem[]>([])
const selected = ref<number[]>([])
const view = ref('review')
const loading = ref(false)
let request = 0

async function load() {
  const current = ++request
  loading.value = true
  selected.value = []
  try {
    const data = await mangaApi.review(page.value, view.value)
    if (current !== request) return
    total.value = data.total
    items.value = data.items
    if (page.value > 1 && !data.items.length) page.value--
  } finally {
    if (current === request) loading.value = false
  }
}
async function changed(itemId?: number) {
  if (itemId) await mangaApi.restore(itemId)
  await load()
  emit('changed')
}
watch(view, () => {
  page.value = 1
})
watch([view, page], load, { immediate: true })
defineExpose({ load })
</script>

<template>
  <VCard :loading="loading">
    <div class="pa-3 d-flex flex-wrap align-center gap-2">
      <VBtnToggle v-model="view" mandatory color="primary" density="compact" variant="tonal">
        <VBtn value="review">待核实</VBtn>
        <VBtn value="recycle">回收站</VBtn>
      </VBtnToggle>
      <span class="text-caption text-medium-emphasis">共 {{ total }} 项</span>
      <VSpacer />
      <SeriesBinding v-if="view === 'review'" :item-ids="selected" @saved="changed()" />
    </div>
    <VDivider />
    <div v-for="item in items" :key="item.id" class="review-row d-flex align-center flex-wrap gap-3 px-4 py-3">
      <VCheckboxBtn
        v-if="view === 'review'"
        v-model="selected"
        :aria-label="item.file_name"
        :value="item.id"
        class="flex-grow-0"
      />
      <div style="flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere">
        <strong class="text-subtitle-2">{{ item.file_name }}</strong>
        <div class="text-caption text-medium-emphasis">{{ item.file_path }}</div>
        <div class="text-caption text-warning">{{ item.corrupt_reason || item.review_reason }}</div>
      </div>
      <VChip size="small">{{ availabilityLabels[item.availability] }}</VChip>
      <VBtn v-if="view === 'recycle'" size="small" color="primary" variant="text" @click="changed(item.id)"
        >还原索引</VBtn
      >
      <VBtn v-else-if="item.series_id" size="small" variant="text" :to="`/manga/detail?id=${item.series_id}`"
        >查看系列</VBtn
      >
    </div>
    <div v-if="!items.length && !loading" class="pa-8 text-center text-medium-emphasis">
      {{ view === 'review' ? '当前没有待核实的文件' : '回收站为空' }}
    </div>
    <VPagination v-if="total > 30" v-model="page" :length="Math.ceil(total / 30)" />
  </VCard>
</template>

<style scoped>
.review-row + .review-row {
  border-top: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
}
</style>
