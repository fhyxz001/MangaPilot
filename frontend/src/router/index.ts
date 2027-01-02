import { createRouter, createWebHashHistory } from 'vue-router'
import { configureNProgress } from '@/api/nprogress'
import { setRequestNavigatingState } from '@/utils/requestOptimizer'
import { getInitializationStatus } from '@/utils/initialization'
import { PERMISSION_FEATURE } from '@/utils/permission'
import { useAuthStore, useGlobalSettingsStore, useUserStore } from '@/stores'
import { listOffline } from '@/utils/offlineBooks'

configureNProgress()

/** 服务端不可达时，只有这两个页面能完全依靠本机数据工作。 */
const offlineShelf = { path: '/manga/history', query: { view: 'offline' } }

// MangaPilot 保留路由：login / dashboard / manga / novel / resource / explore / downloading / filemanager / site / setting。
const router = createRouter({
  history: createWebHashHistory(import.meta.env.BASE_URL),
  scrollBehavior(to, from, savedPosition) {
    const keepAlive =
      typeof to.meta.keepAlive === 'function' ? Boolean(to.meta.keepAlive(to)) : Boolean(to.meta.keepAlive)
    if (keepAlive && savedPosition) return savedPosition
    return { top: 0 }
  },
  routes: [
    { path: '/', redirect: '/dashboard' },
    {
      path: '/manga/reader',
      component: () => import('../pages/manga/reader.vue'),
      meta: { keepAlive: false, permission: 'manage' },
    },
    {
      path: '/novel/reader',
      component: () => import('../pages/novel/reader.vue'),
      meta: { keepAlive: false, permission: 'manage' },
    },
    {
      // 在线章节已并入主阅读器，保留旧链接的跳转。
      path: '/manga/suwayomi/reader',
      redirect: to => ({
        path: '/manga/reader',
        query: { id: to.query.chapterId, source: 'suwayomi', cid: to.query.mangaId },
      }),
    },
    {
      path: '/',
      component: () => import('../layouts/default.vue'),
      children: [
        {
          path: '/dashboard',
          component: () => import('../pages/dashboard.vue'),
          meta: { keepAlive: true, permission: 'admin' },
        },
        {
          path: '/manga',
          component: () => import('../pages/manga/index.vue'),
          meta: { keepAlive: true, permission: 'manage' },
        },
        {
          path: '/manga/doujin',
          component: () => import('../pages/manga/doujin.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/manga/doujin/detail',
          component: () => import('../pages/manga/doujin-detail.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/novel',
          component: () => import('../pages/novel/index.vue'),
          meta: { keepAlive: true, permission: 'manage' },
        },
        {
          path: '/novel/detail',
          component: () => import('../pages/novel/detail.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/manga/all',
          component: () => import('../pages/manga/all.vue'),
          meta: { keepAlive: true, permission: 'manage' },
        },
        {
          path: '/manga/history',
          component: () => import('../components/manga/ReadingHub.vue'),
          meta: { keepAlive: true, permission: 'manage' },
        },
        {
          path: '/manga/115',
          component: () => import('../pages/manga/cloud115.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/manga/suwayomi',
          component: () => import('../pages/manga/suwayomi.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/manga/suwayomi/detail',
          component: () => import('../pages/manga/suwayomi-detail.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/manga/manage',
          component: () => import('../pages/manga/manage.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/manga/detail',
          component: () => import('../pages/manga/detail.vue'),
          meta: { keepAlive: false, permission: 'manage' },
        },
        {
          path: '/manga/ingest',
          redirect: { path: '/manga', query: {} },
        },
        {
          path: '/explore',
          component: () => import('../pages/explore/index.vue'),
          meta: { keepAlive: true, permission: 'search' },
        },
        {
          path: '/explore/detail',
          component: () => import('../pages/explore/detail.vue'),
          meta: { keepAlive: false, permission: 'search' },
        },
        {
          // 原生搜索以专用路由投影顶栏搜索面板；网页直接打开此路径时仍可搜索。
          path: '/search',
          component: () => import('../pages/search.vue'),
          meta: { keepAlive: false, permission: 'search' },
        },
        {
          path: '/resource',
          component: () => import('../pages/resource.vue'),
          meta: { keepAlive: true, permission: 'search', feature: PERMISSION_FEATURE.SEARCH_RESOURCE },
        },
        {
          path: '/downloading',
          component: () => import('../pages/reorganize/downloading.vue'),
          meta: { keepAlive: true, permission: 'manage', feature: PERMISSION_FEATURE.MANAGE_DOWNLOADING },
        },
        {
          path: '/site',
          component: () => import('../pages/site.vue'),
          meta: { keepAlive: true, permission: 'manage', feature: PERMISSION_FEATURE.MANAGE_SITE },
        },
        {
          path: '/setting',
          component: () => import('../pages/setting.vue'),
          meta: { keepAlive: true, permission: 'admin' },
        },
        {
          path: '/filemanager',
          component: () => import('../pages/reorganize/filemanager.vue'),
          meta: {
            keepAlive: true,
            permission: 'manage',
            feature: PERMISSION_FEATURE.MANAGE_FILEMANAGER,
            hideFooter: true,
          },
        },
      ],
    },
    {
      path: '/',
      component: () => import('../layouts/blank.vue'),
      children: [
        { path: 'login', component: () => import('../pages/login.vue'), meta: { public: true } },
        { path: 'service-status', component: () => import('../pages/service-status.vue'), meta: { public: true } },
        { path: '/:pathMatch(.*)*', component: () => import('../pages/[...all].vue') },
      ],
    },
  ],
})

router.beforeEach(async (to, _from, next) => {
  // 兼容收藏夹和旧客户端指向「漫画管理 → 我的阅读」的链接。
  if (to.path === '/manga/manage' && to.query.tab === 'reading') {
    next({ path: '/manga/history', query: { view: to.query.view }, replace: true })
    return
  }

  setRequestNavigatingState(true)
  if (to.path === '/service-status') {
    next()
    return
  }

  let initStatus
  try {
    initStatus = await getInitializationStatus()
  } catch {
    setRequestNavigatingState(false)
    const downloaded = await listOffline()
      .then(books => books.length > 0)
      .catch(() => false)
    const readable = to.path === '/manga/reader' || (to.path === offlineShelf.path && to.query.view === 'offline')
    if (downloaded && readable) next()
    // 设备完全断网时直接进入已下载列表；服务重启等情况仍显示状态页并自动重连。
    else if (downloaded && !navigator.onLine) next(offlineShelf)
    else next('/service-status')
    return
  }

  const authStore = useAuthStore()
  const userStore = useUserStore()

  // 未初始化账号时强制进入首次初始化登录页。
  if (!initStatus.initialized) {
    if (authStore.token) authStore.resetSession()
    if (to.path === '/login') {
      next()
      return
    }
    if (to.fullPath && to.fullPath !== '/') authStore.setOriginalPath(to.fullPath)
    next('/login')
    return
  }

  // 已初始化但未登录时跳转登录页。
  if (!authStore.token) {
    if (to.path === '/login') {
      next()
      return
    }
    if (to.fullPath && to.fullPath !== '/') authStore.setOriginalPath(to.fullPath)
    next('/login')
    return
  }

  // 校验已保存令牌并拉取当前用户资料（顺带在必要时续期资源 Cookie）。
  const validSession = await userStore.ensureCurrentUserLoaded()
  if (!validSession) {
    authStore.resetSession()
    if (to.path === '/login') {
      next()
      return
    }
    if (to.fullPath && to.fullPath !== '/') authStore.setOriginalPath(to.fullPath)
    next('/login')
    return
  }

  if (to.path === '/login') {
    const target =
      authStore.originalPath && !authStore.originalPath.startsWith('/login') ? authStore.originalPath : '/dashboard'
    authStore.setOriginalPath(null)
    next(target)
    return
  }

  if (to.path.startsWith('/manga/doujin')) {
    const settings = useGlobalSettingsStore()
    if (!settings.isInitialized) await settings.initialize()
    if (settings.get('DOUJIN_GLOBAL_ENABLED') === false) {
      next('/manga')
      return
    }
  }

  next()
})

router.afterEach(() => {
  setTimeout(() => setRequestNavigatingState(false), 100)
})

export default router
