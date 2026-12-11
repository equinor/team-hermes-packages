import type Polygon from '@arcgis/core/geometry/Polygon'

import { openRings, type Coordinate, type Rings } from '@/helpers/rings'

export type SelectionHandleKind = 'vertex' | 'midpoint'

export interface SelectionHandle {
  kind: SelectionHandleKind
  /** Vertex position in the open rings; a midpoint splits the edge from this vertex to the next. */
  ring: number
  index: number
  x: number
  y: number
  /** Length of the edge a midpoint splits, in map units; 0 for vertices. */
  edge: number
}

const shift = ([x, y, ...rest]: Coordinate, dx: number, dy: number) => [x + dx, y + dy, ...rest]

const withRing = (rings: Rings, ring: number, update: (points: Coordinate[]) => Coordinate[]) =>
  rings.map((points, i) => (i === ring ? update(points) : points))

export const moveVertex = (rings: Rings, ring: number, index: number, dx: number, dy: number) =>
  withRing(rings, ring, (points) => points.map((point, i) => (i === index ? shift(point, dx, dy) : point)))

/** Adds a vertex halfway along the edge from vertex `index` to the next, at `index + 1`. */
export const insertMidpoint = (rings: Rings, ring: number, index: number) =>
  withRing(rings, ring, (points) => {
    const from = points[index]
    const to = points[(index + 1) % points.length]
    const midpoint = from.map((value, i) => (value + (to[i] ?? value)) / 2)
    return [...points.slice(0, index + 1), midpoint, ...points.slice(index + 1)]
  })

/** Removes a vertex, or returns null when its ring would keep fewer than three. */
export const removeVertex = (rings: Rings, ring: number, index: number) =>
  rings[ring] && rings[ring].length > 3
    ? withRing(rings, ring, (points) => points.filter((_, i) => i !== index))
    : null

export const translate = (rings: Rings, dx: number, dy: number) =>
  rings.map((points) => points.map((point) => shift(point, dx, dy)))

/** Handles in drawing order, bottom to top: edge midpoints, then vertices. */
export function selectionHandles(polygon: Polygon): SelectionHandle[] {
  const rings = openRings(polygon)
  const midpoints = rings.flatMap((points, ring) =>
    points.map(([ax, ay], index): SelectionHandle => {
      const [bx, by] = points[(index + 1) % points.length]
      return { kind: 'midpoint', ring, index, x: (ax + bx) / 2, y: (ay + by) / 2, edge: Math.hypot(bx - ax, by - ay) }
    })
  )
  const vertices = rings.flatMap((points, ring) =>
    points.map(([x, y], index): SelectionHandle => ({ kind: 'vertex', ring, index, x, y, edge: 0 }))
  )
  return [...midpoints, ...vertices]
}

/** Midpoints of short edges are hidden, so handles do not crowd. */
export const handleShown = (handle: SelectionHandle, minEdge: number) =>
  handle.kind !== 'midpoint' || handle.edge >= minEdge

const PRIORITY: readonly SelectionHandleKind[] = ['vertex', 'midpoint']

/**
 * The shown handle within reach of a map point. Vertices win over midpoints, so every corner stays reachable on
 * small areas; among handles of the same kind the nearest wins.
 */
export function handleAt(
  handles: readonly SelectionHandle[],
  x: number,
  y: number,
  reach: Readonly<Record<SelectionHandleKind, number>>,
  minEdge: number
) {
  let best: { handle: SelectionHandle; rank: number; distance: number } | null = null
  for (const handle of handles) {
    if (!handleShown(handle, minEdge)) continue
    const distance = Math.hypot(handle.x - x, handle.y - y)
    if (distance > reach[handle.kind]) continue
    const rank = PRIORITY.indexOf(handle.kind)
    if (!best || rank < best.rank || (rank === best.rank && distance < best.distance))
      best = { handle, rank, distance }
  }
  return best?.handle ?? null
}
