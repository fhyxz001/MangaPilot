<script setup lang="ts">
import { getApiErrorMessage } from '@/api'
import { formatBytes, mangaApi } from '@/api/manga'
import { backupApi, type BackupOverview } from '@/api/mangaBackup'
import { useVisiblePolling } from '@/composables/useVisiblePolling'

/** 自动备份开关属于书库设置表单，此处只处理已有归档和恢复。 */
const overview = ref<BackupOverview>()
const loading = ref(false)
const busy = ref('')
const error = ref('')
const confirming = ref('')
const taskId = ref<number>()
const taskText = ref('')
const date = (seconds: number) => new Date(seconds * 1000).toLocaleString()

async function load() {
  loading.value = true
  error.value = ''
  try {
    overview.value = await backupApi.list()
  } catch (cause) {
    error.value = getApiErrorMessage(cause) || '读取备份列表失败'
  } finally {
    loading.value = false
  }
}
/** 备份在任务队列中执行，完成后刷新列表。 */
const poll = useVisiblePolling(async () => {
  const task = (await mangaApi.listTasks(1)).items.find(row => row.id === taskId.value)
  const running = !!task && ['queued', 'running', 'pausing', 'cancelling'].includes(task.status)
  taskText.value = running ? String(task.progress?.current_title || '正在备份…') : ''
  if (!running) {
    if (task?.error) error.value = task.error
    taskId.value = undefined
    const reason = error.value
    await load()
    if (reason) error.value = reason
  }
  return running
})
async function create() {
  if (busy.value || taskId.value) return
  busy.value = 'create'
  error.value = ''
  try {
    taskId.value = (await backupApi.create()).task_id
    taskText.value = '等待开始…'
    poll(true)
  } catch (cause) {
    error.value = getApiErrorMessage(cause) || '无法创建备份'
  } finally {
    busy.value = ''
  }
}
/** 删除和恢复都要求点击两次，第一次只切换为确认文案。 */
async function confirm(key: string, action: () => Promise<BackupOverview>) {
  if (busy.value) return
  if (confirming.value !== key) {
    confirming.value = key
    return
  }
  confirming.value = ''
  busy.value = key
  error.value = ''
  try {
    overview.value = await action()
  } catch (cause) {
    error.value = getApiErrorMessage(cause) || '操作失败，请重试'
  } finally {
    busy.value = ''
  }
}
async function restart() {
  busy.value = 'restart'
  error.value = ''
  try {
    await backupApi.restart()
    taskText.value = '正在重启，稍后请刷新页面查看恢复结果。'
  } catch (cause) {
    error.value = getApiErrorMessage(cause) || '当前环境不支持自动重启，请手动重启 MangaPilot'
  } finally {
    busy.value = ''
  }
}
onMounted(load)
</script>

<template>
  <div class="backup-panel">
    <div class="d-flex flex-wrap align-center gap-2">
      <strong>已有备份</strong>
      <VSpacer />
      <VBtn size="small" variant="text" :loading="loading" @click="load">刷新</VBtn>
      <VBtn size="small" color="primary" variant="tonal" :loading="busy === 'create' || !!taskId" @click="create"
        >立即备份</VBtn
      >
    </div>
    <p v-if="taskText" role="status" class="mb-0">{{ taskText }}</p>
    <VAlert v-if="error" type="error" variant="tonal">{{ error }}</VAlert>
    <VAlert v-if="overview?.pending" type="warning" variant="tonal">
      已安排恢复 {{ overview.pending.name }}，重启后生效。当前数据会先另存一份，恢复失败时自动还原。
      <div class="d-flex gap-2 mt-2">
        <VBtn size="small" color="warning" variant="flat" :loading="busy === 'restart'" @click="restart">立即重启</VBtn>
        <VBtn size="small" variant="text" @click="confirm('cancel', backupApi.cancel)">{{
          confirming === 'cancel' ? '确认取消恢复？' : '取消恢复'
        }}</VBtn>
      </div>
    </VAlert>
    <VAlert v-else-if="overview?.last_restore" :type="overview.last_restore.success ? 'success' : 'error'" variant="tonal">
      {{ overview.last_restore.message }}（{{ date(overview.last_restore.at) }}）
      <div v-if="overview.last_restore.rollback" class="text-caption">
        恢复前的数据保存在 {{ overview.last_restore.rollback }}，确认无误后可手动删除。
      </div>
    </VAlert>
    <ul v-if="overview?.items.length">
      <li v-for="item in overview.items" :key="item.name">
        <div class="backup-name">
          <span>{{ date(item.created) }}</span>
          <small>{{ item.name }} · {{ formatBytes(item.size) }}</small>
        </div>
        <VBtn
          size="small"
          :variant="confirming === `restore:${item.name}` ? 'flat' : 'text'"
          color="warning"
          :loading="busy === `restore:${item.name}`"
          @click="confirm(`restore:${item.name}`, () => backupApi.restore(item.name))"
          >{{ confirming === `restore:${item.name}` ? '确认恢复到此时？' : '恢复' }}</VBtn
        >
        <VBtn
          size="small"
          :variant="confirming === `delete:${item.name}` ? 'flat' : 'text'"
          color="error"
          :loading="busy === `delete:${item.name}`"
          @click="confirm(`delete:${item.name}`, () => backupApi.remove(item.name))"
          >{{ confirming === `delete:${item.name}` ? '确认删除？' : '删除' }}</VBtn
        >
      </li>
    </ul>
    <p v-else-if="overview && !loading" class="text-medium-emphasis mb-0">还没有完整备份。</p>
    <p v-if="overview" class="text-caption text-medium-emphasis mb-0">
      备份位于 {{ overview.directory }}。更换机器时把 zip 文件复制到新机器的同一目录，即可在这里恢复。漫画文件本身不在备份内。
    </p>
  </div>
</template>

<style scoped>
.backup-panel {
  display: grid;
  gap: 12px;
}
.backup-panel ul {
  margin: 0;
  padding: 0;
  list-style: none;
}
.backup-panel li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding-block: 8px;
  border-block-start: 1px dashed var(--mp-ink-soft);
}
.backup-name {
  display: grid;
  flex: 1 1 220px;
  min-inline-size: 0;
  overflow-wrap: anywhere;
}
.backup-name small {
  color: var(--mp-muted-fg);
}
</style>
