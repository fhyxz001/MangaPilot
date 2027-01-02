<script setup lang="ts">
import { doujinApi, type ShelfGroups } from '@/api/doujin'
import { useEhTags } from '@/api/doujinEh'
import { exactTag } from './doujin'

const props = defineProps<{ groups: ShelfGroups; ids: number[]; query: string }>()
const emit = defineEmits<{ groups: [groups: ShelfGroups]; search: [query: string]; refresh: []; clear: [] }>()
const { formatTag } = useEhTags()
const open = ref(false)
const name = ref('')
const mode = ref('collection')
const busy = ref(false)
const error = ref('')
const confirmId = ref<number>()
const ns = ref('other')
const value = ref('')
const targetNs = ref('')
const targetValue = ref('')
const remove = ref(false)
const preview = ref<{ count: number; ids: number[] }>()
const rule = computed(() => ({
  namespace: ns.value,
  value: value.value,
  target: remove.value ? undefined : { namespace: targetNs.value, value: targetValue.value },
}))
const valid = computed(
  () =>
    ns.value &&
    value.value &&
    (remove.value ||
      (targetNs.value && targetValue.value && (targetNs.value !== ns.value || targetValue.value !== value.value))),
)
watch(rule, () => {
  preview.value = undefined
})
watch([open, mode], () => {
  error.value = ''
  name.value = ''
  confirmId.value = undefined
  preview.value = undefined
})

async function modify(request: () => Promise<ShelfGroups>, clear = false) {
  busy.value = true
  error.value = ''
  try {
    emit('groups', await request())
    if (clear) emit('clear')
    confirmId.value = undefined
    name.value = ''
  } catch {
    error.value = '无法保存，请检查名称和选择范围后重试。'
  } finally {
    busy.value = false
  }
}
function save() {
  if (mode.value === 'collection') void modify(() => doujinApi.saveGroup({ name: name.value, ids: props.ids }), true)
  else void modify(() => doujinApi.saveGroup({ name: name.value, q: props.query }))
}
function members(c: ShelfGroups['collections'][number], adding: boolean) {
  const ids = adding ? [...new Set([...c.ids, ...props.ids])] : c.ids.filter(id => !props.ids.includes(id))
  void modify(() => doujinApi.saveGroup({ id: c.id, name: c.name, ids }), true)
}
async function clean(apply: boolean) {
  if (!valid.value || (apply && !preview.value?.count)) return
  busy.value = true
  error.value = ''
  const snapshot = rule.value
  try {
    const result = await doujinApi.rules({ ...snapshot, apply })
    if (apply) {
      emit('refresh')
      open.value = false
    } else if (snapshot === rule.value) preview.value = result
  } catch {
    error.value = '规则执行失败，请检查标签。'
  } finally {
    busy.value = false
  }
}
function search(q: string) {
  open.value = false
  emit('search', q)
}
</script>

<template>
  <VBtn variant="tonal" prepend-icon="mdi-folder-multiple-outline" @click="open = true"
    >整理书架{{ ids.length ? ` · ${ids.length}` : '' }}</VBtn
  >
  <VDialog v-model="open" max-width="640" :persistent="busy">
    <VCard class="pa-5 organizer">
      <div class="line">
        <h2 class="text-h6">整理书架</h2>
        <VSpacer /><VBtn icon="mdi-close" aria-label="关闭" variant="text" :disabled="busy" @click="open = false" />
      </div>
      <VTabs v-model="mode" color="primary" show-arrows>
        <VTab value="collection">虚拟合集</VTab><VTab value="filter">智能筛选</VTab><VTab value="rule">标签清洗</VTab>
      </VTabs>
      <VAlert v-if="error" type="warning" variant="tonal">{{ error }}</VAlert>
      <template v-if="mode === 'rule'">
        <p>精确匹配原文标签。可移除无用标签，或更改名称、迁移命名空间。</p>
        <div class="line">
          <VTextField v-model.trim="ns" label="原命名空间" hide-details density="compact" /><VTextField
            v-model.trim="value"
            label="原标签"
            hide-details
            density="compact"
          />
        </div>
        <VCheckbox v-model="remove" label="移除该标签（黑名单）" hide-details />
        <div v-if="!remove" class="line">
          <VTextField v-model.trim="targetNs" label="新命名空间" hide-details density="compact" /><VTextField
            v-model.trim="targetValue"
            label="新标签"
            hide-details
            density="compact"
          />
        </div>
        <p v-if="preview" role="status">
          影响 {{ preview.count }} 本<span v-if="preview.ids.length">
            · 作品编号 {{ preview.ids.slice(0, 20).join('、') }}{{ preview.count > 20 ? '…' : '' }}</span
          >
        </p>
        <div class="line">
          <VBtn :disabled="!valid || busy" variant="tonal" @click="clean(false)">预览范围</VBtn>
          <VBtn :disabled="!preview?.count || busy" color="primary" @click="clean(true)">确认应用</VBtn>
        </div>
      </template>
      <template v-else>
        <p v-if="mode === 'collection'">
          已选 {{ ids.length }} 本。在平铺视图勾选作品，可跨页选择。合集不会移动文件或合并阅读记录。
        </p>
        <p v-else>{{ query ? `保存条件：${query}` : '请先在书架搜索或筛选，再保存为动态入口。' }}</p>
        <div class="line">
          <VTextField v-model.trim="name" label="名称" density="compact" hide-details />
          <VBtn
            color="primary"
            :disabled="busy || !name || !(mode === 'collection' ? ids.length : query)"
            @click="save"
            >{{ mode === 'collection' ? '创建合集' : '保存筛选' }}</VBtn
          >
        </div>
        <section v-for="entry in mode === 'collection' ? groups.collections : groups.filters" :key="entry.id">
          <div class="line">
            <button class="entry" type="button" @click="search('q' in entry ? entry.q : `collection:${entry.id}`)">
              {{ entry.name }} · {{ 'q' in entry ? entry.q : `${entry.ids.length} 本` }}
            </button>
            <VSpacer />
            <VBtn v-if="entry.id !== confirmId" size="small" variant="text" @click="confirmId = entry.id"
              >删除入口</VBtn
            >
            <template v-else
              ><VBtn color="error" size="small" :disabled="busy" @click="modify(() => doujinApi.deleteGroup(entry.id))"
                >确认删除</VBtn
              ><VBtn size="small" variant="text" @click="confirmId = undefined">取消</VBtn></template
            >
          </div>
          <template v-if="'ids' in entry">
            <div v-if="ids.length" class="line">
              <VBtn
                variant="tonal"
                size="small"
                :disabled="busy || ids.every(id => entry.ids.includes(id))"
                @click="members(entry, true)"
                >加入选中项</VBtn
              >
              <VBtn
                variant="text"
                size="small"
                :disabled="busy || !ids.some(id => entry.ids.includes(id)) || entry.ids.every(id => ids.includes(id))"
                @click="members(entry, false)"
                >移出选中项</VBtn
              >
            </div>
            <div class="line">
              <VChip
                v-for="t in entry.tags"
                :key="exactTag(t.namespace, t.value)"
                size="small"
                @click="search(exactTag(t.namespace, t.value))"
                >{{ t.namespace }}:{{ formatTag(t.namespace, t.value) }}</VChip
              >
            </div>
          </template>
        </section>
      </template>
    </VCard>
  </VDialog>
</template>

<style scoped>
.organizer {
  overflow-wrap: anywhere;
}
.line {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  margin-block: 8px;
}
.line :deep(.v-input) {
  flex: 1 1 165px;
}
p,
section {
  padding-block: 12px;
  font-size: var(--mp-text-body);
}
section {
  border-block-start: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
}
.entry {
  text-align: start;
  color: rgb(var(--v-theme-primary));
  max-inline-size: 100%;
  min-block-size: 40px;
}
</style>
