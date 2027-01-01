import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import { expect, it } from 'vitest'
import { bookModelKey, groupBookFaces } from '../bookMeshes'
import type { ShelfBookData } from '../types'

it.each([new THREE.BoxGeometry(), new RoundedBoxGeometry(1, 2, 0.2, 2, 0.01)])(
  '合并 $type 面组时保留每个材质的三角形和原始绕序',
  geometry => {
    const edge = new THREE.MeshStandardMaterial()
    const spine = new THREE.MeshStandardMaterial()
    const original = geometry.getIndex()
    const expected = [[], []] as number[][]
    geometry.groups.forEach(({ start, count }, face) => {
      for (let i = start; i < start + count; i++) expected[face === 1 ? 1 : 0].push(original ? original.getX(i) : i)
    })
    const materials = groupBookFaces(geometry, [edge, spine, edge, edge, edge, edge])
    expect(materials).toEqual([edge, spine])
    expect(geometry.groups).toHaveLength(2)
    const indices = Array.from(geometry.getIndex()!.array)
    expect(indices.length).toBe(expected.flat().length)
    geometry.groups.forEach(({ start, count, materialIndex }, index) => {
      expect(materialIndex).toBe(index)
      expect(indices.slice(start, start + count)).toEqual(expected[index])
    })
    geometry.dispose()
    edge.dispose()
    spine.dispose()
  },
)

it('复用键忽略非印刷元数据，但不能复用其他来源、封面或阅读位置的书体', () => {
  const book = { id: 'a', source: 'local', title: '收藏', progress: 0.1 } as ShelfBookData
  const key = bookModelKey(book)
  expect(bookModelKey({ ...book, summary: '新简介' })).toBe(key)
  expect(bookModelKey({ ...book, source: '115' })).not.toBe(key)
  expect(bookModelKey({ ...book, coverUrl: '/api/cover' })).not.toBe(key)
  expect(bookModelKey({ ...book, progress: 0.7 })).not.toBe(key)
})
