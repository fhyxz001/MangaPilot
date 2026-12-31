<script setup lang="ts">
import VersionPanel from './VersionPanel.vue'

/** 仅在漫画详情中打开当前系列的版本弹窗。 */
defineProps<{ seriesId: number }>()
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
  <VDialog v-model="open" max-width="1040" scrollable>
    <VCard>
      <VCardTitle class="d-flex align-center"
        >切换版本<VSpacer /><VBtn icon="mdi-close" aria-label="关闭" variant="text" @click="open = false"
      /></VCardTitle>
      <VCardText><VersionPanel v-if="open" :series-id="seriesId" @changed="emit('changed')" @read="read" /></VCardText>
    </VCard>
  </VDialog>
</template>
