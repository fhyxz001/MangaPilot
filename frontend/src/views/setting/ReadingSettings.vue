<script setup lang="ts">
import { defaults, prefKey, readPreferences } from '@/components/manga/readerPreferences'

/** 本浏览器的默认阅读样式；不改动单独保存的系列和云目录。 */
const props = defineProps<{ active: boolean }>()
const form = reactive({ ...defaults })
const failed = ref(false)
const dirty = ref(false)
const saved = ref(false)
watch(
  form,
  () => {
    dirty.value = true
    saved.value = false
  },
  { flush: 'sync' },
)
function reload() {
  if (!props.active || dirty.value) return
  Object.assign(form, readPreferences(prefKey) ?? defaults)
  dirty.value = false
  saved.value = false
}
onMounted(reload)
onActivated(reload)
watch(() => props.active, reload)
function save() {
  try {
    localStorage.setItem(prefKey, JSON.stringify({ ...form, zoom: undefined }))
    failed.value = false
    dirty.value = false
    saved.value = true
  } catch {
    failed.value = true
  }
}
</script>

<template>
  <VCard>
    <VCardTitle>阅读偏好</VCardTitle>
    <VCardText>
      <p class="mb-5">仅在当前浏览器生效。已单独设置的漫画或云目录继续使用各自的偏好。</p>
      <VRow dense>
        <VCol cols="12" sm="4">
          <VSelect
            v-model="form.mode"
            label="阅读布局"
            :items="[
              { title: '单页', value: 'single' },
              { title: '双页 · 横图独显', value: 'double' },
              { title: '连续滚动 / 条漫', value: 'scroll' },
            ]"
          />
        </VCol>
        <VCol cols="12" sm="4">
          <VSelect
            v-model="form.fit"
            :disabled="form.mode === 'scroll'"
            label="图片适应"
            :items="[
              { title: '适应屏幕', value: 'screen' },
              { title: '适应宽度', value: 'width' },
              { title: '原始尺寸', value: 'original' },
            ]"
          />
        </VCol>
        <VCol cols="12" sm="4">
          <VSelect
            v-model="form.tone"
            label="阅读背景"
            :items="[
              { title: '墨黑', value: 'night' },
              { title: '灰色', value: 'gray' },
              { title: '纸白', value: 'paper' },
            ]"
          />
        </VCol>
      </VRow>
      <VSwitch v-model="form.rtl" :disabled="form.mode === 'scroll'" label="从右向左阅读" hide-details />
      <VSwitch v-model="form.cover" :disabled="form.mode !== 'double'" label="双页时封面单独成页" hide-details />
      <VSwitch v-model="form.crop" :disabled="form.mode === 'scroll'" label="自动裁去白边" />
      <VAlert v-if="failed" type="error">无法保存偏好，请允许本地存储后重试。</VAlert>
      <div class="d-flex flex-wrap align-center gap-3">
        <VBtn variant="flat" :disabled="!dirty" @click="save">保存阅读偏好</VBtn>
        <VBtn variant="outlined" @click="Object.assign(form, defaults)">恢复默认值</VBtn>
        <span v-if="saved" role="status">已保存，下次打开漫画时生效。</span>
      </div>
    </VCardText>
  </VCard>
</template>
