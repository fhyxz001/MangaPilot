import { shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import VerticalNav from '../VerticalNav.vue'

vi.mock('vue-router', () => ({ useRoute: () => ({ path: '/dashboard' }) }))
vi.mock('vuetify', async importOriginal => {
  const actual = await importOriginal<typeof import('vuetify')>()
  return { ...actual, useDisplay: () => ({ mdAndDown: false }) }
})
vi.mock('vue-i18n', async importOriginal => {
  const actual = await importOriginal<typeof import('vue-i18n')>()
  return { ...actual, useI18n: () => ({ t: (key: string) => key }) }
})
vi.mock('@/stores', () => ({
  useGlobalSettingsStore: () => ({ get: () => false }),
}))

it('标题只显示 MangaPilot 品牌，不附带 v3 运行时标识', () => {
  const wrapper = shallowMount(VerticalNav, {
    props: { isOverlayNavActive: false, toggleIsOverlayNavActive: vi.fn() },
    global: {
      stubs: {
        RouterLink: { template: '<a><slot /></a>' },
        ThemeLogoMark: true,
        PerfectScrollbar: { template: '<ul><slot /></ul>' },
      },
    },
  })

  try {
    expect(wrapper.text()).toContain('MangaPilot')
    expect(wrapper.text()).not.toMatch(/\bv3t?\b/i)
  } finally {
    wrapper.unmount()
  }
})
