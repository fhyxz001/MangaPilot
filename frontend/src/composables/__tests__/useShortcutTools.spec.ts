import { expect, it, vi } from 'vitest'
import { useShortcutTools } from '../useShortcutTools'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores', () => ({ useUserStore: () => ({ superUser: true, permissions: [] }) }))
vi.mock('@/utils/permission', () => ({
  buildUserPermissionContext: () => ({ is_superuser: true }),
  filterItemsByPermission: (items: unknown[]) => items,
  hasItemPermission: () => true,
}))
vi.mock('@/composables/useSharedDialog', () => ({ openSharedDialog: vi.fn() }))

it('只保留漫画版当前可用的捷径入口', () => {
  const { visibleShortcuts } = useShortcutTools()

  expect(visibleShortcuts.value.map(item => item.dialog)).toEqual(['logging', 'netTest', 'scheduler', 'systemTest'])
})
