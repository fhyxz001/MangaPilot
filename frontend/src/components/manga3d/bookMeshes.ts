import type { BoxGeometry, Material } from 'three'
import type { ShelfBookData } from './types'

/** 仅模型、书签与印刷内容变化时失效。书目对象或所在下标变化本身不影响复用。 */
export function bookModelKey(book: ShelfBookData) {
  return JSON.stringify([
    book.source,
    book.id,
    book.seriesId,
    book.coverUrl,
    book.title,
    book.subtitle,
    book.author,
    book.publisher,
    book.volumeNumber,
    book.volumeLabel,
    book.rating,
    book.progress,
    book.artKind,
    book.binding,
    book.bgPrimary,
    book.bgSecondary,
    book.accent,
    book.secondaryAccent,
  ])
}

/**
 * 仅在新建书体时调用。沿用 BoxGeometry 面序，按材质引用合并不连续的三角形组。
 * RoundedBoxGeometry 默认无索引，故要兼容直接读取顶点序号；法线、UV 和绕序均保持不变。
 */
export function groupBookFaces<T extends Material>(geometry: BoxGeometry, faces: [T, T, T, T, T, T]) {
  const original = geometry.getIndex()
  const batches = new Map<T, number[]>()
  for (const { materialIndex = 0, start, count } of geometry.groups) {
    const material = faces[materialIndex]
    const batch = batches.get(material) ?? []
    for (let i = start; i < start + count; i++) batch.push(original ? original.getX(i) : i)
    batches.set(material, batch)
  }
  const indices: number[] = []
  geometry.clearGroups()
  for (const batch of batches.values()) {
    geometry.addGroup(indices.length, batch.length, geometry.groups.length)
    indices.push(...batch)
  }
  geometry.setIndex(indices)
  return Array.from(batches.keys())
}
