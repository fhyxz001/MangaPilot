<script setup lang="ts">
import { getApiErrorMessage } from '@/api'
import { novelApi, type NovelBook, type NovelEdit } from '@/api/novel'

/** 只修改书架信息，不改动原文件。 */
const props = defineProps<{ book?: NovelBook }>()
const emit = defineEmits<{ close: []; saved: [series: string] }>()
const draft = ref<NovelEdit>({ title: '', author: '', series: '', volume: null })
const volume = ref('')
const saving = ref(false)
const error = ref('')
const open = computed({
  get: () => !!props.book,
  set: value => {
    if (!value) emit('close')
  },
})
const invalid = computed(() => {
  const text = volume.value.trim()
  return !draft.value.title.trim() || !draft.value.series.trim() || (!!text && !/^\d{1,4}(\.\d{1,2})?$/.test(text))
})

watch(
  () => props.book,
  book => {
    if (!book) return
    const { title, author, series } = book
    draft.value = { title, author, series, volume: book.volume }
    volume.value = book.volume === null ? '' : String(book.volume)
    error.value = ''
  },
  { immediate: true },
)

async function save() {
  if (!props.book || invalid.value || saving.value) return
  saving.value = true
  error.value = ''
  try {
    const text = volume.value.trim()
    const { title, author, series } = draft.value
    const result = await novelApi.edit(props.book.id, { title, author, series, volume: text ? Number(text) : null })
    emit('saved', result.series)
  } catch (cause) {
    error.value = getApiErrorMessage(cause) || '保存失败，请重试'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <VDialog v-model="open" max-width="520">
    <VCard>
      <VCardTitle>修改书籍信息</VCardTitle>
      <VCardText class="fields">
        <VAlert v-if="error" type="error" variant="tonal">{{ error }}</VAlert>
        <VTextField v-model="draft.title" label="书名" maxlength="300" density="compact" hide-details />
        <VTextField v-model="draft.author" label="作者" maxlength="200" density="compact" hide-details />
        <VTextField v-model="draft.series" label="系列" maxlength="300" density="compact" hide-details />
        <VTextField
          v-model="volume"
          label="卷号（可选，支持 10.5）"
          inputmode="decimal"
          maxlength="7"
          density="compact"
          hide-details
        />
        <p class="mb-0">系列名相同的书会归在一起。保存后重新扫描不会覆盖，原文件不受影响。</p>
      </VCardText>
      <VCardActions>
        <VSpacer />
        <VBtn variant="text" @click="open = false">取消</VBtn>
        <VBtn color="primary" variant="flat" :disabled="invalid" :loading="saving" @click="save">保存</VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>

<style scoped>
.fields {
  display: grid;
  gap: 14px;
}
.fields p {
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
}
</style>
