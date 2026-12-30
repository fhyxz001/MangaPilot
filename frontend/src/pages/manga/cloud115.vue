<script setup lang="ts">
import ShelfHeader from '@/components/manga/ShelfHeader.vue'
import MoreActions from '@/components/manga/MoreActions.vue'
import QRCode from 'qrcode'
import { useRoute, useRouter } from 'vue-router'
import { mangaApi } from '@/api/manga'
import { mangaU115Api, type U115Book, type U115Folder } from '@/api/mangaU115'
import U115RenameDialog from '@/components/dialog/U115RenameDialog.vue'

const route = useRoute()
const router = useRouter()

const checking = ref(true)
const connected = ref(false)
const loadingFiles = ref(false)
const error = ref('')

// 扫码授权状态
const qrLoading = ref(false)
const qrImage = ref('')
const qrTicket = ref('')
const qrTip = ref('')
const qrExpired = ref(false)
let pollTimer: ReturnType<typeof setTimeout> | undefined
let pollingStopped = false

// 目录状态
const currentCid = ref(normalizeCid(route.query.cid))
const breadcrumbs = ref<Array<{ id: string; name: string }>>([{ id: '0', name: '根目录' }])
const folders = ref<U115Folder[]>([])
const books = ref<U115Book[]>([])
const restoreKey = ref('')
const restoreMessage = ref('')
const restoreError = ref('')
let restoreTimer: ReturnType<typeof setInterval> | undefined

function normalizeCid(raw: unknown): string {
  if (typeof raw === 'string' && /^\d{1,24}$/.test(raw)) return raw
  return '0'
}

function formatSize(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return ''
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let val = bytes
  let idx = 0
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024
    idx++
  }
  return `${val >= 10 || idx === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[idx]}`
}

function getErrorMessage(error: unknown, fallback: string) {
  const value = error as { response?: { status?: number; data?: { message?: string } }; message?: string }
  return value?.response?.data?.message || value?.message || fallback
}

function stopPolling() {
  pollingStopped = true
  clearTimeout(pollTimer)
  pollTimer = undefined
}

function stopRestorePolling() {
  if (restoreTimer) {
    clearInterval(restoreTimer)
    restoreTimer = undefined
  }
}

async function startRestore(key: string, payload: { cid: string; item_id?: number; name?: string }) {
  if (restoreKey.value) return
  restoreKey.value = key
  restoreError.value = ''
  restoreMessage.value = '已加入取回队列，正在下载并核验…'
  try {
    const res = await mangaU115Api.restore(payload)
    if (res.task_id) pollRestoreTask(res.task_id)
  } catch (err) {
    restoreKey.value = ''
    restoreMessage.value = ''
    restoreError.value = getErrorMessage(err, '取回任务启动失败')
  }
}

async function restoreFolder(folder: U115Folder) {
  if (restoreKey.value) return
  if (!window.confirm(`将文件夹「${folder.name}」及其内容复制到本地书架？115 网盘中的原目录和文件将保留。`)) return
  await startRestore(`folder-${folder.id}`, { cid: folder.id, name: folder.name })
}

async function restoreBook(book: U115Book) {
  if (restoreKey.value) return
  if (!window.confirm(`将漫画「${book.name}」复制到本地书架？115 网盘中的原文件将保留。`)) return
  await startRestore(`book-${book.id}`, { cid: currentCid.value, item_id: book.id, name: book.name })
}

function pollRestoreTask(taskId: number) {
  stopRestorePolling()
  restoreTimer = setInterval(async () => {
    try {
      const res = await mangaApi.listTasks(1)
      const task = res.items.find(item => item.id === taskId)
      if (!task) return
      const progress = task.progress || {}
      const count = progress.total != null ? `${progress.processed ?? 0}/${progress.total}` : ''
      restoreMessage.value = [count, String(progress.current_title || progress.message || '')]
        .filter(Boolean)
        .join(' · ')
      if (task.status === 'completed') {
        stopRestorePolling()
        restoreKey.value = ''
        restoreMessage.value = '取回完成，已保留 115 网盘中的原件'
      } else if (['failed', 'cancelled', 'skipped'].includes(task.status)) {
        stopRestorePolling()
        restoreKey.value = ''
        restoreMessage.value = ''
        restoreError.value = task.error || '取回任务未完成'
      }
    } catch {
      // 网络抖动时继续轮询，离开页面或任务结束即可停止。
    }
  }, 2000)
}

async function checkStatus() {
  checking.value = true
  error.value = ''
  try {
    const res = await mangaU115Api.status()
    connected.value = Boolean(res.connected)
    if (connected.value) {
      await loadDirectory(currentCid.value)
    }
  } catch (err) {
    error.value = getErrorMessage(err, '检查 115 授权状态失败')
  } finally {
    checking.value = false
  }
}

async function startQrAuth() {
  stopPolling()
  qrLoading.value = true
  qrExpired.value = false
  qrImage.value = ''
  qrTicket.value = ''
  qrTip.value = '正在生成授权二维码…'
  error.value = ''
  try {
    const res = await mangaU115Api.qr()
    qrTicket.value = res.ticket
    qrImage.value = await QRCode.toDataURL(res.content, { width: 220, margin: 2 })
    qrTip.value = '请使用 115 网盘 App 扫码确认登录'
    pollingStopped = false
    schedulePoll(1500)
  } catch (err) {
    qrTip.value = ''
    error.value = getErrorMessage(err, '生成二维码失败，请检查 U115_APP_ID 配置')
  } finally {
    qrLoading.value = false
  }
}

function schedulePoll(delay = 2000) {
  if (pollingStopped || !qrTicket.value) return
  clearTimeout(pollTimer)
  pollTimer = setTimeout(async () => {
    if (pollingStopped || !qrTicket.value) return
    try {
      const res = await mangaU115Api.poll(qrTicket.value)
      qrTip.value = res.tip || qrTip.value
      if (res.status === 2) {
        stopPolling()
        qrTicket.value = ''
        qrImage.value = ''
        connected.value = true
        currentCid.value = '0'
        breadcrumbs.value = [{ id: '0', name: '根目录' }]
        await router.replace({ path: '/manga/115', query: {} })
        await loadDirectory('0', true)
        return
      }
      if (res.status < 0) {
        stopPolling()
        qrExpired.value = true
        qrTicket.value = ''
        qrTip.value = res.tip || '二维码已失效，请重新生成'
        return
      }
      schedulePoll(2000)
    } catch {
      schedulePoll(3000)
    }
  }, delay)
}

async function disconnect() {
  if (!window.confirm('确定断开 115 授权并清理本机阅读缓存吗？（不会删除网盘文件）')) return
  stopPolling()
  try {
    await mangaU115Api.disconnect()
    connected.value = false
    folders.value = []
    books.value = []
    qrImage.value = ''
    qrTicket.value = ''
    qrTip.value = ''
    qrExpired.value = false
    currentCid.value = '0'
    breadcrumbs.value = [{ id: '0', name: '根目录' }]
    await router.replace({ path: '/manga/115', query: {} })
  } catch (err) {
    error.value = getErrorMessage(err, '断开授权失败')
  }
}

async function loadDirectory(cid: string, refresh = false) {
  loadingFiles.value = true
  error.value = ''
  try {
    const res = await mangaU115Api.files(cid, refresh)
    currentCid.value = cid
    folders.value = res.folders || []
    books.value = res.books || []
  } catch (err) {
    const status = (err as { response?: { status?: number } })?.response?.status
    if (status === 403) {
      connected.value = false
      folders.value = []
      books.value = []
      error.value = '115 授权已失效，请重新扫码登录'
    } else {
      error.value = getErrorMessage(err, '读取 115 目录失败')
    }
  } finally {
    loadingFiles.value = false
  }
}

async function openFolder(folder: U115Folder) {
  const existingIdx = breadcrumbs.value.findIndex(item => item.id === folder.id)
  if (existingIdx >= 0) {
    breadcrumbs.value = breadcrumbs.value.slice(0, existingIdx + 1)
  } else {
    breadcrumbs.value = [...breadcrumbs.value, folder]
  }
  await router.replace({ path: '/manga/115', query: folder.id === '0' ? {} : { cid: folder.id } })
  await loadDirectory(folder.id)
}

async function jumpBreadcrumb(index: number) {
  const target = breadcrumbs.value[index]
  if (!target || target.id === currentCid.value) return
  breadcrumbs.value = breadcrumbs.value.slice(0, index + 1)
  await router.replace({ path: '/manga/115', query: target.id === '0' ? {} : { cid: target.id } })
  await loadDirectory(target.id)
}

async function goParent() {
  if (breadcrumbs.value.length > 1) {
    await jumpBreadcrumb(breadcrumbs.value.length - 2)
    return
  }
  if (currentCid.value !== '0') {
    breadcrumbs.value = [{ id: '0', name: '根目录' }]
    await router.replace({ path: '/manga/115', query: {} })
    await loadDirectory('0')
  }
}

function openBook(book: U115Book) {
  router.push({
    path: '/manga/reader',
    query: {
      id: String(book.id),
      source: '115',
      cid: currentCid.value,
    },
  })
}

onMounted(() => {
  void checkStatus()
})

onBeforeUnmount(() => {
  stopPolling()
  stopRestorePolling()
})
</script>

<template>
  <div class="pa-2 pa-md-4">
    <VCard class="pa-3 pa-md-4 mb-3">
      <ShelfHeader cloud>
        <template v-if="connected">
          <U115RenameDialog
            :key="currentCid"
            :cid="currentCid"
            :disabled="loadingFiles || !!restoreKey || !!error"
            @refresh="loadDirectory(currentCid, true)"
          />
          <VBtn
            variant="text"
            icon="mdi-refresh"
            aria-label="刷新目录"
            title="刷新目录"
            :loading="loadingFiles"
            @click="loadDirectory(currentCid, true)"
          />
          <MoreActions compact label="网盘设置"
            ><VListItem title="断开 115 授权" class="text-error" prepend-icon="mdi-link-off" @click="disconnect"
          /></MoreActions>
        </template>
      </ShelfHeader>
      <div class="text-caption text-medium-emphasis">
        {{ connected ? '点击漫画即可阅读。取回只复制到本地，保留网盘原件。' : '连接 115 网盘后可在线阅读和取回漫画。' }}
      </div>
    </VCard>
    <VAlert v-if="error" type="error" variant="tonal" class="mb-4" closable @click:close="error = ''">
      {{ error }}
    </VAlert>
    <VAlert v-if="restoreMessage" type="info" variant="tonal" class="mb-4">
      {{ restoreMessage }}
    </VAlert>
    <VAlert v-if="restoreError" type="error" variant="tonal" class="mb-4" closable @click:close="restoreError = ''">
      {{ restoreError }}
    </VAlert>

    <VCard v-if="checking" class="pa-10 text-center" variant="tonal">
      <VProgressCircular indeterminate color="info" size="40" class="mb-3" />
      <div class="text-body-2 text-medium-emphasis">正在检查 115 授权状态…</div>
    </VCard>

    <!-- 未授权：扫码登录 -->
    <VCard v-else-if="!connected" class="mx-auto pa-6 pa-md-8 text-center" max-width="460" variant="outlined">
      <VAvatar color="info" variant="tonal" size="64" class="mb-4">
        <VIcon icon="mdi-qrcode-scan" size="34" />
      </VAvatar>
      <h2 class="text-h6 font-weight-bold mb-2">授权登录 115 网盘</h2>
      <p class="text-body-2 text-medium-emphasis mb-5">
        点击下方按钮生成授权二维码，使用手机 115 网盘 App 扫码确认即可在线阅读。
      </p>

      <div v-if="qrImage" class="d-flex flex-column align-center mb-4">
        <div class="pa-3 rounded-lg bg-white elevation-2 mb-3">
          <img :src="qrImage" alt="115 授权二维码" width="220" height="220" style="display: block" />
        </div>
        <div class="text-body-2" :class="qrExpired ? 'text-error' : 'text-medium-emphasis'">
          {{ qrTip }}
        </div>
      </div>
      <div v-else-if="qrTip" class="text-body-2 text-medium-emphasis mb-4">
        {{ qrTip }}
      </div>

      <VBtn color="info" size="large" prepend-icon="mdi-qrcode-scan" :loading="qrLoading" @click="startQrAuth">
        {{ qrImage ? '刷新二维码' : '生成授权二维码' }}
      </VBtn>
    </VCard>

    <!-- 已授权：目录浏览 -->
    <VCard v-else variant="outlined">
      <div class="d-flex flex-wrap align-center justify-space-between gap-2 px-4 py-3 border-b">
        <div class="d-flex flex-wrap align-center gap-1">
          <VBtn
            icon="mdi-arrow-up"
            variant="text"
            size="small"
            title="返回上级目录"
            :disabled="currentCid === '0' && breadcrumbs.length <= 1"
            @click="goParent"
          />
          <template v-for="(crumb, idx) in breadcrumbs" :key="crumb.id">
            <VIcon v-if="idx > 0" icon="mdi-chevron-right" size="16" class="text-medium-emphasis" />
            <VBtn
              variant="text"
              size="small"
              :color="idx === breadcrumbs.length - 1 ? 'primary' : undefined"
              @click="jumpBreadcrumb(idx)"
            >
              <span class="text-truncate" style="max-width: min(50vw, 20rem)" :title="crumb.name">{{
                crumb.name
              }}</span>
            </VBtn>
          </template>
          <VChip v-if="breadcrumbs.length === 1 && currentCid !== '0'" size="small" variant="tonal" class="ms-2">
            目录 ID: {{ currentCid }}
          </VChip>
        </div>
        <div class="text-caption text-medium-emphasis">{{ folders.length }} 个文件夹 · {{ books.length }} 本漫画</div>
      </div>

      <div v-if="loadingFiles" class="pa-10 text-center">
        <VProgressCircular indeterminate color="info" size="36" class="mb-3" />
        <div class="text-body-2 text-medium-emphasis">正在读取 115 目录…</div>
      </div>

      <div v-else-if="!folders.length && !books.length" class="pa-10 text-center text-medium-emphasis">
        <VIcon icon="mdi-folder-open-outline" size="42" class="mb-2 opacity-60" />
        <div>当前目录没有子文件夹或支持的漫画文件（zip/cbz/rar/cbr/pdf/图片）</div>
      </div>

      <VList v-else lines="one" class="py-1">
        <VListItem
          v-for="folder in folders"
          :key="`dir-${folder.id}`"
          prepend-icon="mdi-folder-outline"
          :title="folder.name"
          @click="openFolder(folder)"
        >
          <template #append>
            <div class="d-flex align-center gap-2">
              <VBtn
                variant="text"
                size="small"
                color="primary"
                prepend-icon="mdi-download"
                :loading="restoreKey === `folder-${folder.id}`"
                :disabled="Boolean(restoreKey)"
                @click.stop="restoreFolder(folder)"
              >
                取回
              </VBtn>
              <VIcon icon="mdi-chevron-right" size="18" class="text-medium-emphasis" />
            </div>
          </template>
        </VListItem>

        <VDivider v-if="folders.length && books.length" class="my-1" />

        <VListItem
          v-for="book in books"
          :key="`book-${book.id}`"
          prepend-icon="mdi-book-open-page-variant-outline"
          :title="book.name"
          :subtitle="formatSize(book.size)"
          @click="openBook(book)"
        >
          <template #append>
            <div class="d-flex align-center gap-2">
              <VBtn
                variant="text"
                size="small"
                color="primary"
                prepend-icon="mdi-download"
                :loading="restoreKey === `book-${book.id}`"
                :disabled="Boolean(restoreKey)"
                @click.stop="restoreBook(book)"
              >
                取回
              </VBtn>
              <VIcon icon="mdi-chevron-right" size="18" class="text-medium-emphasis" />
            </div>
          </template>
        </VListItem>
      </VList>
    </VCard>
  </div>
</template>
