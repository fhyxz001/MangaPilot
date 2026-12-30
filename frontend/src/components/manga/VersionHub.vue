<script setup lang="ts">
import VersionPanel from './VersionPanel.vue'

/** 无系列 ID 时管理全库；管理页可直接内嵌该面板。 */
const props = defineProps<{ seriesId?: number; embedded?: boolean; hideTrigger?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const open = ref(false)
defineExpose({
  show: () => {
    open.value = true
  },
})
const router = useRouter()
function read(id: number) {
  open.value = false
  void router.push({ path: '/manga/reader', query: { id } })
}
</script>

<template>
  <VersionPanel v-if="props.embedded" :series-id="props.seriesId" @changed="emit('changed')" @read="read" />
  <template v-else>
    <VBtn v-if="!hideTrigger" prepend-icon="mdi-bookshelf" variant="tonal" @click="open = true">{{
      seriesId ? '切换版本' : '版本与分类'
    }}</VBtn>
    <VDialog v-model="open" max-width="1040" scrollable>
      <VCard>
        <VCardTitle class="d-flex align-center"
          >版本与分类<VSpacer /><VBtn icon="mdi-close" aria-label="关闭" variant="text" @click="open = false"
        /></VCardTitle>
        <VCardText
          ><VersionPanel v-if="open" :series-id="props.seriesId" @changed="emit('changed')" @read="read"
        /></VCardText>
      </VCard>
    </VDialog>
  </template>
</template>
