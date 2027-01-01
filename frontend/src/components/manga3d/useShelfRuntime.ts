import { inject, onUnmounted, provide, type InjectionKey } from 'vue'
import type { ShelfRuntime } from './shelfRuntime'

// 全局布局静态引用书架入口，不能在这里引入 Three.js；由第一个异步场景交付工厂。
type Factory = () => ShelfRuntime
const key: InjectionKey<(create: Factory) => ShelfRuntime> = Symbol('shelfRuntime')

/** 子组件先释放模型与材质，最外层最后销毁上下文。 */
export function provideShelfRuntime() {
  let runtime: ShelfRuntime | undefined
  provide(key, create => (runtime ??= create()))
  onUnmounted(() => runtime?.dispose())
  return () => runtime
}

/** 独立挂载场景时，同样需要在卸载后清理。 */
export function useShelfRuntime(create: Factory) {
  const owner = inject(key, null)
  if (owner) return owner(create)
  const runtime = create()
  onUnmounted(runtime.dispose)
  return runtime
}
