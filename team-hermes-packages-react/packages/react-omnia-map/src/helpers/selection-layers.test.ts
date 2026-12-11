import * as projection from '@arcgis/core/geometry/operators/projectOperator'
import Point from '@arcgis/core/geometry/Point'
import Polygon from '@arcgis/core/geometry/Polygon'
import Polyline from '@arcgis/core/geometry/Polyline'
import SpatialReference from '@arcgis/core/geometry/SpatialReference'
import { geographicToWebMercator } from '@arcgis/core/geometry/support/webMercatorUtils'
import Graphic from '@arcgis/core/Graphic'
import FeatureLayer from '@arcgis/core/layers/FeatureLayer'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import GroupLayer from '@arcgis/core/layers/GroupLayer'
import { describe, expect, it, vi } from 'vite-plus/test'

import {
  emptySelection,
  sameSelection,
  selectMapLayers,
  selectionGeometryIn,
  selectionPolygon,
} from '@/helpers/selection-layers'

vi.mock('@arcgis/core/geometry/operators/projectOperator', { spy: true })

const polygon = () =>
  new Polygon({
    spatialReference: { wkid: 4326 },
    rings: [
      [
        [0, 0],
        [0, 4],
        [4, 4],
        [4, 0],
        [0, 0],
      ],
    ],
  })
const point = (x: number, y: number) => new Graphic({ geometry: new Point({ longitude: x, latitude: y }) })
const signal = () => new AbortController().signal

describe('selectMapLayers', () => {
  it('selects individual graphics, includes the boundary and preserves coincident objects', async () => {
    const inside = point(2, 2)
    const coincident = point(2, 2)
    const boundary = point(0, 1)
    const outside = point(5, 5)
    const hidden = point(1, 1)
    hidden.visible = false
    const layer = new GraphicsLayer({ graphics: [inside, coincident, boundary, outside, hidden] })
    const result = await selectMapLayers([layer, layer], polygon(), signal())
    expect(result.count).toBe(3)
    expect(result.layers).toEqual([{ type: 'graphics', layer, graphics: [inside, coincident, boundary] }])
    expect(layer.graphics.length).toBe(5)
  })

  it('selects crossing lines and overlapping polygons rather than requiring containment', async () => {
    const line = new Graphic({
      geometry: new Polyline({
        spatialReference: { wkid: 4326 },
        paths: [
          [
            [-1, 2],
            [6, 2],
          ],
        ],
      }),
    })
    const overlapping = new Graphic({
      geometry: new Polygon({
        spatialReference: { wkid: 4326 },
        rings: [
          [
            [3, 3],
            [3, 5],
            [5, 5],
            [5, 3],
            [3, 3],
          ],
        ],
      }),
    })
    const layer = new GraphicsLayer({ graphics: [line, overlapping] })
    expect((await selectMapLayers([layer], polygon(), signal())).count).toBe(2)
  })

  it('uses the polygon, not its bounding box, and transforms WGS84/Web Mercator', async () => {
    const concave = new Polygon({
      spatialReference: { wkid: 4326 },
      rings: [
        [
          [0, 0],
          [0, 4],
          [1, 4],
          [1, 1],
          [4, 1],
          [4, 0],
          [0, 0],
        ],
      ],
    })
    const included = point(0.5, 3)
    const excluded = point(3, 3)
    const layer = new GraphicsLayer({ graphics: [included, excluded] })
    const projected = geographicToWebMercator(concave)
    if (projected.type !== 'polygon') throw new Error('Expected polygon')
    expect((await selectMapLayers([layer], projected, signal())).count).toBe(1)
  })

  it('does not silently clip FeatureLayer object IDs or discard the layer definition filter', async () => {
    const layer = new FeatureLayer({
      source: [point(1, 1)],
      objectIdField: 'id',
      geometryType: 'point',
      fields: [{ name: 'id', type: 'oid' }],
      definitionExpression: 'active = 1',
    })
    vi.spyOn(layer, 'load').mockResolvedValue(layer)
    const ids = Array.from({ length: 70_000 }, (_, i) => i + 1)
    const query = vi.spyOn(layer, 'queryObjectIds').mockResolvedValue(ids)
    const result = await selectMapLayers([layer], polygon(), signal())
    expect(result.count).toBe(70_000)
    expect(result.layers).toEqual([{ type: 'feature', layer, objectIds: ids }])
    expect(query.mock.calls[0][0]?.where).toContain('active = 1')
    expect(query.mock.calls[0][0]?.spatialRelationship).toBe('intersects')
    expect(query.mock.calls[0][1]?.signal).toBeInstanceOf(AbortSignal)
  })

  it('rejects service-backed layers before making a selection query', async () => {
    const layer = new FeatureLayer({ url: 'https://example.test/FeatureServer/0' })
    const query = vi.spyOn(layer, 'queryObjectIds')
    await expect(selectMapLayers([layer], polygon(), signal())).rejects.toThrow('client-side')
    expect(query).not.toHaveBeenCalled()
  })

  it('ignores hidden layers and cancels superseded queries', async () => {
    const layer = new GraphicsLayer({ graphics: [point(1, 1)], visible: false })
    expect((await selectMapLayers([layer], polygon(), signal())).count).toBe(0)
    const controller = new AbortController()
    controller.abort()
    await expect(selectMapLayers([layer], polygon(), controller.signal)).rejects.toThrow()
  })

  it('ignores selectable children of hidden groups for graphics and feature layers', async () => {
    const graphics = new GraphicsLayer({ graphics: [point(1, 1)] })
    const feature = new FeatureLayer({
      source: [point(1, 1)],
      objectIdField: 'id',
      geometryType: 'point',
      fields: [{ name: 'id', type: 'oid' }],
    })
    vi.spyOn(feature, 'load').mockResolvedValue(feature)
    const query = vi.spyOn(feature, 'queryObjectIds').mockResolvedValue([1])
    const group = new GroupLayer({ layers: [graphics, feature], visible: false })

    expect(graphics.visible).toBe(true)
    expect(feature.visible).toBe(true)
    expect((await selectMapLayers([graphics, feature], polygon(), signal())).count).toBe(0)
    expect(query).not.toHaveBeenCalled()

    group.visible = true
    expect((await selectMapLayers([graphics, feature], polygon(), signal())).count).toBe(2)
    expect(query).toHaveBeenCalledOnce()
  })

  it('ignores layers and groups outside their scale-dependent visibility range', async () => {
    const graphics = new GraphicsLayer({ graphics: [point(1, 1)] })
    const feature = new FeatureLayer({
      source: [point(1, 1)],
      objectIdField: 'id',
      geometryType: 'point',
      fields: [{ name: 'id', type: 'oid' }],
      minScale: 1_000,
      maxScale: 100,
    })
    vi.spyOn(feature, 'load').mockResolvedValue(feature)
    const query = vi.spyOn(feature, 'queryObjectIds').mockResolvedValue([1])
    const group = new GroupLayer({ layers: [graphics, feature] })
    const layers = [graphics, feature] as const

    expect((await selectMapLayers(layers, polygon(), signal(), 1_500)).count).toBe(1)
    expect((await selectMapLayers(layers, polygon(), signal(), 50)).count).toBe(1)
    expect(query).not.toHaveBeenCalled()

    group.minScale = 1_000
    group.maxScale = 100
    expect((await selectMapLayers(layers, polygon(), signal(), 1_500)).count).toBe(0)
    expect((await selectMapLayers(layers, polygon(), signal(), 50)).count).toBe(0)
    expect(query).not.toHaveBeenCalled()
    expect((await selectMapLayers(layers, polygon(), signal(), 500)).count).toBe(2)
    expect(query).toHaveBeenCalledOnce()
  })

  it('distinguishes cleared selection from an active empty area', () => {
    expect(sameSelection(emptySelection(), { geometry: polygon(), layers: [], count: 0 })).toBe(false)
    expect(sameSelection(emptySelection(), emptySelection())).toBe(true)
  })

  it('rejects degenerate and non-finite areas', () => {
    const invalid = polygon()
    invalid.rings = [
      [
        [0, 0],
        [1, 1],
        [2, 2],
        [0, 0],
      ],
    ]
    expect(() => selectionPolygon(invalid)).toThrow()
    invalid.rings = [
      [
        [0, 0],
        [0, 1],
        [Number.NaN, 1],
        [0, 0],
      ],
    ]
    expect(() => selectionPolygon(invalid)).toThrow()
  })

  it('normalizes a self-crossing area before using its boundary for selection', async () => {
    const crossing = new Polygon({
      spatialReference: { wkid: 4326 },
      rings: [
        [
          [0, 0],
          [4, 4],
          [0, 4],
          [4, 0],
          [0, 0],
        ],
      ],
    })
    const normalized = selectionPolygon(crossing)
    const top = point(2, 3)
    const bottom = point(2, 1)
    const layer = new GraphicsLayer({ graphics: [top, bottom, point(0.5, 2)] })
    const result = await selectMapLayers([layer], normalized, signal())
    expect(result.layers).toEqual([{ type: 'graphics', layer, graphics: [top, bottom] }])
    expect(result.geometry).toBe(normalized)
  })

  it('reports an unsupported projection instead of treating it as an empty result', async () => {
    vi.mocked(projection.isLoaded).mockReturnValueOnce(true)
    vi.mocked(projection.execute).mockReturnValueOnce(null)
    await expect(selectionGeometryIn(polygon(), new SpatialReference({ wkid: 32632 }))).rejects.toThrow(
      'Cannot project selection geometry'
    )
  })
})
