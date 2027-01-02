<script lang="ts" setup>
import { useToast } from 'vue-toastification'
import type { DownloaderConf, Site } from '@/api/types'
import { doneNProgress, startNProgress } from '@/api/nprogress'
import { numberValidator, requiredValidator } from '@/@validators'
import api from '@/api'
import { getApiBusinessErrorMessage } from '@/api/client'
import { useDisplay } from 'vuetify'
import { useI18n } from 'vue-i18n'

// 国际化
const { t } = useI18n()

// 显示器宽度
const display = useDisplay()

// 输入参数
const props = defineProps({
  siteid: Number,
  oper: String,
})

// 注册事件
const emit = defineEmits(['save', 'remove', 'close'])

// 站点编辑表单数据
const siteForm = ref<Site>({
  id: props.siteid ?? 0,
  url: '',
  rss: '',
  cookie: '',
  ua: '',
  pri: 0,
  is_active: true,
  limit_interval: 0,
  limit_seconds: 0,
  name: '',
  domain: '',
  downloader: '',
})

// 提示框
const $toast = useToast()

// 维护类型
const siteType = ref('cookie')

// 是否限流
const isLimit = ref(false)

// 状态下拉项
const statusItems = [
  { title: t('site.status.enabled'), value: true },
  { title: t('site.status.disabled'), value: false },
]

// 生成1到50的优先级下拉框选项
const priorityItems = ref(
  Array.from({ length: 100 }, (_, i) => i + 1).map(item => ({
    title: item,
    value: item,
  })),
)

// 下载器选项
const downloaderOptions = ref<{ title: string; value: string }[]>([])

interface SiteParserOption {
  name: string
  label: string
  schema: string
  auth_mode: string
  domains: string[]
  description: string
}

const parserSpecs = ref<SiteParserOption[]>([])
const selectedParser = ref('auto')
const customApiUrl = ref('')

const parserSelectItems = computed(() => [
  { title: '自动识别（按域名匹配专站）', value: 'auto' },
  ...parserSpecs.value.map(item => ({ title: item.label, value: item.name })),
])

const detectedParser = computed<SiteParserOption | null>(() => {
  if (!parserSpecs.value.length) return null
  if (selectedParser.value && selectedParser.value !== 'auto') {
    return parserSpecs.value.find(item => item.name === selectedParser.value) ?? null
  }
  const rawUrl = String(siteForm.value.url || siteForm.value.domain || '').trim().toLowerCase()
  let host = ''
  if (rawUrl) {
    try {
      host = new URL(rawUrl.includes('://') ? rawUrl : `https://${rawUrl}`).hostname.toLowerCase()
    } catch {
      host = rawUrl.replace(/^https?:\/\//, '').split('/')[0]
    }
  }
  if (host) {
    const matched = parserSpecs.value.find(spec =>
      spec.domains.some(domain => host === domain || host.endsWith(`.${domain}`)),
    )
    if (matched) return matched
  }
  const cred = String(siteForm.value.apikey || siteForm.value.token || '').trim()
  if (cred.startsWith('fxo_')) {
    return parserSpecs.value.find(item => item.name === 'FluxTorrent') ?? null
  }
  return parserSpecs.value.find(item => item.name === 'NexusPhpSpider') ?? null
})

const parserHint = computed(() => {
  const spec = detectedParser.value
  if (!spec) return '留作自动识别时将按域名自动选择专站爬虫，否则回退通用 NexusPHP'
  const prefix = selectedParser.value === 'auto' ? `当前自动匹配：${spec.label}` : `已指定：${spec.label}`
  return spec.description ? `${prefix} · ${spec.description}` : prefix
})

async function loadParserOptions() {
  try {
    const list = await api.get<SiteParserOption[]>('site/parsers', { feedback: 'silent' })
    if (Array.isArray(list)) parserSpecs.value = list
  } catch (error) {
    console.error('Failed to load site parsers', error)
  }
}

function hydrateParserFromNote() {
  const note = (siteForm.value as Site & { note?: unknown }).note
  if (note && typeof note === 'object' && !Array.isArray(note)) {
    const record = note as Record<string, unknown>
    selectedParser.value = typeof record.parser === 'string' && record.parser.trim() ? record.parser.trim() : 'auto'
    customApiUrl.value = typeof record.api_url === 'string' ? record.api_url : ''
  } else {
    selectedParser.value = 'auto'
    customApiUrl.value = ''
  }
}

function syncParserToNote() {
  const existing = (siteForm.value as Site & { note?: unknown }).note
  const base: Record<string, unknown> =
    existing && typeof existing === 'object' && !Array.isArray(existing)
      ? { ...(existing as Record<string, unknown>) }
      : {}
  if (selectedParser.value && selectedParser.value !== 'auto') {
    base.parser = selectedParser.value
  } else {
    delete base.parser
  }
  const cleanApi = customApiUrl.value.trim()
  if (cleanApi) {
    base.api_url = cleanApi
  } else {
    delete base.api_url
  }
  if (Object.keys(base).length > 0) {
    ;(siteForm.value as Site & { note?: unknown }).note = base
  } else if (existing && typeof existing === 'object' && !Array.isArray(existing)) {
    ;(siteForm.value as Site & { note?: unknown }).note = null
  }
}

async function loadDownloaderSetting() {
  try {
    const downloaders: DownloaderConf[] = await api.get('download/clients')
    downloaderOptions.value = [
      { title: t('common.default'), value: '' },
      ...downloaders.map(item => ({
        title: item.name,
        value: item.name,
      })),
    ]
  } catch (error) {
    console.error(t('site.errors.loadDownloader'), error)
  }
}

// 查询站点信息
async function fetchSiteInfo() {
  try {
    siteForm.value = await api.get(`site/${props.siteid}`)
    siteForm.value.proxy = siteForm.value.proxy === 1
    siteForm.value.render = siteForm.value.render === 1
    hydrateParserFromNote()
  } catch (error) {
    console.error(error)
  }
}

// 调用API 新增站点
async function addSite() {
  if (!siteForm.value?.url) return
  syncParserToNote()
  startNProgress()
  try {
    await api.post('site/', siteForm.value, { feedback: 'silent' })
    $toast.success(t('site.messages.addSuccess'))
    emit('save')
  } catch (error) {
    const message = getApiBusinessErrorMessage(error)
    $toast.error(message ? `${t('site.messages.addFailed')}：${message}` : t('site.messages.addFailed'))
    console.error(error)
  }
  doneNProgress()
}

// 调用API更新站点信息
async function updateSiteInfo() {
  syncParserToNote()
  startNProgress()
  try {
    if (isLimit.value) {
      siteForm.value.limit_interval = siteForm.value.limit_interval || 0
      siteForm.value.limit_count = siteForm.value.limit_count || 0
      siteForm.value.limit_seconds = siteForm.value.limit_seconds || 0
    } else {
      siteForm.value.limit_interval = 0
      siteForm.value.limit_count = 0
      siteForm.value.limit_seconds = 0
    }
    await api.put('site/', siteForm.value, { feedback: 'silent' })
    $toast.success(`${siteForm.value?.name} ${t('site.messages.updateSuccess')}`)
    emit('save')
  } catch (error) {
    const message = getApiBusinessErrorMessage(error)
    $toast.error(
      message
        ? `${siteForm.value?.name} ${t('site.messages.updateFailed')}：${message}`
        : `${siteForm.value?.name} ${t('site.messages.updateFailed')}！`,
    )
    console.error(error)
  }
  doneNProgress()
}

onMounted(async () => {
  await loadParserOptions()
  if (props.oper !== 'add') {
    await fetchSiteInfo()
    if (siteForm.value.limit_interval || siteForm.value.limit_count || siteForm.value.limit_seconds)
      isLimit.value = true
    if (siteForm.value.apikey || siteForm.value.token) siteType.value = 'api'
  }
  await loadDownloaderSetting()
})
</script>

<template>
  <VDialog scrollable :close-on-back="false" eager max-width="45rem" :fullscreen="!display.mdAndUp.value">
    <VCard>
      <VCardItem :class="['pe-12', props.oper === 'add' ? 'py-3' : 'py-2']">
        <template #prepend>
          <VIcon :icon="oper == 'add' ? 'mdi-web-plus' : 'mdi-web'" class="me-2" />
        </template>
        <VCardTitle>{{ `${props.oper === 'add' ? t('site.actions.add') : t('site.actions.edit')}` }}</VCardTitle>
        <VCardSubtitle>{{ siteForm.name }}</VCardSubtitle>
      </VCardItem>
      <VDialogCloseBtn @click="emit('close')" />
      <VDivider />
      <VCardText>
        <VForm @submit.prevent="() => {}">
          <VRow>
            <VCol cols="12" md="6">
              <VTextField
                v-model="siteForm.url"
                :label="t('site.fields.url')"
                :rules="[requiredValidator]"
                :hint="t('site.hints.url')"
                persistent-hint
                prepend-inner-icon="mdi-web"
              />
            </VCol>
            <VCol cols="6" md="3">
              <VAutocomplete
                v-model="siteForm.pri"
                :label="t('site.fields.priority')"
                :items="priorityItems"
                :rules="[requiredValidator]"
                :hint="t('site.hints.priority')"
                persistent-hint
                prepend-inner-icon="mdi-priority-high"
              />
            </VCol>
            <VCol cols="6" md="3">
              <VSelect
                v-model="siteForm.is_active"
                :items="statusItems"
                :label="t('site.fields.status')"
                :hint="t('site.hints.status')"
                persistent-hint
                prepend-inner-icon="mdi-toggle-switch"
              />
            </VCol>
          </VRow>
          <VRow>
            <VCol cols="12" md="6">
              <VTextField
                v-model="siteForm.rss"
                :label="t('site.fields.rss')"
                :hint="t('site.hints.rss')"
                persistent-hint
                prepend-inner-icon="mdi-rss"
              />
            </VCol>
            <VCol cols="6" md="3">
              <VTextField
                v-model="siteForm.timeout"
                class="num"
                :label="t('site.fields.timeout')"
                :hint="t('site.hints.timeout')"
                persistent-hint
                prepend-inner-icon="mdi-timer"
              />
            </VCol>
            <VCol cols="6" md="3">
              <VAutocomplete
                v-model="siteForm.downloader"
                :label="t('site.fields.downloader')"
                :items="downloaderOptions"
                :hint="t('site.hints.downloader')"
                persistent-hint
                prepend-inner-icon="mdi-download"
              />
            </VCol>
            <VCol cols="12">
              <VSelect
                v-model="selectedParser"
                label="搜索适配器（专站爬虫）"
                :items="parserSelectItems"
                :hint="parserHint"
                persistent-hint
                prepend-inner-icon="mdi-spider-web"
              />
            </VCol>
          </VRow>
          <VTabs v-model="siteType" show-arrows class="v-tabs-pill mt-3">
            <VTab value="cookie" selected-class="v-tab--selected">
              <div>
                <VIcon size="20" start icon="mdi-cookie" />
                Cookie
              </div>
            </VTab>
            <VTab value="api" selected-class="v-tab--selected">
              <div>
                <VIcon size="20" start icon="mdi-api" />
                API
              </div>
            </VTab>
          </VTabs>
          <VWindow v-model="siteType" class="my-3 disable-tab-transition" :touch="false">
            <VWindowItem value="cookie">
              <VRow>
                <VCol cols="12">
                  <VTextarea
                    v-model="siteForm.cookie"
                    :label="t('site.fields.cookie')"
                    :hint="t('site.hints.cookie')"
                    persistent-hint
                    prepend-inner-icon="mdi-cookie"
                  />
                </VCol>
                <VCol cols="12">
                  <VTextField
                    v-model="siteForm.ua"
                    :label="t('site.fields.userAgent')"
                    :hint="t('site.hints.userAgent')"
                    persistent-hint
                    prepend-inner-icon="mdi-web-box"
                  />
                </VCol>
              </VRow>
            </VWindowItem>
            <VWindowItem value="api">
              <VRow>
                <VCol cols="12" md="6">
                  <VTextField
                    v-model="siteForm.token"
                    :label="t('site.fields.authorization')"
                    :hint="t('site.hints.authorization')"
                    persistent-hint
                    prepend-inner-icon="mdi-key"
                  />
                </VCol>
                <VCol cols="12" md="6">
                  <VTextField
                    v-model="siteForm.apikey"
                    :label="t('site.fields.apiKey')"
                    :hint="t('site.hints.apiKey')"
                    persistent-hint
                    prepend-inner-icon="mdi-api"
                  />
                </VCol>
                <VCol cols="12">
                  <VTextField
                    v-model="customApiUrl"
                    label="自定义 API 地址（可选）"
                    placeholder="留空按站点地址自动推导，如 https://api.m-team.cc"
                    hint="仅在专站使用独立或反代 API 域名时填写"
                    persistent-hint
                    prepend-inner-icon="mdi-link-variant"
                  />
                </VCol>
              </VRow>
            </VWindowItem>
          </VWindow>
          <VRow>
            <VCol cols="12" md="4">
              <VSwitch v-model="isLimit" :label="t('site.fields.limitAccess')" />
            </VCol>
          </VRow>
          <VRow v-if="isLimit">
            <VCol cols="12" md="4">
              <VTextField
                v-model="siteForm.limit_interval"
                class="num"
                :label="t('site.fields.limitInterval')"
                :rules="[numberValidator]"
                :hint="t('site.hints.limitInterval')"
                persistent-hint
                prepend-inner-icon="mdi-clock-outline"
              />
            </VCol>
            <VCol cols="12" md="4">
              <VTextField
                v-model="siteForm.limit_count"
                class="num"
                :label="t('site.fields.limitCount')"
                :rules="[numberValidator]"
                :hint="t('site.hints.limitCount')"
                persistent-hint
                prepend-inner-icon="mdi-counter"
              />
            </VCol>
            <VCol cols="12" md="4">
              <VTextField
                v-model="siteForm.limit_seconds"
                class="num"
                :label="t('site.fields.limitSeconds')"
                :rules="[numberValidator]"
                :hint="t('site.hints.limitSeconds')"
                persistent-hint
                prepend-inner-icon="mdi-timer-sand"
              />
            </VCol>
          </VRow>
          <VRow>
            <VCol cols="12" md="6">
              <VSwitch
                v-model="siteForm.proxy"
                :label="t('site.fields.useProxy')"
                :hint="t('site.hints.useProxy')"
                persistent-hint
              />
            </VCol>
            <VCol cols="12" md="6">
              <VSwitch
                v-model="siteForm.render"
                :label="t('site.fields.browserSimulation')"
                :hint="t('site.hints.browserSimulation')"
                persistent-hint
              />
            </VCol>
          </VRow>
        </VForm>
      </VCardText>
      <VDivider />
      <VCardActions class="app-dialog-actions">
        <VSpacer />
        <VBtn
          v-if="props.oper === 'add'"
          color="primary"
          variant="flat"
          @click="addSite"
          prepend-icon="mdi-plus"
          class="px-5"
        >
          {{ t('site.actions.add') }}
        </VBtn>
        <VBtn
          v-else
          color="primary"
          variant="flat"
          @click="updateSiteInfo"
          prepend-icon="mdi-content-save"
          class="px-5"
        >
          {{ t('common.save') }}
        </VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>
