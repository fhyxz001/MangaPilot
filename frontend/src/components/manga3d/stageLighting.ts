import type { StageMood } from './types'

// 近景有 PMREM 反射，展厅仅有半球补光，因此共享色温、分别标定照度。
const lighting = {
  alabaster: {
    sky: 0xf6faff,
    ground: 0xd9dde4,
    sun: 0xfffaf0,
    strip: 0xfff1d8,
    backdrop: 0xc9ced6,
    lining: 0xfff3de,
    poster: 0xffffff,
    shelfFill: 1.15,
    shelfKey: 1.55,
    shelfShadow: 0.72,
    wash: 0.08,
    glow: 0.05,
    storeFill: 2.38,
    storeKey: 1.26,
    storeShadow: 0.56,
  },
  afternoon: {
    sky: 0xfff7ed,
    ground: 0xe0c4a5,
    sun: 0xffdfb5,
    strip: 0xffe5bf,
    backdrop: 0xcab39a,
    lining: 0xffdfb9,
    poster: 0xffefda,
    shelfFill: 1.06,
    shelfKey: 1.67,
    shelfShadow: 0.79,
    wash: 0.15,
    glow: 0.1,
    storeFill: 2.19,
    storeKey: 1.47,
    storeShadow: 0.64,
  },
  obsidian: {
    sky: 0xdce6f7,
    ground: 0xc2cad6,
    sun: 0xfff4e6,
    strip: 0xfff6e5,
    backdrop: 0x333a46,
    lining: 0xe1c39e,
    poster: 0xe0e4eb,
    shelfFill: 1.08,
    shelfKey: 1.62,
    shelfShadow: 0.68,
    wash: 0.3,
    glow: 0.24,
    storeFill: 1.92,
    storeKey: 1.22,
    storeShadow: 0.58,
  },
} as const

/** 只改变光源与非受光表面的颜色，保留木皮、纸张和印刷品的固有色。 */
export function stageLighting(mood: StageMood) {
  return lighting[mood]
}
