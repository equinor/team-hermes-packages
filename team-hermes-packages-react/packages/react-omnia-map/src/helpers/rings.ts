import Polygon from '@arcgis/core/geometry/Polygon'

export type Coordinate = number[]
/** Polygon rings without their closing points. */
export type Rings = Coordinate[][]

/** Ring without repeated consecutive points or its closing point. */
export function openRing(ring: Coordinate[]) {
  const points = ring.filter((point, i) => i === 0 || point[0] !== ring[i - 1][0] || point[1] !== ring[i - 1][1])
  while (points.length > 1 && points[0][0] === points.at(-1)?.[0] && points[0][1] === points.at(-1)?.[1]) {
    points.pop()
  }
  return points
}

export const openRings = (polygon: Polygon): Rings => polygon.rings.map((ring) => openRing(ring))

/** Closes open rings into a polygon with the spatial reference and dimensions of `source`. */
export const polygonFrom = (source: Polygon, rings: Rings) =>
  new Polygon({
    spatialReference: source.spatialReference,
    hasZ: source.hasZ,
    hasM: source.hasM,
    rings: rings.map((points) => [...points, points[0]]),
  })

/**
 * Whether a point lies inside open rings by the even-odd rule, so holes are outside and both loops of an outline
 * that crosses itself are inside.
 */
export function ringsContain(rings: Rings, x: number, y: number) {
  let inside = false
  for (const points of rings) {
    for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
      const [ax, ay] = points[i]
      const [bx, by] = points[j]
      if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) inside = !inside
    }
  }
  return inside
}
