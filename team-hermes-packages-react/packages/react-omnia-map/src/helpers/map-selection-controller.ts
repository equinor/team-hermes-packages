import type { ResourceHandle } from '@arcgis/core/core/Handles'
import { isAbortError } from '@arcgis/core/core/promiseUtils'
import { watch, whenOnce } from '@arcgis/core/core/reactiveUtils'
import { execute as difference } from '@arcgis/core/geometry/operators/differenceOperator'
import Point from '@arcgis/core/geometry/Point'
import type Polygon from '@arcgis/core/geometry/Polygon'
import Graphic from '@arcgis/core/Graphic'
import FeatureLayer from '@arcgis/core/layers/FeatureLayer'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import type { SimpleMarkerSymbolProperties } from '@arcgis/core/symbols/SimpleMarkerSymbol'
import type { DoubleClickEvent, DragEvent, KeyDownEvent, PointerMoveEvent } from '@arcgis/core/views/input/types'
import SketchViewModel from '@arcgis/core/widgets/Sketch/SketchViewModel'
import type { CreateEvent, CreateToolEventInfo } from '@arcgis/core/widgets/Sketch/types'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'

import { setPanCursor, setSelectionCursor } from '@/helpers/pan-cursor'
import { pointerIdOf, pointerTypeOf } from '@/helpers/pointer-type'
import { suppressPopups } from '@/helpers/popup-suppression'
import { openRings, polygonFrom, ringsContain } from '@/helpers/rings'
import {
  handleAt,
  handleShown,
  insertMidpoint,
  moveVertex,
  removeVertex,
  selectionHandles,
  translate,
  type SelectionHandle,
  type SelectionHandleKind,
} from '@/helpers/selection-handles'
import {
  registerSelectionHandles,
  selectionOverlayLayers,
  setSelectionDrawing,
  type ViewPress,
} from '@/helpers/selection-interaction'
import {
  emptySelection,
  isLayerEffectivelyVisible,
  sameSelection,
  selectMapLayers,
  selectionGeometryIn,
  selectionPolygon,
  type MapSelection,
  type SelectableMapLayer,
} from '@/helpers/selection-layers'
import { freehandOutline, outlineCrosses } from '@/helpers/selection-outline'

export type MapSelectionMode = 'pan' | 'draw'
export interface MapSelectionState {
  selection: MapSelection
  mode: MapSelectionMode
  status: 'loading' | 'ready' | 'selecting' | 'error'
  error: string | null
  /** The shown outline crosses itself and is not applied; `selection` keeps the last valid area. */
  unapplied: boolean
}

export const initialSelectionState = (): MapSelectionState => ({
  selection: emptySelection(),
  mode: 'pan',
  status: 'loading',
  error: null,
  unapplied: false,
})

const TEAL = '#007079'
const AREA_SYMBOL = {
  type: 'simple-fill' as const,
  color: [0, 112, 121, 0.06],
  outline: { color: TEAL, width: 2 },
}
const MASK_SYMBOL = { type: 'simple-fill' as const, color: [0, 0, 0, 0.32], outline: null }
const HANDLE_SYMBOLS: Record<SelectionHandleKind, SimpleMarkerSymbolProperties & { type: 'simple-marker' }> = {
  vertex: { type: 'simple-marker', size: 10, color: 'white', outline: { color: TEAL, width: 2 } },
  midpoint: { type: 'simple-marker', size: 7, color: TEAL, outline: { color: 'white', width: 1.5 } },
}
/** Midpoints of edges shorter than this are hidden, so the handles do not crowd. */
const MIN_EDGE_PX = 40
/** How far from a handle, in pixels, a press still grabs it; fingers get more room. */
const POINTER_REACH = { vertex: 10, midpoint: 9 }
const HANDLE_REACH = {
  mouse: POINTER_REACH,
  pen: POINTER_REACH,
  touch: { vertex: 20, midpoint: 16 },
} satisfies Record<string, Record<SelectionHandleKind, number>>

const CROSSING_OUTLINE = 'The outline crosses itself. Drag the points so it encloses one area, or undo.'

interface HandleDrag {
  /** The vertex being dragged, or null when moving the whole area. */
  vertex: { ring: number; index: number } | null
  before: Polygon
  rings: number[][][]
  origin: Point
  current: Polygon
  /** Set when the drag was cancelled or replaced; the rest of the gesture is swallowed. */
  cancelled: boolean
}

/** Owns only the sketch, its overlays and highlight handles, never the application's data layers. */
export class MapSelectionController {
  private readonly view
  private readonly map
  private readonly sketch: SketchViewModel
  private readonly outline = new GraphicsLayer({ title: 'Selection area', listMode: 'hide' })
  private readonly mask = new GraphicsLayer({ title: 'Selection mask', listMode: 'hide' })
  private readonly handleLayer = new GraphicsLayer({ title: 'Selection handles', listMode: 'hide' })
  private readonly overlays = [this.mask, this.outline, this.handleLayer]
  private readonly maskGraphic = new Graphic({ symbol: MASK_SYMBOL })
  private subscriptions: ResourceHandle[] = []
  private layerHandles: ResourceHandle[] = []
  private highlights: ResourceHandle[] = []
  private layers: readonly SelectableMapLayer[] = []
  private request?: AbortController
  private requestedGeometry: Polygon | null = null
  /** The freehand path in drawing order; the sketch's own geometry splits it where it crosses into clockwise rings. */
  private drawnPath: number[][] = []
  /** The shown area while panning, which handles and drags act on; null while drawing. */
  private handleArea: Polygon | null = null
  private handles: SelectionHandle[] = []
  private handleKinds = ''
  private handleGraphics: Graphic[] = []
  private drag: HandleDrag | null = null
  /** Where each pointer was pressed, until it is released or starts a drag; a view drag's origin is its first move. */
  private readonly presses = new globalThis.Map<number, { x: number; y: number }>()
  private releasePopupSuppression?: () => void
  private ignoreSketchEvents = false
  private toolRevision = 0
  private destroyed = false
  private frame = 0
  private state: MapSelectionState = { ...initialSelectionState(), status: 'ready' }

  constructor(
    private readonly parent: ArcgisMap,
    private readonly notify: (state: MapSelectionState) => void,
    private readonly onChange: (selection: MapSelection) => void
  ) {
    this.view = parent.view
    const map = this.view.map
    if (!map) throw new Error('The map must be ready before starting selection.')
    this.map = map
    for (const layer of this.overlays) selectionOverlayLayers.add(layer)
    this.mask.add(this.maskGraphic)
    this.map.addMany(this.overlays)
    setPanCursor(this.view, true)
    this.sketch = new SketchViewModel({
      view: this.view,
      layer: this.outline,
      creationMode: 'single',
      updateOnGraphicClick: false,
      polygonSymbol: AREA_SYMBOL,
      defaultCreateOptions: { hasZ: false },
    })
    this.subscriptions.push(
      { remove: registerSelectionHandles(parent, (press) => !!this.hitTest(press)?.handle) },
      this.sketch.on('create', this.onCreate),
      this.map.layers.on('change', this.keepOverlaysOnTop),
      watch(
        () => this.view.extent,
        () => this.scheduleMask()
      ),
      watch(
        () => this.view.resolution,
        () => this.renderHandles()
      ),
      this.view.on('pointer-down', ({ pointerId, x, y }) => {
        this.presses.set(pointerId, { x, y })
      }),
      this.view.on('pointer-up', ({ pointerId }) => {
        this.presses.delete(pointerId)
      }),
      this.view.on('drag', this.onDrag),
      this.view.on('click', (event) => {
        if (this.hitTest(event)?.handle) event.stopPropagation()
      }),
      this.view.on('double-click', this.onDoubleClick),
      this.view.on('key-down', this.onKeyDown),
      this.view.on('pointer-move', this.onPointerMove),
      this.view.on('pointer-leave', () => {
        if (!this.drag) setSelectionCursor(this.view, '')
      })
    )
    this.publish()
  }

  setLayers(layers: readonly SelectableMapLayer[]) {
    if (this.layers.length === layers.length && this.layers.every((layer, i) => layer === layers[i])) return
    this.layerHandles.forEach((handle) => handle.remove())
    this.layerHandles = []
    this.layers = [...layers]
    const refresh = () => {
      const unapplied = this.state.unapplied
      const geometry = unapplied
        ? this.state.selection.geometry
        : (this.requestedGeometry ?? this.state.selection.geometry)
      const dragging = this.drag !== null && !this.drag.cancelled
      if (geometry && this.state.mode !== 'draw' && !dragging) void this.calculate(geometry, unapplied)
    }
    for (const layer of new Set(layers)) {
      this.layerHandles.push(watch(() => isLayerEffectivelyVisible(layer, this.view.scale), refresh))
      if (layer instanceof FeatureLayer) {
        this.layerHandles.push(
          layer.on('edits', refresh),
          watch(() => layer.definitionExpression, refresh)
        )
      } else {
        this.layerHandles.push(
          watch(() => layer.graphics.map((graphic) => [graphic.visible, graphic.geometry?.toJSON()]), refresh)
        )
      }
    }
    refresh()
  }

  draw = () => {
    this.interrupt()
    this.requestedGeometry = null
    this.outline.removeAll()
    this.scheduleMask()
    this.setMode('draw')
    this.prepareTool(this.sketch.create('polygon', { mode: 'freehand' }))
  }

  pan = () => {
    if (this.state.mode === 'draw') this.cancel()
  }

  /** Leaves drawing, or discards a crossing outline, and shows the last applied area again. */
  cancel = () => {
    const geometry = this.state.selection.geometry
    this.interrupt()
    this.setMode('pan')
    if (geometry) {
      this.showArea(geometry)
      void this.calculate(geometry)
    } else {
      this.clear()
    }
  }

  /** Applies a programmatic area through the same validation and selection path as a finished sketch. */
  select = (geometry: Polygon) => {
    this.interrupt()
    this.setMode('pan')
    return this.calculate(geometry)
  }

  clear = () => {
    this.interrupt()
    this.setMode('pan')
    this.requestedGeometry = null
    this.outline.removeAll()
    this.maskGraphic.geometry = null
    this.highlights.forEach((handle) => handle.remove())
    this.highlights = []
    this.renderHandles()
    const changed = this.state.selection.geometry !== null
    const selection = emptySelection()
    this.publish({ selection, status: 'ready', error: null, unapplied: false })
    if (changed) this.onChange(selection)
  }

  destroy() {
    this.destroyed = true
    this.interrupt()
    this.setMode('pan')
    cancelAnimationFrame(this.frame)
    for (const handle of [...this.subscriptions, ...this.layerHandles, ...this.highlights]) handle.remove()
    this.sketch.destroy()
    this.map?.removeMany(this.overlays)
    for (const layer of this.overlays) layer.destroy()
  }

  /** Layers added later go on top, so the overlays move back above them to dim them and keep the handles visible. */
  private keepOverlaysOnTop = () => {
    const { layers } = this.map
    const top = layers.toArray().slice(-this.overlays.length)
    if (this.overlays.every((layer, i) => top[i] === layer)) return
    for (const layer of this.overlays) if (layers.includes(layer)) layers.reorder(layer, layers.length - 1)
  }

  private async calculate(input: Polygon, preserveUnapplied = false) {
    this.request?.abort()
    const request = new AbortController()
    this.request = request
    this.requestedGeometry = input
    const nextHighlights: ResourceHandle[] = []
    if (!preserveUnapplied) this.publish({ status: 'selecting', error: null, unapplied: false })
    try {
      const projected = await selectionGeometryIn(input, this.view.spatialReference)
      request.signal.throwIfAborted()
      if (projected.type !== 'polygon') throw new Error('Selection requires a polygon.')
      const geometry = selectionPolygon(projected)
      this.requestedGeometry = geometry
      if (!preserveUnapplied) this.showArea(geometry)
      const selection = await selectMapLayers(this.layers, geometry, request.signal, this.view.scale)
      request.signal.throwIfAborted()
      const changed = !sameSelection(selection, this.state.selection)
      if (changed) {
        const targets = selection.layers.flatMap((item) => {
          const targets = item.type === 'feature' ? [...item.objectIds] : [...item.graphics]
          return targets.length === 0 ? [] : [{ layer: item.layer, targets }]
        })
        const layerViews = await Promise.all(
          targets.map(async ({ layer }) => {
            await whenOnce(() => this.map.allLayers.includes(layer), request.signal)
            return this.parent.whenLayerView(layer)
          })
        )
        request.signal.throwIfAborted()
        targets.forEach(({ targets: selected }, index) => {
          nextHighlights.push(layerViews[index].highlight(selected))
        })
        request.signal.throwIfAborted()
        this.highlights.forEach((handle) => handle.remove())
        this.highlights = nextHighlights
      }
      if (preserveUnapplied) {
        if (changed || this.state.error !== CROSSING_OUTLINE) {
          this.publish({ selection, status: 'error', error: CROSSING_OUTLINE, unapplied: true })
        }
      } else {
        this.publish({ selection, status: 'ready', error: null, unapplied: false })
      }
      if (changed) this.onChange(selection)
    } catch (error) {
      nextHighlights.forEach((handle) => handle.remove())
      if (request.signal.aborted || this.destroyed || isAbortError(error)) return
      if (preserveUnapplied) {
        console.error('Cannot update map selection.', error)
        const message = error instanceof Error ? error.message : String(error)
        this.publish({
          status: 'error',
          error: `${CROSSING_OUTLINE} The previous selection could not be refreshed: ${message}`,
          unapplied: true,
        })
      } else {
        this.report(error)
      }
    }
  }

  /** Selects inside an outline, or shows a crossing outline unapplied so its points can be fixed. */
  private apply(geometry: Polygon, crosses = outlineCrosses(geometry)) {
    this.showArea(geometry)
    if (!crosses) {
      void this.calculate(geometry)
      return
    }
    this.request?.abort()
    this.publish({ status: 'error', error: CROSSING_OUTLINE, unapplied: true })
    if (this.state.selection.geometry) void this.calculate(this.state.selection.geometry, true)
  }

  private report = (error: unknown) => {
    if (this.destroyed || isAbortError(error)) return
    console.error('Cannot update map selection.', error)
    this.revert(error instanceof Error ? error.message : String(error))
  }

  /** Shows the last applied area again and why the operation was not applied. */
  private revert(message: string) {
    this.interrupt()
    this.setMode('pan')
    this.requestedGeometry = this.state.selection.geometry
    this.showArea(this.state.selection.geometry)
    this.publish({ status: 'error', error: message, unapplied: false })
  }

  /** Finishes a freehand stroke into an area, which is applied unless its outline crosses itself. */
  private onCreate = (event: CreateEvent) => {
    if (this.ignoreSketchEvents || this.destroyed) return
    const geometry = event.graphic?.geometry
    if (event.state === 'cancel') {
      this.cancel()
    } else if (event.state !== 'complete') {
      this.trace(event.toolEventInfo)
    } else if (geometry?.type === 'polygon') {
      const path = this.drawnPath
      this.drawnPath = []
      try {
        // The sketch's own polygon splits the stroke where it crosses, so the outline is rebuilt from the path.
        const outline = freehandOutline(
          path.length >= 3 ? polygonFrom(geometry, [path]) : geometry,
          this.view.resolution
        )
        this.showArea(outline.polygon)
        this.setMode('pan')
        this.apply(outline.polygon, outline.crosses)
      } catch (error) {
        this.report(error)
      }
    }
  }

  /** What a press lands on while panning: a handle, or the inside of the area. Null elsewhere and while drawing. */
  private hitTest({ x, y, native }: ViewPress) {
    const area = this.handleArea
    const point = area && this.view.toMap({ x, y })
    if (!area || !point) return null
    const resolution = this.view.resolution
    const reach = HANDLE_REACH[pointerTypeOf(native)]
    const handle = handleAt(
      this.handles,
      point.x,
      point.y,
      { vertex: reach.vertex * resolution, midpoint: reach.midpoint * resolution },
      MIN_EDGE_PX * resolution
    )
    return handle || ringsContain(area.rings, point.x, point.y) ? { area, point, handle } : null
  }

  private onPointerMove = (event: PointerMoveEvent) => {
    if (this.drag || event.buttons !== 0 || event.pointerType === 'touch') return
    const hit = this.hitTest(event)
    setSelectionCursor(this.view, hit?.handle ? 'pointer' : hit ? 'move' : '')
  }

  /** Removes a corner, while keeping at least three. */
  private onDoubleClick = (event: DoubleClickEvent) => {
    const hit = this.hitTest(event)
    if (!hit?.handle) return
    event.stopPropagation()
    const { area, handle } = hit
    const rings = handle.kind === 'vertex' && removeVertex(openRings(area), handle.ring, handle.index)
    if (rings) this.apply(polygonFrom(area, rings))
  }

  /** Escape puts back the area during a drag, or discards a crossing outline. */
  private onKeyDown = (event: KeyDownEvent) => {
    if (event.key !== 'Escape' || this.state.mode !== 'pan') return
    if (this.drag && !this.drag.cancelled) {
      event.stopPropagation()
      this.cancelDrag()
    } else if (this.state.unapplied) {
      event.stopPropagation()
      this.cancel()
    }
  }

  /** Drags a corner, a new corner from an edge midpoint, or the whole area from inside it; other drags pan the map. */
  private onDrag = (event: DragEvent) => {
    if (event.action === 'start') this.drag = this.startDrag(event)
    const drag = this.drag
    if (!drag) return
    if (event.action === 'added') {
      // A second finger puts the area back and hands the gesture to the map, which pinches from here.
      this.cancelDrag()
      this.drag = null
      return
    }
    event.stopPropagation()
    if (event.action === 'end') {
      this.drag = null
      setSelectionCursor(this.view, '')
    }
    if (drag.cancelled) return
    const point = this.view.toMap({ x: event.x, y: event.y })
    if (point) {
      const dx = point.x - drag.origin.x
      const dy = point.y - drag.origin.y
      const { vertex } = drag
      const rings = vertex ? moveVertex(drag.rings, vertex.ring, vertex.index, dx, dy) : translate(drag.rings, dx, dy)
      drag.current = polygonFrom(drag.before, rings)
      this.showArea(drag.current)
    }
    if (event.action === 'end') this.apply(drag.current)
  }

  /** Grabs the handle or the area where the drag's pointer was pressed, if any. */
  private startDrag(event: DragEvent): HandleDrag | null {
    const pointerId = pointerIdOf(event.native) ?? -1
    const press = { ...(this.presses.get(pointerId) ?? event.origin), native: event.native }
    this.presses.delete(pointerId)
    const hit = event.button === 0 ? this.hitTest(press) : null
    if (!hit) return null
    const { area, point, handle } = hit
    this.request?.abort()
    setSelectionCursor(this.view, handle ? 'grabbing' : 'move')
    const rings = openRings(area)
    return {
      vertex: handle && { ring: handle.ring, index: handle.kind === 'midpoint' ? handle.index + 1 : handle.index },
      before: area,
      rings: handle?.kind === 'midpoint' ? insertMidpoint(rings, handle.ring, handle.index) : rings,
      origin: point,
      current: area,
      cancelled: false,
    }
  }

  /** Puts the area back as it was before the drag. */
  private cancelDrag() {
    const drag = this.drag
    if (!drag || drag.cancelled) return
    drag.cancelled = true
    setSelectionCursor(this.view, '')
    this.apply(drag.before)
  }

  /** Stops what the tool is doing: a drag, a pending selection and the sketch. */
  private interrupt() {
    if (this.drag) this.drag.cancelled = true
    this.request?.abort()
    this.stopSketch()
  }

  private displayedArea() {
    const geometry = this.outline.graphics.getItemAt(0)?.geometry
    return geometry?.type === 'polygon' ? geometry : null
  }

  /** Shows corner and midpoint handles on the shown area while panning. */
  private renderHandles() {
    const area = this.state.mode === 'pan' && !this.destroyed ? this.displayedArea() : null
    if (area !== this.handleArea) {
      this.handleArea = area
      this.handles = area ? selectionHandles(area) : []
    }
    const kinds = this.handles.map((handle) => handle.kind).join()
    if (kinds !== this.handleKinds) {
      this.handleKinds = kinds
      this.handleLayer.removeAll()
      this.handleGraphics = this.handles.map((handle) => new Graphic({ symbol: HANDLE_SYMBOLS[handle.kind] }))
      this.handleLayer.addMany(this.handleGraphics)
    }
    if (!area) return
    const minEdge = MIN_EDGE_PX * this.view.resolution
    this.handles.forEach((handle, i) => {
      const graphic = this.handleGraphics[i]
      const point = graphic.geometry
      if (point?.type !== 'point' || point.x !== handle.x || point.y !== handle.y) {
        graphic.geometry = new Point({ x: handle.x, y: handle.y, spatialReference: area.spatialReference })
      }
      const visible = handleShown(handle, minEdge)
      if (graphic.visible !== visible) graphic.visible = visible
    })
  }

  /** Follows the vertices of the single freehand stroke as they are added. */
  private trace(info: CreateToolEventInfo | null | undefined) {
    if (info?.type !== 'vertex-add' && info?.type !== 'vertex-remove') return
    for (const { componentIndex, vertexIndex, coordinates } of info.vertices) {
      if (componentIndex !== 0) continue
      if (info.type === 'vertex-add') this.drawnPath.splice(vertexIndex, 0, coordinates.slice(0, 2))
      else this.drawnPath.splice(vertexIndex, 1)
    }
  }

  private stopSketch() {
    this.toolRevision++
    this.drawnPath = []
    this.ignoreSketchEvents = true
    try {
      this.sketch.cancel()
    } finally {
      this.ignoreSketchEvents = false
    }
  }

  private prepareTool(operation: Promise<void>) {
    const revision = this.toolRevision
    this.publish({ status: 'loading', error: null, unapplied: false })
    void operation
      .then(() => {
        if (this.destroyed) return
        if (revision !== this.toolRevision) {
          if (this.state.mode === 'pan') this.stopSketch()
          return
        }
        if (this.state.status === 'loading') this.publish({ status: 'ready' })
      })
      .catch((error: unknown) => {
        if (revision === this.toolRevision) this.report(error)
      })
  }

  private showArea(geometry: Polygon | null) {
    const graphic = this.outline.graphics.getItemAt(0)
    if (graphic) graphic.geometry = geometry
    else this.outline.add(new Graphic({ geometry, symbol: AREA_SYMBOL }))
    this.scheduleMask()
    this.renderHandles()
  }

  private scheduleMask() {
    if (this.frame || this.destroyed) return
    this.frame = requestAnimationFrame(() => {
      this.frame = 0
      try {
        const geometry = this.displayedArea()
        const visible = this.view.visibleArea
        this.maskGraphic.geometry = geometry && visible ? (difference(visible, geometry) ?? null) : null
      } catch (error) {
        this.maskGraphic.geometry = null
        console.error('Cannot draw selection mask.', error)
        this.publish({ status: 'error', error: 'Cannot draw the selection mask.' })
      }
    })
  }

  private setMode(mode: MapSelectionMode) {
    setPanCursor(this.view, mode === 'pan' && !this.destroyed)
    setSelectionCursor(this.view, '')
    setSelectionDrawing(this.parent, mode === 'draw')
    if (mode === 'pan') {
      this.releasePopupSuppression?.()
      this.releasePopupSuppression = undefined
    } else {
      this.releasePopupSuppression ??= suppressPopups(this.view)
      this.view.closePopup()
    }
    this.publish({ mode })
    this.renderHandles()
  }

  private publish(update: Partial<MapSelectionState> = {}) {
    this.state = { ...this.state, ...update }
    if (!this.destroyed) this.notify(this.state)
  }
}
