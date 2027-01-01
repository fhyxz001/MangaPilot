<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { loadEhSettings, parseEhDictionary, saveEhSettings, type EhOptions } from '@/api/doujinEh'
import api from '@/api'
import { useGlobalSettingsStore } from '@/stores'

const language = ref<EhOptions['language']>('both')
const configured = ref(false)
const cookie = ref('')
const clearCookie = ref(false)
const count = ref(0)
const file = ref<File | null>(null)
const busy = ref(false)
const message = ref('')
const error = ref(false)
const globalSettings = useGlobalSettingsStore()
const doujinGlobalEnabled = ref(globalSettings.get('DOUJIN_GLOBAL_ENABLED') !== false)
const languages = [
  { title: '中文', value: 'zh' },
  { title: '英文', value: 'en' },
  { title: '双语', value: 'both' },
]

async function update(save: boolean) {
  busy.value = true
  message.value = ''
  error.value = false
  try {
    let dictionary
    if (save && file.value) {
      if (file.value.size > 100 * 1024 * 1024) throw new Error('文件过大')
      dictionary = parseEhDictionary(await file.value.text())
    }
    const data = save
      ? await saveEhSettings(language.value, clearCookie.value ? '' : cookie.value.trim() || undefined, dictionary)
      : await loadEhSettings()
    language.value = data.language
    configured.value = data.configured
    count.value = Object.keys(data.dictionary).length
    if (save) message.value = '已保存，上架作品的英文标签保持不变。'
    clearCookie.value = false
    cookie.value = ''
    file.value = null
  } catch {
    error.value = true
    message.value = save ? '保存失败，请检查 Cookie 与词典格式（上限 100 MB）。' : '无法读取同人志设置，请重试。'
  } finally {
    busy.value = false
  }
}
onMounted(() => update(false))

/** 全局入口可见性随登录用户设置持久化，失败时恢复原值。 */
async function saveDoujinVisibility(value: boolean | null) {
  const enabled = value === true
  const previous = globalSettings.get('DOUJIN_GLOBAL_ENABLED') !== false
  doujinGlobalEnabled.value = enabled
  globalSettings.setData({ ...globalSettings.getData, DOUJIN_GLOBAL_ENABLED: enabled })
  try {
    await api.post('system/env', { DOUJIN_GLOBAL_ENABLED: enabled }, { feedback: 'all' })
    globalSettings.setData({ ...globalSettings.getData, DOUJIN_GLOBAL_ENABLED: enabled })
  } catch {
    doujinGlobalEnabled.value = previous
    globalSettings.setData({ ...globalSettings.getData, DOUJIN_GLOBAL_ENABLED: previous })
  }
}
</script>

<template>
  <VCard title="同人志 · 画廊与标签" class="pa-2">
    <VCardText class="pb-0">
      <VSwitch
        :model-value="doujinGlobalEnabled"
        label="全局显示同人志入口"
        hint="关闭后隐藏导航入口，并阻止通过链接打开同人志页面。"
        persistent-hint
        color="primary"
        density="compact"
        @update:model-value="saveDoujinVisibility"
      />
    </VCardText>
    <VCardText class="d-flex flex-column ga-4">
      <p>手动刮削会向 E-Hentai 发送画廊编号、封面 SHA-1 摘要或标题与标签，不上传图片。请求间隔至少 4 秒。</p>
      <VTextField
        v-model="cookie"
        type="password"
        autocomplete="new-password"
        label="ExHentai Cookie（可选）"
        :disabled="clearCookie || busy"
        :hint="
          configured
            ? '已配置；留空保持不变，不回显原值。'
            : '留空使用公开站。凭据仅存于本机同人志索引，请保护配置目录。'
        "
      />
      <VCheckbox v-if="configured" v-model="clearCookie" label="清除已保存的 Cookie" hide-details />
      <VDivider />
      <VSelect v-model="language" :items="languages" label="标签显示语言" hide-details />
      <p>
        离线词典 · {{ count.toLocaleString() }} 条。下载
        <a href="https://github.com/EhTagTranslation/Database/releases/latest" target="_blank" rel="noopener noreferrer"
          >EhTagTranslation Database</a
        >
        的 db.text.json 并导入以更新译名。原作者及社区贡献者，
        <a href="https://creativecommons.org/licenses/by-nc-sa/3.0/" target="_blank" rel="noopener noreferrer"
          >CC BY-NC-SA 3.0</a
        >。未翻译的标签显示原文。
      </p>
      <VFileInput v-model="file" accept=".json" label="导入或更新本地词典" hide-details />
      <VAlert v-if="message" :type="error ? 'warning' : 'success'" density="compact" variant="tonal">{{
        message
      }}</VAlert>
      <div class="d-flex ga-2">
        <VBtn :loading="busy" color="primary" @click="update(true)">保存同人志设置</VBtn>
        <VBtn v-if="error" variant="text" @click="update(false)">重新读取</VBtn>
      </div>
    </VCardText>
  </VCard>
</template>
