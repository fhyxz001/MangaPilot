import type { NavMenu, NavMenuTabItem } from '@/@layouts/types'
import type { Composer } from 'vue-i18n'
import { PERMISSION_FEATURE } from '@/utils/permission'

/** MangaPilot 主导航：dashboard / manga / explore / resource / downloading / filemanager / site / setting。 */
export function getNavMenus(t: Composer['t']): NavMenu[] {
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
      header: t('menu.start'),
      admin: false,
      footer: true,
      permission: 'manage',
    },
    {
      title: t('navItems.explore'),
      icon: 'mdi-compass-outline',
      iconColor: 'primary',
      to: '/explore',
      header: t('menu.start'),
      admin: false,
      footer: true,
      permission: 'search',
    },
    {
      title: '115 云书架',
      icon: 'mdi-cloud-outline',
      iconColor: 'info',
      to: '/manga/115',
      header: t('menu.start'),
      admin: false,
      permission: 'manage',
    },
    {
      title: t('navItems.mangaSuwayomi'),
      icon: 'mdi-book-sync-outline',
      iconColor: 'secondary',
      to: '/manga/suwayomi',
      header: t('menu.start'),
      admin: false,
      permission: 'manage',
    },
    {
      title: '漫画管理',
      icon: 'mdi-bookshelf',
      iconColor: 'primary',
      to: '/manga/manage',
      header: t('menu.organize'),
      admin: false,
      permission: 'manage',
    },
    {
      title: t('navItems.mangaIngest'),
      icon: 'mdi-inbox-arrow-down',
      iconColor: 'info',
      to: '/manga/ingest',
      header: t('menu.organize'),
      admin: false,
      permission: 'manage',
    },
    {
      title: t('navItems.searchResult'),
      icon: 'mdi-magnify',
      iconColor: 'info',
      to: '/resource',
      header: t('menu.start'),
      admin: false,
      permission: 'search',
      feature: PERMISSION_FEATURE.SEARCH_RESOURCE,
    },
    {
      title: t('navItems.downloadManager'),
      icon: 'mdi-download-outline',
      iconColor: 'info',
      to: '/downloading',
      header: t('menu.organize'),
      admin: false,
      permission: 'manage',
      feature: PERMISSION_FEATURE.MANAGE_DOWNLOADING,
    },
    {
      title: t('navItems.fileManager'),
      icon: 'mdi-folder-multiple-outline',
      iconColor: 'success',
      to: '/filemanager',
      header: t('menu.organize'),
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

/** 系统设置标签（已摘 subscribe）。 */
export function getSettingTabs(t: Composer['t']): NavMenuTabItem[] {
  return [
    { title: t('settingTabs.system.title'), icon: 'mdi-server-network', tab: 'system', description: t('settingTabs.system.description') },
    { title: t('settingTabs.site.title'), icon: 'mdi-web', tab: 'site', description: t('settingTabs.site.description') },
    { title: t('settingTabs.search.title'), icon: 'mdi-magnify', tab: 'search', description: t('settingTabs.search.description') },
    { title: t('settingTabs.messaging.title'), icon: 'mdi-message-processing-outline', tab: 'messaging', description: t('settingTabs.messaging.description') },
  ]
}
