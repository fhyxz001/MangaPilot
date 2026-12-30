<script setup lang="ts">
import { mangaApi, type LocalDeletePreview, type LocalDeleteSelection } from '@/api/manga'

/** 返回已完整删除的系列编号，详情页据此决定刷新还是返回书架。 */
const emit = defineEmits<{ changed: [removed: number[]] }>()
const visible = ref(false)
const busy = ref(false)
const error = ref('')
const files = ref(false)
const confirmed = ref(false)
const preview = ref<LocalDeletePreview>()
let selection: LocalDeleteSelection = {}

function message(err: unknown) {
  const data = (err as { response?: { data?: { detail?: string; message?: string } } }).response?.data
  return data?.detail || data?.message || '操作未确认，请刷新书架后核对。'
}

async function load(withFiles: boolean) {
  files.value = withFiles
  confirmed.value = false
  busy.value = true
  error.value = ''
  preview.value = undefined
  try {
    preview.value = await mangaApi.previewLocalDelete(selection, withFiles)
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

/** 固定本次选择，避免分页、路由或列表刷新改变确认范围。 */
function open(target: LocalDeleteSelection) {
  if (busy.value) return
  selection = target.series_ids ? { series_ids: [...target.series_ids] } : { item_ids: [...(target.item_ids || [])] }
  visible.value = true
  void load(false)
}
defineExpose({ open })

async function submit() {
  if (!preview.value || busy.value || (files.value && (!confirmed.value || !preview.value.count))) return
  busy.value = true
  try {
    const result = await mangaApi.confirmLocalDelete(selection, files.value, preview.value.token)
    visible.value = false
    if (result.pending.length) window.alert(`索引已删除，以下暂存文件未能清除：\n${result.pending.join('\n')}`)
    emit('changed', result.removed)
  } catch (err) {
    preview.value = undefined
    error.value = message(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <VDialog v-model="visible" :persistent="busy" max-width="620" scrollable>
    <VCard>
      <VCardTitle>删除本地漫画</VCardTitle>
      <VCardText>
        <p class="mb-2">仅处理本地书架，不会删除 115 网盘资源。云归档和隔离记录会保留。</p>
        <VCheckbox
          :model-value="files"
          :disabled="busy"
          hide-details
          color="error"
          label="同时永久删除本地漫画文件"
          @update:model-value="load(!!$event)"
        />
        <VProgressLinear v-if="busy" indeterminate />
        <VAlert v-else-if="error" type="error" variant="tonal">{{ error }}</VAlert>
        <template v-else-if="preview">
          <VAlert :type="files ? 'warning' : 'info'" variant="tonal" class="my-2">
            {{
              files
                ? '文件删除后无法撤销。图片卷只删除列出的图片，不清空文件夹。'
                : '仅移除书架记录，保留本地文件。再次扫描时可能重新收录。'
            }}
            删除最后一卷时会一并移除空系列及其编辑历史。
          </VAlert>
          <div class="text-break font-weight-medium my-2">{{ preview.titles.join('、') }}</div>
          <div>将移除 {{ preview.rows.length }} 条卷册记录，删除 {{ preview.count }} 个本地文件</div>
          <div class="text-caption text-break overflow-y-auto my-2" style="max-height: 28vh">
            <div v-for="row in preview.rows" :key="row.id">
              {{ row.path }}{{ row.missing ? '（缺失，仅移除记录）' : '' }}
            </div>
            <template v-if="files">
              <strong>永久删除清单</strong>
              <div v-for="path in preview.paths" :key="path">{{ path }}</div>
            </template>
          </div>
          <VCheckbox
            v-if="files && preview.count"
            v-model="confirmed"
            color="error"
            hide-details
            label="我已核对清单，确认永久删除以上文件"
          />
          <p v-else-if="files">没有可删除的本地文件，请取消勾选后仅移除记录。</p>
        </template>
      </VCardText>
      <VCardActions>
        <VSpacer />
        <VBtn :disabled="busy" @click="visible = false">取消</VBtn>
        <VBtn v-if="error" @click="load(files)">重新预览</VBtn>
        <VBtn
          v-else
          color="error"
          variant="flat"
          :disabled="busy || !preview || (files && !confirmed)"
          @click="submit"
          >{{ files ? '永久删除' : '从书架移除' }}</VBtn
        >
      </VCardActions>
    </VCard>
  </VDialog>
</template>
