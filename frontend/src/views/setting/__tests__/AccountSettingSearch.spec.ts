import { flushPromises, shallowMount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { expect, it, vi } from 'vitest'
import en from '@/locales/en-US'
import cn from '@/locales/zh-CN'
import tw from '@/locales/zh-TW'
import AccountSettingSearch from '../AccountSettingSearch.vue'

vi.mock('@/api', () => ({ default: { get: async (path: string) => (path === 'site/' ? [] : { value: [] }) } }))
vi.mock('@/api/configuration', () => ({ getSharedConfiguration: async () => ({}) }))
vi.mock('@/api/rule', () => ({ listFilterRuleGroups: async () => [] }))
vi.mock('@/composables/useSilentSettingRefresh', () => ({ useSilentSettingRefresh: vi.fn() }))
vi.mock('vue-toastification', () => ({ useToast: () => ({}) }))

it.each([
  ['zh-CN', cn, '设置漫画搜索的站点范围。'],
  ['zh-TW', tw, '設定漫畫搜尋的站點範圍。'],
  ['en-US', en, 'Choose which sites to search for manga.'],
] as const)('%s 搜索站点提示与设置导航使用漫画文案', async (locale, messages, hint) => {
  const i18n = createI18n({ legacy: false, locale, messages: { [locale]: messages } })
  const wrapper = shallowMount(AccountSettingSearch, {
    global: {
      plugins: [i18n],
      renderStubDefaultSlot: true,
      stubs: { VAutocomplete: true, VTextField: true, VSwitch: true },
    },
  })
  try {
    await flushPromises()
    expect(wrapper.text()).toContain(hint)
    const copy = [
      ...Object.values(messages.setting.search),
      messages.setting.system.securityImageDomainAdd,
      messages.setting.system.globalImageCacheHint,
      messages.settingTabs.system.description,
      messages.settingTabs.search.description,
    ]
    expect(copy.join(' ')).not.toMatch(/影[视視]|[电電]影|字幕|豆瓣|tmdb|movie|subtitle|video|media server/i)
  } finally {
    wrapper.unmount()
  }
})
