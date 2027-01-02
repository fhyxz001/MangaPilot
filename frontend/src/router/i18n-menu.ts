import type { NavMenu, NavMenuTabItem } from '@/@layouts/types'
import type { Composer } from 'vue-i18n'
import { PERMISSION_FEATURE } from '@/utils/permission'

/** MangaPilot 主导航：dashboard / manga / explore / resource / downloading / filemanager / site / setting。 */
export function getNavMenus(t: Composer['t'], doujinEnabled = true): NavMenu[] {
  const doujinMenu: NavMenu[] = doujinEnabled
    ? [
        {
          title: t('navItems.doujin'),
          icon: 'mdi-book-account-outline',
          iconColor: 'primary',
          to: '/manga/doujin',
          header: t('menu.reading'),
          admin: false,
          permission: 'manage',
        },
      ]
    : []
  return [
    {
      title: t('navItems.dashboard'),
      icon: 'mdi-home-outline',
      iconColor: 'primary',
      to: '/dashboard',
      header: t('menu.start'),
      admin: false,
      footer: true,
      permission: 'admin',
    },
    {
      title: t('navItems.mangaShelf'),
      icon: 'mdi-bookshelf',
      iconColor: 'primary',
      to: '/manga',
      header: t('menu.reading'),
      admin: false,
      footer: true,
      permission: 'manage',
    },
    ...doujinMenu,
    {
      title: t('navItems.novel'),
      icon: 'mdi-book-open-variant',
      iconColor: 'primary',
      to: '/novel',
      header: t('menu.reading'),
      admin: false,
      permission: 'manage',
    },
    {
      title: t('navItems.mangaSuwayomi'),
      icon: 'mdi-book-sync-outline',
      iconColor: 'secondary',
      to: '/manga/suwayomi',
      header: t('menu.reading'),
      admin: false,
      permission: 'manage',
    },
    {
      title: t('navItems.readingHistory'),
      icon: 'mdi-history',
      iconColor: 'primary',
      to: '/manga/history',
      header: t('menu.reading'),
      admin: false,
      permission: 'manage',
    },
    {
      title: t('navItems.explore'),
      icon: 'mdi-compass-outline',
      iconColor: 'primary',
      to: '/explore',
      header: t('menu.discovery'),
      admin: false,
      footer: true,
      permission: 'search',
    },
    {
      title: t('navItems.searchResult'),
      icon: 'mdi-magnify',
      iconColor: 'info',
      to: '/resource',
      header: t('menu.discovery'),
      admin: false,
      permission: 'search',
      feature: PERMISSION_FEATURE.SEARCH_RESOURCE,
    },
    {
      title: t('navItems.downloadManager'),
      icon: 'mdi-download-outline',
      iconColor: 'info',
      to: '/downloading',
      header: t('menu.management'),
      admin: false,
      permission: 'manage',
      feature: PERMISSION_FEATURE.MANAGE_DOWNLOADING,
    },
    {
      title: t('navItems.libraryManager'),
      icon: 'mdi-book-cog-outline',
      iconColor: 'primary',
      to: '/manga/manage',
      header: t('menu.management'),
      admin: false,
      permission: 'manage',
    },
    {
      title: t('navItems.fileManager'),
      icon: 'mdi-folder-multiple-outline',
      iconColor: 'success',
      to: '/filemanager',
      header: t('menu.management'),
      admin: true,
      permission: 'manage',
      feature: PERMISSION_FEATURE.MANAGE_FILEMANAGER,
    },
    {
      title: t('navItems.siteManager'),
      icon: 'mdi-web',
      iconColor: 'info',
      to: '/site',
      header: t('menu.system'),
      admin: true,
      permission: 'manage',
      feature: PERMISSION_FEATURE.MANAGE_SITE,
    },
    {
      title: t('navItems.settings'),
      icon: 'mdi-cog-outline',
      iconColor: 'secondary',
      to: '/setting',
      header: t('menu.system'),
      admin: true,
      permission: 'admin',
      tabs: getSettingTabs(t),
    } as NavMenu,
  ]
}

/** 系统设置标签（已摘 subscribe、messaging）。 */
export function getSettingTabs(t: Composer['t']): NavMenuTabItem[] {
  return [
    {
      title: t('settingTabs.system.title'),
      icon: 'mdi-server-network',
      tab: 'system',
      description: t('settingTabs.system.description'),
    },
    {
      title: t('navItems.librarySettings'),
      icon: 'mdi-bookshelf',
      tab: 'library',
      description: t('navItems.librarySettingsHint'),
    },
    {
      title: '同人志',
      icon: 'mdi-tag-multiple-outline',
      tab: 'doujin',
      description: 'E-Hentai 刮削与标签翻译',
    },
    {
      title: t('navItems.aiSettings'),
      icon: 'mdi-creation',
      tab: 'ai',
      description: 'Base URL · API Key · Model',
    },
    {
      title: 'MCP 接入',
      icon: 'mdi-lan-connect',
      tab: 'mcp',
      description: '内网 AI 客户端、令牌权限与调用记录',
    },
    {
      title: t('navItems.readingPreferences'),
      icon: 'mdi-book-open-page-variant-outline',
      tab: 'reading',
      description: t('navItems.readingPreferencesHint'),
    },
    {
      title: t('settingTabs.site.title'),
      icon: 'mdi-web',
      tab: 'site',
      description: t('settingTabs.site.description'),
    },
    {
      title: t('settingTabs.search.title'),
      icon: 'mdi-magnify',
      tab: 'search',
      description: t('settingTabs.search.description'),
    },
  ]
}
