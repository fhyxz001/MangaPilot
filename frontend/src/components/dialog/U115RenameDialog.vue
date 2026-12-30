<script setup lang="ts">
import { mangaU115Api, type U115RenameRow } from '@/api/mangaU115'

/** 仅处理当前目录，改名请求结束后通知云书架绕过缓存刷新。 */
const props = defineProps<{ cid: string; disabled: boolean }>()
const emit = defineEmits<{ refresh: [] }>()
const open = ref(false)
const busy = ref(false)
const error = ref('')
const token = ref('')
const rows = ref<U115RenameRow[]>([])
const selected = ref<string[]>([])
const available = computed(() => rows.value.filter(row => !row.reason).map(row => row.id))

async function request(apply: boolean) {
  if (busy.value) return
  busy.value = true
  open.value = true
  error.value = ''
  const preview = token.value
  token.value = ''
  rows.value = []
  try {
    const result = apply
      ? await mangaU115Api.rename(props.cid, preview, selected.value)
      : await mangaU115Api.rename(props.cid)
    token.value = result.token
    rows.value = result.rows
    selected.value = available.value
  } catch (err) {
    const data = (err as { response?: { data?: { message?: string; detail?: string } } }).response?.data
    error.value = data?.message || data?.detail || (apply ? '未能确认改名结果，请刷新核对' : '读取目录失败，请重试')
  } finally {
    busy.value = false
    if (apply) emit('refresh')
  }
}
</script>

<template>
  <VBtn variant="tonal" color="primary" prepend-icon="mdi-rename-box" :disabled="disabled" @click="request(false)">
    一键重命名
  </VBtn>
  <VDialog v-model="open" max-width="720" scrollable :persistent="busy">
    <VCard>
      <VCardTitle>115 网盘 · 一键重命名</VCardTitle>
      <VCardText>
        <p class="text-body-2 mb-3">只修改当前目录下的文件夹和漫画文件名，保留扩展名，不改图片页或子目录内容。</p>
        <VProgressLinear v-if="busy" indeterminate color="primary" />
        <VAlert v-else-if="error" type="error" variant="tonal">{{ error }}</VAlert>
        <template v-else>
          <div v-if="!rows.length">未发现需要规范的名称。</div>
          <VCheckbox
            v-else-if="token"
            hide-details
            :label="`全选可改名项（${selected.length}/${available.length}）`"
            :disabled="!available.length"
            :model-value="!!available.length && selected.length === available.length"
            :indeterminate="!!selected.length && selected.length < available.length"
            @update:model-value="selected = $event ? available : []"
          />
          <div v-else>改名成功 {{ available.length }} 项，未确认或跳过 {{ rows.length - available.length }} 项</div>
          <div v-for="row in rows" :key="row.id" class="d-flex align-center gap-2 py-2 border-t">
            <VCheckboxBtn
              v-if="token"
              v-model="selected"
              :value="row.id"
              :disabled="!!row.reason"
              :aria-label="row.before"
              class="flex-grow-0"
            />
            <VIcon :icon="row.type === 'dir' ? 'mdi-folder-outline' : 'mdi-book-outline'" />
            <div class="text-body-2 text-break">
              <div class="text-medium-emphasis">{{ row.before }}</div>
              <div>→ {{ row.after }}</div>
              <div v-if="row.reason" class="text-warning">{{ row.reason }}</div>
            </div>
          </div>
        </template>
      </VCardText>
      <VCardActions>
        <VSpacer />
        <VBtn :disabled="busy" @click="open = false">{{ token ? '取消' : '关闭' }}</VBtn>
        <VBtn
          v-if="token && available.length"
          color="primary"
          variant="flat"
          :disabled="!selected.length"
          @click="request(true)"
        >
          确认改名（{{ selected.length }}）
        </VBtn>
        <VBtn v-if="error" color="primary" @click="request(false)">重新预览</VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>
