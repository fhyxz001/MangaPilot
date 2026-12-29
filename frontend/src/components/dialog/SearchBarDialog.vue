<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { getNavMenus, getSettingTabs } from '@/router/i18n-menu'
import type { NativePanelSource } from '@/native/registry'
import { nativePanelId } from '@/native/panel'

// 全局搜索：只保留资源搜索与保留菜单导航（媒体/订阅/插件搜索已移除）。
const props = withDefaults(
  defineProps<{
    modelValue: boolean
    showActivator?: boolean
  }>(),
  { showActivator: false },
)
const emit = defineEmits(['close', 'update:modelValue'])
const { t } = useI18n()
const router = useRouter()

const dialog = computed({
  get: () => props.modelValue,
  set: val => emit('update:modelValue', val),
})
const searchWord = ref('')
const searchWordInput = ref<{ focus: () => void } | null>(null)

interface MenuEntry {
  title: string
  to: string
  icon?: string
}

const menuEntries = computed<MenuEntry[]>(() => {
  const entries: MenuEntry[] = []
  for (const menu of getNavMenus(t)) {
    if (typeof menu.to === 'string') entries.push({ title: menu.title, to: menu.to, icon: menu.icon as string })
  }
  for (const tab of getSettingTabs(t)) {
    entries.push({ title: tab.title, to: `/setting?tab=${tab.tab}`, icon: tab.icon })
  }
  return entries
})

const matchedMenus = computed(() => {
  const word = searchWord.value.trim().toLowerCase()
  if (!word) return menuEntries.value
  return menuEntries.value.filter(item => item.title.toLowerCase().includes(word))
})

function closeSearch() {
  dialog.value = false
  emit('close')
}

function goPage(to: string) {
  closeSearch()
  void router.push(to)
}

function searchResource() {
  const keyword = searchWord.value.trim()
  if (!keyword) return
  closeSearch()
  void router.push({ path: '/resource', query: { keyword } })
}

function focusSearchInput() {
  void nextTick(() => searchWordInput.value?.focus())
}

function nativePanel(): NativePanelSource {
  return {
    title: t('common.search'),
    sections: [
      {
        id: 'resource',
        items: [
          {
            id: nativePanelId('resource-search', searchWord.value),
            title: t('navItems.searchResult'),
            subtitle: searchWord.value || undefined,
            invoke: searchResource,
          },
        ],
      },
      {
        id: 'menus',
        items: matchedMenus.value.map(item => ({
          id: nativePanelId('menu', item.to),
          title: item.title,
          invoke: () => goPage(item.to),
        })),
      },
    ],
    onQuery: (text: string) => {
      searchWord.value = text
    },
  }
}

function nativeSearchPage(): NativePanelSource {
  return nativePanel()
}

defineExpose({ focusSearchInput, nativePanel, nativeSearchPage })
</script>

<template>
  <div>
    <IconBtn v-if="showActivator" :aria-label="t('common.search')" @click="dialog = true">
      <VIcon icon="mdi-magnify" />
    </IconBtn>
    <VDialog v-model="dialog" max-width="40rem" @after-enter="focusSearchInput">
      <VCard>
        <VCardText>
          <VTextField
            ref="searchWordInput"
            v-model="searchWord"
            :label="t('common.search')"
            prepend-inner-icon="mdi-magnify"
            autofocus
            clearable
            @keydown.enter="searchResource"
          />
          <VList>
            <VListItem v-if="searchWord.trim()" prepend-icon="mdi-magnify" @click="searchResource">
              <VListItemTitle>{{ t('navItems.searchResult') }}: {{ searchWord.trim() }}</VListItemTitle>
            </VListItem>
            <VListItem
              v-for="item in matchedMenus"
              :key="item.to"
              :prepend-icon="item.icon || 'mdi-menu'"
              @click="goPage(item.to)"
            >
              <VListItemTitle>{{ item.title }}</VListItemTitle>
            </VListItem>
          </VList>
        </VCardText>
      </VCard>
    </VDialog>
  </div>
</template>
