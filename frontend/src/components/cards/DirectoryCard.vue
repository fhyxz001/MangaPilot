<script setup lang="ts">
import type { StorageConf, TransferDirectoryConf } from '@/api/types'
import { useI18n } from 'vue-i18n'

// MangaPilot 下载目录卡：仅名称/存储/下载路径（媒体类型、分类、整理方式已删）。
const props = withDefaults(
  defineProps<{ directory: TransferDirectoryConf; storages?: StorageConf[]; width?: string; height?: string }>(),
  { storages: () => [], width: undefined, height: undefined },
)
const emit = defineEmits<{
  close: []
  'update:directory': [patch: Partial<TransferDirectoryConf>]
  'update:modelValue': [value: { download?: string; library?: string }]
}>()
const { t } = useI18n()
const storageOptions = computed(() =>
  props.storages.map(storage => ({ title: storage.name, value: storage.id || storage.type })),
)
function updateDirectory(patch: Partial<TransferDirectoryConf>) {
  emit('update:directory', patch)
  if ('download_path' in patch) emit('update:modelValue', { download: patch.download_path })
}
</script>
<template>
  <VCard variant="flat" class="app-card-shell mp-setting-card" :width="props.width" :height="props.height">
    <VCardText>
      <VForm>
        <VRow dense>
          <VCol cols="12">
            <VTextField
              :model-value="props.directory.name"
              variant="underlined"
              :label="t('directory.alias')"
              @update:model-value="updateDirectory({ name: $event })"
            />
          </VCol>
          <VCol cols="4">
            <VAutocomplete
              :model-value="props.directory.storage"
              variant="underlined"
              :items="storageOptions"
              :label="t('directory.resourceStorage')"
              @update:model-value="updateDirectory({ storage: $event })"
            />
          </VCol>
          <VCol cols="8">
            <VPathField
              :model-value="props.directory.download_path"
              :storage="props.directory.storage"
              variant="underlined"
              :label="t('directory.resourceDirectory')"
              @update:model-value="updateDirectory({ download_path: $event })"
            />
          </VCol>
        </VRow>
      </VForm>
      <div class="d-flex justify-end">
        <IconBtn class="cursor-move" :aria-label="t('settingCard.dragSort')" @click.stop>
          <VIcon class="cursor-move" icon="mdi-drag" />
        </IconBtn>
        <VDialogCloseBtn @click="emit('close')" />
      </div>
    </VCardText>
  </VCard>
</template>
