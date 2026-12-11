import { execute as contains } from '@arcgis/core/geometry/operators/containsOperator'
import Point from '@arcgis/core/geometry/Point'
import Polygon from '@arcgis/core/geometry/Polygon'
import { describe, expect, it } from 'vite-plus/test'

import { freehandOutline, outlineCrosses } from '@/helpers/selection-outline'

const outline = (points: number[][]) =>
  new Polygon({ spatialReference: { wkid: 4326 }, rings: [[...points, points[0]]] })
const arc = (radius: number, from: number, to: number, steps: number) =>
  Array.from({ length: steps + 1 }, (_, i) => {
    const angle = from + ((to - from) * i) / steps
    return [Math.cos(angle) * radius, Math.sin(angle) * radius]
  })
const line = (from: number[], to: number[], steps = 20) =>
  Array.from({ length: steps }, (_, i) => from.map((value, axis) => value + ((to[axis] - value) * i) / steps))
const corners = (polygon: Polygon) =>
  polygon.rings.flatMap((ring) => ring.slice(0, -1).map(([x, y]) => `${x} ${y}`)).sort()

describe('selection outline', () => {
  it('keeps no corner where a stroke along an edge started', () => {
    const stroke = [
      ...line([0.2, 0], [4, 0]),
      ...line([4, 0], [4, 4]),
      ...line([4, 4], [0, 4]),
      ...line([0, 4], [0, 0]),
      [0, 0],
    ]
    const result = freehandOutline(outline(stroke), 0.01)
    expect(result.crosses).toBe(false)
    expect(corners(result.polygon)).toEqual(['0 0', '0 4', '4 0', '4 4'])
  })

  it('detects an outline that crosses or touches itself', () => {
    expect(
      outlineCrosses(
        outline([
          [0, 0],
          [4, 0],
          [4, 4],
          [0, 4],
        ])
      )
    ).toBe(false)
    expect(
      outlineCrosses(
        outline([
          [0, 0],
          [4, 4],
          [0, 4],
          [4, 0],
        ])
      )
    ).toBe(true)
    expect(
      outlineCrosses(
        outline([
          [0, 0],
          [4, 0],
          [2, 2],
          [4, 4],
          [0, 4],
          [2, 2],
        ])
      )
    ).toBe(true)
  })

  it('detects intersections between distinct rings', () => {
    const outer = [
      [-5, -5],
      [5, -5],
      [5, 5],
      [-5, 5],
    ]
    const enclosedHole = [
      [-2, -2],
      [2, -2],
      [2, 2],
      [-2, 2],
    ]
    const crossingHole = [
      [-2, -2],
      [6, -2],
      [6, 2],
      [-2, 2],
    ]

    expect(outlineCrosses(new Polygon({ spatialReference: { wkid: 4326 }, rings: [outer, enclosedHole] }))).toBe(false)
    expect(outlineCrosses(new Polygon({ spatialReference: { wkid: 4326 }, rings: [outer, crossingHole] }))).toBe(true)
  })

  it('completes a 12,000-point freehand outline without a quadratic scan', () => {
    const points = Array.from({ length: 12_000 }, (_, i) => {
      const angle = (i / 12_000) * Math.PI * 2
      return [Math.cos(angle), Math.sin(angle)]
    })
    const started = Date.now()

    const result = freehandOutline(outline(points), 0.001)
    expect(result.crosses).toBe(false)
    expect(result.polygon.rings[0].length).toBeLessThan(points.length)
    expect(Date.now() - started).toBeLessThan(3_000)
  })

  it('keeps a figure eight as drawn and reports that it crosses', () => {
    const points = Array.from({ length: 80 }, (_, i) => {
      const t = (i / 80) * Math.PI * 2
      return [2 * Math.cos(t), Math.sin(2 * t)]
    })
    const result = freehandOutline(outline(points), 0.01)
    expect(result.crosses).toBe(true)
    expect(result.polygon.rings).toHaveLength(1)
    expect(outlineCrosses(result.polygon)).toBe(true)
  })

  it('merges a lap drawn past the start into one area, including the part covered twice', () => {
    const lap = arc(2, 0, Math.PI * 2, 60).slice(0, -1)
    const overshoot = arc(2.6, 0, Math.PI / 2, 15)
    const result = freehandOutline(outline([...lap, ...overshoot]), 0.01)
    expect(result.crosses).toBe(false)
    expect(result.polygon.rings).toHaveLength(1)
    expect(outlineCrosses(result.polygon)).toBe(false)
    const inside = (x: number, y: number) =>
      contains(result.polygon, new Point({ x, y, spatialReference: result.polygon.spatialReference }))
    expect(inside(1.6, 1)).toBe(true)
    expect(inside(1.5, 1.9)).toBe(true)
  })

  it('merges overlapping loops drawn the same way into one area', () => {
    const first = arc(2, 0, Math.PI * 2, 60).slice(0, -1)
    const second = arc(1.5, -Math.PI / 2, Math.PI * 1.5, 40).map(([x, y]) => [x + 2, y + 1.5])
    const result = freehandOutline(outline([...first, ...second]), 0.01)
    expect(result.crosses).toBe(false)
    expect(result.polygon.rings).toHaveLength(1)
    const inside = (x: number, y: number) =>
      contains(result.polygon, new Point({ x, y, spatialReference: result.polygon.spatialReference }))
    expect(inside(-1, 0)).toBe(true)
    expect(inside(1.2, 1)).toBe(true)
    expect(inside(2, 2.5)).toBe(true)
  })

  it('drops a small loop that turns back against the drawing', () => {
    const result = freehandOutline(
      outline([
        [0, 0],
        [2.2, 0],
        [2.2, -0.3],
        [1.9, -0.3],
        [1.9, 0.1],
        [4, 0.1],
        [4, 4],
        [0, 4],
      ]),
      0.01
    )
    expect(result.crosses).toBe(false)
    expect(result.polygon.rings).toHaveLength(1)
    expect(outlineCrosses(result.polygon)).toBe(false)
    expect(result.polygon.extent?.ymin).toBeGreaterThanOrEqual(0)
  })
})
