<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ehControl, ehRevision, ehStatus, enqueueEh, type EhQueue } from '@/api/doujinEh'

const props = defineProps<{ selectedIds?: number[] }>()
const emit = defineEmits<{ refresh: [] }>()
const open = ref(false)
const queue = ref<EhQueue>()
const links = ref<Record<number, string>>({})
const busy = ref(false)
const page = ref(1)
const error = ref('')
const notice = ref('')
const counts = computed(() => queue.value?.counts)
const pending = computed(() => (counts.value?.pending ?? 0) + (counts.value?.running ?? 0))
const unresolved = computed(() => (counts.value?.failed ?? 0) + (counts.value?.review ?? 0))
const processed = computed(() => unresolved.value + (counts.value?.done ?? 0))
const total = computed(() => pending.value + processed.value)
const percent = computed(() => (total.value ? Math.round((100 * processed.value) / total.value) : 0))
let timer: ReturnType<typeof setTimeout> | undefined
let generation = 0

/** 对话框关闭后仅在后台任务仍活跃时轮询。 */
async function refresh() {
  const request = ++generation
  clearTimeout(timer)
  try {
    const next = await ehStatus(page.value)
    if (request !== generation || !next?.counts) return
    error.value = ''
    const before = processed.value
    const previous = queue.value
    queue.value = next
    const max = Math.max(1, Math.ceil(unresolved.value / 20))
    if (page.value > max) page.value = max
    if (previous && before !== processed.value) emit('refresh')
    if (!next.paused && pending.value) timer = setTimeout(refresh, 4000)
  } catch {
    if (request === generation) error.value = '加载队列失败，请刷新重试。'
  }
}

async function run(action: 'pause' | 'resume' | 'retry' | 'enqueue', id?: number, url?: string) {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    if (action === 'enqueue') {
      const result = await enqueueEh(id ? [id] : (props.selectedIds ?? []), url?.trim())
      notice.value = result.queued ? `已加入 ${result.queued} 本。` : '作品已在队列中或不在书架。'
      if (id) delete links.value[id]
    } else {
      await ehControl(action)
      await refresh()
    }
  } catch {
    error.value = '操作失败，请检查链接或稍后重试。'
  } finally {
    busy.value = false
  }
}

watch([page, ehRevision], refresh)
watch(open, visible => {
  if (visible) void refresh()
})
onMounted(refresh)
onBeforeUnmount(() => {
  generation++
  clearTimeout(timer)
})
</script>

<template>
  <VBtn variant="tonal" prepend-icon="mdi-tag-search-outline" @click="open = true">
    刮削队列<span v-if="pending || unresolved" class="ms-1"> · {{ pending + unresolved }}</span>
  </VBtn>
  <VDialog v-model="open" max-width="680" scrollable>
    <VCard>
      <VCardTitle class="d-flex align-center justify-space-between"
        >同人志刮削队列
        <VBtn icon="mdi-close" aria-label="关闭队列" variant="text" @click="open = false" />
      </VCardTitle>
      <VCardText class="d-flex flex-column ga-4">
        <VAlert v-if="error" type="warning" variant="tonal">{{ error }}</VAlert>
        <div v-if="queue && counts" class="summary">
          <strong aria-live="polite"
            >{{ queue.paused ? '已暂停' : pending ? '匹配中' : '暂无待执行任务' }} · {{ processed }} /
            {{ total }}</strong
          >
          <VProgressLinear :model-value="percent" :height="5" class="my-3" aria-label="刮削进度" />
          <span
            >成功 {{ counts.done }}（{{ processed ? Math.round((100 * counts.done) / processed) : 0 }}%） · 待确认
            {{ counts.review }} · 失败 {{ counts.failed }}</span
          >
        </div>
        <div class="d-flex flex-wrap ga-2">
          <VBtn color="primary" :disabled="!selectedIds?.length || busy" @click="run('enqueue')"
            >刮削所选 {{ selectedIds?.length ?? 0 }} 本</VBtn
          >
          <VBtn v-if="queue && !queue.paused && pending" :disabled="busy" variant="tonal" @click="run('pause')"
            >暂停</VBtn
          >
          <VBtn v-if="queue?.paused || pending" :disabled="busy" variant="tonal" @click="run('resume')">继续</VBtn>
          <VBtn :disabled="!counts?.failed || busy" variant="tonal" @click="run('retry')">重试失败</VBtn>
          <VBtn variant="text" :disabled="busy" @click="refresh">刷新</VBtn>
        </div>
        <p v-if="notice" role="status">{{ notice }}</p>
        <small
          >仅向画廊发送首图摘要或检索词。暂停将在当前作品结束后生效，服务重启后可点「继续」。
          <RouterLink to="/setting?tab=doujin" @click="open = false">凭据与标签翻译</RouterLink>
        </small>
        <article v-for="item in queue?.items" :key="item.id" class="task">
          <strong>{{ item.name }}</strong>
          <p class="text-medium-emphasis">{{ item.reason }}</p>
          <div
            v-for="candidate in item.candidates"
            :key="candidate.source_url"
            class="d-flex ga-2 align-center justify-space-between"
          >
            <a :href="candidate.source_url" target="_blank" rel="noreferrer noopener"
              >{{ candidate.title }} · {{ candidate.page_count }} 页</a
            >
            <VBtn size="small" variant="tonal" :disabled="busy" @click="run('enqueue', item.id, candidate.source_url)"
              >采用</VBtn
            >
          </div>
          <div class="d-flex align-center ga-2">
            <VTextField v-model="links[item.id]" label="手动指定 HTTPS 画廊链接" density="compact" hide-details />
            <VBtn
              variant="text"
              :disabled="busy || !links[item.id]?.trim()"
              @click="run('enqueue', item.id, links[item.id])"
              >补刮</VBtn
            >
          </div>
        </article>
        <VPagination v-if="unresolved > 20" v-model="page" :length="Math.ceil(unresolved / 20)" :total-visible="4" />
      </VCardText>
    </VCard>
  </VDialog>
</template>

<style scoped>
.summary {
  font-variant-numeric: tabular-nums;
}
.task {
  display: grid;
  gap: 0.65rem;
  border-block-start: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  padding-block-start: 1rem;
  overflow-wrap: anywhere;
}
</style>
