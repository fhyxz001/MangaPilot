<script setup lang="ts">
import { useToast } from 'vue-toastification'
import api, { isApiBusinessFailure, isApiResponse } from '@/api'
import { doneNProgress, startNProgress } from '@/api/nprogress'
import { listDownloadDirectories } from '@/api/storage'
import type { DownloadDirectory, DownloaderConf, TorrentInfo } from '@/api/types'
import { formatFileSize } from '@/@core/utils/formatters'
import { VCardTitle, VChip } from 'vuetify/lib/components/index.mjs'
import { useI18n } from 'vue-i18n'
import {
  buildDownloadDirectoryOptions,
  filterDownloadDirectoryOption,
  toDownloadDirectoryValue,
} from '@/utils/downloadDirectory'
import type { DownloadDirectoryOption } from '@/utils/downloadDirectory'
import { useConfirm } from '@/composables/useConfirm'

interface DownloadAddedData {
  requires_confirmation?: boolean
}

// 多语言支持
const { t } = useI18n()

// 输入参数：保留 title/torrent；media/musicType 为旧调用兼容占位，不再参与下载。
const props = defineProps({
  title: String,
  media: Object,
  torrent: Object as PropType<TorrentInfo>,
  musicType: String,
})

// 定义成功和失败事件
const emit = defineEmits(['done', 'error', 'close'])

// 提示框
const $toast = useToast()
const createConfirm = useConfirm()

// 选择的下载器
const selectedDownloader = ref<string | null>(null)

// 选择的保存目录
const selectedDirectory = ref<string | null>(null)

// 下载器
const downloaders = ref<Array<Pick<DownloaderConf, 'name' | 'type'>>>([])

// 所有目录设置
const directories = ref<DownloadDirectory[]>([])

// 是否正在加载
const loading = ref(false)

// 计算按钮图标
const icon = computed(() => (loading.value ? 'mdi-progress-download' : 'mdi-download'))

// 计算按钮文字
const buttonText = computed(() =>
  loading.value ? t('dialog.addDownload.downloading') : t('dialog.addDownload.startDownload'),
)

// 下载确认副标题，未传媒体标题时回退到种子标题。
const dialogSubtitle = computed(() => {
  const siteName = props.torrent?.site_name?.trim()
  const displayTitle = props.title?.trim() || props.torrent?.title?.trim()

  return [siteName, displayTitle].filter(Boolean).join(' - ')
})

// 加载目录设置
async function loadDirectories() {
  try {
    directories.value = await listDownloadDirectories()
  } catch (error) {
    console.log(error)
  }
}

// 保存目录下拉项：Vuetify 的 title 固定为路径，别名标签只在列表项插槽里展示，避免输入框被标签污染
const targetDirectories = computed(() => buildDownloadDirectoryOptions(directories.value))

// VCombobox 选中选项时回传整个对象，这里归一为路径字符串；自由输入和追加子路径保持原样
const selectedDirectoryModel = computed({
  get: () => selectedDirectory.value,
  set: (value: string | DownloadDirectoryOption | null) => {
    selectedDirectory.value = toDownloadDirectoryValue(value)
  },
})

// 调用API查询下载器设置
async function loadDownloaderSetting() {
  try {
    downloaders.value = await api.get<
      Array<Pick<DownloaderConf, 'name' | 'type'>>,
      Array<Pick<DownloaderConf, 'name' | 'type'>>
    >('download/clients')
  } catch (error) {
    console.log(error)
  }
}

// 下载器可选项
const downloaderOptions = computed(() => {
  return downloaders.value.map(item => ({
    title: item.name,
    value: item.name,
  }))
})

// 添加下载
async function addDownload() {
  startNProgress()
  loading.value = true
  try {
    const payload: {
      downloader: string | null
      allow_unrecognized?: boolean
      save_path: string | null
      torrent_in: TorrentInfo | undefined
    } = {
      torrent_in: props.torrent,
      downloader: selectedDownloader.value,
      save_path: selectedDirectory.value,
    }

    const endpoint = 'download/add'

    try {
      await api.post<null>(endpoint, payload, { feedback: 'silent' })
    } catch (error) {
      if (
        !isApiBusinessFailure(error) ||
        !isApiResponse<DownloadAddedData>(error.payload) ||
        error.payload.data?.requires_confirmation !== true
      ) {
        throw error
      }

      const confirmed = await createConfirm({
        type: 'warn',
        title: t('dialog.addDownload.unrecognizedTitle'),
        content: t('dialog.addDownload.unrecognizedContent'),
        confirmText: t('dialog.addDownload.continueDownload'),
      })
      if (!confirmed) return

      payload.allow_unrecognized = true
      await api.post<null>(endpoint, payload, { feedback: 'silent' })
    }

    // 添加下载成功
    $toast.success(
      t('dialog.addDownload.downloadSuccess', { site: props.torrent?.site_name, title: props.torrent?.title }),
    )
    // 下载成功，返回链接
    emit('done', props.torrent?.enclosure)
  } catch (error) {
    console.error(error)
    const message = error instanceof Error ? error.message : String(error)
    $toast.error(
      t('dialog.addDownload.downloadFailed', {
        site: props.torrent?.site_name,
        title: props.torrent?.title,
        message,
      }),
    )
    emit('error', message)
  } finally {
    loading.value = false
    doneNProgress()
  }
}

onMounted(() => {
  loadDirectories()
  loadDownloaderSetting()
})
</script>
<template>
  <VDialog max-width="35rem" scrollable>
    <VCard>
      <VCardItem class="py-2">
        <template #prepend>
          <VIcon icon="mdi-monitor-arrow-down-variant" class="me-2" />
        </template>
        <VCardTitle>{{ t('dialog.addDownload.confirmDownload') }}</VCardTitle>
        <VCardSubtitle>{{ dialogSubtitle }}</VCardSubtitle>
      </VCardItem>
      <VDialogCloseBtn @click="emit('close')" />
      <VDivider />
      <VCardText>
        <VList lines="one">
          <VListItem>
            <template #prepend>
              <VIcon icon="mdi-web"></VIcon>
            </template>
            <VListItemTitle>
              <span class="whitespace-break-spaces me-2">{{ torrent?.title }}</span>
              <span class="text-green-700 ms-2 text-sm">↑{{ torrent?.seeders }}</span>
              <span class="text-orange-700 ms-2 text-sm">↓{{ torrent?.peers }}</span>
            </VListItemTitle>
          </VListItem>
          <VListItem v-if="torrent?.description">
            <template #prepend>
              <VIcon icon="mdi-subtitles-outline"></VIcon>
            </template>
            <VListItemTitle>
              <span class="text-body-2 whitespace-break-spaces">{{ torrent?.description }}</span>
            </VListItemTitle>
          </VListItem>
          <VListItem v-if="torrent?.size">
            <template #prepend>
              <VIcon icon="mdi-database"></VIcon>
            </template>
            <VListItemTitle>
              <span class="text-body-2">
                <VChip variant="tonal" label>
                  {{ formatFileSize(torrent?.size || 0) }}
                </VChip>
              </span>
            </VListItemTitle>
          </VListItem>
        </VList>
        <VRow class="px-5">
          <VCol cols="12" md="6">
            <VSelect
              v-model="selectedDownloader"
              :items="downloaderOptions"
              :label="t('dialog.addDownload.downloader')"
              variant="underlined"
              :placeholder="t('dialog.addDownload.defaultPlaceholder')"
              density="comfortable"
              prepend-inner-icon="mdi-download"
            />
          </VCol>
          <VCol cols="12" md="6">
            <VCombobox
              v-model="selectedDirectoryModel"
              :items="targetDirectories"
              item-title="value"
              item-value="value"
              :custom-filter="filterDownloadDirectoryOption"
              :label="t('dialog.addDownload.saveDirectory')"
              :placeholder="t('dialog.addDownload.autoPlaceholder')"
              variant="underlined"
              density="comfortable"
              prepend-inner-icon="mdi-folder"
            >
              <template #item="{ props: itemProps, item }">
                <VListItem v-bind="itemProps" role="option" :title="item.raw.title" />
              </template>
            </VCombobox>
          </VCol>
        </VRow>
      </VCardText>
      <VCardText class="text-center">
        <VBtn variant="elevated" :disabled="loading" @click="addDownload" :prepend-icon="icon" class="px-5">
          {{ buttonText }}
        </VBtn>
      </VCardText>
    </VCard>
  </VDialog>
</template>
