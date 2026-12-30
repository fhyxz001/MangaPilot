<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  mangaSuwayomiApi,
  type SuwayomiCategory,
  type SuwayomiChapter,
  type SuwayomiDownloadStatus,
  type SuwayomiManga,
  type SuwayomiSettings,
  type SuwayomiSettingsPayload,
  type SuwayomiSource,
} from '@/api/mangaSuwayomi'

const tab = ref<'search' | 'library' | 'downloads' | 'settings'>('library')
const notice = ref('')
const noticeType = ref<'success' | 'error' | 'info'>('info')

// 配置
const settingsInfo = ref<SuwayomiSettings | null>(null)
const form = ref<SuwayomiSettingsPayload>({
  enabled: false,
  base_url: 'http://127.0.0.1:4567',
  auth_mode: 'none',
  username: '',
  password: '',
  token: '',
  timeout: 15,
})
const savingSettings = ref(false)
const testing = ref(false)

// 源与检索
const sources = ref<SuwayomiSource[]>([])
const selectedSourceId = ref('')
const searchQuery = ref('')
const searchMode = ref<'search' | 'popular' | 'latest'>('search')
const searchPage = ref(1)
const searchHasNext = ref(false)
const searchResults = ref<SuwayomiManga[]>([])
const searching = ref(false)

// 书架追更
const categories = ref<SuwayomiCategory[]>([])
const selectedCategory = ref<number | null>(null)
const libraryItems = ref<SuwayomiManga[]>([])
const loadingLibrary = ref(false)

// 下载队列
const downloadStatus = ref<SuwayomiDownloadStatus>({ state: 'STOPPED', queue: [] })
const loadingDownloads = ref(false)

// 详情弹窗
const detailDialog = ref(false)
const detailLoading = ref(false)
const detailManga = ref<SuwayomiManga | null>(null)
const detailChapters = ref<SuwayomiChapter[]>([])

// 在线阅读弹窗
const readerDialog = ref(false)
const readerLoading = ref(false)
const readerChapter = ref<SuwayomiChapter | null>(null)
const readerPages = ref<{ index: number; url: string }[]>([])

function showNotice(message: string, type: 'success' | 'error' | 'info' = 'info') {
  notice.value = message
  noticeType.value = type
}

function errorMessage(err: any, fallback: string): string {
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || fallback
}

async function loadSettings() {
  try {
    const res = await mangaSuwayomiApi.getSettings()
    if (res.success && res.data) {
      settingsInfo.value = res.data
      form.value.enabled = res.data.enabled
      form.value.base_url = res.data.base_url || 'http://127.0.0.1:4567'
      form.value.auth_mode = res.data.auth_mode || 'none'
      form.value.username = res.data.username || ''
      form.value.password = ''
      form.value.token = ''
      form.value.timeout = res.data.timeout || 15
      if (!res.data.enabled) {
        tab.value = 'settings'
      }
    }
  } catch (err) {
    showNotice(errorMessage(err, '读取 Suwayomi 配置失败'), 'error')
  }
}

async function saveSettings() {
  savingSettings.value = true
  try {
    const res = await mangaSuwayomiApi.saveSettings(form.value)
    if (res.success && res.data) {
      settingsInfo.value = res.data
      form.value.password = ''
      form.value.token = ''
      showNotice(res.message || '配置已保存', 'success')
      if (res.data.enabled) {
        await Promise.allSettled([loadSources(), loadLibrary(), loadDownloads()])
      }
    }
  } catch (err) {
    showNotice(errorMessage(err, '保存配置失败'), 'error')
  } finally {
    savingSettings.value = false
  }
}

async function testConnection() {
  testing.value = true
  try {
    const res = await mangaSuwayomiApi.testConnection(form.value)
    if (res.success) {
      const ver = res.data?.version || ''
      showNotice(`连接成功${ver ? `（${res.data?.name || 'Suwayomi'} ${ver}）` : ''}`, 'success')
    }
  } catch (err) {
    showNotice(errorMessage(err, '连接 Suwayomi 失败'), 'error')
  } finally {
    testing.value = false
  }
}

async function loadSources() {
  try {
    const res = await mangaSuwayomiApi.listSources()
    if (res.success) {
      sources.value = res.data || []
      if (!selectedSourceId.value && sources.value.length > 0) {
        selectedSourceId.value = sources.value[0].id
      }
    }
  } catch (err) {
    showNotice(errorMessage(err, '获取扩展源失败'), 'error')
  }
}

async function runSearch(page = 1) {
  if (!selectedSourceId.value) {
    showNotice('请先选择一个扩展源', 'info')
    return
  }
  searching.value = true
  searchPage.value = page
  try {
    const res = await mangaSuwayomiApi.search({
      source_id: selectedSourceId.value,
      q: searchQuery.value,
      page,
      mode: searchMode.value,
    })
    if (res.success && res.data) {
      searchResults.value = res.data.items || []
      searchHasNext.value = Boolean(res.data.has_next_page)
    }
  } catch (err) {
    showNotice(errorMessage(err, '在线检索失败'), 'error')
  } finally {
    searching.value = false
  }
}

async function loadLibrary() {
  loadingLibrary.value = true
  try {
    const res = await mangaSuwayomiApi.listLibrary(selectedCategory.value)
    if (res.success && res.data) {
      categories.value = res.data.categories || []
      libraryItems.value = res.data.items || []
    }
  } catch (err) {
    showNotice(errorMessage(err, '加载 Suwayomi 书架失败'), 'error')
  } finally {
    loadingLibrary.value = false
  }
}

async function triggerLibraryUpdate() {
  try {
    const res = await mangaSuwayomiApi.updateLibrary(selectedCategory.value)
    if (res.success) {
      showNotice(res.message || '已触发书架更新', 'success')
    }
  } catch (err) {
    showNotice(errorMessage(err, '触发书架更新失败'), 'error')
  }
}

async function loadDownloads() {
  loadingDownloads.value = true
  try {
    const res = await mangaSuwayomiApi.getDownloads()
    if (res.success && res.data) {
      downloadStatus.value = res.data
    }
  } catch (err) {
    showNotice(errorMessage(err, '获取下载队列失败'), 'error')
  } finally {
    loadingDownloads.value = false
  }
}

async function controlDownloader(action: 'start' | 'stop' | 'clear') {
  try {
    const res = await mangaSuwayomiApi.controlDownloads(action)
    if (res.success && res.data) {
      downloadStatus.value = res.data
      showNotice('下载器指令已执行', 'success')
    }
  } catch (err) {
    showNotice(errorMessage(err, '控制下载器失败'), 'error')
  }
}

async function openDetail(manga: SuwayomiManga, refresh = false) {
  detailDialog.value = true
  detailLoading.value = true
  detailManga.value = manga
  detailChapters.value = []
  try {
    const res = await mangaSuwayomiApi.getManga(manga.id, refresh)
    if (res.success && res.data) {
      detailManga.value = res.data.manga
      detailChapters.value = res.data.chapters || []
    }
  } catch (err) {
    showNotice(errorMessage(err, '获取漫画详情失败'), 'error')
  } finally {
    detailLoading.value = false
  }
}

async function toggleFollow(manga: SuwayomiManga) {
  try {
    const next = !manga.in_library
    const res = await mangaSuwayomiApi.toggleLibrary(manga.id, next)
    if (res.success) {
      manga.in_library = next
      if (detailManga.value?.id === manga.id) {
        detailManga.value.in_library = next
      }
      showNotice(res.message || (next ? '已加入追更书架' : '已移出追更书架'), 'success')
      await loadLibrary()
    }
  } catch (err) {
    showNotice(errorMessage(err, '更新追更状态失败'), 'error')
  }
}

async function enqueueChapter(chapterId: number) {
  try {
    const res = await mangaSuwayomiApi.enqueueDownloads([chapterId])
    if (res.success) {
      showNotice(res.message || '已加入下载队列', 'success')
      await loadDownloads()
    }
  } catch (err) {
    showNotice(errorMessage(err, '加入下载队列失败'), 'error')
  }
}

async function toggleChapterRead(chapter: SuwayomiChapter) {
  try {
    const next = !chapter.is_read
    const res = await mangaSuwayomiApi.updateProgress(chapter.id, { is_read: next })
    if (res.success) {
      chapter.is_read = next
      showNotice(next ? '已标记为已读' : '已标记为未读', 'success')
    }
  } catch (err) {
    showNotice(errorMessage(err, '同步已读状态失败'), 'error')
  }
}

async function openReader(chapter: SuwayomiChapter) {
  readerDialog.value = true
  readerLoading.value = true
  readerChapter.value = chapter
  readerPages.value = []
  try {
    const res = await mangaSuwayomiApi.getChapterPages(chapter.id)
    if (res.success && res.data) {
      readerPages.value = res.data.pages || []
    }
  } catch (err) {
    showNotice(errorMessage(err, '加载在线章节页面失败'), 'error')
  } finally {
    readerLoading.value = false
  }
}

async function markReaderFinished() {
  if (!readerChapter.value) return
  try {
    await mangaSuwayomiApi.updateProgress(readerChapter.value.id, {
      is_read: true,
      last_page_read: Math.max(0, readerPages.value.length - 1),
    })
    readerChapter.value.is_read = true
    readerDialog.value = false
    showNotice('已同步已读进度到 Suwayomi', 'success')
  } catch (err) {
    showNotice(errorMessage(err, '同步进度失败'), 'error')
  }
}

onMounted(async () => {
  await loadSettings()
  if (settingsInfo.value?.enabled) {
    await Promise.allSettled([loadSources(), loadLibrary(), loadDownloads()])
  }
})
</script>

<template>
  <div class="pa-4">
    <div class="d-flex flex-wrap align-center justify-space-between gap-3 mb-4">
      <div>
        <h2 class="text-h5 font-weight-bold">Suwayomi 追更中心</h2>
        <div class="text-body-2 text-medium-emphasis">
          通过 GraphQL API 对接 Suwayomi-Server：在线源检索、书架追更、下载调度与流式阅读
        </div>
      </div>
      <VChip :color="settingsInfo?.enabled ? 'success' : 'warning'" variant="tonal" size="small">
        {{ settingsInfo?.enabled ? '已启用' : '未启用' }}
      </VChip>
    </div>

    <VAlert
      v-if="notice"
      :type="noticeType"
      variant="tonal"
      closable
      class="mb-4"
      @click:close="notice = ''"
    >
      {{ notice }}
    </VAlert>

    <VTabs v-model="tab" class="mb-4">
      <VTab value="library">书架追更</VTab>
      <VTab value="search">在线检索</VTab>
      <VTab value="downloads">下载队列</VTab>
      <VTab value="settings">连接设置</VTab>
    </VTabs>

    <VWindow v-model="tab">
      <!-- 书架追更 -->
      <VWindowItem value="library">
        <div class="d-flex flex-wrap align-center gap-3 mb-4">
          <VSelect
            v-model="selectedCategory"
            :items="[{ id: null, name: '全部分类' }, ...categories]"
            item-title="name"
            item-value="id"
            density="compact"
            label="分类"
            style="max-width: 240px"
            hide-details
            @update:model-value="loadLibrary"
          />
          <VBtn variant="tonal" prepend-icon="mdi-refresh" :loading="loadingLibrary" @click="loadLibrary">
            刷新书架
          </VBtn>
          <VBtn color="primary" prepend-icon="mdi-cloud-sync-outline" @click="triggerLibraryUpdate">
            检查更新
          </VBtn>
        </div>

        <VRow v-if="libraryItems.length">
          <VCol v-for="item in libraryItems" :key="item.id" cols="6" sm="4" md="3" lg="2">
            <VCard class="h-100 cursor-pointer" @click="openDetail(item)">
              <VImg :src="item.thumbnail_url || undefined" height="220" cover class="bg-grey-lighten-3">
                <template #placeholder>
                  <div class="d-flex align-center justify-center fill-height text-medium-emphasis">
                    <VIcon icon="mdi-book-open-page-variant" size="36" />
                  </div>
                </template>
              </VImg>
              <VCardText class="pa-2">
                <div class="text-subtitle-2 text-truncate">{{ item.title }}</div>
                <div class="text-caption text-medium-emphasis d-flex justify-space-between mt-1">
                  <span>未读 {{ item.unread_count }}</span>
                  <span>已下 {{ item.download_count }}</span>
                </div>
              </VCardText>
            </VCard>
          </VCol>
        </VRow>
        <VAlert v-else-if="!loadingLibrary" type="info" variant="tonal">
          暂无书架漫画，可在「在线检索」中添加追更。
        </VAlert>
      </VWindowItem>

      <!-- 在线检索 -->
      <VWindowItem value="search">
        <div class="d-flex flex-wrap align-center gap-3 mb-4">
          <VSelect
            v-model="selectedSourceId"
            :items="sources"
            :item-title="(s: SuwayomiSource) => `${s.name} (${s.lang})`"
            item-value="id"
            label="扩展源"
            density="compact"
            style="min-width: 240px; max-width: 320px"
            hide-details
          />
          <VSelect
            v-model="searchMode"
            :items="[
              { title: '关键词', value: 'search' },
              { title: '热门', value: 'popular' },
              { title: '最新', value: 'latest' },
            ]"
            label="模式"
            density="compact"
            style="max-width: 140px"
            hide-details
          />
          <VTextField
            v-if="searchMode === 'search'"
            v-model="searchQuery"
            label="搜索漫画名"
            density="compact"
            style="min-width: 240px"
            hide-details
            @keyup.enter="runSearch(1)"
          />
          <VBtn color="primary" :loading="searching" prepend-icon="mdi-magnify" @click="runSearch(1)">
            检索
          </VBtn>
          <VBtn variant="text" prepend-icon="mdi-refresh" @click="loadSources">
            刷新源
          </VBtn>
        </div>

        <VRow v-if="searchResults.length">
          <VCol v-for="item in searchResults" :key="item.id" cols="6" sm="4" md="3" lg="2">
            <VCard class="h-100 cursor-pointer" @click="openDetail(item)">
              <VImg :src="item.thumbnail_url || undefined" height="220" cover class="bg-grey-lighten-3" />
              <VCardText class="pa-2">
                <div class="text-subtitle-2 text-truncate">{{ item.title }}</div>
                <VChip
                  v-if="item.in_library"
                  size="x-small"
                  color="success"
                  variant="tonal"
                  class="mt-1"
                >
                  已追更
                </VChip>
              </VCardText>
            </VCard>
          </VCol>
        </VRow>
        <div v-if="searchResults.length" class="d-flex justify-center gap-3 mt-4">
          <VBtn :disabled="searchPage <= 1 || searching" variant="tonal" @click="runSearch(searchPage - 1)">
            上一页
          </VBtn>
          <VBtn :disabled="!searchHasNext || searching" variant="tonal" @click="runSearch(searchPage + 1)">
            下一页
          </VBtn>
        </div>
      </VWindowItem>

      <!-- 下载队列 -->
      <VWindowItem value="downloads">
        <div class="d-flex flex-wrap align-center gap-3 mb-4">
          <VChip color="primary" variant="tonal">状态：{{ downloadStatus.state }}</VChip>
          <VBtn variant="tonal" prepend-icon="mdi-refresh" :loading="loadingDownloads" @click="loadDownloads">
            刷新
          </VBtn>
          <VBtn color="success" variant="tonal" prepend-icon="mdi-play" @click="controlDownloader('start')">
            启动
          </VBtn>
          <VBtn color="warning" variant="tonal" prepend-icon="mdi-pause" @click="controlDownloader('stop')">
            停止
          </VBtn>
          <VBtn color="error" variant="tonal" prepend-icon="mdi-delete-sweep" @click="controlDownloader('clear')">
            清空
          </VBtn>
        </div>
        <VTable v-if="downloadStatus.queue.length">
          <thead>
            <tr>
              <th>漫画</th>
              <th>章节</th>
              <th>状态</th>
              <th>进度</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="q in downloadStatus.queue" :key="q.chapter_id">
              <td>{{ q.manga_title }}</td>
              <td>{{ q.chapter_name }}</td>
              <td>{{ q.state }}</td>
              <td>{{ Math.round((q.progress || 0) * 100) }}%</td>
            </tr>
          </tbody>
        </VTable>
        <VAlert v-else type="info" variant="tonal">当前下载队列为空。</VAlert>
      </VWindowItem>

      <!-- 连接设置 -->
      <VWindowItem value="settings">
        <VCard max-width="640">
          <VCardText>
            <VSwitch v-model="form.enabled" label="启用 Suwayomi-Server 对接" color="primary" class="mb-3" />
            <VTextField
              v-model="form.base_url"
              label="服务地址"
              placeholder="http://127.0.0.1:4567"
              class="mb-3"
            />
            <VSelect
              v-model="form.auth_mode"
              :items="[
                { title: '无鉴权', value: 'none' },
                { title: 'Basic Auth', value: 'basic' },
                { title: 'Bearer Token', value: 'bearer' },
              ]"
              label="鉴权方式"
              class="mb-3"
            />
            <template v-if="form.auth_mode === 'basic'">
              <VTextField v-model="form.username" label="用户名" class="mb-3" />
              <VTextField
                v-model="form.password"
                type="password"
                :label="settingsInfo?.password_configured ? '密码（留空保持不变）' : '密码'"
                class="mb-3"
              />
            </template>
            <VTextField
              v-if="form.auth_mode === 'bearer'"
              v-model="form.token"
              type="password"
              :label="settingsInfo?.token_configured ? 'Bearer Token（留空保持不变）' : 'Bearer Token'"
              class="mb-3"
            />
            <VTextField v-model.number="form.timeout" type="number" label="请求超时（秒）" class="mb-3" />
            <div class="d-flex gap-3">
              <VBtn color="primary" :loading="savingSettings" @click="saveSettings">保存配置</VBtn>
              <VBtn variant="tonal" :loading="testing" @click="testConnection">测试连接</VBtn>
            </div>
          </VCardText>
        </VCard>
      </VWindowItem>
    </VWindow>

    <!-- 漫画详情与章节弹窗 -->
    <VDialog v-model="detailDialog" max-width="820" scrollable>
      <VCard v-if="detailManga">
        <VCardTitle class="d-flex align-center justify-space-between">
          <span class="text-truncate">{{ detailManga.title }}</span>
          <div class="d-flex gap-2">
            <VBtn
              size="small"
              :color="detailManga.in_library ? 'default' : 'primary'"
              variant="tonal"
              @click="toggleFollow(detailManga)"
            >
              {{ detailManga.in_library ? '移出书架' : '加入追更' }}
            </VBtn>
            <VBtn size="small" variant="text" prepend-icon="mdi-refresh" @click="openDetail(detailManga, true)">
              刷新章节
            </VBtn>
          </div>
        </VCardTitle>
        <VCardText>
          <div v-if="detailLoading" class="py-8 text-center">
            <VProgressCircular indeterminate />
          </div>
          <template v-else>
            <p v-if="detailManga.description" class="text-body-2 text-medium-emphasis mb-4">
              {{ detailManga.description }}
            </p>
            <VList density="compact">
              <VListItem v-for="ch in detailChapters" :key="ch.id">
                <VListItemTitle :class="{ 'text-medium-emphasis': ch.is_read }">
                  {{ ch.name }}
                </VListItemTitle>
                <VListItemSubtitle>
                  <span v-if="ch.is_downloaded" class="mr-2">已下载</span>
                  <span v-if="ch.is_read" class="mr-2">已读</span>
                  <span v-if="ch.scanlator">{{ ch.scanlator }}</span>
                </VListItemSubtitle>
                <template #append>
                  <div class="d-flex gap-1">
                    <VBtn size="small" variant="text" color="primary" @click="openReader(ch)">阅读</VBtn>
                    <VBtn size="small" variant="text" @click="enqueueChapter(ch.id)">下载</VBtn>
                    <VBtn size="small" variant="text" @click="toggleChapterRead(ch)">
                      {{ ch.is_read ? '标未读' : '标已读' }}
                    </VBtn>
                  </div>
                </template>
              </VListItem>
            </VList>
          </template>
        </VCardText>
      </VCard>
    </VDialog>

    <!-- 轻量在线条漫阅读器 -->
    <VDialog v-model="readerDialog" fullscreen>
      <VCard class="bg-black text-white">
        <VToolbar color="grey-darken-4" density="compact">
          <VBtn icon="mdi-close" @click="readerDialog = false" />
          <VToolbarTitle>{{ readerChapter?.name || '在线阅读' }}</VToolbarTitle>
          <VBtn variant="tonal" color="success" class="mr-2" @click="markReaderFinished">
            标记已读并同步
          </VBtn>
        </VToolbar>
        <VCardText class="overflow-y-auto pa-0">
          <div v-if="readerLoading" class="py-16 text-center">
            <VProgressCircular indeterminate color="white" />
          </div>
          <div v-else class="d-flex flex-column align-center">
            <img
              v-for="page in readerPages"
              :key="page.index"
              :src="page.url"
              loading="lazy"
              style="max-width: 960px; width: 100%; display: block"
            />
          </div>
        </VCardText>
      </VCard>
    </VDialog>
  </div>
</template>
