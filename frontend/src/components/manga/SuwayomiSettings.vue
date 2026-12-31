<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { mangaSuwayomiApi as api, type SuwayomiSettings, type SuwayomiSettingsPayload } from '@/api/mangaSuwayomi'
import { suwayomiError } from './suwayomi'

/** 表单只编辑副本，保存成功后才替换上层使用的连接。 */
const props = defineProps<{ settings: SuwayomiSettings }>()
const emit = defineEmits<{ saved: [settings: SuwayomiSettings] }>()
function draft(data: SuwayomiSettings): SuwayomiSettingsPayload {
  return {
    enabled: data.enabled,
    base_url: data.base_url || 'http://127.0.0.1:4567',
    auth_mode: data.auth_mode,
    username: data.username || '',
    password: '',
    token: '',
    timeout: data.timeout,
  }
}
const form = ref(draft(props.settings))
const notice = ref<{ type: 'success' | 'error'; text: string }>()
watch(
  form,
  () => {
    notice.value = undefined
  },
  { deep: true, flush: 'sync' },
)
const saving = ref(false)
const testing = ref(false)
const busy = computed(() => saving.value || testing.value)
const invalidTimeout = computed(
  () => !Number.isFinite(form.value.timeout) || form.value.timeout < 2 || form.value.timeout > 120,
)
const invalidAddress = computed(() => !form.value.base_url?.trim())

async function saveSettings() {
  if (busy.value || invalidTimeout.value || (form.value.enabled && invalidAddress.value)) return
  saving.value = true
  notice.value = undefined
  try {
    const saved = await api.saveSettings({ ...form.value })
    form.value = draft(saved)
    emit('saved', saved)
    notice.value = { type: 'success', text: '配置已保存' }
  } catch (err) {
    notice.value = { type: 'error', text: suwayomiError(err, '保存配置失败') }
  } finally {
    saving.value = false
  }
}

async function testConnection() {
  if (busy.value || invalidTimeout.value || invalidAddress.value) return
  testing.value = true
  notice.value = undefined
  try {
    const info = await api.testConnection({ ...form.value })
    notice.value = {
      type: 'success',
      text: `连接成功（${info.name || 'Suwayomi'}${info.version ? ` ${info.version}` : ''}）`,
    }
  } catch (err) {
    notice.value = { type: 'error', text: suwayomiError(err, '连接 Suwayomi 失败') }
  } finally {
    testing.value = false
  }
}
</script>
<template>
  <VCard class="settings-panel mx-auto pa-4 pa-md-6">
    <VSwitch v-model="form.enabled" label="启用 Suwayomi" color="primary" hide-details :disabled="busy" />
    <p class="text-body-2 text-medium-emphasis mt-1 mb-4">
      <template v-if="!settings.enabled">启用并保存后即可使用在线功能。本地追更无需连接。</template>
      填写 MangaPilot 后端可访问的服务地址。测试连接不会保存配置。
    </p>
    <div class="settings-grid">
      <VTextField
        v-model="form.base_url"
        class="full"
        :mobile-layout="false"
        :disabled="busy"
        label="服务地址"
        placeholder="http://127.0.0.1:4567"
        hide-details="auto"
        :error-messages="form.enabled && invalidAddress ? '请输入服务地址' : ''"
      />
      <VSelect
        v-model="form.auth_mode"
        :mobile-layout="false"
        :disabled="busy"
        :items="[
          { title: '无鉴权', value: 'none' },
          { title: '用户名和密码', value: 'basic' },
          { title: 'Bearer Token', value: 'bearer' },
        ]"
        label="鉴权方式"
        hide-details
      />
      <VTextField
        v-model.number="form.timeout"
        :mobile-layout="false"
        :disabled="busy"
        type="number"
        min="2"
        max="120"
        label="请求超时（秒）"
        hide-details="auto"
        :error-messages="invalidTimeout ? '请输入 2 到 120 秒' : ''"
      />
      <template v-if="form.auth_mode === 'basic'">
        <VTextField v-model="form.username" :mobile-layout="false" :disabled="busy" label="用户名" hide-details />
        <VTextField
          v-model="form.password"
          :mobile-layout="false"
          :disabled="busy"
          type="password"
          :label="settings.password_configured ? '密码（留空保持不变）' : '密码'"
          hide-details
        />
      </template>
      <VTextField
        v-if="form.auth_mode === 'bearer'"
        v-model="form.token"
        class="full"
        :mobile-layout="false"
        :disabled="busy"
        type="password"
        :label="settings.token_configured ? 'Bearer Token（留空保持不变）' : 'Bearer Token'"
        hide-details
      />
    </div>
    <VAlert v-if="notice" :type="notice.type" variant="tonal" closable class="mt-4" @click:close="notice = undefined">{{
      notice.text
    }}</VAlert>
    <div class="d-flex flex-wrap justify-end gap-2 mt-5">
      <VBtn
        variant="tonal"
        :loading="testing"
        :disabled="saving || invalidTimeout || invalidAddress"
        @click="testConnection"
        >测试连接</VBtn
      >
      <VBtn
        color="primary"
        :loading="saving"
        :disabled="testing || invalidTimeout || (form.enabled && invalidAddress)"
        @click="saveSettings"
        >保存配置</VBtn
      >
    </div>
  </VCard>
</template>
<style scoped>
.settings-panel {
  max-width: 44rem;
}
.settings-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1.25rem;
  align-items: start;
}
.full {
  grid-column: 1/-1;
}
.settings-grid > * {
  min-width: 0;
}
@container (max-width: 33rem) {
  .settings-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
