import { execute as generalize } from '@arcgis/core/geometry/operators/generalizeOperator'
import { executeMany as union } from '@arcgis/core/geometry/operators/unionOperator'
import type Polygon from '@arcgis/core/geometry/Polygon'

import { openRing, openRings, polygonFrom, type Coordinate } from '@/helpers/rings'

/** Hand jitter is ignored up to this share of the drawing's diagonal, leaving roughly 10–20 editable corners. */
const FREEHAND_TOLERANCE = 0.025
/** Loops turning against the drawing and below this share of its largest loop are slips, and are dropped. */
const SMALL_LOOP_RATIO = 0.1

const turn = (a: Coordinate, b: Coordinate, c: Coordinate) =>
  (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

const within = (a: Coordinate, b: Coordinate, p: Coordinate) =>
  Math.min(a[0], b[0]) <= p[0] &&
  p[0] <= Math.max(a[0], b[0]) &&
  Math.min(a[1], b[1]) <= p[1] &&
  p[1] <= Math.max(a[1], b[1])

/** Where segments ab and cd cross or touch, if they do. */
function meeting(a: Coordinate, b: Coordinate, c: Coordinate, d: Coordinate): Coordinate | null {
  const ta = turn(c, d, a)
  const tb = turn(c, d, b)
  const tc = turn(a, b, c)
  const td = turn(a, b, d)
  if (Math.sign(ta) * Math.sign(tb) < 0 && Math.sign(tc) * Math.sign(td) < 0) {
    const t = ta / (ta - tb)
    return [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]
  }
  if (ta === 0 && within(c, d, a)) return a
  if (tb === 0 && within(c, d, b)) return b
  if (tc === 0 && within(a, b, c)) return c
  if (td === 0 && within(a, b, d)) return d
  return null
}

/** First crossing between non-adjacent edges of an open ring, as edge indexes and the shared point. */
function firstCrossing(points: Coordinate[]) {
  const n = points.length
  for (let i = 0; i < n; i++) {
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue
      const at = meeting(points[i], points[i + 1], points[j], points[(j + 1) % n])
      if (at) return { i, j, at }
    }
  }
  return null
}

/** Splits an open ring at its crossings into loops that do not cross themselves. */
function loops(points: Coordinate[]): Coordinate[][] {
  const crossing = firstCrossing(points)
  if (!crossing) return points.length >= 3 ? [points] : []
  const { i, j, at } = crossing
  return [
    ...loops(openRing([at, ...points.slice(i + 1, j + 1)])),
    ...loops(openRing([at, ...points.slice(j + 1), ...points.slice(0, i + 1)])),
  ]
}

/** Shoelace area; negative for clockwise rings, which ArcGIS treats as outer rings. */
const signedArea = (points: Coordinate[]) =>
  points.reduce((sum, point, i) => {
    const next = points[(i + 1) % points.length]
    return sum + point[0] * next[1] - next[0] * point[1]
  }, 0) / 2

function distanceToSegment(point: Coordinate, a: Coordinate, b: Coordinate) {
  const dx = b[0] - a[0]
  const dy = b[1] - a[1]
  const lengthSquared = dx * dx + dy * dy
  const t =
    lengthSquared === 0
      ? 0
      : Math.max(0, Math.min(1, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / lengthSquared))
  return Math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy)
}

/** Generalizing keeps where each ring starts, which is a corner only if the stroke turned there. */
const withoutStraightStart = (polygon: Polygon, tolerance: number) =>
  polygonFrom(
    polygon,
    openRings(polygon).map((points) =>
      points.length > 3 && distanceToSegment(points[0], points[points.length - 1], points[1]) <= tolerance
        ? points.slice(1)
        : points
    )
  )

/** Whether any ring of the outline crosses or touches itself. */
export function outlineCrosses(polygon: Polygon) {
  return polygon.rings.some((ring) => firstCrossing(openRing(ring)) !== null)
}

/**
 * Splits a self-crossing outline into loops. Loops turning the same way as the largest overlap it, as when drawing
 * past the start, and are merged with it. Small loops turning the other way are slips and are dropped; larger ones,
 * as in a figure eight, enclose a separate area, so the outline is left as drawn and reported as crossing.
 */
function untangle(polygon: Polygon) {
  if (polygon.rings.length !== 1) return { polygon, crosses: outlineCrosses(polygon) }
  const parts = loops(openRing(polygon.rings[0]))
    .map((points) => ({ points, area: signedArea(points) }))
    .filter(({ area }) => area !== 0)
  const main = parts.reduce<(typeof parts)[number] | undefined>(
    (largest, part) => (!largest || Math.abs(part.area) > Math.abs(largest.area) ? part : largest),
    undefined
  )
  if (!main) return { polygon, crosses: false }
  const sameWay = parts.filter(({ area }) => Math.sign(area) === Math.sign(main.area))
  if (
    parts.some(({ area }) => Math.sign(area) !== Math.sign(main.area) && Math.abs(area / main.area) > SMALL_LOOP_RATIO)
  )
    return { polygon, crosses: true }
  if (sameWay.length === 1) return { polygon: polygonFrom(polygon, [main.points]), crosses: false }
  const merged = union(
    sameWay.map(({ points, area }) => polygonFrom(polygon, [area < 0 ? points : [...points].reverse()]))
  )
  if (merged?.type !== 'polygon' || merged.rings.length !== 1) return { polygon, crosses: true }
  return { polygon: merged, crosses: false }
}

/**
 * Turns a freehand drawing into one area with a few editable corners. `crosses` means the outline still encloses
 * separate areas, so it must be reshaped before it can be used.
 */
export function freehandOutline(polygon: Polygon, resolution: number) {
  const untangled = untangle(polygon)
  const extent = untangled.polygon.extent
  const size = extent ? Math.hypot(extent.width, extent.height) : 0
  const tolerance = Math.max(resolution, size * FREEHAND_TOLERANCE)
  const generalized = generalize(untangled.polygon, tolerance)
  if (generalized?.type !== 'polygon') throw new Error('The selection must enclose a valid area.')
  const result = untangle(withoutStraightStart(generalized, tolerance))
  return { polygon: result.polygon, crosses: untangled.crosses || result.crosses }
}
