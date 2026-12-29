<script lang="ts" setup>
import type { NativeStandaloneMenuBinding } from '@/native/standalone'
import { useToast } from 'vue-toastification'
import api, { getApiErrorMessage } from '@/api'
import { listTransferDirectories, saveStorageInstances } from '@/api/storage'
import type { StorageConf, TransferDirectoryConf } from '@/api/types'
import DirectoryCard from '@/components/cards/DirectoryCard.vue'
import StorageCard from '@/components/cards/StorageCard.vue'
import { useI18n } from 'vue-i18n'
import { useSilentSettingRefresh } from '@/composables/useSilentSettingRefresh'
import { useStorageOptions } from '@/composables/useStorageOptions'
import { openSharedDialog } from '@/composables/useSharedDialog'
import { createStorageId, findStorage, storageReference } from '@/utils/storage'

const { t } = useI18n()
const { catalog: storageCatalog, loadStorageCatalog } = useStorageOptions()

const props = defineProps({
  active: {
    type: Boolean,
    default: true,
  },
})

// 拖拽排序按需加载，避免设置框架预加载目录页时带上交互依赖。
const Draggable = defineAsyncComponent(() => import('vuedraggable').then(module => module.default))
const StorageCustomConfigDialog = defineAsyncComponent(
  () => import('@/components/dialog/StorageCustomConfigDialog.vue'),
)

// 所有下载目录
const directories = ref<TransferDirectoryConf[]>([])

// 所有存储
const storages = ref<StorageConf[]>([])
const storageSaving = ref(false)
const storagesLoaded = ref(false)
let storageReadGeneration = 0

const directorySaveError = ref<string | null>(null)

// 提示框
const $toast = useToast()

// 只有本地存储保持单实例，其他提供方可重复添加。
const storageOptions = computed(() => {
  return storageCatalog.value
    .filter(item => item.type !== 'local' || !storages.value.some(storage => storage.type === 'local'))
    .map(item => ({
      title: item.name_i18n || item.name,
      value: item.type,
    }))
})

// 移动结束
function orderDirectoryCards() {
  // 更新所有目录的优先级
  directories.value.forEach((item, index) => {
    item.priority = index
  })
}

/** 首次加载完整配置，后续刷新只合并凭据，保留名称、排序和删除草稿。 */
async function loadStorages() {
  const generation = ++storageReadGeneration
  try {
    const result = await api.get<{ value?: StorageConf[] }>('system/setting/Storages')
    if (generation !== storageReadGeneration) return
    const latest = result.value ?? []
    if (!storagesLoaded.value) {
      storages.value = latest
      storagesLoaded.value = true
    } else {
      storages.value = storages.value.map(storage => {
        const saved = findStorage(latest, storageReference(storage))
        return saved ? { ...storage, config: saved.config } : storage
      })
    }
  } catch (error) {
    console.log(error)
  }
}

/** 保存元数据并使用服务端身份回读；不提交可能已过期的连接凭据。 */
async function persistStorages(candidate: StorageConf[]): Promise<boolean> {
  if (storageSaving.value || !storagesLoaded.value) return false
  storageSaving.value = true
  try {
    const saved = await saveStorageInstances(
      candidate.map(storage => ({
        id: storageReference(storage),
        type: storage.type,
        name: storage.name,
      })),
    )
    storages.value = saved.map(storage => ({ ...findStorage(candidate, storageReference(storage)), ...storage }))
    await loadStorages()
    $toast.success(t('setting.directory.storageSaveSuccess'))
    return true
  } catch (error) {
    console.log(error)
    $toast.error(t('setting.directory.storageSaveFailed'))
    return false
  } finally {
    storageSaving.value = false
  }
}

/** 显式保存当前卡片草稿，防止点击事件被误当作候选配置。 */
async function saveStorages(): Promise<void> {
  await persistStorages(storages.value)
}

/** 卡片只修改当前名称草稿，实例身份与提供方类型保持不变。 */
function renameStorage(storage: StorageConf, name: string): void {
  if (!storageSaving.value && name.trim()) storage.name = name.trim()
}

// 查询目录
async function loadDirectories(options: { rethrow?: boolean } = {}) {
  try {
    directories.value = await listTransferDirectories()
  } catch (error) {
    console.log(error)
    if (options.rethrow) throw error
  }
}

// 保存目录
async function saveDirectories() {
  orderDirectoryCards()
  directorySaveError.value = null
  try {
    const names = directories.value.map(item => item.name)
    if (new Set(names).size !== names.length) {
      $toast.error(t('setting.directory.duplicateDirectoryName'))
      return
    }
    await api.post('system/setting/Directories', directories.value, { feedback: 'silent' })
    // 服务端负责把稳定 ID 解析为当前规范路径，成功后必须以回读快照替换本地草稿。
    await loadDirectories({ rethrow: true })
    $toast.success(t('setting.directory.directorySaveSuccess'))
  } catch (error) {
    console.log(error)
    const message = getApiErrorMessage(error) || t('setting.directory.directorySaveFailed')
    directorySaveError.value = message
    $toast.error(message)
  }
}

// 添加媒体库目录
function addDirectory() {
  let name = `${t('setting.directory.defaultDirName')}${directories.value.length + 1}`
  while (directories.value.some(item => item.name === name)) {
    name = `${t('setting.directory.defaultDirName')}${
      parseInt(name.split(t('setting.directory.defaultDirName'))[1]) + 1
    }`
  }
  directories.value.push({
    name: name,
    storage: 'local',
    download_path: '',
    priority: -1,
    monitor_type: '',
    media_type: '',
    media_category: '',
    media_category_id: null,
    transfer_type: '',
  })
  orderDirectoryCards()
}

// 移除媒体库目录
function removeDirectory(directory: TransferDirectoryConf) {
  const index = directories.value.indexOf(directory)
  if (index > -1) {
    directories.value.splice(index, 1)
  }
}

/** 回写目录卡片编辑后的下载与媒体库路径。 */
function updateDirectoryPaths(directory: TransferDirectoryConf, value?: { download?: string; library?: string }) {
  directory.download_path = value?.download
  directory.library_path = value?.library
}

/** 在父页面持有的目录草稿上应用卡片的显式字段补丁。 */
function applyDirectoryPatch(directory: TransferDirectoryConf, patch: Partial<TransferDirectoryConf>): void {
  Object.assign(directory, patch)
}

/** 新实例先保存身份再显示；自定义类型在首次持久化前确认。 */
async function addStorage(storageType = 'custom'): Promise<void> {
  if (
    !storagesLoaded.value ||
    storageSaving.value ||
    (storageType === 'local' && storages.value.some(item => item.type === 'local'))
  )
    return
  const baseName =
    storageCatalog.value.find(item => item.type === storageType)?.name_i18n || t(`storage.${storageType}`)
  let name = baseName
  let ordinal = 1
  while (storages.value.some(item => item.name === name)) name = `${baseName} ${++ordinal}`
  let id = storageType === 'local' ? 'local' : createStorageId()
  while (storages.value.some(item => storageReference(item) === id)) id = createStorageId()
  const storage: StorageConf = { id, name, type: storageType, config: {} }
  if (storageType === 'custom') {
    storage.type = `custom${storages.value.length + 1}`
    const controller = openSharedDialog(
      StorageCustomConfigDialog,
      { storage, allowTypeEdit: true },
      {
        done: async (confirmed: StorageConf) => {
          if (storageSaving.value) return
          controller.updateProps({ saving: true })
          const saved = await persistStorages([
            ...storages.value,
            { ...storage, name: confirmed.name, type: confirmed.type },
          ])
          if (saved) controller.close()
          else controller.updateProps({ saving: false })
        },
      },
      { closeOn: ['close'] },
    )
    return
  }
  await persistStorages([...storages.value, storage])
}

/** 删除当前草稿项，提交成功之前保留服务端配置。 */
function removeStorage(storage: StorageConf) {
  if (storageSaving.value) return
  const targetRef = storageReference(storage)
  const index = storages.value.findIndex(item => item === storage || storageReference(item) === targetRef)
  if (index > -1) {
    storages.value.splice(index, 1)
  }
}

/** 并行加载目录页所属数据，存储刷新保留本地元数据草稿。 */
async function loadPageData() {
  await Promise.all([
    loadDirectories(),
    loadStorages(),
    loadStorageCatalog(),
  ])
}

// 加载数据
onMounted(() => {
  loadPageData()
})

useSilentSettingRefresh(loadPageData, {
  active: computed(() => props.active),
})
/** 添加存储菜单保留原可用类型与末尾自定义入口的顺序。 */
const nativeAddStorageMenu = computed<NativeStandaloneMenuBinding>(() => ({
  key: 'add-storage',
  title: t('setting.directory.storage'),
  items: action => [
    ...storageOptions.value.map(item =>
      action(item.value, { title: item.title, invoke: () => addStorage(item.value) }),
    ),
    action('custom', { title: t('storage.custom'), invoke: () => addStorage('custom') }),
  ],
}))
</script>

<template>
  <VRow>
    <VCol cols="12">
      <VCard>
        <VCardItem>
          <VCardTitle>{{ t('setting.directory.storage') }}</VCardTitle>
          <VCardSubtitle>{{ t('setting.directory.storageDesc') }}</VCardSubtitle>
          <template v-if="storagesLoaded" #append>
            <span class="mp-setting-count">{{ storages.length }}</span>
          </template>
        </VCardItem>
        <VCardText>
          <Draggable
            v-if="storages.length"
            v-model="storages"
            handle=".cursor-move"
            :item-key="storageReference"
            :disabled="storageSaving"
            tag="div"
            :component-data="{ 'class': 'grid gap-3 grid-app-card' }"
          >
            <template #item="{ element }">
              <StorageCard
                :storage="element"
                :disabled="storageSaving"
                @close="removeStorage(element)"
                @rename="renameStorage(element, $event)"
                @done="loadStorages"
              />
            </template>
          </Draggable>
          <div v-else-if="storagesLoaded" class="mp-setting-empty">
            <VIcon icon="mdi-harddisk" size="18" />
            <span>{{ t('common.noData') }}</span>
          </div>
        </VCardText>
        <div class="mp-setting-card-footer">
          <VForm @submit.prevent="() => {}">
            <div class="mp-setting-toolbar">
              <div class="mp-setting-toolbar__group">
                <VBtn
                  type="submit"
                  class="mp-setting-toolbar__primary"
                  :loading="storageSaving"
                  :disabled="storageSaving || !storagesLoaded"
                  prepend-icon="mdi-content-save"
                  @click="saveStorages()"
                >
                  {{ t('common.save') }}
                </VBtn>
                <VBtn
                  color="success"
                  variant="tonal"
                  :aria-label="t('common.add')"
                  :disabled="storageSaving || !storagesLoaded"
                >
                  <VIcon icon="mdi-plus" />
                  <VMenu activator="parent" close-on-content-click :native-menu="nativeAddStorageMenu">
                    <VList>
                      <VListItem v-for="item in storageOptions" :key="item.value" @click="addStorage(item.value)">
                        <VListItemTitle>{{ item.title }}</VListItemTitle>
                      </VListItem>
                      <VListItem @click="addStorage('custom')">
                        <VListItemTitle>{{ t('storage.custom') }}</VListItemTitle>
                      </VListItem>
                    </VList>
                  </VMenu>
                </VBtn>
              </div>
            </div>
          </VForm>
        </div>
      </VCard>
    </VCol>
  </VRow>
  <VRow>
    <VCol cols="12">
      <VCard>
        <VCardItem>
          <VCardTitle>{{ t('setting.directory.directory') }}</VCardTitle>
          <VCardSubtitle>{{ t('setting.directory.directoryDesc') }}</VCardSubtitle>
          <template #append>
            <span class="mp-setting-count">
              {{ directories.length }}
            </span>
          </template>
        </VCardItem>
        <VCardText>
          <VAlert
            v-if="directorySaveError"
            type="error"
            variant="tonal"
            class="mb-4"
            data-testid="directory-save-error"
          >
            {{ directorySaveError }}
          </VAlert>
          <Draggable
            v-if="directories.length"
            v-model="directories"
            handle=".cursor-move"
            item-key="pri"
            tag="div"
            @end="orderDirectoryCards"
            :component-data="{ 'class': 'grid gap-3 grid-directory-card items-start' }"
          >
            <template #item="{ element }">
              <DirectoryCard
                :directory="element"
                :storages="storages"
                @update:directory="applyDirectoryPatch(element, $event)"
                @update:modelValue="updateDirectoryPaths(element, $event)"
                @close="removeDirectory(element)"
              />
            </template>
          </Draggable>
          <div v-else class="mp-setting-empty">
            <VIcon icon="mdi-folder-plus-outline" size="18" />
            <span>{{ t('common.noData') }}</span>
          </div>
        </VCardText>
        <div class="mp-setting-card-footer">
          <VForm @submit.prevent="() => {}">
            <div class="mp-setting-toolbar">
              <div class="mp-setting-toolbar__group">
                <VBtn
                  type="submit"
                  class="mp-setting-toolbar__primary"
                  prepend-icon="mdi-content-save"
                  @click="saveDirectories"
                >
                  {{ t('common.save') }}
                </VBtn>
                <VBtn color="success" variant="tonal" :aria-label="t('common.add')" @click="addDirectory">
                  <VIcon icon="mdi-plus" />
                </VBtn>
              </div>
            </div>
          </VForm>
        </div>
      </VCard>
    </VCol>
  </VRow>
</template>

