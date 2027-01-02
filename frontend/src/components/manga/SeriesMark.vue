<script setup lang="ts">
import { getApiErrorMessage } from '@/api'
import { readingStates, social, type Preference } from '@/api/mangaSocial'
import { trackerApi, type TrackerLink } from '@/api/mangaTracker'

/** 个人阅读状态、评分与笔记；已开启同步时显示 Bangumi 与 AniList 的绑定和结果。 */
const props = defineProps<{ seriesId: number }>()
const open = ref(false)
const mark = ref<Preference>()
const draft = ref<Preference>()
const links = ref<TrackerLink[]>([])
const remoteIds = reactive<Record<string, string>>({})
const loading = ref(false)
const saving = ref(false)
const syncing = ref(false)
const error = ref('')
const notice = ref('')
let sequence = 0

const states = Object.entries(readingStates).map(([value, title]) => ({ value, title }))
const ratings = [{ value: 0, title: '未评分' }, ...Array.from({ length: 10 }, (_, i) => ({ value: 10 - i, title: `${10 - i} 分` }))]
const summary = computed(() => {
  const value = mark.value
  if (!value) return '我的标记'
  const parts = [value.status === 'none' ? '' : readingStates[value.status], value.rating ? `${value.rating} 分` : '']
  return parts.filter(Boolean).join(' · ') || '我的标记'
})
const syncable = computed(() => links.value.some(link => link.enabled))

function applyLinks(rows: TrackerLink[]) {
  links.value = rows
  for (const row of rows) remoteIds[row.source] = row.remote_id
}
async function load() {
  const current = ++sequence
  const id = props.seriesId
  mark.value = undefined
  links.value = []
  if (!id) return
  try {
    const value = await social.get(id)
    if (current === sequence) mark.value = value
  } catch {
    // 标记读取失败不影响详情页，打开弹窗时会再次尝试。
  }
}
async function show() {
  open.value = true
  loading.value = true
  error.value = notice.value = ''
  const current = ++sequence
  const id = props.seriesId
  try {
    const [value, rows] = await Promise.all([social.get(id), trackerApi.series(id)])
    if (current !== sequence) return
    mark.value = value
    draft.value = { ...value }
    applyLinks(rows)
  } catch (cause) {
    if (current === sequence) error.value = getApiErrorMessage(cause) || '读取个人标记失败，请重试'
  } finally {
    if (current === sequence) loading.value = false
  }
}
/** 只提交改动的字段，避免覆盖其他设备刚保存的内容。 */
async function save() {
  const before = mark.value
  const next = draft.value
  if (!before || !next || saving.value) return
  saving.value = true
  error.value = ''
  try {
    for (const link of links.value) {
      const wanted = (remoteIds[link.source] ?? '').trim()
      if (wanted !== link.remote_id) applyLinks(await trackerApi.bind(props.seriesId, link.source, wanted))
    }
    const changes: Partial<Preference> = {}
    for (const key of Object.keys(next) as (keyof Preference)[]) {
      if (next[key] !== before[key]) Object.assign(changes, { [key]: next[key] })
    }
    if (Object.keys(changes).length) {
      mark.value = await social.save(props.seriesId, changes)
      window.dispatchEvent(new Event('manga-social-change'))
    }
    open.value = false
  } catch (cause) {
    error.value = getApiErrorMessage(cause) || '保存失败，请重试'
  } finally {
    saving.value = false
  }
}
async function syncNow() {
  if (syncing.value) return
  syncing.value = true
  error.value = notice.value = ''
  try {
    const result = await trackerApi.sync(props.seriesId)
    applyLinks(result.items)
    notice.value = result.message
  } catch (cause) {
    error.value = getApiErrorMessage(cause) || '同步失败，请重试'
  } finally {
    syncing.value = false
  }
}
function syncStatus(link: TrackerLink) {
  if (link.error) return link.error
  if (link.synced) return `${link.message || '已同步'} · ${new Date(link.synced * 1000).toLocaleString()}`
  return link.enabled ? '尚未同步' : '未开启同步'
}
watch(() => props.seriesId, load, { immediate: true })
</script>

<template>
  <VBtn variant="tonal" prepend-icon="mdi-bookmark-outline" @click="show">{{ summary }}</VBtn>
  <VDialog v-model="open" max-width="520" scrollable>
    <VCard :loading="loading">
      <VCardTitle>我的标记</VCardTitle>
      <VCardText>
        <VAlert v-if="error" type="error" variant="tonal" class="mb-3">{{ error }}</VAlert>
        <template v-if="draft">
          <div class="mark-grid">
            <VSelect v-model="draft.status" :items="states" label="阅读状态" density="compact" hide-details />
            <VSelect v-model="draft.rating" :items="ratings" label="我的评分" density="compact" hide-details />
          </div>
          <VSwitch v-model="draft.favorite" label="收藏" color="primary" density="compact" hide-details />
          <VTextarea v-model="draft.note" label="笔记" rows="2" maxlength="2000" density="compact" hide-details />
          <div class="mark-sync">
            <div class="d-flex align-center">
              <strong>进度同步</strong>
              <VSpacer />
              <VBtn v-if="syncable" size="small" variant="tonal" :loading="syncing" @click="syncNow">立即同步</VBtn>
              <VBtn v-else size="small" variant="text" to="/setting?tab=library">前往开启</VBtn>
            </div>
            <div v-for="link in links" :key="link.source" class="mark-link">
              <VTextField
                v-model="remoteIds[link.source]"
                :label="`${link.label} 条目编号`"
                placeholder="留空自动匹配"
                inputmode="numeric"
                maxlength="12"
                density="compact"
                hide-details
              />
              <small :class="{ 'text-error': link.error }">
                {{ syncStatus(link) }}
                <a v-if="link.url" :href="link.url" target="_blank" rel="noopener noreferrer">查看条目</a>
              </small>
            </div>
            <p v-if="notice" class="mb-0" role="status">{{ notice }}</p>
          </div>
        </template>
      </VCardText>
      <VCardActions>
        <VSpacer />
        <VBtn variant="text" @click="open = false">取消</VBtn>
        <VBtn color="primary" variant="flat" :loading="saving" :disabled="!draft || loading" @click="save">保存</VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>

<style scoped>
.mark-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  padding-block-start: 6px;
}
.mark-sync {
  display: grid;
  gap: 12px;
  margin-block-start: 18px;
  padding-block-start: 14px;
  border-block-start: 1px solid var(--mp-ink-soft);
}
.mark-link {
  display: grid;
  gap: 4px;
}
.mark-link small {
  color: var(--mp-muted-fg);
  overflow-wrap: anywhere;
}
</style>
