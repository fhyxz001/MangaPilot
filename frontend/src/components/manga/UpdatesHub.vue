<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import api from '@/api'

/** 日历以北京时间分日，时间戳单位为秒。 */
interface UpdateEvent {
  at: number
  title: string
  body: string
  kind: 'ingest' | 'plan' | 'update' | 'published' | 'filled'
}
interface Inbox {
  items: (UpdateEvent & { id: number; seen: number })[]
  total: number
  unread: number
  channels: boolean
}

const labels = { ingest: '入库', plan: '计划', update: '资源', published: '出版', filled: '补齐' }
const clock = (seconds: number) => new Date(seconds * 1000 + 8 * 3600000).toISOString()
const today = () => clock(Date.now() / 1000).slice(0, 10)
const month = ref(today().slice(0, 7))
const day = ref(Number(today().slice(-2)))
const events = ref<(UpdateEvent & { day: number })[]>([])
const calendarBusy = ref(false)
const calendarError = ref(false)
const days = computed(() => {
  const first = new Date(`${month.value}-01T00:00:00Z`)
  const offset = (first.getUTCDay() + 6) % 7
  first.setUTCMonth(first.getUTCMonth() + 1, 0)
  const counts = new Map<number, number>()
  for (const event of events.value) counts.set(event.day, (counts.get(event.day) || 0) + 1)
  return Array.from({ length: first.getUTCDate() }, (_, i) => ({
    date: i + 1, count: counts.get(i + 1) || 0, column: i ? undefined : offset + 1,
  }))
})
const agenda = computed(() => events.value.filter(event => event.day === day.value))

async function loadCalendar(step = 0) {
  if (calendarBusy.value) return
  calendarBusy.value = true
  calendarError.value = false
  if (step) {
    const cursor = new Date(`${month.value}-01T00:00:00Z`)
    cursor.setUTCMonth(cursor.getUTCMonth() + step)
    month.value = cursor.toISOString().slice(0, 7)
    day.value = 1
  }
  try {
    events.value = await api.get<typeof events.value>('manga/updates/calendar', {
      params: { month: month.value }, feedback: 'silent',
    })
    if (step) day.value = events.value[0]?.day ?? 1
  } catch {
    events.value = []
    calendarError.value = true
  } finally {
    calendarBusy.value = false
  }
}

const inbox = ref<Inbox>({ items: [], total: 0, unread: 0, channels: false })
const page = ref(1)
const onlyUnread = ref(false)
const busy = ref(false)
const error = ref('')

// 写操作与列表刷新串行；末页最后一条已读后自动退回有效页。
async function loadInbox(target = page.value, unread = onlyUnread.value, action?: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action?.()
    const fetchPage = () => api.get<Inbox>('manga/updates/inbox', {
      params: { page: target, unread }, feedback: 'silent',
    })
    let data = await fetchPage()
    if (!data.items.length && target > 1) {
      target = Math.max(1, Math.ceil(data.total / 20))
      if (data.total) data = await fetchPage()
    }
    inbox.value = data
    page.value = target
    onlyUnread.value = unread
  } catch (err) {
    error.value = err instanceof Error ? err.message : '通知操作失败，请刷新重试'
  } finally {
    busy.value = false
  }
}

function markRead(params: { notice_id: number } | { through: number }) {
  void loadInbox(page.value, onlyUnread.value, () => api.post('manga/updates/read', {}, { params, feedback: 'silent' }))
}
function toggleChannels() {
  void loadInbox(page.value, onlyUnread.value, () => api.put('manga/updates/channels', {}, {
    params: { enabled: !inbox.value.channels }, feedback: 'silent',
  }))
}
function refresh() {
  void loadCalendar()
  void loadInbox()
}
onMounted(refresh)
</script>

<template>
  <section class="updates-hub" aria-label="漫画更新">
    <VCard variant="outlined" class="pa-4">
      <header class="bar">
        <strong>更新日历</strong>
        <span class="text-caption text-medium-emphasis">北京时间</span>
        <VSpacer />
        <VBtn icon="mdi-refresh" variant="text" size="small" aria-label="刷新日历和通知" :disabled="busy || calendarBusy" @click="refresh" />
      </header>
      <div class="bar justify-space-between my-2">
        <VBtn icon="mdi-chevron-left" variant="text" size="small" aria-label="上个月" :disabled="calendarBusy || month === '1970-01'" @click="loadCalendar(-1)" />
        <strong class="month">{{ month }}</strong>
        <VBtn icon="mdi-chevron-right" variant="text" size="small" aria-label="下个月" :disabled="calendarBusy || month === '9998-12'" @click="loadCalendar(1)" />
      </div>
      <VProgressLinear v-if="calendarBusy" indeterminate />
      <VAlert v-else-if="calendarError" type="error" variant="tonal">日历加载失败，请刷新重试。</VAlert>
      <template v-else>
        <div class="dates">
          <span v-for="name in '一二三四五六日'" :key="name" class="text-caption text-medium-emphasis">{{ name }}</span>
          <button v-for="cell in days" :key="cell.date" type="button" :style="{ gridColumnStart: cell.column }"
            :aria-pressed="day === cell.date" :aria-label="`${cell.date} 日，${cell.count} 项`"
            :class="{ today: month === today().slice(0, 7) && cell.date === Number(today().slice(-2)) }"
            @click="day = cell.date">
            {{ cell.date }}<small v-if="cell.count">{{ cell.count }}项</small>
          </button>
        </div>
        <VDivider class="my-3" />
        <strong class="text-body-2">{{ day }} 日 · {{ agenda.length }} 项</strong>
        <p v-if="!agenda.length" class="muted">{{ events.length ? '当天暂无更新' : '本月暂无更新或追更计划' }}</p>
        <div v-for="(event, index) in agenda" :key="index" class="entry">
          <span class="text-caption text-primary">{{ labels[event.kind] }} {{ event.kind === 'ingest' ? '' : clock(event.at).slice(11, 16) }}</span>
          <strong>{{ event.title }}</strong>
          <p>{{ event.body }}</p>
        </div>
      </template>
    </VCard>
    <VCard variant="outlined" class="pa-4">
      <header class="bar">
        <strong>追更通知</strong>
        <VChip size="small" color="primary">{{ inbox.unread }} 未读</VChip>
        <VSpacer />
        <VBtn variant="text" size="small" :disabled="busy" @click="loadInbox(1, !onlyUnread)">{{ onlyUnread ? '查看全部' : '只看未读' }}</VBtn>
        <VBtn v-if="page === 1 && inbox.items[0]" variant="tonal" size="small" :disabled="busy || !inbox.unread"
          @click="markRead({ through: inbox.items[0].id })">全部已读</VBtn>
      </header>
      <VSwitch label="同步新通知到已配置的消息渠道" color="primary" density="compact" hide-details
        :model-value="inbox.channels" :disabled="busy || !!error" @update:model-value="toggleChannels" />
      <VProgressLinear v-if="busy" indeterminate />
      <VAlert v-else-if="error" type="error" variant="tonal">{{ error }} <VBtn variant="text" @click="loadInbox()">刷新</VBtn></VAlert>
      <p v-else-if="!inbox.items.length" class="muted">{{ onlyUnread ? '未读通知已清空' : '暂无追更通知' }}</p>
      <article v-for="notice in inbox.items" :key="notice.id" class="entry" :class="{ fresh: !notice.seen }">
        <div class="bar">
          <span class="text-caption text-medium-emphasis">{{ labels[notice.kind] }} · {{ clock(notice.at).slice(0, 16).replace('T', ' ') }}</span>
          <VSpacer />
          <VBtn v-if="!notice.seen" color="primary" size="small" variant="text" :disabled="busy" @click="markRead({ notice_id: notice.id })">标为已读</VBtn>
        </div>
        <strong>{{ notice.title }}</strong>
        <p>{{ notice.body }}</p>
      </article>
      <VPagination v-if="inbox.total > 20" :length="Math.ceil(inbox.total / 20)" :model-value="page" :disabled="busy"
        :total-visible="5" density="compact" @update:model-value="loadInbox($event)" />
    </VCard>
  </section>
</template>

<style scoped>
.updates-hub { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr)); align-items: start; gap: 16px; }
.updates-hub > * { min-width: 0; border-color: rgba(var(--v-border-color), var(--v-border-opacity)); }
.bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.month { font: bold 1.4rem Georgia, serif; letter-spacing: .06em; }
.dates { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 3px; text-align: center; font-variant-numeric: tabular-nums; }
.dates button { min-height: 48px; border-radius: 8px; font-size: .9rem; }
.dates button:hover { background: rgba(var(--v-theme-primary), .1); }
.dates button:focus-visible { outline: 2px solid rgb(var(--v-theme-primary)); outline-offset: 1px; }
.dates small { display: block; font-size: .68rem; color: rgb(var(--v-theme-primary)); }
.dates .today { box-shadow: inset 0 0 0 1px rgb(var(--v-theme-primary)); }
.dates button[aria-pressed='true'] { background: rgb(var(--v-theme-primary)); color: rgb(var(--v-theme-on-primary)); }
.dates button[aria-pressed='true'] small { color: inherit; }
.entry, .muted { padding: 12px; margin-top: 8px; overflow-wrap: anywhere; font-size: .9rem; }
.entry { border-inline-start: 3px solid rgba(var(--v-theme-on-surface), .14); }
.entry strong { display: block; margin: 4px 0; }
.fresh { border-color: rgb(var(--v-theme-primary)); background: rgba(var(--v-theme-primary), .05); }
.muted { opacity: var(--v-medium-emphasis-opacity); text-align: center; }
</style>
