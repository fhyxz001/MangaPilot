<script setup lang="ts">
import { mangaApi, type MangaSettings } from '@/api/manga'

/** 仅在设置页首次切换到书库选项时读取，切换标签保留未提交的编辑。 */
const props = defineProps<{ active: boolean }>()
const settingsForm = ref<MangaSettings | null>(null)
const libraryDirsText = ref('')
const targetTagsText = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')

async function loadSettings() {
  if (loading.value || saving.value) return
  loading.value = true
  error.value = ''
  try {
    const cfg = await mangaApi.getSettings()
    settingsForm.value = { ...cfg }
    libraryDirsText.value = (cfg.library_dirs || []).join('\n')
    targetTagsText.value = (cfg.ingest_target_tags || []).join(', ')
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
  },
  { immediate: true },
)

async function saveSettings() {
  if (!settingsForm.value || saving.value || loading.value) return
  saving.value = true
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
  } catch {
    error.value = '保存失败，已保留当前输入。请检查设置后重新保存。'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <VCard :loading="loading">
    <VCardTitle class="d-flex align-center flex-wrap gap-2"
      >书架与入库设置<VSpacer />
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
        <h3 class="text-subtitle-1 font-weight-bold mb-3">目录与扫描</h3>
        <VTextarea
          v-model="libraryDirsText"
          label="NAS 漫画书架目录（每行一个）"
          hint="填写服务器可访问的目录。Docker 部署请使用容器内路径，保存后返回书架进行增量扫描。"
          persistent-hint
          placeholder="/data/library"
          rows="3"
          variant="outlined"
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
              label="115 取回本地目录（留空取入库目标/首个书架）"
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
              label="定时增量扫描间隔（分钟，0=仅手动）"
              variant="outlined"
              density="compact"
            />
          </VCol>
          <VCol cols="12" sm="6">
            <VTextField
              v-model="settingsForm.bangumi_token"
              label="Bangumi Token（可选）"
              variant="outlined"
              density="compact"
              type="password"
            />
          </VCol>
          <VCol cols="12" sm="8">
            <VSelect
              v-model="settingsForm.preferred_sources"
              multiple
              chips
              :items="['bangumi', 'anilist', 'mangadex', 'mangaupdates', 'kitsu']"
              label="优先来源（依选择顺序，其余备用）"
              density="compact"
            />
          </VCol>
          <VCol cols="6" sm="4">
            <VSwitch v-model="settingsForm.extract_covers" label="自动抽封面" color="primary" density="compact" />
          </VCol>
          <VCol cols="6" sm="4">
            <VSwitch v-model="settingsForm.verify_zip_crc" label="完整 CRC 校验" color="warning" density="compact" />
          </VCol>
          <VCol cols="6" sm="4">
            <VSwitch
              v-model="settingsForm.auto_sync_comicinfo"
              label="自动回写 ComicInfo"
              color="success"
              density="compact"
            />
          </VCol>
        </VRow>

        <VDivider class="my-3" />
        <h3 class="text-subtitle-1 font-weight-bold mb-3">整理与归档</h3>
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
              label="入库目标书架目录（留空取首个书架目录）"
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
              v-model="settingsForm.downloader_path_prefix"
              label="下载器路径前缀（Docker 映射用）"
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
          <VCol cols="12" sm="6">
            <VTextField
              v-model="targetTagsText"
              label="仅入库包含这些标签的种子（逗号分隔）"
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
          <VCol cols="12" sm="6">
            <VTextField
              v-model="settingsForm.ingest_folder_template"
              label="目录模板"
              hint="可用：{series} {author} {year}"
              persistent-hint
              variant="outlined"
              density="compact"
            />
          </VCol>
          <VCol cols="12" sm="6">
            <VTextField
              v-model="settingsForm.ingest_file_template"
              label="文件名模板（不含扩展名）"
              hint="可用：{series} {number_label} {volume} {chapter} {author} {year}"
              persistent-hint
              variant="outlined"
              density="compact"
            />
          </VCol>
        </VRow>
      </VCardText>
      <VDivider />
      <VCardActions>
        <VSpacer />
        <VBtn variant="text" :disabled="saving || loading" @click="loadSettings">放弃更改</VBtn>
        <VBtn color="primary" variant="flat" :loading="saving" :disabled="loading" @click="saveSettings">保存设置</VBtn>
      </VCardActions>
    </template>
  </VCard>
</template>
