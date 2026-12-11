import { execute as area } from '@arcgis/core/geometry/operators/areaOperator'
import { execute as intersects } from '@arcgis/core/geometry/operators/intersectsOperator'
import * as projection from '@arcgis/core/geometry/operators/projectOperator'
import { execute as simplify } from '@arcgis/core/geometry/operators/simplifyOperator'
import Polygon from '@arcgis/core/geometry/Polygon'
import type SpatialReference from '@arcgis/core/geometry/SpatialReference'
import { geographicToWebMercator, webMercatorToGeographic } from '@arcgis/core/geometry/support/webMercatorUtils'
import type { GeometryUnion } from '@arcgis/core/geometry/types'
import type Graphic from '@arcgis/core/Graphic'
import FeatureLayer from '@arcgis/core/layers/FeatureLayer'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import GroupLayer from '@arcgis/core/layers/GroupLayer'
import type Layer from '@arcgis/core/layers/Layer'
import type { ObjectId } from '@arcgis/core/views/types'

export type SelectableMapLayer = GraphicsLayer | FeatureLayer

export function isLayerEffectivelyVisible(layer: Layer, scale?: number): boolean {
  let current: Layer | null = layer
  while (current) {
    if (!current.visible) return false
    const scaleRange = current as Layer & { minScale?: number; maxScale?: number }
    if (
      scale !== undefined &&
      ((scaleRange.minScale && scale > scaleRange.minScale) || (scaleRange.maxScale && scale < scaleRange.maxScale))
    ) {
      return false
    }
    current = current.parent instanceof GroupLayer ? current.parent : null
  }
  return true
}

export type MapLayerSelection =
  | { type: 'feature'; layer: FeatureLayer; objectIds: readonly ObjectId[] }
  | { type: 'graphics'; layer: GraphicsLayer; graphics: readonly Graphic[] }

export interface MapSelection {
  /** null means no area filter; a polygon with count 0 means an active area without matches. */
  geometry: Polygon | null
  layers: readonly MapLayerSelection[]
  count: number
}

export function emptySelection(): MapSelection {
  return { geometry: null, layers: [], count: 0 }
}

export function selectionPolygon(geometry: Polygon): Polygon {
  if (
    !geometry.spatialReference ||
    geometry.rings.length === 0 ||
    geometry.rings.some((ring) => ring.length < 4 || ring.some(([x, y]) => !Number.isFinite(x) || !Number.isFinite(y)))
  ) {
    throw new Error('Draw a closed area with at least three distinct corners.')
  }
  const polygon = simplify(geometry)
  if (!polygon || polygon.type !== 'polygon' || Math.abs(area(polygon)) === 0) {
    throw new Error('The selection must enclose a valid area.')
  }
  return polygon.clone()
}

export async function selectionGeometryIn(geometry: GeometryUnion, target: SpatialReference) {
  const source = geometry.spatialReference
  if (!source) throw new Error('Selection geometry is missing its spatial reference.')
  if (source.equals(target)) return geometry
  if (source.isWGS84 && target.isWebMercator) return geographicToWebMercator(geometry)
  if (source.isWebMercator && target.isWGS84) return webMercatorToGeographic(geometry)
  if (!projection.isLoaded()) await projection.load()
  const projected = projection.execute(geometry, target)
  if (!projected) throw new Error('Cannot project selection geometry into the layer spatial reference.')
  return projected
}

export async function selectMapLayers(
  layers: readonly SelectableMapLayer[],
  geometry: Polygon,
  signal: AbortSignal,
  scale?: number
): Promise<MapSelection> {
  const selections = await Promise.all(
    [...new Set(layers)].map(async (layer): Promise<MapLayerSelection> => {
      signal.throwIfAborted()
      if (layer instanceof FeatureLayer) {
        if (layer.url || !layer.source) throw new Error('Selection requires a client-side FeatureLayer source.')
        await layer.load()
        signal.throwIfAborted()
        if (layer.geometryType !== 'point') throw new Error('FeatureLayer selection currently supports point layers.')
        const query = layer.createQuery()
        query.geometry = geometry
        query.spatialRelationship = 'intersects'
        const objectIds = isLayerEffectivelyVisible(layer, scale) ? await layer.queryObjectIds(query, { signal }) : []
        return { type: 'feature', layer, objectIds }
      }
      const graphics: Graphic[] = []
      if (isLayerEffectivelyVisible(layer, scale)) {
        const polygons = new Map<string, GeometryUnion>()
        for (const graphic of layer.graphics) {
          signal.throwIfAborted()
          if (!graphic.visible || !graphic.geometry) continue
          const reference = graphic.geometry.spatialReference
          if (!reference) throw new Error('A selectable graphic is missing its spatial reference.')
          const key = JSON.stringify(reference.toJSON())
          let polygon = polygons.get(key)
          if (!polygon) {
            polygon = await selectionGeometryIn(geometry, reference)
            polygons.set(key, polygon)
          }
          if (intersects(polygon, graphic.geometry)) graphics.push(graphic)
        }
      }
      return { type: 'graphics', layer, graphics }
    })
  )
  signal.throwIfAborted()
  return {
    geometry,
    layers: selections,
    count: selections.reduce(
      (sum, item) => sum + (item.type === 'feature' ? item.objectIds.length : item.graphics.length),
      0
    ),
  }
}

/** Ignore ordering changes, but never confuse a cleared area with an empty active area. */
export function sameSelection(a: MapSelection, b: MapSelection): boolean {
  if (a.count !== b.count || a.layers.length !== b.layers.length) return false
  if (JSON.stringify(a.geometry?.toJSON()) !== JSON.stringify(b.geometry?.toJSON())) return false
  return a.layers.every((left) => {
    const right = b.layers.find((item) => item.layer === left.layer)
    if (!right || right.type !== left.type) return false
    if (left.type === 'feature' && right.type === 'feature') {
      const ids = new Set(right.objectIds)
      return left.objectIds.length === right.objectIds.length && left.objectIds.every((id) => ids.has(id))
    }
    if (left.type === 'graphics' && right.type === 'graphics') {
      const graphics = new Set(right.graphics)
      return left.graphics.length === right.graphics.length && left.graphics.every((graphic) => graphics.has(graphic))
    }
    return false
  })
}
