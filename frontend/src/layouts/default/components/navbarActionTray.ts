import type { InjectionKey } from 'vue'

/** 顶栏右侧小屏折叠操作栏的宿主上下文。 */
export interface NavbarActionTrayContext {
  /** 在小屏执行完操作后主动收起横向展开的操作栏。 */
  collapseTray: () => void
}

/** 顶栏右侧操作栏上下文的依赖注入键。 */
export const NAVBAR_ACTION_TRAY_KEY: InjectionKey<NavbarActionTrayContext> = Symbol('navbar-action-tray')
