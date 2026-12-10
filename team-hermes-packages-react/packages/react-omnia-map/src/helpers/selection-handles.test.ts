import Polygon from '@arcgis/core/geometry/Polygon'
import { describe, expect, it } from 'vite-plus/test'

import { handleAt, selectionHandles } from '@/helpers/selection-handles'

const square = new Polygon({
  spatialReference: { wkid: 3857 },
  rings: [
    [
      [0, 0],
      [0, 10],
      [10, 10],
      [10, 0],
      [0, 0],
    ],
  ],
})

describe('handleAt', () => {
  const handles = selectionHandles(square)

  it('prefers a corner over a nearer midpoint, so every corner stays reachable on small areas', () => {
    const reach = { vertex: 5, midpoint: 5 }
    expect(handleAt(handles, 0.5, 3, reach, 0)).toMatchObject({ kind: 'vertex', x: 0, y: 0 })
    expect(handleAt(handles, 0.5, 3, { ...reach, vertex: 1 }, 0)).toMatchObject({ kind: 'midpoint', x: 0, y: 5 })
  })

  it('only grabs midpoints of edges long enough to be shown', () => {
    const reach = { vertex: 1, midpoint: 1 }
    expect(handleAt(handles, 0.5, 5, reach, 10)).toMatchObject({ kind: 'midpoint', x: 0, y: 5 })
    expect(handleAt(handles, 0.5, 5, reach, 11)).toBeNull()
  })
})
