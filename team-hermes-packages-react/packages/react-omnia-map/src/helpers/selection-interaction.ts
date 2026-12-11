import type Layer from '@arcgis/core/layers/Layer'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'

/**
 * Coordinates the selection tool with the map's own click handling. The tool registers what it owns here, and
 * OmniaMap and the popup hooks check it, without either side holding a reference to the other.
 */

export interface ViewPress {
  x: number
  y: number
  native?: PointerEvent | MouseEvent
}

/** The selection's own graphics layers, which `hideWebMapLayers` must leave visible. */
export const selectionOverlayLayers = new WeakSet<Layer>()

const drawingMaps = new WeakSet<ArcgisMap>()
/** Counts how often drawing started, so clicks made before can tell their async results are stale. */
const drawingRevisions = new WeakMap<ArcgisMap, number>()
const handleHits = new WeakMap<ArcgisMap, (press: ViewPress) => boolean>()

export function setSelectionDrawing(parent: ArcgisMap, drawing: boolean) {
  if (!drawing) {
    drawingMaps.delete(parent)
    return
  }
  drawingMaps.add(parent)
  // Keep the revision after returning to pan so old async click results cannot reopen popups.
  drawingRevisions.set(parent, (drawingRevisions.get(parent) ?? 0) + 1)
}

export const isSelectionDrawing = (parent: ArcgisMap) => drawingMaps.has(parent)

/** Tells clicks on the map whether they land on a selection handle. Returns a function that unregisters. */
export function registerSelectionHandles(parent: ArcgisMap, hits: (press: ViewPress) => boolean) {
  handleHits.set(parent, hits)
  return () => {
    if (handleHits.get(parent) === hits) handleHits.delete(parent)
  }
}

/** Whether a click belongs to the selection, so it must not open popups or reach click callbacks. */
export function isSelectionClick(parent: ArcgisMap, press: ViewPress) {
  return drawingMaps.has(parent) || (handleHits.get(parent)?.(press) ?? false)
}

/**
 * Starts handling a map click. Returns null when the click belongs to the selection; otherwise `stale()` tells
 * whether drawing has started since, so the click's async results must be dropped.
 */
export function trackMapClick(parent: ArcgisMap, press: ViewPress): { stale: () => boolean } | null {
  if (isSelectionClick(parent, press)) return null
  const revision = drawingRevisions.get(parent)
  return { stale: () => drawingRevisions.get(parent) !== revision }
}
