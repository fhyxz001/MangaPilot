<script setup lang="ts">
import { formatBytes, mangaApi, type BangumiArchiveStatus, type MangaSettings } from '@/api/manga'
import { trackerApi, type TrackerSource } from '@/api/mangaTracker'
import BackupPanel from '@/components/manga/BackupPanel.vue'
import { useVisiblePolling } from '@/composables/useVisiblePolling'

/** 仅在设置页首次切换到书库选项时读取，切换标签保留未提交的编辑。 */
const props = defineProps<{ active: boolean }>()
const settingsForm = ref<MangaSettings | null>(null)
const libraryDirsText = ref('')
const targetTagsText = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const groups = ['目录与扫描', '元数据与封面', '下载与入库', '路径与命名', '进度同步', '备份与恢复'] as const
const group = ref<(typeof groups)[number]>(groups[0])
const saved = ref('')
/** AniList 的令牌需要用户自建的客户端编号换取，编号只用于拼接授权地址，不会保存。 */
const anilistClient = ref('')
const anilistUrl = computed(() =>
  /^\d{1,10}$/.test(anilistClient.value.trim())
    ? `https://anilist.co/api/v2/oauth/authorize?client_id=${anilistClient.value.trim()}&response_type=token`
    : '',
)
const trackerBusy = ref('')
const archiveStatus = ref<BangumiArchiveStatus | null>(null)
const archiveLocalPath = ref('')
const archiveBusy = ref(false)
const archiveRunning = computed(() =>
  Boolean(archiveStatus.value?.task && ['queued', 'running', 'pausing', 'cancelling'].includes(archiveStatus.value.task.status)),
)
const pollArchive = useVisiblePolling(async () => {
  await loadArchiveStatus()
  return archiveRunning.value
}, 3000)

async function loadArchiveStatus() {
  try {
    archiveStatus.value = await mangaApi.getBangumiArchiveStatus()
  } catch {
    // 静默忽略，待用户重试。
  }
}

async function syncArchive(useLocal = false) {
  if (archiveBusy.value || archiveRunning.value) return
  archiveBusy.value = true
  try {
    await mangaApi.syncBangumiArchive(useLocal ? archiveLocalPath.value.trim() : '')
    await loadArchiveStatus()
    pollArchive(true)
  } finally {
    archiveBusy.value = false
  }
}

async function removeArchive() {
  if (archiveBusy.value || archiveRunning.value) return
  archiveBusy.value = true
  try {
    await mangaApi.clearBangumiArchive()
    await loadArchiveStatus()
  } finally {
    archiveBusy.value = false
  }
}
/** 成功和失败均由请求层提示，此处只管理按钮状态。 */
async function runTracker(action: TrackerSource | 'all') {
  if (trackerBusy.value) return
  trackerBusy.value = action
  try {
    await (action === 'all' ? trackerApi.syncAll() : trackerApi.check(action))
  } catch {
    // 错误已由请求层展示。
  } finally {
    trackerBusy.value = ''
  }
}
// 用提交时的快照比较，保存期间继续输入不会被误判为已保存。
const snapshot = computed(() => JSON.stringify([settingsForm.value, libraryDirsText.value, targetTagsText.value]))
const changed = computed(() => !!settingsForm.value && snapshot.value !== saved.value)

async function loadSettings() {
  if (loading.value || saving.value) return
  loading.value = true
  error.value = ''
  try {
    const cfg = await mangaApi.getSettings()
    settingsForm.value = { ...cfg }
    libraryDirsText.value = (cfg.library_dirs || []).join('\n')
    targetTagsText.value = (cfg.ingest_target_tags || []).join(', ')
    saved.value = snapshot.value
  } catch {
    error.value = '书库设置读取失败，请检查连接后重试。'
  } finally {
    loading.value = false
  }
}

watch(
  () => props.active,
  active => {
    if (active && !settingsForm.value) void loadSettings()
    if (active && !archiveStatus.value) {
      void loadArchiveStatus().then(() => {
        if (archiveRunning.value) pollArchive(true)
      })
    }
  },
  { immediate: true },
)

async function saveSettings() {
  if (!settingsForm.value || saving.value || loading.value) return
  saving.value = true
  const submitted = snapshot.value
  error.value = ''
  try {
    await mangaApi.saveSettings({
      ...settingsForm.value,
      library_dirs: libraryDirsText.value
        .split('\n')
        .map(s => s.trim())
        .filter(Boolean),
      ingest_target_tags: targetTagsText.value
        .split(/[,，]/)
        .map(s => s.trim())
        .filter(Boolean),
    })
    saved.value = submitted
  } catch {
    error.value = '保存失败，已保留当前输入。请检查设置后重新保存。'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <VCard :loading="loading" class="library-settings">
    <VCardTitle class="d-flex align-center flex-wrap gap-2"
      >相关入口<VSpacer />
      <VBtn to="/manga/115?cid=0" variant="text" size="small">115 漫画目录</VBtn>
      <VBtn to="/manga/suwayomi?tab=settings" variant="text" size="small">追更连接设置</VBtn>
      <VBtn to="/manga" variant="outlined" size="small" prepend-icon="mdi-bookshelf">返回书架</VBtn>
    </VCardTitle>
    <VAlert v-if="error" type="error" class="ma-3" role="alert" variant="tonal"
      >{{ error }}
      <VBtn v-if="!settingsForm" variant="text" @click="loadSettings">重试</VBtn>
    </VAlert>
    <template v-if="settingsForm">
      <VCardText>
        <nav class="section-picker" aria-label="书架设置分组">
          <button v-for="name in groups" :key="name" type="button" :aria-pressed="group === name" @click="group = name">
            {{ name }}
          </button>
        </nav>
        <section v-show="group === groups[0]">
          <VTextarea
            v-model="libraryDirsText"
            label="NAS 漫画书架目录（每行一个）"
            hint="填写服务器可访问的目录。Docker 部署请使用容器内路径，保存后返回书架进行增量扫描。"
            placeholder="/data/library"
            rows="3"
            variant="outlined"
            class="mb-3"
          />
          <VTextField
            v-model="settingsForm.novel_dir"
            label="轻小说目录"
            hint="存放 EPUB 和 TXT 小说，漫画扫描会跳过。修改后请到轻小说页重新扫描。"
            placeholder="/novel"
            variant="outlined"
            density="compact"
            class="mb-3"
          />
          <VRow dense class="mb-1">
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.u115_archive_dir"
                label="115 归档目录（网盘路径）"
                placeholder="/漫画归档"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.u115_restore_dir"
                label="115 取回本地目录"
                hint="留空使用入库目标或首个书架目录"
                placeholder="/data/library"
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
          <VRow dense>
            <VCol cols="12" sm="6">
              <VTextField
                v-model.number="settingsForm.auto_scan_interval_minutes"
                type="number"
                label="增量扫描间隔（分钟）"
                hint="填 0 仅手动扫描"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VSwitch v-model="settingsForm.verify_zip_crc" label="完整 CRC 校验" color="warning" density="compact" />
            </VCol>
          </VRow>
        </section>
        <section v-show="group === groups[1]">
          <VRow dense>
            <VCol cols="12">
              <VTextField
                v-model="settingsForm.bangumi_token"
                label="Bangumi Token（可选）"
                variant="outlined"
                density="compact"
                type="password"
              />
            </VCol>
            <VCol cols="12">
              <VSelect
                v-model="settingsForm.preferred_sources"
                multiple
                chips
                :items="['bangumi', 'anilist', 'mangadex', 'mangaupdates', 'kitsu']"
                label="优先来源（依选择顺序，其余备用）"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VSwitch v-model="settingsForm.extract_covers" label="自动抽封面" color="primary" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VSwitch
                v-model="settingsForm.auto_sync_comicinfo"
                label="自动回写 ComicInfo"
                color="success"
                density="compact"
              />
            </VCol>
          </VRow>

          <VDivider class="my-4" />
          <div class="d-flex flex-wrap align-center justify-space-between gap-2 mb-2">
            <div>
              <div class="text-subtitle-2">Bangumi Archive 离线数据</div>
              <p class="text-caption text-medium-emphasis mb-0">
                导入官方 Bangumi 公开周更归档后，系列关联（前传、续集、番外、原作轻小说、动画化）可直接零限流离线查询，并在在线接口限流时自动兜底。
              </p>
            </div>
            <VChip v-if="archiveStatus?.installed" size="small" color="success" variant="tonal">
              已导入 · {{ formatBytes(archiveStatus.db_size) }}
            </VChip>
            <VChip v-else size="small" variant="tonal">未导入</VChip>
          </div>

          <div v-if="archiveStatus?.installed" class="text-body-2 mb-3">
            已收录 {{ archiveStatus.subject_count.toLocaleString('zh-CN') }} 条目（书籍
            {{ archiveStatus.book_count.toLocaleString('zh-CN') }}）、{{
              archiveStatus.relation_count.toLocaleString('zh-CN')
            }}
            条关联
            <span v-if="archiveStatus.release_tag" class="text-medium-emphasis">
              · 版本 {{ archiveStatus.release_tag }}
            </span>
            <span v-if="archiveStatus.imported_at" class="text-medium-emphasis">
              · 更新于 {{ new Date(archiveStatus.imported_at * 1000).toLocaleString() }}
            </span>
          </div>

          <VAlert
            v-if="archiveRunning"
            type="info"
            variant="tonal"
            density="compact"
            class="mb-3"
          >
            正在同步 Bangumi Archive：{{
              archiveStatus?.task?.progress?.current_title || '排队处理中…'
            }}
          </VAlert>
          <VAlert
            v-else-if="archiveStatus?.task?.status === 'failed' && archiveStatus.task.error"
            type="warning"
            variant="tonal"
            density="compact"
            class="mb-3"
          >
            最近一次导入失败：{{ archiveStatus.task.error }}
          </VAlert>

          <VRow dense class="align-center">
            <VCol cols="12" md="7">
              <VTextField
                v-model="archiveLocalPath"
                label="本地 Archive 路径（可选）"
                placeholder="/data/dump-2026.zip 或包含 subject.jsonlines 的目录"
                variant="outlined"
                density="compact"
                hide-details
              />
            </VCol>
            <VCol cols="12" md="5" class="d-flex flex-wrap gap-2">
              <VBtn
                color="primary"
                variant="flat"
                size="small"
                prepend-icon="mdi-cloud-download-outline"
                :loading="archiveBusy || archiveRunning"
                @click="syncArchive(false)"
              >
                下载 / 更新最新
              </VBtn>
              <VBtn
                variant="tonal"
                size="small"
                prepend-icon="mdi-folder-zip-outline"
                :disabled="!archiveLocalPath.trim() || archiveBusy || archiveRunning"
                @click="syncArchive(true)"
              >
                本地导入
              </VBtn>
              <VBtn
                v-if="archiveStatus?.installed"
                color="error"
                variant="text"
                size="small"
                :disabled="archiveBusy || archiveRunning"
                @click="removeArchive"
              >
                清除
              </VBtn>
            </VCol>
          </VRow>
        </section>
        <section v-show="group === groups[2]">
          <VSelect
            v-model="settingsForm.storage_policy"
            label="收藏策略"
            variant="outlined"
            density="compact"
            :items="[
              { title: '标准化优先 · 允许转 CBZ、嵌入 XML，可能断开硬链接', value: 'standard' },
              { title: '保种优先 · 硬链接与独立 XML，跨盘回退复制', value: 'seed' },
              { title: '原始收藏 · 仅索引源文件，不移动、不写入', value: 'original' },
            ]"
          />
          <VAlert
            v-if="settingsForm.auto_ingest_enabled && !targetTagsText.trim()"
            type="warning"
            class="mb-3"
            variant="tonal"
            >为避免误处理其他下载，请填写漫画标签。未设置时定时自动入库不会执行。</VAlert
          >
          <VSwitch
            v-model="settingsForm.ingest_auto_scrape"
            label="入库后自动刮削（低匹配度转待整理）"
            density="compact"
            color="primary"
          />
          <div class="text-subtitle-2 mb-2">qBittorrent 下载整理入库</div>
          <VRow dense>
            <VCol cols="6" sm="4">
              <VSwitch
                v-model="settingsForm.auto_ingest_enabled"
                label="启用自动入库"
                color="primary"
                density="compact"
              />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch
                v-model="settingsForm.ingest_convert_cbz"
                :disabled="settingsForm.storage_policy !== 'standard'"
                label="自动转 CBZ"
                color="primary"
                density="compact"
              />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch
                v-model="settingsForm.ingest_write_comicinfo"
                :disabled="settingsForm.storage_policy === 'original'"
                label="入库写 ComicInfo"
                color="success"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_library_dir"
                label="入库目标书架目录"
                hint="留空使用首个书架目录"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VSelect
                v-model="settingsForm.ingest_mode"
                :disabled="settingsForm.storage_policy !== 'standard' || settingsForm.ingest_convert_cbz"
                :items="[
                  { title: '硬链接（推荐，保种）', value: 'hardlink' },
                  { title: '复制', value: 'copy' },
                  { title: '移动', value: 'move' },
                ]"
                label="原样入库模式"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="targetTagsText"
                label="自动入库标签"
                hint="仅入库包含这些标签的种子，用逗号分隔"
                placeholder="manga, 漫画"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_done_tag"
                label="入库完成后回写标签"
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
        </section>
        <section v-show="group === groups[3]">
          <h3 class="text-subtitle-2 mb-3">Docker 路径映射</h3>
          <VRow dense>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.downloader_path_prefix"
                label="下载器路径前缀"
                placeholder="/data/downloads"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.local_path_prefix"
                label="本机/容器实际路径前缀"
                placeholder="/data/downloads"
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
          <h3 class="text-subtitle-2 mb-3">归档命名模板</h3>
          <VRow dense>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_folder_template"
                label="目录模板"
                hint="可用：{series} {author} {year}"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_file_template"
                label="文件名模板（不含扩展名）"
                hint="可用：{series} {number_label} {volume} {chapter} {author} {year}"
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
        </section>
        <section v-show="group === groups[4]">
          <p class="text-body-2 mb-4">
            在详情页标记状态、评分，或读完一卷后，自动更新你在 Bangumi 与 AniList
            上的收藏。只从本地写向站点；站点上更靠前的卷话进度不会被覆盖。
          </p>
          <VSwitch
            v-model="settingsForm.tracker_bangumi"
            :disabled="!settingsForm.bangumi_token?.trim()"
            label="同步到 Bangumi"
            color="primary"
            density="compact"
            hide-details
          />
          <p class="text-caption text-medium-emphasis mb-4">
            使用「元数据与封面」中的 Bangumi Token，可在
            <a href="https://next.bgm.tv/demo/access-token" target="_blank" rel="noopener noreferrer">令牌页面</a>
            生成。
          </p>
          <VSwitch
            v-model="settingsForm.tracker_anilist"
            :disabled="!settingsForm.anilist_token?.trim()"
            label="同步到 AniList"
            color="primary"
            density="compact"
            hide-details
          />
          <VRow dense class="mt-1">
            <VCol cols="12" sm="8">
              <VTextField
                v-model="settingsForm.anilist_token"
                label="AniList 访问令牌"
                type="password"
                autocomplete="off"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="4">
              <VTextField
                v-model="anilistClient"
                label="AniList 客户端编号"
                inputmode="numeric"
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
          <p class="text-caption text-medium-emphasis mb-4">
            在
            <a href="https://anilist.co/settings/developer" target="_blank" rel="noopener noreferrer"
              >AniList 开发者设置</a
            >
            新建客户端，回调地址填 <code>https://anilist.co/api/v2/oauth/pin</code>，再把得到的编号填在右侧，
            <a v-if="anilistUrl" :href="anilistUrl" target="_blank" rel="noopener noreferrer">前往授权并复制令牌</a>
            <template v-else>即可出现授权链接</template>。
          </p>
          <div class="d-flex flex-wrap gap-2">
            <VBtn
              variant="tonal"
              size="small"
              :disabled="changed || !settingsForm.bangumi_token?.trim()"
              :loading="trackerBusy === 'bangumi'"
              @click="runTracker('bangumi')"
              >测试 Bangumi</VBtn
            >
            <VBtn
              variant="tonal"
              size="small"
              :disabled="changed || !settingsForm.anilist_token?.trim()"
              :loading="trackerBusy === 'anilist'"
              @click="runTracker('anilist')"
              >测试 AniList</VBtn
            >
            <VBtn
              variant="tonal"
              size="small"
              color="primary"
              :disabled="changed || !(settingsForm.tracker_bangumi || settingsForm.tracker_anilist)"
              :loading="trackerBusy === 'all'"
              @click="runTracker('all')"
              >同步全部漫画</VBtn
            >
          </div>
          <p v-if="changed" class="text-caption mt-2 mb-0">保存设置后才能测试或同步。</p>
        </section>
        <section v-show="group === groups[5]">
          <p class="text-body-2 mb-4">
            完整备份包含书库资料、阅读进度、书签、评分、统计、追更规则、版本分组、同人志索引和系统设置。
          </p>
          <VRow dense>
            <VCol cols="12" sm="6">
              <VSwitch v-model="settingsForm.backup_enabled" label="每天自动备份" color="primary" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VSwitch
                v-model="settingsForm.backup_covers"
                label="包含封面（保留自定义封面，体积更大）"
                color="primary"
                density="compact"
              />
            </VCol>
            <VCol cols="6">
              <VTextField
                v-model.number="settingsForm.backup_hour"
                type="number"
                min="0"
                max="23"
                label="备份时间（点）"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="6">
              <VTextField
                v-model.number="settingsForm.backup_keep"
                type="number"
                min="1"
                max="90"
                label="本地保留份数"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VSwitch v-model="settingsForm.backup_u115" label="同时上传到 115" color="warning" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.backup_u115_dir"
                :disabled="!settingsForm.backup_u115"
                label="115 备份目录"
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
          <VAlert type="warning" variant="tonal" density="compact" class="mb-4">
            备份文件含站点 Cookie、网盘授权和 API 密钥，且未加密。请妥善保管，上传网盘前确认目录未被分享。
          </VAlert>
          <BackupPanel v-if="group === groups[5]" />
        </section>
      </VCardText>
      <VCardActions class="save-bar">
        <span v-if="changed" class="text-caption text-medium-emphasis" role="status">有未保存更改</span>
        <VSpacer />
        <VBtn variant="text" :disabled="!changed || saving || loading" @click="loadSettings">放弃更改</VBtn>
        <VBtn color="primary" variant="flat" :loading="saving" :disabled="!changed || loading" @click="saveSettings"
          >保存设置</VBtn
        >
      </VCardActions>
    </template>
  </VCard>
</template>

<style scoped>
.library-settings.v-card {
  overflow: clip;
}
.section-picker {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 4px;
  margin-bottom: 24px;
  background: rgba(var(--v-theme-on-surface), 0.05);
  padding: 4px;
  border-radius: 8px;
}
.section-picker button {
  font-size: var(--mp-text-body);
  min-height: 44px;
  border-radius: 6px;
}
.section-picker button[aria-pressed='true'] {
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-primary));
  font-weight: 700;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.1);
}
.save-bar {
  position: sticky;
  bottom: 0;
  z-index: 2;
  background: rgb(var(--v-theme-surface));
  border-top: 1px solid rgba(var(--v-border-color), 0.16);
  flex-wrap: wrap;
  justify-content: flex-end;
}
@media (max-width: 700px) {
  .section-picker {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .save-bar {
    bottom: calc(64px + env(safe-area-inset-bottom, 0px));
  }
}
</style>
