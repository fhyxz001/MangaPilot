<script setup lang="ts">
import { useRoute } from 'vue-router'
import api from '@/api'
import { mangaApi } from '@/api/manga'

/** 仅向模型发送选中的文件名，目录及数据库 ID 不出站。 */
const props = defineProps<{ seriesIds?: number[] }>()
interface Entry {
  id: number
  file_name: string
  series_id: number | null
  title: string | null
}
interface Target {
  id: number
  title: string
}
interface Hint {
  item_id: number
  updated_at: number
  file_name: string
  title: string
  author: string | null
  translator: string | null
  year: number | null
  volume: number | null
  chapter: number | null
  matches: Target[]
  target: number | null
  ai: boolean
}
const route = useRoute()
const q = ref(String(route.query.q || ''))
const pending = ref(!q.value && !props.seriesIds?.length)
const page = ref(1)
const total = ref(0)
const provider = ref('')
const rows = ref<Entry[]>([])
const selected = ref<number[]>([])
const hints = ref<Hint[]>([])
const busy = ref(false)
const message = ref('')
const error = ref('')
const chosen = computed(() => rows.value.filter(row => selected.value.includes(row.id)))
async function action(run: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = message.value = ''
  try {
    await run()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作未完成，请重试'
  } finally {
    busy.value = false
  }
}
function load(n = 1) {
  return action(async () => {
    selected.value = []
    hints.value = []
    const data = await api.get<{ rows: Entry[]; total: number; provider: string }>('manga/health/candidates', {
      params: { q: q.value, pending: pending.value, page: n, series: props.seriesIds?.join(',') },
    })
    rows.value = data.rows
    page.value = n
    total.value = data.total
    provider.value = data.provider
  })
}
const confirmAi = ref(false)
const confirmAssignId = ref<number | null>(null)
function recognize(ai: boolean) {
  const names = chosen.value.map(row => row.file_name)
  if (!names.length) return
  if (ai) {
    if (!confirmAi.value) {
      confirmAi.value = true
      return
    }
    confirmAi.value = false
  }
  return action(async () => {
    hints.value = await api.post<Hint[]>(
      'manga/health/identify',
      { ids: chosen.value.map(r => r.id), engine: ai ? 'ai' : 'local', confirmed_names: ai ? names : [] },
      { timeout: 90000, feedback: 'silent' },
    )
  })
}
function findSeries(h: Hint) {
  return action(async () => {
    const result = await mangaApi.listSeries({ q: h.title, count: 30 })
    const map = new Map(h.matches.map(s => [s.id, s]))
    result.items.forEach(s => map.set(s.id, { id: s.id, title: s.title }))
    h.matches = Array.from(map.values())
    if (!result.total) message.value = '没有找到相近系列，可选择新建。'
  })
}
function save(h: Hint) {
  const target = h.matches.find(m => m.id === h.target)
  if (confirmAssignId.value !== h.item_id) {
    confirmAssignId.value = h.item_id
    return
  }
  confirmAssignId.value = null
  return action(async () => {
    const { series_id } = await api.post<{ series_id: number }>('manga/health/assign', {
      item_id: h.item_id,
      updated_at: h.updated_at,
      target: h.target,
      title: h.title.trim(),
      author: h.author || null,
      translator: h.translator || null,
      year: h.year || null,
      volume: h.volume === null || String(h.volume) === '' ? null : Number(h.volume),
      chapter: h.chapter === null || String(h.chapter) === '' ? null : Number(h.chapter),
    })
    const title = target?.title || h.title
    const item = rows.value.find(r => r.id === h.item_id)
    if (item) {
      item.title = title
      item.series_id = series_id
    }
    hints.value = hints.value.filter(row => row !== h)
    selected.value = selected.value.filter(i => i !== h.item_id)
    for (const next of hints.value)
      if (!target && next.title === h.title && !next.target) {
        next.matches.push({ id: series_id, title })
        next.target = series_id
      }
    message.value = `已归入《${title}》，未移动文件。`
  })
}
onMounted(() => load())
</script>
<template>
  <VCard class="pa-4" :loading="busy">
    <h2 class="text-h6 mb-2">文件名辅助识别</h2>
    <p class="text-body-2 text-medium-emphasis">
      本地规则不联网。{{
        provider
          ? `可选模型：${provider}`
          : '使用 AI 识别前，请先填写模型地址、模型名和密钥。'
      }}
      <VBtn variant="text" size="small" to="/setting?tab=ai" prepend-icon="mdi-creation">AI 配置</VBtn>
    </p>
    <div class="d-flex flex-wrap align-center gap-2 my-4">
      <VTextField v-model="q" label="文件名" clearable hide-details density="compact" @keyup.enter="load()" />
      <VCheckbox
        v-model="pending"
        :disabled="busy"
        label="仅待识别"
        hide-details
        density="compact"
        @update:model-value="load()"
      />
      <VBtn variant="tonal" :disabled="busy" @click="load()">查询</VBtn>
      <VBtn :disabled="busy || !chosen.length" variant="tonal" @click="recognize(false)">本地解析</VBtn>
      <VBtn
        :disabled="busy || !chosen.length || !provider"
        :color="confirmAi ? 'warning' : 'primary'"
        @click="recognize(true)"
        >{{ confirmAi ? `确认发送 ${chosen.length} 个文件名给 AI？` : `AI 识别 · ${chosen.length}` }}</VBtn
      >
      <VBtn v-if="confirmAi" variant="text" @click="confirmAi = false">取消</VBtn>
    </div>
    <VAlert v-if="error" type="error" variant="tonal" class="my-3">{{ error }}</VAlert>
    <p v-else-if="message" class="text-body-2 my-3">{{ message }}</p>
    <p v-if="!rows.length && !busy" class="text-body-2 text-medium-emphasis my-3">
      暂无符合条件的条目，可取消「仅待识别」后查询。
    </p>
    <VTable v-else density="compact">
      <thead>
        <tr>
          <th>
            <VCheckboxBtn
              :disabled="busy"
              :model-value="!!rows.length && selected.length === rows.length"
              aria-label="全选本页"
              @update:model-value="selected = $event ? rows.map(r => r.id) : []"
            />
          </th>
          <th>文件名</th>
          <th>当前系列</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.id">
          <td><VCheckboxBtn v-model="selected" :disabled="busy" :value="row.id" :aria-label="row.file_name" /></td>
          <td>{{ row.file_name }}</td>
          <td>{{ row.title || '未归属' }}</td>
        </tr>
      </tbody>
    </VTable>
    <VPagination
      v-if="total > 12"
      :disabled="busy"
      :model-value="page"
      :length="Math.ceil(total / 12)"
      :total-visible="5"
      @update:model-value="load"
    />
    <VCard v-for="h in hints" :key="h.item_id" class="pa-4 mt-4" variant="outlined">
      <span class="text-caption font-weight-bold mr-2">{{ h.ai ? 'AI 建议' : '本地规则' }}</span>{{ h.file_name }}
      <div class="inputs my-4">
        <VTextField v-model="h.title" label="建议系列名" density="compact" hide-details />
        <VTextField v-model="h.author" label="作者（新建时）" density="compact" hide-details />
        <VTextField v-model.number="h.year" label="年份（新建时）" type="number" density="compact" hide-details />
        <VTextField v-model.number="h.volume" label="卷号" type="number" min="0" density="compact" hide-details />
        <VTextField v-model.number="h.chapter" label="话号" type="number" min="0" density="compact" hide-details />
        <VTextField v-model="h.translator" label="汉化组" density="compact" hide-details />
      </div>
      <div class="d-flex flex-wrap gap-2 align-center">
        <VSelect
          v-model="h.target"
          label="目标系列"
          :items="[
            { title: '新建系列', value: null },
            ...h.matches.map(m => ({ title: `${m.title} · #${m.id}`, value: m.id })),
          ]"
          density="compact"
          hide-details
        />
        <VBtn variant="text" :disabled="busy || !h.title?.trim()" @click="findSeries(h)">按建议名查找</VBtn>
        <VBtn
          :color="confirmAssignId === h.item_id ? 'warning' : 'primary'"
          :disabled="busy || !h.title?.trim()"
          @click="save(h)"
          >{{ confirmAssignId === h.item_id ? '确认写入索引？' : '确认归属' }}</VBtn
        >
        <VBtn v-if="confirmAssignId === h.item_id" variant="text" @click="confirmAssignId = null">取消</VBtn>
      </div>
    </VCard>
  </VCard>
</template>
<style scoped>
.inputs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(165px, 100%), 1fr));
  gap: 12px;
}
</style>
