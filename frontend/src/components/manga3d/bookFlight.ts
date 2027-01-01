import type { BookOrigin } from './sceneHandoff'

/** 只变换正在显示的六面书体，不复制书衣、截图或再建一个渲染器。 */
export function bookFlight(dialog: HTMLElement, model: HTMLElement, origin: BookOrigin, spine: boolean) {
  const stage = model.parentElement!.getBoundingClientRect()
  const height = model.offsetHeight
  const width = model.offsetWidth
  if (!height || !width || !origin.width || !origin.height || !model.animate) return
  const dx = origin.left + origin.width / 2 - (stage.left + stage.width / 2)
  const dy = origin.top + origin.height / 2 - (stage.top + stage.height / 2)
  const angle = spine ? 87 : 0
  const depth = model.querySelector<HTMLElement>('.spine')?.offsetWidth ?? width * 0.14
  const projected = spine ? depth + width * Math.cos((angle * Math.PI) / 180) : width
  const sx = Math.min(4, origin.width / projected)
  const sy = Math.min(4, origin.height / height)
  const atShelf = `translate3d(${dx}px, ${dy}px, 0) scale(${sx}, ${sy}) rotateY(${angle}deg)`
  const atHand = getComputedStyle(model).transform
  const surfaces = Array.from(
    dialog.querySelectorAll<HTMLElement>('.scrim, .sheet-paper, header, section, .floor-shadow, .controls'),
    element => ({ element, opacity: getComputedStyle(element).opacity }),
  )
  const motions: Animation[] = []

  function stop() {
    for (const motion of motions) {
      motion.onfinish = null
      motion.cancel()
    }
    motions.length = 0
    dialog.classList.remove('in-flight')
  }
  function play(returning: boolean, done?: () => void) {
    const duration = returning ? 225 : 285
    const easing = returning ? 'cubic-bezier(.42,0,.32,1)' : 'cubic-bezier(.2,.73,.24,1)'
    const options: KeyframeAnimationOptions = { duration, easing, fill: 'both' }
    dialog.classList.add('in-flight')
    const flight = model.animate(
      returning ? [{ transform: atHand }, { transform: atShelf }] : [{ transform: atShelf }, { transform: atHand }],
      options,
    )
    motions.push(flight)
    for (const { element, opacity } of surfaces) {
      motions.push(
        element.animate(
          returning
            ? [{ opacity }, { opacity: 0, offset: 0.76 }, { opacity: 0 }]
            : [{ opacity: 0 }, { opacity: 0, offset: 0.16 }, { opacity }],
          options,
        ),
      )
    }
    flight.onfinish = () => {
      if (returning) done?.()
      else stop()
    }
  }
  return { play, stop }
}
