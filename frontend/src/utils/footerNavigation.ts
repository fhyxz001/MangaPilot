import type { NavMenu } from '@/@layouts/types'

/** Dock 的已确定内部路由和图标，不把任意链接对象带入导航声明。 */
export type FooterMenu = NavMenu & { to: string; icon: string }

/** “更多”面板的一组入口，标题沿用菜单自身的 header。 */
export interface FooterMoreGroup {
  title: string
  items: FooterMenu[]
}

/** 只保留内部路由菜单，并补齐缺省图标。 */
function toFooterMenus(menus: NavMenu[]): FooterMenu[] {
  return menus
    .filter((menu): menu is NavMenu & { to: string } => typeof menu.to === 'string')
    .map(menu => ({ ...menu, icon: typeof menu.icon === 'string' ? menu.icon : 'mdi-apps' }))
}

/** 网页 Dock 和原生 Tab 共用现有菜单优先级，输入必须先按权限过滤。
 */
export function buildFooterMenus(authorizedMenus: NavMenu[]): FooterMenu[] {
  const menus = toFooterMenus(authorizedMenus)
  const preferred = menus.filter(menu => menu.footer === true)
  if (preferred.length >= 3) return preferred.slice(0, 3)
  const remaining = menus.filter(menu => menu.footer !== true && !preferred.some(item => item.to === menu.to))
  return [...preferred, ...remaining.slice(0, 3 - preferred.length)]
}

/** 按 header 分组列出没有进入 Dock 的页面，输入必须先按权限过滤。 */
export function buildFooterMoreGroups(authorizedMenus: NavMenu[]): FooterMoreGroup[] {
  // Dock 不足三项时会用普通菜单补位，不能只看 footer 标记。
  const dockPaths = new Set(buildFooterMenus(authorizedMenus).map(menu => menu.to))
  const groups = new Map<string, FooterMenu[]>()
  for (const menu of toFooterMenus(authorizedMenus)) {
    if (dockPaths.has(menu.to)) continue
    const items = groups.get(menu.header)
    if (items) items.push(menu)
    else groups.set(menu.header, [menu])
  }
  return Array.from(groups, ([title, items]) => ({ title, items }))
}

/** 菜单路径互为前缀（如 /manga 与 /manga/history），按最长匹配确定路由归属的菜单项。 */
export function findOwnerMenuPath(menus: NavMenu[], routePath: string): string | undefined {
  let owner: string | undefined
  for (const { to } of menus) {
    if (typeof to !== 'string' || (routePath !== to && !routePath.startsWith(`${to}/`))) continue
    if (!owner || to.length > owner.length) owner = to
  }
  return owner
}
