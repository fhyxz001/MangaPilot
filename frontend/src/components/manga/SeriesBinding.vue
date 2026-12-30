<script setup lang="ts">
import { mangaApi, type MangaSeries } from '@/api/manga'

/** 整个来源系列合并，或把选中条目拆分到新系列、归到已有系列。 */
const props = defineProps<{ itemIds?: number[]; sourceId?: number; hideTrigger?: boolean }>()
const emit = defineEmits<{ saved: [id: number] }>()
const open = ref(false)
defineExpose({
  show: () => {
    open.value = true
  },
})
const target = ref<number>()
const title = ref('')
const create = ref(false)
const search = ref('')
const options = ref<MangaSeries[]>([])
const saving = ref(false)
let sequence = 0

watch([search, open], ([query, visible], _, cleanup) => {
  const request = ++sequence
  if (!visible) return
  const timer = setTimeout(async () => {
    const result = await mangaApi.listSeries({ q: query || '', count: 40 })
    if (request === sequence) options.value = result.items.filter(item => item.id !== props.sourceId)
  }, 250)
  cleanup(() => clearTimeout(timer))
})

async function save() {
  saving.value = true
  try {
    const result = await mangaApi.organize({
      ...(props.sourceId ? { source_id: props.sourceId } : { item_ids: props.itemIds }),
      ...(create.value ? { title: title.value.trim() } : { target_id: target.value }),
    })
    open.value = false
    emit('saved', result.series_id)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <VBtn
    v-if="!hideTrigger"
    variant="tonal"
    color="primary"
    :disabled="!sourceId && !itemIds?.length"
    @click="open = true"
  >
    {{ sourceId ? '合并系列' : `调整归属 / 拆分（${itemIds?.length || 0}）` }}
  </VBtn>
  <VDialog v-model="open" max-width="500">
    <VCard>
      <VCardTitle>{{ sourceId ? '将整个系列合并到…' : `调整 ${itemIds?.length} 个条目的归属` }}</VCardTitle>
      <VCardText>
        <VAlert v-if="sourceId" type="warning" variant="tonal" class="mb-4">
          将保留目标系列的元数据，移除来源系列。此操作不能自动撤销，磁盘文件不会移动。
        </VAlert>
        <VSwitch v-else v-model="create" label="拆分为新系列" color="primary" />
        <VTextField v-if="create" v-model="title" label="新系列标题" maxlength="512" />
        <VAutocomplete
          v-else
          v-model="target"
          v-model:search="search"
          no-filter
          label="搜索目标系列"
          :items="options"
          :item-title="(item: MangaSeries) => `${item.title} · ${item.authors.join(' / ') || '未知作者'} #${item.id}`"
          item-value="id"
          no-data-text="未找到符合条件的系列"
        />
        <div class="text-caption text-medium-emphasis">手动指定的归属会在重新扫描时保留。</div>
      </VCardText>
      <VCardActions>
        <VSpacer />
        <VBtn @click="open = false">取消</VBtn>
        <VBtn :disabled="create ? !title.trim() : !target" color="primary" :loading="saving" @click="save">
          {{ sourceId ? '确认合并' : '保存归属' }}
        </VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>
