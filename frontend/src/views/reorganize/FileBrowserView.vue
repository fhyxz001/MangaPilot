<script lang="ts" setup>
import api from '@/api'
import { mangaU115Api } from '@/api/mangaU115'
import { listDownloadDirectories, listStorageOptions } from '@/api/storage'
import type { DownloadDirectory, FileItem, StorageOption } from '@/api/types'
import FileBrowser from '@/components/filebrowser/FileBrowser.vue'
import { useUserStore } from '@/stores'
import { resolveStorageReference, storageReference } from '@/utils/storage'

const endpoints = {
  list: {
    url: '/storage/list?sort={sort}',
    method: 'post',
  },
  mkdir: {
    url: '/storage/mkdir?name={name}',
    method: 'post',
  },
  delete: {
    url: '/storage/delete',
    method: 'post',
  },
  download: {
    url: '/storage/download',
    method: 'post',
  },
  image: {
    url: '/storage/image',
    method: 'post',
  },
  rename: {
    url: '/storage/rename?new_name={newname}',
    method: 'post',
  },
}

// 所有存储
const storages = ref<StorageOption[]>([])
const storageReferences = computed(() => storages.value.map(storageReference))
const { t } = useI18n()
const user = useUserStore()
const localId = computed(() => resolveStorageReference(storages.value, 'local'))
const cloudId = ref<string>()
const directories = ref<DownloadDirectory[]>([])

// 当前文件项
const operItem = ref<FileItem | undefined>(undefined)

// fileid的堆栈
const itemstack = ref<FileItem[]>([])

/** 将下载目录归并到共同入口，兼容 Windows 路径分隔符。 */
function findCommonPath(paths: string[]): string {
  let commonPath
  if (!paths || paths.length === 0) {
    commonPath = '/'
  } else if (paths.length === 1) {
    commonPath = paths[0]
    commonPath = commonPath.replace(/\\/g, '/')
  } else {
    const normalizedPaths = paths.map(path => path.replace(/\\/g, '/'))
    const splitPaths = normalizedPaths.map(path => path.split('/'))
    const commonParts: string[] = []
    for (let i = 0; i < splitPaths[0].length; i++) {
      const part = splitPaths[0][i]
      if (splitPaths.every(pathParts => pathParts[i] === part)) {
        commonParts.push(part)
      } else {
        break
      }
    }
    commonPath = commonParts.join('/')
  }

  if (!commonPath.endsWith('/')) {
    commonPath += '/'
  }

  if (commonPath.includes(':')) {
    commonPath = commonPath.replace('\\', '/')
  }

  return commonPath
}

const STORAGE_KEY = 'fileBrowserView.activeStorage'

/** 文件浏览器初始存储与路径入口。 */
interface BrowserInitialParams {
  storage: string
  path: string
  name: string
}

/** 从可用存储和下载目录中选择初始入口，未配置有效目录时回退到存储根路径。 */
function determineBrowserInitialParams(preferred: string): BrowserInitialParams {
  const isAvailable = (storage: string) => storageReferences.value.includes(storage)
  const buckets = directories.value.reduce<Map<string, string[]>>((dict, item) => {
    const storage = resolveStorageReference(storages.value, item.storage || 'local')
    // filter out directories whose storage is not available
    if (!isAvailable(storage)) {
      return dict
    }
    if (item.download_path == undefined) {
      return dict
    }
    if (!dict.has(storage)) {
      dict.set(storage, [item.download_path])
    } else {
      dict.get(storage)!.push(item.download_path)
    }
    return dict
  }, new Map())

  // 明确选择的存储即使没有下载目录，也应打开其根目录而不是其他盘的下载目录。
  let storage = resolveStorageReference(storages.value, preferred)
  if (!isAvailable(storage)) {
    storage = Array.from(buckets.entries()).reduce<[string, string[]]>(
      (prev, curr) => {
        return curr[1].length > prev[1].length ? curr : prev
      },
      [localId.value, []],
    )[0]
  }

  const path = findCommonPath(buckets.get(storage) ?? [])
  return {
    storage,
    path,
    name: path.split('/').filter(Boolean).pop() ?? '/',
  }
}

/** 快捷入口与存储菜单共用路径栈；再次点击当前盘不重置目录。 */
function openStorage(reference: string) {
  const entry = determineBrowserInitialParams(reference)
  if (operItem.value?.storage === entry.storage) return
  pathChanged({ type: 'dir', ...entry })
}

let loadVersion = 0
/** 文件管理会被缓存；从扫码页返回时重新获取实例，不覆盖仍然有效的浏览位置。 */
async function loadStorages() {
  const version = ++loadVersion
  const [options, paths, status] = await Promise.all([
    listStorageOptions().catch(() => undefined),
    listDownloadDirectories().catch(() => []),
    user.superUser ? mangaU115Api.status().catch(() => undefined) : undefined,
  ])
  if (version !== loadVersion) return
  if (!options && operItem.value) return
  const available = options ?? []
  const local = available.find(item => item.type === 'local') ?? { type: 'local', name: t('storage.local') }
  // 授权接口只管理第一组 115；不要把其他已配置账号误当成云书架账号。
  const first = available.find(item => item.type === 'u115')
  cloudId.value = first && status?.connected !== false ? storageReference(first) : undefined
  storages.value = [
    local,
    ...available.filter(item => item !== local && !(item === first && status?.connected === false)),
  ]
  directories.value = paths
  if (!operItem.value || !storageReferences.value.includes(operItem.value.storage)) {
    openStorage(localStorage.getItem(STORAGE_KEY) || '')
  }
}

/** 对齐目录尾部分隔符，以保留同一目录已有的云盘身份。 */
function directoryPath(path: string) {
  let end = path.length
  while (end > 1 && path[end - 1] === '/') end -= 1
  return path.slice(0, end) || '/'
}

/** 切换当前路径并同步存储偏好及面包屑路径栈。 */
function pathChanged(item: FileItem, treeAncestors: FileItem[] = []) {
  // save storage to localStorage
  if (operItem.value && item.storage !== operItem.value.storage) {
    localStorage.setItem(STORAGE_KEY, item.storage)
  }

  // 路径栈表示当前路径的祖先，不是点击历史；树可以直接跳过任意中间层。
  const knownItems = new Map(
    [...itemstack.value, ...treeAncestors]
      .filter(ancestor => ancestor.storage === item.storage)
      .map(ancestor => [directoryPath(ancestor.path), ancestor]),
  )
  const root = knownItems.get('/') ?? { storage: item.storage, type: 'dir', name: '/', path: '/', fileid: 'root' }
  const ancestors: FileItem[] = [
    item.path === '/' ? { ...item, type: 'dir', name: '/', fileid: item.fileid || 'root' } : root,
  ]
  const segments = item.path.split('/').filter(Boolean)
  const prefix = item.path.startsWith('/') ? '/' : ''
  segments.forEach((name, index) => {
    const path = prefix + segments.slice(0, index + 1).join('/') + '/'
    ancestors.push(
      index === segments.length - 1
        ? item
        : (knownItems.get(directoryPath(path)) ?? {
            storage: item.storage,
            type: 'dir',
            name,
            path,
          }),
    )
  })
  operItem.value = item
  itemstack.value = ancestors
}

let inactive = false
onMounted(loadStorages)
onDeactivated(() => {
  inactive = true
  loadVersion++
})
onActivated(() => {
  if (inactive) void loadStorages()
  inactive = false
})
</script>

<template>
  <div class="file-browser-page">
    <div v-if="operItem && (user.superUser || cloudId)" class="d-flex gap-2 mb-2">
      <VBtn
        size="small"
        prepend-icon="mdi-harddisk"
        :variant="operItem.storage === localId ? 'flat' : 'tonal'"
        :aria-pressed="operItem.storage === localId"
        @click="openStorage(localId)"
        >{{ t('storage.local') }}</VBtn
      >
      <VBtn
        size="small"
        prepend-icon="mdi-cloud-outline"
        :variant="operItem.storage === cloudId ? 'flat' : 'tonal'"
        :aria-pressed="operItem.storage === cloudId"
        :to="cloudId ? undefined : '/manga/115'"
        :append-icon="cloudId ? undefined : 'mdi-open-in-new'"
        @click="cloudId && openStorage(cloudId)"
        >{{ t('storage.u115') }}</VBtn
      >
    </div>
    <FileBrowser
      v-if="operItem"
      :storages="storages"
      :tree="false"
      :itemstack="itemstack"
      :endpoints="endpoints"
      :axios="api"
      :item="operItem"
      @pathchanged="pathChanged"
    />
  </div>
</template>

<style lang="scss" scoped>
.file-browser-page {
  position: relative;
  // 主卡片的圆角阴影需延伸到页面留白，列表滚动由卡片内部约束。
  overflow: visible;
  block-size: 100%;
}
</style>
