<script setup lang="ts">
import ShelfHeader from '@/components/manga/ShelfHeader.vue'
import MoreActions from '@/components/manga/MoreActions.vue'
import U115RenameDialog from '@/components/dialog/U115RenameDialog.vue'
import GlobalShelfOverlay from '@/components/manga3d/GlobalShelfOverlay.vue'
import QRCode from 'qrcode'
import { useRoute, useRouter } from 'vue-router'
import { mangaApi, type MetadataCandidate } from '@/api/manga'
import {
  mangaU115Api,
  type U115Book,
  type U115Folder,
  type U115IndexConfig,
  type U115IndexItem,
  type U115IndexSeries,
  type U115IndexStatus,
  type U115MangaDir,
} from '@/api/mangaU115'

const route = useRoute()
const router = useRouter()

const checking = ref(true)
const connected = ref(false)
const activeTab = ref<'index' | 'browse'>(route.query.cid ? 'browse' : 'index')
const error = ref('')
const show3D = ref(false)

// 扫码授权状态
const qrLoading = ref(false)
const qrImage = ref('')
const qrTicket = ref('')
const qrTip = ref('')
const qrExpired = ref(false)
let pollTimer: ReturnType<typeof setTimeout> | undefined
let pollingStopped = false

// 索引状态与列表
const indexStatus = ref<U115IndexStatus | null>(null)
const indexConfig = ref<U115IndexConfig>({
  dirs: [],
  auto_enabled: true,
  hour: 4,
  minute: 30,
  request_delay_ms: 1200,
  max_depth: 5,
})
const indexSeries = ref<U115IndexSeries[]>([])
const indexTotal = ref(0)
const indexPage = ref(1)
const indexPageSize = 24
const indexQuery = ref('')
const indexRootFilter = ref('')
const indexSort = ref('updated_at')
const loadingIndex = ref(false)
const syncing = ref(false)
let indexPollTimer: ReturnType<typeof setInterval> | undefined

// 索引系列详情弹窗
const detailDialog = ref(false)
const detailLoading = ref(false)
const detailSeries = ref<U115IndexSeries | null>(null)
const detailItems = ref<U115IndexItem[]>([])

const coverBusy = ref(false)
const coverStop = ref(false)
const coverReport = ref('')
const coverTarget = ref<U115IndexSeries | null>(null)
const indexDirty = ref(false)

function onCloudRenamed() {
  indexDirty.value = true
  void loadDirectory(currentCid.value, true)
}
const coverKeyword = ref('')
const coverCandidates = ref<MetadataCandidate[]>([])
const coverHint = ref('')
const coverSearching = ref(false)
let coverSearchId = 0

function updateCover(id: number, url: string) {
  const row = indexSeries.value.find(item => item.id === id)
  if (row) row.cover_url = url
  if (detailSeries.value?.id === id) detailSeries.value.cover_url = url
}

const confirmFillAi = ref(false)
const confirmActionKey = ref<string | null>(null)
const confirmDisconnect = ref(false)
/** 固定启动时的筛选条件，逐页串行处理；停止时只等待当前请求。 */
async function fillCovers(useAi = false) {
  if (coverBusy.value || !indexTotal.value) return
  if (useAi) {
    if (!confirmFillAi.value) {
      confirmFillAi.value = true
      return
    }
    confirmFillAi.value = false
  }
  const filter = { q: indexQuery.value?.trim() || undefined, root_cid: indexRootFilter.value, sort: indexSort.value }
  coverBusy.value = true
  coverStop.value = false
  let saved = 0, missed = 0, failed = 0, processed = 0, total = indexTotal.value
  const summary = () => `${processed}/${total} · 新增 ${saved} · 未匹配 ${missed} · 失败 ${failed}`
  coverReport.value = '正在读取索引…'
  try {
    for (let page = 1; !coverStop.value; page++) {
      const result = await mangaU115Api.listIndexSeries({ ...filter, page, count: 100 })
      total = result.total
      for (const item of result.items) {
        if (coverStop.value) break
        if (!item.cover_url) {
          coverReport.value = `${summary()} · 正在匹配《${item.title}》`
          try {
            const data = await mangaU115Api.scrapeIndexCover(item.id, undefined, useAi)
            if (data.cover_url) updateCover(item.id, data.cover_url)
            if (data.status === 'saved') saved++
            if (data.status === 'missed') missed++
          } catch {
            failed++
          }
        }
        processed++
      }
      if (!result.items.length || page * 100 >= total) break
    }
    coverReport.value = `${coverStop.value ? '已停止' : '补齐结束'} · ${summary()}`
  } catch (err) {
    coverReport.value = `${getErrorMessage(err, '读取索引失败')} · ${summary()}`
  } finally {
    coverBusy.value = false
  }
}

async function searchCovers() {
  const keyword = coverKeyword.value.trim()
  if (!keyword || coverBusy.value) return
  const seq = ++coverSearchId
  coverSearching.value = true
  coverCandidates.value = []
  coverHint.value = ''
  try {
    const { candidates, errors } = await mangaApi.searchMetadata(keyword, 6)
    if (seq !== coverSearchId) return
    coverCandidates.value = candidates.filter(item => item.cover_url)
    if (Object.keys(errors).length) coverHint.value = '部分来源不可用，可稍后重试。'
    else if (!coverCandidates.value.length) coverHint.value = '没有匹配的封面，请尝试别名或原名。'
  } catch (err) {
    if (seq === coverSearchId) coverHint.value = getErrorMessage(err, '搜索失败，请重试')
  } finally {
    if (seq === coverSearchId) coverSearching.value = false
  }
}

function pickCover(item: U115IndexSeries) {
  coverTarget.value = item
  coverKeyword.value = item.title
  void searchCovers()
}

async function applyCover(candidate: MetadataCandidate) {
  const target = coverTarget.value
  if (!target || coverBusy.value) return
  coverBusy.value = true
  try {
    const data = await mangaU115Api.scrapeIndexCover(target.id, candidate)
    if (data.status !== 'saved' || !data.cover_url) {
      coverHint.value = '该作品没有可用封面，请换一张。'
      return
    }
    updateCover(target.id, data.cover_url)
    coverTarget.value = null
    coverReport.value = `已更新《${target.title}》的封面`
  } catch (err) {
    coverHint.value = getErrorMessage(err, '封面保存失败，请换一张或重试')
  } finally {
    coverBusy.value = false
  }
}

// 索引设置弹窗
const configDialog = ref(false)
const savingConfig = ref(false)
const configDraft = ref<U115IndexConfig>({
  dirs: [],
  auto_enabled: true,
  hour: 4,
  minute: 30,
  request_delay_ms: 1200,
  max_depth: 5,
})

// 目录浏览状态
const loadingFiles = ref(false)
const currentCid = ref(normalizeCid(route.query.cid))
const breadcrumbs = ref<Array<{ id: string; name: string }>>([{ id: '0', name: '根目录' }])
const folders = ref<U115Folder[]>([])
const books = ref<U115Book[]>([])
const restoreKey = ref('')
const restoreMessage = ref('')
const restoreError = ref('')
let restoreTimer: ReturnType<typeof setInterval> | undefined

const configuredCidSet = computed(() => new Set(indexConfig.value.dirs.map(item => item.cid)))
const isCurrentDirConfigured = computed(() => configuredCidSet.value.has(currentCid.value))
const isIndexRunning = computed(() => Boolean(indexStatus.value?.running || syncing.value))
const currentBreadcrumbPath = computed(() => {
  if (currentCid.value === '0') return '/'
  if (breadcrumbs.value.length <= 1) return `/${currentCid.value}`
  return (
    '/' +
    breadcrumbs.value
      .slice(1)
      .map(item => item.name)
      .join('/')
  )
})
const scheduleLabel = computed(() => {
  const cfg = indexStatus.value || indexConfig.value
  if (!cfg.auto_enabled) return '仅手动更新'
  const hh = String(cfg.hour ?? 4).padStart(2, '0')
  const mm = String(cfg.minute ?? 30).padStart(2, '0')
  return `每日 ${hh}:${mm} 自动更新`
})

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

function formatTime(ts?: number | null): string {
  if (!ts) return '尚未建立'
  const d = new Date(ts * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function getErrorMessage(err: unknown, fallback: string) {
  const value = err as { response?: { status?: number; data?: { message?: string } }; message?: string }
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

function stopIndexPolling() {
  if (indexPollTimer) {
    clearInterval(indexPollTimer)
    indexPollTimer = undefined
  }
}

function startIndexPolling() {
  if (indexPollTimer) return
  indexPollTimer = setInterval(async () => {
    try {
      const st = await mangaU115Api.getIndexStatus()
      indexStatus.value = st
      if (!st.running) {
        stopIndexPolling()
        syncing.value = false
        await loadIndexSeries()
      }
    } catch {
      // 网络抖动时保留轮询
    }
  }, 2000)
}

async function loadIndexConfigAndStatus() {
  try {
    const [cfg, st] = await Promise.all([mangaU115Api.getIndexConfig(), mangaU115Api.getIndexStatus()])
    indexConfig.value = cfg
    indexStatus.value = st
    if (st.running) startIndexPolling()
  } catch (err) {
    error.value = getErrorMessage(err, '读取 115 索引状态失败')
  }
}

async function loadIndexSeries() {
  loadingIndex.value = true
  try {
    const res = await mangaU115Api.listIndexSeries({
      q: indexQuery.value?.trim() || undefined,
      root_cid: indexRootFilter.value || undefined,
      sort: indexSort.value,
      page: indexPage.value,
      count: indexPageSize,
    })
    indexSeries.value = res.items || []
    indexTotal.value = res.total || 0
  } catch (err) {
    error.value = getErrorMessage(err, '读取本地 115 索引失败')
  } finally {
    loadingIndex.value = false
  }
}

async function triggerSync(rootCids?: string[]) {
  if (!indexConfig.value.dirs.length) {
    activeTab.value = 'browse'
    error.value = '请先在“网盘目录”中将至少一个文件夹设为漫画目录'
    return
  }
  syncing.value = true
  error.value = ''
  try {
    await mangaU115Api.syncIndex(rootCids)
    const st = await mangaU115Api.getIndexStatus()
    indexStatus.value = st
    startIndexPolling()
  } catch (err) {
    syncing.value = false
    error.value = getErrorMessage(err, '启动 115 索引更新失败')
  }
}

function searchIndex() {
  if (indexPage.value !== 1) indexPage.value = 1
  else void loadIndexSeries()
}

async function persistDirs(dirs: U115MangaDir[]) {
  const payload: U115IndexConfig = {
    ...indexConfig.value,
    dirs,
  }
  const saved = await mangaU115Api.saveIndexConfig(payload)
  indexConfig.value = saved
  if (indexStatus.value) {
    indexStatus.value = { ...indexStatus.value, configured_dirs: saved.dirs }
  }
}

async function toggleMangaDir(dir: U115MangaDir) {
  error.value = ''
  try {
    const exists = configuredCidSet.value.has(dir.cid)
    const next = exists ? indexConfig.value.dirs.filter(item => item.cid !== dir.cid) : [...indexConfig.value.dirs, dir]
    await persistDirs(next)
  } catch (err) {
    error.value = getErrorMessage(err, '保存漫画目录失败')
  }
}

function toggleCurrentDir() {
  const name =
    currentCid.value === '0'
      ? '根目录'
      : breadcrumbs.value[breadcrumbs.value.length - 1]?.name || `目录 ${currentCid.value}`
  void toggleMangaDir({ cid: currentCid.value, name, path: currentBreadcrumbPath.value })
}

function toggleFolderDir(folder: U115Folder) {
  const base = currentBreadcrumbPath.value === '/' ? '' : currentBreadcrumbPath.value
  void toggleMangaDir({ cid: folder.id, name: folder.name, path: `${base}/${folder.name}` })
}

function openConfigDialog() {
  configDraft.value = {
    ...indexConfig.value,
    dirs: indexConfig.value.dirs.map(item => ({ ...item })),
  }
  configDialog.value = true
}

function removeDraftDir(cid: string) {
  configDraft.value.dirs = configDraft.value.dirs.filter(item => item.cid !== cid)
}

async function saveConfig(syncAfter = false) {
  savingConfig.value = true
  error.value = ''
  try {
    const saved = await mangaU115Api.saveIndexConfig(configDraft.value)
    indexConfig.value = saved
    configDialog.value = false
    await loadIndexConfigAndStatus()
    if (syncAfter && saved.dirs.length) {
      await triggerSync()
    }
  } catch (err) {
    error.value = getErrorMessage(err, '保存索引配置失败')
  } finally {
    savingConfig.value = false
  }
}

let detailRequest = 0
async function openSeriesDetail(entry: U115IndexSeries | number) {
  const request = ++detailRequest
  const id = typeof entry === 'number' ? entry : entry.id
  detailSeries.value = typeof entry === 'number' ? null : entry
  detailItems.value = []
  detailDialog.value = true
  detailLoading.value = true
  try {
    const res = await mangaU115Api.getIndexSeriesDetail(id)
    if (request !== detailRequest) return
    detailSeries.value = res.series
    detailItems.value = res.items || []
  } catch (err) {
    if (request !== detailRequest) return
    detailDialog.value = false
    error.value = getErrorMessage(err, '读取索引详情失败')
  } finally {
    if (request === detailRequest) detailLoading.value = false
  }
}

// 全局搜索直接打开索引记录，不依赖该记录是否在分页列表的当前页。
watch([() => route.query.series, connected], ([series, ready]) => {
  if (!ready || typeof series !== 'string' || !/^[1-9]\d*$/.test(series) || !Number.isSafeInteger(Number(series)))
    return
  activeTab.value = 'index'
  void openSeriesDetail(Number(series))
})
watch(detailDialog, open => {
  if (open) return
  detailRequest++
  if (route.path === '/manga/115' && route.query.series) {
    void router.replace({ path: route.path, query: { ...route.query, series: undefined } })
  }
})

function openIndexedReader(bookId: number | null, cid: string) {
  if (!bookId || !cid) return
  void router.push({ path: '/manga/reader', query: { id: String(bookId), source: '115', cid } })
}

function jumpToConfiguredDir(dir: U115MangaDir) {
  activeTab.value = 'browse'
  breadcrumbs.value =
    dir.cid === '0'
      ? [{ id: '0', name: '根目录' }]
      : [
          { id: '0', name: '根目录' },
          { id: dir.cid, name: dir.name },
        ]
  void router.replace({ path: '/manga/115', query: dir.cid === '0' ? {} : { cid: dir.cid } })
  void loadDirectory(dir.cid)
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
  const key = `folder-${folder.id}`
  if (confirmActionKey.value !== key) {
    confirmActionKey.value = key
    restoreMessage.value = `再次点击以确认将「${folder.name}」复制到本地书架`
    return
  }
  confirmActionKey.value = null
  await startRestore(key, { cid: folder.id, name: folder.name })
}

async function restoreBook(book: U115Book) {
  if (restoreKey.value) return
  const key = `book-${book.id}`
  if (confirmActionKey.value !== key) {
    confirmActionKey.value = key
    restoreMessage.value = `再次点击以确认将「${book.name}」复制到本地书架`
    return
  }
  confirmActionKey.value = null
  await startRestore(key, { cid: currentCid.value, item_id: book.id, name: book.name })
}

async function restoreIndexedItem(item: U115IndexItem) {
  if (restoreKey.value) return
  const key = `idx-${item.id}`
  if (confirmActionKey.value !== key) {
    confirmActionKey.value = key
    restoreMessage.value = `再次点击以确认将「${item.name}」复制到本地书架`
    return
  }
  confirmActionKey.value = null
  await startRestore(key, { cid: item.cid, item_id: item.id, name: item.name })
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
      // 网络抖动时继续轮询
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
      await Promise.all([loadIndexConfigAndStatus(), loadIndexSeries()])
      // 仅在目录浏览标签页或明确传入 cid 时才访问 115 网盘列举接口，避免打开页面就触发风控。
      if (activeTab.value === 'browse') {
        await loadDirectory(currentCid.value)
      } else if (!indexConfig.value.dirs.length && !indexTotal.value) {
        activeTab.value = 'browse'
        await loadDirectory(currentCid.value)
      }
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
        activeTab.value = 'browse'
        await router.replace({ path: '/manga/115', query: {} })
        await Promise.all([loadIndexConfigAndStatus(), loadIndexSeries(), loadDirectory('0', true)])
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
  if (!confirmDisconnect.value) {
    confirmDisconnect.value = true
    error.value = '再次点击以确认断开 115 授权并清理本机索引与阅读缓存（不删除网盘文件）'
    return
  }
  confirmDisconnect.value = false
  stopPolling()
  stopIndexPolling()
  try {
    await mangaU115Api.disconnect()
    connected.value = false
    folders.value = []
    books.value = []
    indexSeries.value = []
    indexTotal.value = 0
    indexStatus.value = null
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

watch(activeTab, tab => {
  if (!connected.value) return
  if (tab === 'browse' && !folders.value.length && !books.value.length && !loadingFiles.value) {
    void loadDirectory(currentCid.value)
  } else if (tab === 'index') {
    void loadIndexSeries()
  }
})
watch([indexRootFilter, indexSort], searchIndex)
watch(indexPage, loadIndexSeries)

onMounted(() => {
  void checkStatus()
})

onDeactivated(() => { coverStop.value = true })
onBeforeUnmount(() => {
  coverStop.value = true
  stopPolling()
  stopRestorePolling()
  stopIndexPolling()
})
</script>

<template>
  <div class="pa-2 pa-md-4">
    <VCard class="pa-3 pa-md-4 mb-3">
      <ShelfHeader cloud>
        <template v-if="connected">
          <VBtn
            color="primary"
            prepend-icon="mdi-database-refresh-outline"
            :loading="isIndexRunning"
            :disabled="!indexConfig.dirs.length"
            @click="indexDirty = false; triggerSync()"
          >
            更新索引
          </VBtn>
          <VBtn variant="tonal" prepend-icon="mdi-cube-scan" @click="show3D = true">3D 书架</VBtn>
          <MoreActions compact label="网盘操作">
            <VListItem title="索引与定时设置" prepend-icon="mdi-cog-outline" @click="openConfigDialog" />
            <VDivider class="my-1" />
            <VListItem title="断开 115 授权" class="text-error" prepend-icon="mdi-link-off" @click="disconnect" />
          </MoreActions>
        </template>
      </ShelfHeader>
      <div class="cloud-summary d-flex flex-wrap align-center gap-x-4 gap-y-1 text-caption text-medium-emphasis num">
        <template v-if="connected">
          <span>{{ indexConfig.dirs.length }} 个漫画目录</span>
          <span>{{ indexStatus?.series_count ?? 0 }} 部系列</span>
          <span>{{ indexStatus?.book_count ?? 0 }} 卷/话</span>
          <span v-if="indexStatus?.total_size">{{ formatSize(indexStatus.total_size) }}</span>
          <span>上次索引：{{ formatTime(indexStatus?.last_sync_at) }}</span>
          <span>{{ scheduleLabel }}</span>
        </template>
        <span v-else>连接 115 网盘后配置漫画目录、建立本地索引，并在 3D 书架中零请求浏览。</span>
      </div>
    </VCard>

    <VAlert v-if="error" type="error" variant="tonal" class="mb-3" closable @click:close="error = ''">
      {{ error }}
    </VAlert>
    <VAlert v-if="restoreMessage" type="info" variant="tonal" class="mb-3">
      {{ restoreMessage }}
    </VAlert>
    <VAlert v-if="restoreError" type="error" variant="tonal" class="mb-3" closable @click:close="restoreError = ''">
      {{ restoreError }}
    </VAlert>

    <VAlert v-if="connected && isIndexRunning" type="info" variant="tonal" class="mb-3">
      <div class="d-flex flex-wrap align-center justify-space-between gap-2 mb-1 text-body-2">
        <span>正在低频建立 115 索引：{{ indexStatus?.current_title || '准备中…' }}</span>
        <span class="num">
          已请求 {{ indexStatus?.requests ?? 0 }} 次 · 已发现 {{ indexStatus?.series_found ?? 0 }} 部
        </span>
      </div>
      <VProgressLinear indeterminate color="primary" height="6" aria-label="建立 115 索引" />
    </VAlert>
    <VAlert
      v-else-if="connected && indexStatus?.last_sync_error"
      :type="indexStatus.last_sync_status === 'partial' ? 'warning' : 'error'"
      variant="tonal"
      class="mb-3"
    >
      最近索引提示：{{ indexStatus.last_sync_error }}
    </VAlert>

    <VCard v-if="checking" class="pa-10 text-center" variant="tonal">
      <VProgressCircular indeterminate color="info" size="40" class="mb-3" />
      <div class="text-body-2 text-medium-emphasis">正在检查 115 授权状态…</div>
    </VCard>

    <!-- 未授权：扫码登录 -->
    <VCard v-else-if="!connected" class="mx-auto pa-6 pa-md-8 text-center" max-width="460" variant="outlined">
      <VAvatar color="primary" variant="outlined" rounded="0" size="64" class="mb-4">
        <VIcon icon="mdi-qrcode-scan" size="34" />
      </VAvatar>
      <h2 class="text-h6 font-weight-bold mb-2">授权登录 115 网盘</h2>
      <p class="text-body-2 text-medium-emphasis mb-5">
        扫码授权后可选择特定文件夹作为漫画目录，系统将低频建立本地索引，避免触发 115 风控。
      </p>

      <div v-if="qrImage" class="d-flex flex-column align-center mb-4">
        <div class="cloud-qr pa-3 bg-white mb-3">
          <img :src="qrImage" alt="115 授权二维码" width="220" height="220" />
        </div>
        <div class="text-body-2" :class="qrExpired ? 'text-error' : 'text-medium-emphasis'">
          {{ qrTip }}
        </div>
      </div>
      <div v-else-if="qrTip" class="text-body-2 text-medium-emphasis mb-4">
        {{ qrTip }}
      </div>

      <VBtn color="primary" size="large" prepend-icon="mdi-qrcode-scan" :loading="qrLoading" @click="startQrAuth">
        {{ qrImage ? '刷新二维码' : '生成授权二维码' }}
      </VBtn>
    </VCard>

    <!-- 已授权：索引书架 / 网盘目录 -->
    <template v-else>
      <VCard class="mb-4 pa-3">
        <VTabs v-model="activeTab" density="compact" color="primary">
          <VTab value="index" prepend-icon="mdi-bookshelf">索引书架（{{ indexStatus?.series_count ?? 0 }}）</VTab>
          <VTab value="browse" prepend-icon="mdi-folder-cog-outline">网盘目录</VTab>
        </VTabs>
        <div v-if="activeTab === 'index'" class="d-flex flex-wrap align-center gap-2 mt-3">
          <VTextField
            v-model="indexQuery"
            placeholder="搜索索引漫画、作者或路径"
            prepend-inner-icon="mdi-magnify"
            density="compact"
            hide-details
            clearable
            style="min-width: 180px; flex: 1 1 220px"
            @keyup.enter="searchIndex"
            @click:prepend-inner="searchIndex"
            @click:clear="searchIndex"
          />
          <VSelect
            v-model="indexSort"
            :items="[
              { title: '最近更新', value: 'updated_at' },
              { title: '标题', value: 'title' },
              { title: '卷话数', value: 'books' },
              { title: '体积从大到小', value: 'size' },
              { title: '最近索引', value: 'indexed_at' },
            ]"
            density="compact"
            hide-details
            style="width: 145px; flex: 0 0 auto"
          />
          <VSelect
            v-if="indexConfig.dirs.length"
            v-model="indexRootFilter"
            :items="[
              { title: '全部目录', value: '' },
              ...indexConfig.dirs.map(dir => ({ title: dir.name, value: dir.cid })),
            ]"
            density="compact"
            hide-details
            style="width: 150px; flex: 0 0 auto"
          />
          <VBtn v-if="coverBusy && !coverTarget" variant="outlined" :disabled="coverStop" @click="coverStop = true">
            {{ coverStop ? '正在停止…' : '停止刮削' }}
          </VBtn>
          <VMenu v-else>
            <template #activator="{ props: menuProps }">
              <VBtn
                v-bind="menuProps"
                prepend-icon="mdi-image-search-outline"
                append-icon="mdi-menu-down"
                variant="tonal"
                :disabled="!indexTotal || loadingIndex || syncing || coverBusy"
              >
                补齐封面
              </VBtn>
            </template>
            <VList density="compact">
              <VListItem
                prepend-icon="mdi-image-search-outline"
                title="自动补齐封面"
                subtitle="按当前书名匹配刮削源"
                @click="fillCovers(false)"
              />
              <VListItem
                prepend-icon="mdi-creation"
                title="AI 补齐封面"
                subtitle="未命中时用 AI 清洗书名重试"
                @click="fillCovers(true)"
              />
            </VList>
          </VMenu>
        </div>
        <div v-if="activeTab === 'index' && coverReport" class="text-caption text-medium-emphasis mt-2" role="status">
          {{ coverReport }}
        </div>
      </VCard>

      <!-- Tab 1: 本地索引书架（零网盘请求） -->
      <div v-if="activeTab === 'index'">
        <div class="d-flex flex-wrap align-center gap-2 mb-3">
          <span class="mp-canvas-pill num text-body-2">共 {{ indexTotal }} 部</span>
          <span class="text-caption text-medium-emphasis">仅在本地缓存封面，不修改网盘文件</span>
        </div>

        <VProgressLinear v-if="loadingIndex && indexSeries.length" indeterminate color="primary" class="mb-3" />

        <div v-if="loadingIndex && !indexSeries.length" class="cloud-shelf-grid" aria-label="加载 115 云书架">
          <div v-for="n in 12" :key="n" class="cloud-shelf-cell">
            <div class="mp-cover-frame cloud-cover-frame" style="background: var(--mp-tone-soft)" />
            <div class="pa-2">
              <div style="block-size: 2.6em; background: var(--mp-tone-soft); border-radius: 2px" />
              <div style="block-size: 0.78rem; inline-size: 58%; margin-block-start: 6px; background: var(--mp-tone-soft); border-radius: 2px" />
            </div>
          </div>
        </div>

        <div v-if="indexSeries.length" class="cloud-shelf-grid">
          <div v-for="item in indexSeries" :key="item.id" class="cloud-shelf-cell">
            <VCard class="h-100 d-flex flex-column cursor-pointer manga-card" hover @click="openSeriesDetail(item)">
              <div class="mp-cover-frame cloud-cover-frame">
                <VImg v-if="item.cover_url" :src="item.cover_url" :alt="item.title" cover height="100%">
                  <template #placeholder>
                    <div class="d-flex align-center justify-center fill-height">
                      <VIcon icon="mdi-book-image-outline" size="36" color="grey" />
                    </div>
                  </template>
                </VImg>
                <div v-else class="d-flex align-center justify-center fill-height">
                  <VIcon icon="mdi-book-image-outline" size="42" color="grey" />
                </div>
                <div class="cloud-cover-badges">
                  <span class="mp-speech-badge">
                    {{
                      item.picture_count > 0 && item.book_count === 1
                        ? `${item.picture_count} 页`
                        : `${item.book_count} 卷`
                    }}
                  </span>
                </div>
              </div>
              <div class="pa-2 flex-grow-1 d-flex flex-column">
                <div class="text-body-2 font-weight-bold cloud-card-title" :title="item.title">
                  {{ item.title }}
                </div>
                <div class="text-caption text-medium-emphasis text-truncate mt-1" :title="item.path">
                  {{ item.author || item.root_name }}
                  <span v-if="item.total_size" class="num"> · {{ formatSize(item.total_size) }}</span>
                </div>
                <div class="d-flex align-center gap-1 mt-auto pt-2">
                  <VBtn
                    size="x-small"
                    color="primary"
                    variant="tonal"
                    prepend-icon="mdi-book-open-page-variant-outline"
                    :disabled="!item.first_book_id"
                    @click.stop="openIndexedReader(item.first_book_id, item.first_book_cid)"
                  >
                    阅读
                  </VBtn>
                  <VSpacer />
                  <VBtn
                    size="x-small"
                    variant="text"
                    icon="mdi-image-edit-outline"
                    :title="item.cover_url ? '换封面' : '刮削封面'"
                    :aria-label="item.cover_url ? '换封面' : '刮削封面'"
                    :disabled="coverBusy"
                    @click.stop="pickCover(item)"
                  />
                  <VBtn
                    size="x-small"
                    variant="text"
                    icon="mdi-format-list-bulleted"
                    title="选卷"
                    aria-label="选卷"
                    @click.stop="openSeriesDetail(item)"
                  />
                </div>
              </div>
            </VCard>
          </div>
        </div>

        <VCard v-else-if="!loadingIndex" class="pa-8 text-center" variant="outlined">
          <div class="mp-empty-bubble mb-4">
            <VIcon icon="mdi-cloud-search-outline" size="22" class="me-1" />
            {{
              !indexConfig.dirs.length
                ? '尚未配置 115 漫画目录'
                : indexQuery || indexRootFilter
                  ? '没有符合条件的索引漫画'
                  : '还没有建立 115 漫画索引'
            }}
          </div>
          <div class="text-body-2 text-medium-emphasis mb-4">
            {{
              !indexConfig.dirs.length
                ? '请在“网盘目录”中浏览 115 文件夹，并将漫画文件夹设为漫画目录。'
                : '建立索引后，云书架与 3D 书架将直接读取本地索引，避免频繁请求 115。'
            }}
          </div>
          <VBtn
            v-if="!indexConfig.dirs.length"
            color="primary"
            prepend-icon="mdi-folder-cog-outline"
            @click="activeTab = 'browse'"
          >
            去配置漫画目录
          </VBtn>
          <VBtn
            v-else-if="!indexQuery && !indexRootFilter"
            color="primary"
            prepend-icon="mdi-database-refresh-outline"
            :loading="isIndexRunning"
            @click="triggerSync()"
          >
            立即建立索引
          </VBtn>
        </VCard>

        <div v-if="indexTotal > indexPageSize" class="d-flex justify-center mt-4">
          <VPagination v-model="indexPage" :length="Math.ceil(indexTotal / indexPageSize)" :total-visible="7" />
        </div>
      </div>

      <!-- Tab 2: 实时目录浏览与漫画目录配置 -->
      <div v-else>
        <VCard v-if="indexConfig.dirs.length" class="pa-3 mb-3" variant="tonal">
          <div class="d-flex flex-wrap align-center gap-2">
            <span class="text-caption font-weight-medium me-1">已配置漫画目录：</span>
            <VChip
              v-for="dir in indexConfig.dirs"
              :key="dir.cid"
              size="small"
              color="primary"
              variant="flat"
              closable
              prepend-icon="mdi-folder-star-outline"
              @click="jumpToConfiguredDir(dir)"
              @click:close="toggleMangaDir(dir)"
            >
              {{ dir.name }}
            </VChip>
          </div>
        </VCard>

        <VAlert v-if="indexDirty" type="info" variant="tonal" class="mb-3">
          <div class="d-flex flex-wrap align-center justify-space-between gap-2">
            <span>网盘名称已变更，更新索引后「索引书架」才会显示新名称。</span>
            <VBtn
              size="small"
              color="primary"
              variant="flat"
              prepend-icon="mdi-database-refresh-outline"
              :loading="isIndexRunning"
              :disabled="!indexConfig.dirs.length"
              @click="indexDirty = false; triggerSync()"
            >
              立即更新索引
            </VBtn>
          </div>
        </VAlert>
        <VCard variant="outlined">
          <div class="cloud-toolbar d-flex flex-wrap align-center justify-space-between gap-2 px-4 py-3">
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
            </div>
            <div class="d-flex flex-wrap align-center gap-2">
              <VBtn
                size="small"
                :color="isCurrentDirConfigured ? 'success' : 'primary'"
                :variant="isCurrentDirConfigured ? 'tonal' : 'flat'"
                :prepend-icon="isCurrentDirConfigured ? 'mdi-folder-check-outline' : 'mdi-folder-plus-outline'"
                @click="toggleCurrentDir"
              >
                {{ isCurrentDirConfigured ? '已设为漫画目录' : '设为漫画目录' }}
              </VBtn>
              <U115RenameDialog
                :key="currentCid"
                :cid="currentCid"
                :disabled="loadingFiles || !!restoreKey || !!error"
                @refresh="onCloudRenamed"
              />
              <VBtn
                variant="text"
                icon="mdi-refresh"
                size="small"
                aria-label="刷新目录"
                title="刷新目录"
                :loading="loadingFiles"
                @click="loadDirectory(currentCid, true)"
              />
            </div>
          </div>

          <div v-if="loadingFiles" class="pa-10 text-center">
            <VProgressCircular indeterminate color="info" size="36" class="mb-3" />
            <div class="text-body-2 text-medium-emphasis">正在读取 115 目录…</div>
          </div>

          <div v-else-if="!folders.length && !books.length" class="pa-6 text-center">
            <div class="mp-empty-bubble">
              <VIcon
                icon="mdi-folder-open-outline"
                size="22"
                class="me-1"
              />当前目录没有子文件夹或支持的漫画文件（zip/cbz/rar/cbr/pdf/图片）
            </div>
          </div>

          <VList v-else lines="one" class="cloud-files py-1">
            <VListItem
              v-for="folder in folders"
              :key="`dir-${folder.id}`"
              prepend-icon="mdi-folder-outline"
              :title="folder.name"
              @click="openFolder(folder)"
            >
              <template #append>
                <div class="d-flex align-center gap-1">
                  <VBtn
                    variant="text"
                    size="small"
                    :color="configuredCidSet.has(folder.id) ? 'success' : 'secondary'"
                    :prepend-icon="
                      configuredCidSet.has(folder.id) ? 'mdi-folder-check-outline' : 'mdi-folder-plus-outline'
                    "
                    @click.stop="toggleFolderDir(folder)"
                  >
                    {{ configuredCidSet.has(folder.id) ? '已添加' : '设为漫画目录' }}
                  </VBtn>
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

    <VDialog :model-value="!!coverTarget" :persistent="coverBusy" max-width="740" scrollable
      @update:model-value="value => { if (!value) coverTarget = null }">
      <VCard v-if="coverTarget">
        <VCardTitle class="text-truncate">选择封面 · {{ coverTarget.title }}</VCardTitle>
        <VCardText>
          <form class="d-flex align-center gap-2 mb-3" @submit.prevent="searchCovers">
            <VTextField v-model="coverKeyword" label="漫画名或别名" density="compact" hide-details :disabled="coverBusy" />
            <VBtn type="submit" :loading="coverSearching" :disabled="coverBusy || !coverKeyword.trim()">搜索</VBtn>
          </form>
          <p v-if="coverHint" role="status" class="mb-3">{{ coverHint }}</p>
          <VProgressLinear v-if="coverBusy" indeterminate />
          <div class="cover-options">
            <button v-for="candidate in coverCandidates" :key="`${candidate.source}:${candidate.id}`"
              type="button" :disabled="coverBusy" @click="applyCover(candidate)">
              <VImg :src="candidate.cover_url || undefined" :aspect-ratio="2/3" />
              <strong class="d-block text-truncate">{{ candidate.title_zh || candidate.title }}</strong>
              <small>{{ candidate.source }} · {{ candidate.year || '年份未知' }}</small>
            </button>
          </div>
        </VCardText>
        <VCardActions>点击图片仅替换封面<VSpacer /><VBtn :disabled="coverBusy" @click="coverTarget = null">取消</VBtn></VCardActions>
      </VCard>
    </VDialog>

    <!-- 索引系列选卷弹窗 -->
    <VDialog v-model="detailDialog" max-width="640" scrollable>
      <VCard v-if="detailLoading && !detailSeries" class="pa-8 text-center" role="status">正在读取 115 索引…</VCard>
      <VCard v-else-if="detailSeries">
        <VCardTitle class="d-flex align-center justify-space-between">
          <span class="text-truncate">{{ detailSeries.title }}</span>
          <VBtn icon="mdi-close" variant="text" size="small" @click="detailDialog = false" />
        </VCardTitle>
        <VCardSubtitle class="pb-2">
          {{ detailSeries.path }}
        </VCardSubtitle>
        <div v-if="detailSeries.cover_url" class="mp-cover-frame ma-3" style="inline-size: 96px">
          <VImg :src="detailSeries.cover_url" cover height="100%" />
        </div>
        <VDivider />
        <VCardText class="pa-0">
          <div v-if="detailLoading" class="pa-8 text-center">
            <VProgressCircular indeterminate color="primary" />
          </div>
          <VList v-else-if="detailItems.length" lines="one">
            <VListItem
              v-for="vol in detailItems"
              :key="`${vol.cid}-${vol.id}`"
              :prepend-icon="vol.kind === 'pictures' ? 'mdi-image-multiple-outline' : 'mdi-book-open-outline'"
              :title="vol.name"
              :subtitle="formatSize(vol.size)"
              @click="openIndexedReader(vol.id, vol.cid)"
            >
              <template #append>
                <div class="d-flex align-center gap-1">
                  <VBtn
                    size="small"
                    variant="text"
                    color="primary"
                    prepend-icon="mdi-download"
                    :loading="restoreKey === `idx-${vol.id}`"
                    :disabled="Boolean(restoreKey)"
                    @click.stop="restoreIndexedItem(vol)"
                  >
                    取回
                  </VBtn>
                  <VIcon icon="mdi-chevron-right" size="18" class="text-medium-emphasis" />
                </div>
              </template>
            </VListItem>
          </VList>
          <div v-else class="pa-8 text-center"><span class="mp-empty-bubble">暂无卷话记录</span></div>
        </VCardText>
      </VCard>
    </VDialog>

    <!-- 索引与定时/防风控设置弹窗 -->
    <VDialog v-model="configDialog" max-width="580" scrollable>
      <VCard>
        <VCardTitle class="d-flex align-center justify-space-between">
          <span>115 漫画目录与索引设置</span>
          <VBtn icon="mdi-close" variant="text" size="small" @click="configDialog = false" />
        </VCardTitle>
        <VDivider />
        <VCardText>
          <div class="text-subtitle-2 mb-2">已配置的漫画目录</div>
          <div v-if="configDraft.dirs.length" class="d-flex flex-column gap-2 mb-4">
            <div
              v-for="dir in configDraft.dirs"
              :key="dir.cid"
              class="d-flex align-center justify-space-between pa-2 rounded border"
            >
              <div class="text-truncate me-2">
                <div class="text-body-2 font-weight-medium text-truncate">{{ dir.name }}</div>
                <div class="text-caption text-medium-emphasis text-truncate">
                  {{ dir.path || '/' }} · CID {{ dir.cid }}
                </div>
              </div>
              <VBtn
                icon="mdi-delete-outline"
                size="small"
                variant="text"
                color="error"
                aria-label="移除目录"
                @click="removeDraftDir(dir.cid)"
              />
            </div>
          </div>
          <VAlert v-else type="info" variant="tonal" class="mb-4">
            暂未添加目录，请切换到“网盘目录”标签点击“设为漫画目录”。
          </VAlert>

          <VDivider class="mb-3" />
          <div class="text-subtitle-2 mb-2">每日定时更新</div>
          <VSwitch
            v-model="configDraft.auto_enabled"
            label="每天定时自动更新 115 索引（每天最多触发一次）"
            color="primary"
            density="compact"
            class="mb-2"
          />
          <VRow dense class="mb-3">
            <VCol cols="6">
              <VTextField
                v-model.number="configDraft.hour"
                type="number"
                min="0"
                max="23"
                label="更新小时 (0-23)"
                density="compact"
                variant="outlined"
                :disabled="!configDraft.auto_enabled"
              />
            </VCol>
            <VCol cols="6">
              <VTextField
                v-model.number="configDraft.minute"
                type="number"
                min="0"
                max="59"
                label="更新分钟 (0-59)"
                density="compact"
                variant="outlined"
                :disabled="!configDraft.auto_enabled"
              />
            </VCol>
          </VRow>

          <VDivider class="mb-3" />
          <div class="text-subtitle-2 mb-2">防风控参数</div>
          <VRow dense>
            <VCol cols="6">
              <VTextField
                v-model.number="configDraft.request_delay_ms"
                type="number"
                min="300"
                max="10000"
                step="100"
                label="目录请求间隔 (毫秒)"
                hint="建议 1000~2000ms，自动叠加随机抖动"
                density="compact"
                variant="outlined"
              />
            </VCol>
            <VCol cols="6">
              <VTextField
                v-model.number="configDraft.max_depth"
                type="number"
                min="1"
                max="10"
                label="最大递归深度"
                hint="单次最多请求 500 个目录，连续失败自动熔断"
                density="compact"
                variant="outlined"
              />
            </VCol>
          </VRow>
        </VCardText>
        <VDivider />
        <VCardActions class="pa-3">
          <VBtn variant="text" @click="configDialog = false">取消</VBtn>
          <VSpacer />
          <VBtn variant="tonal" :loading="savingConfig" @click="saveConfig(false)">仅保存</VBtn>
          <VBtn color="primary" :loading="savingConfig" :disabled="!configDraft.dirs.length" @click="saveConfig(true)">
            保存并更新索引
          </VBtn>
        </VCardActions>
      </VCard>
    </VDialog>

    <!-- 直接打开 3D 书架并默认展示 115 本地索引 -->
    <GlobalShelfOverlay v-if="show3D" initial-source="115" @close="show3D = false" />
  </div>
</template>

<style scoped>
.cloud-summary {
  border-top: var(--mp-thin-border);
  padding-block-start: 8px;
}
.cloud-qr {
  max-width: 100%;
  border: 2px solid #111;
}
.cloud-qr img {
  display: block;
  max-width: 100%;
  height: auto;
}
.cloud-toolbar {
  border-bottom: var(--mp-frame-border);
  background: var(--mp-tone-soft), var(--mp-paper);
}
.cloud-shelf-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
  gap: 14px;
}
.cloud-shelf-cell {
  min-width: 0;
}
.cloud-cover-frame {
  position: relative;
}
.cloud-cover-badges {
  position: absolute;
  inset-block-start: 6px;
  inset-inline-end: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.cloud-card-title {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  line-height: 1.3;
  min-height: 2.6em;
}
@media (max-width: 600px) {
  .cloud-shelf-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
}
.cloud-cover {
  display: grid;
  place-items: center;
  height: 210px;
  background: var(--mp-tone-soft), var(--mp-paper);
}
.cloud-cover :deep(.v-img) { width: 100%; max-height: 210px; }
.cover-options {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fill, minmax(min(120px, 45%), 1fr));
}
.cover-options button { min-width: 0; padding: 4px; border: var(--mp-thin-border); }
.cover-options button:is(:hover, :focus-visible) { outline: 2px solid currentColor; }
.cloud-index-card {
  cursor: pointer;
  border-block-start: var(--mp-frame-border);
  overflow-wrap: anywhere;
}
.cloud-actions {
  background: var(--mp-hatch-soft), var(--mp-paper);
}
.cloud-index-card:is(:hover, :focus-within) .cloud-actions {
  background: var(--mp-tone), var(--mp-paper-alt);
}
.cloud-files .v-list-item + .v-list-item {
  border-top: var(--mp-thin-border);
}
@media (max-width: 600px) {
  .cloud-files .v-list-item {
    grid-template-areas: 'prepend content' 'append append';
    grid-template-columns: auto minmax(0, 1fr);
    row-gap: 4px;
    padding-block: 8px;
  }
  .cloud-files :deep(.v-list-item__append) {
    justify-self: end;
  }
}
</style>
