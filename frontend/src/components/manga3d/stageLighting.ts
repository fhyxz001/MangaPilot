import type { StageMood } from './types'

// 近景有 PMREM 反射，展厅仅有半球补光，因此共享色温、分别标定照度。
const lighting = {
  alabaster: {
    sky: 0xf6faff,
    ground: 0xe7dac8,
    sun: 0xfffaf0,
    strip: 0xfff1d8,
    backdrop: 0xcbc4b8,
    lining: 0xfff3de,
    poster: 0xffffff,
    shelfFill: 1.15,
    shelfKey: 1.55,
    shelfShadow: 0.72,
    wash: 0.08,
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
    storeFill: 2.19,
    storeKey: 1.47,
    storeShadow: 0.64,
  },
  obsidian: {
    sky: 0xd4deff,
    ground: 0xb6a89e,
    sun: 0xffe2bf,
    strip: 0xffd59d,
    backdrop: 0x252732,
    lining: 0xe1c39e,
    poster: 0xe0e4eb,
    shelfFill: 0.74,
    shelfKey: 1.48,
    shelfShadow: 0.83,
    wash: 0.26,
    storeFill: 1.92,
    storeKey: 1.22,
    storeShadow: 0.58,
  },
} as const

/** 只改变光源与非受光表面的颜色，保留木皮、纸张和印刷品的固有色。 */
export function stageLighting(mood: StageMood) {
  return lighting[mood]
}
