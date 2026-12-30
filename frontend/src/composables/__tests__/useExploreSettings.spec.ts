import { expect, it, vi } from 'vitest'
import api from '@/api'
import { useExploreSettings } from '../useExploreSettings'

vi.mock('@/api', () => ({ default: { get: vi.fn(), put: vi.fn() } }))

it('站点与探索共用 cookie_configured，站点页不回显已有设置', async () => {
  const saved = { cookie: 'demo', cookie_configured: true }
  vi.mocked(api.get).mockResolvedValue(saved)
  vi.mocked(api.put).mockResolvedValue(saved)
  const site = useExploreSettings()
  await site.refreshCookie()
  expect(api.get).toHaveBeenCalledWith('manga/explore/settings', expect.anything())
  expect(site.cookieConfigured.value).toBe(true)
  expect(site.cookieValue.value).toBe('')
  site.cookieValue.value = ' demo '
  await site.refreshCookie(true)
  expect(api.put).toHaveBeenCalledWith('manga/explore/settings', { cookie: 'demo' }, expect.anything())
  expect(site.cookieValue.value).toBe('')
  const explore = useExploreSettings(true)
  await explore.refreshCookie()
  expect(explore.cookieValue.value).toBe('demo')
})
