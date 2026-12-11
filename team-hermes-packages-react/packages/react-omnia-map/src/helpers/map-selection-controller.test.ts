import Accessor from '@arcgis/core/core/Accessor'
import { execute as simplify } from '@arcgis/core/geometry/operators/simplifyOperator'
import Point from '@arcgis/core/geometry/Point'
import Polygon from '@arcgis/core/geometry/Polygon'
import Graphic from '@arcgis/core/Graphic'
import FeatureLayer from '@arcgis/core/layers/FeatureLayer'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import GroupLayer from '@arcgis/core/layers/GroupLayer'
import Map from '@arcgis/core/Map'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vite-plus/test'

import { MapSelectionController } from '@/helpers/map-selection-controller'
import { isSelectionClick, isSelectionDrawing, selectionOverlayLayers } from '@/helpers/selection-interaction'
import { useNearestFirstPopup } from '@/hooks/useNearestFirstPopup'

const sketch = vi.hoisted(() => ({
  cancel: vi.fn(),
  create: vi.fn(async () => {}),
  destroy: vi.fn(),
  events: new globalThis.Map<string, (event: unknown) => void>(),
}))
vi.mock('@arcgis/core/widgets/Sketch/SketchViewModel', () => ({
  default: class {
    cancel = sketch.cancel
    create = sketch.create
    destroy = sketch.destroy
    on(name: string, callback: (event: unknown) => void) {
      sketch.events.set(name, callback)
      return { remove: () => sketch.events.delete(name) }
    }
  },
}))

const polygon = (xmax = 4) =>
  new Polygon({
    spatialReference: { wkid: 4326 },
    rings: [
      [
        [0, 0],
        [0, 4],
        [xmax, 4],
        [xmax, 0],
        [0, 0],
      ],
    ],
  })
const square = ['0 0', '0 4', '4 0', '4 4']
const controllers: MapSelectionController[] = []
const crossingError = expect.stringContaining('crosses itself')

/** Screen position of a map point; the test view has 100 pixels per map unit. */
const at = (x: number, y: number) => ({ x: x * 100, y: y * 100 })

/** The corners of an area, rounded and sorted, so comparisons ignore where simplification starts a ring. */
const corners = (geometry: unknown) =>
  (geometry as Polygon).rings
    .flatMap((ring) => ring.slice(0, -1).map(([x, y]) => `${Math.round(x * 1e3) / 1e3} ${Math.round(y * 1e3) / 1e3}`))
    .sort()

const drawStroke = (points: number[][]) =>
  sketch.events.get('create')?.({
    state: 'active',
    toolEventInfo: {
      type: 'vertex-add',
      added: points,
      vertices: points.map((coordinates, vertexIndex) => ({ componentIndex: 0, vertexIndex, coordinates })),
    },
  })

afterEach(() => {
  controllers.splice(0).forEach((controller) => controller.destroy())
  vi.restoreAllMocks()
})

function setup<T extends GraphicsLayer | FeatureLayer = GraphicsLayer>(
  layer: T = new GraphicsLayer({
    graphics: [new Graphic({ geometry: new Point({ longitude: 2, latitude: 2 }) })],
  }) as T,
  mapLayer: GraphicsLayer | FeatureLayer | GroupLayer = layer
) {
  const map = new Map({ layers: [mapLayer] })
  const container = document.createElement('div')
  container.innerHTML = '<div class="esri-view-surface"></div>'
  const handlers = new globalThis.Map<string, (event: object) => void>()
  const FakeView = Accessor.createSubclass({ properties: { scale: {} } })
  const view = Object.assign(new FakeView(), {
    container,
    map,
    spatialReference: polygon().spatialReference,
    visibleArea: polygon(8),
    resolution: 0.01,
    scale: 500,
    popupEnabled: false,
    closePopup: vi.fn(),
    on(name: string, handler: (event: object) => void) {
      handlers.set(name, handler)
      return { remove: () => handlers.delete(name) }
    },
    toMap: ({ x, y }: { x: number; y: number }) =>
      new Point({ x: x / 100, y: y / 100, spatialReference: { wkid: 4326 } }),
  })
  const remove = vi.fn()
  const highlight = vi.fn(() => ({ remove }))
  const parent = { view, whenLayerView: vi.fn(async () => ({ highlight })) } as unknown as ArcgisMap
  const notify = vi.fn()
  const onChange = vi.fn()
  const controller = new MapSelectionController(parent, notify, onChange)
  controller.setLayers([layer])
  controllers.push(controller)
  const graphicsOf = (title: string) => (map.layers.find((item) => item.title === title) as GraphicsLayer).graphics
  /** Fires a view event and returns its stopPropagation, which keeps the map from panning, zooming or popping up. */
  const fire = (name: string, event: object = {}) => {
    const stopPropagation = vi.fn()
    handlers.get(name)?.({ button: 0, buttons: 0, ...event, stopPropagation })
    return stopPropagation
  }
  /** Fires one drag event between map points and tells whether it was kept from panning the map. */
  const drag = (action: 'start' | 'update' | 'end', from: number[], to = from) =>
    fire('drag', { action, origin: at(from[0], from[1]), ...at(to[0], to[1]) }).mock.calls.length > 0
  const dragTo = (from: number[], to: number[]) => [
    drag('start', from),
    drag('update', from, to),
    drag('end', from, to),
  ]
  const shown = () => graphicsOf('Selection area').getItemAt(0)?.geometry
  return {
    controller,
    parent,
    view,
    map,
    layer,
    notify,
    onChange,
    highlight,
    remove,
    graphicsOf,
    fire,
    drag,
    dragTo,
    shown,
  }
}

describe('MapSelectionController', () => {
  it('keeps owned overlays out of web map hiding and only removes owned resources', async () => {
    const { controller, map, layer, remove } = setup()
    expect(map.layers.filter((item) => selectionOverlayLayers.has(item)).length).toBe(3)
    await controller.select(polygon())
    controller.destroy()
    controllers.pop()
    expect(remove).toHaveBeenCalledOnce()
    expect(map.layers.toArray()).toEqual([layer])
    expect(layer.destroyed).toBe(false)
  })

  it('keeps its overlays above layers added later', async () => {
    const { map } = setup()
    map.add(new GraphicsLayer({ title: 'Added later' }))
    await vi.waitFor(() =>
      expect(map.layers.toArray().map((layer) => layer.title)).toEqual([
        null,
        'Added later',
        'Selection mask',
        'Selection area',
        'Selection handles',
      ])
    )
  })

  it('shows the open-hand cursor only while panning', () => {
    const { controller, view } = setup()
    const surface = view.container.firstElementChild
    expect(surface?.hasAttribute('data-omnia-pan-cursor')).toBe(true)
    controller.draw()
    expect(surface?.hasAttribute('data-omnia-pan-cursor')).toBe(false)
    controller.cancel()
    expect(surface?.hasAttribute('data-omnia-pan-cursor')).toBe(true)
    controller.destroy()
    controllers.pop()
    expect(surface?.hasAttribute('data-omnia-pan-cursor')).toBe(false)
  })

  it('replaces selection, distinguishes no hits from clear, and avoids duplicate callbacks', async () => {
    const { controller, onChange } = setup()
    await controller.select(polygon())
    await controller.select(polygon())
    expect(onChange).toHaveBeenCalledTimes(1)
    await controller.select(polygon(1))
    expect(onChange.mock.lastCall?.[0]).toMatchObject({ count: 0 })
    expect(onChange.mock.lastCall?.[0].geometry).not.toBeNull()
    controller.clear()
    expect(onChange.mock.lastCall?.[0].geometry).toBeNull()
  })

  it('restarts a pending projected selection with the latest requested area when layers change', async () => {
    const { controller, layer, notify } = setup()
    await controller.select(polygon())

    const requested = new Polygon({
      spatialReference: { wkid: 3857 },
      rings: [
        [
          [0, 0],
          [0, 111319.49],
          [111319.49, 111319.49],
          [111319.49, 0],
          [0, 0],
        ],
      ],
    })
    const pending = controller.select(requested)
    controller.setLayers([layer, new GraphicsLayer()])
    await pending

    await vi.waitFor(() =>
      expect(corners(notify.mock.lastCall?.[0].selection.geometry)).toEqual(['0 0', '0 1', '1 0', '1 1'])
    )
  })

  it.each([
    { handle: 'a corner', from: [4, 4], to: [6, 6], expected: ['0 0', '0 4', '4 0', '6 6'] },
    { handle: 'an edge midpoint', from: [2, 4], to: [2, 6], expected: ['0 0', '0 4', '2 6', '4 0', '4 4'] },
    { handle: 'the area from inside', from: [2, 2.5], to: [3, 1.5], expected: ['1 -1', '1 3', '5 -1', '5 3'] },
  ])('applies a drag of $handle on release instead of panning', async ({ from, to, expected }) => {
    const { controller, notify, onChange, drag, shown } = setup()
    await controller.select(polygon())
    const calls = notify.mock.calls.length
    expect([drag('start', from), drag('update', from, to)]).toEqual([true, true])
    expect(corners(shown())).toEqual(expected)
    expect(notify.mock.calls.length).toBe(calls)
    expect(drag('end', from, to)).toBe(true)
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledTimes(2))
    expect(corners(onChange.mock.lastCall?.[0].geometry)).toEqual(expected)
    expect(notify.mock.lastCall?.[0]).toMatchObject({ mode: 'pan', status: 'ready', error: null, unapplied: false })
  })

  it('grabs and moves a handle from where it was pressed, not where the map recognized the drag', async () => {
    const { controller, fire, onChange } = setup()
    await controller.select(polygon())
    const native = { pointerId: 7, pointerType: 'mouse' }
    fire('pointer-down', { pointerId: 7, ...at(4, 4), native })
    const recognized = { origin: at(4.3, 4.3), ...at(4.3, 4.3), native }
    expect(fire('drag', { action: 'start', ...recognized })).toHaveBeenCalled()
    fire('drag', { ...recognized, action: 'end', ...at(5, 5) })
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledTimes(2))
    expect(corners(onChange.mock.lastCall?.[0].geometry)).toEqual(['0 0', '0 4', '4 0', '5 5'])
  })

  it('keeps presses on handles from opening popups, but lets clicks inside and drags outside reach the map', async () => {
    const { controller, parent, fire, dragTo, shown } = setup()
    await controller.select(polygon())
    expect(fire('click', at(4, 4))).toHaveBeenCalled()
    expect(isSelectionClick(parent, at(4, 4))).toBe(true)
    expect(fire('click', at(1, 1))).not.toHaveBeenCalled()
    expect(isSelectionClick(parent, at(1, 1))).toBe(false)
    const near = at(4.12, 4.12)
    expect(isSelectionClick(parent, near)).toBe(false)
    expect(isSelectionClick(parent, { ...near, native: { pointerType: 'touch' } as PointerEvent })).toBe(true)
    expect(dragTo([5, 5], [7, 7])).toEqual([false, false, false])
    expect(corners(shown())).toEqual(square)
    controller.draw()
    expect(dragTo([1, 1], [3, 3])).toEqual([false, false, false])
  })

  it('shows a pointer over handles and a move cursor inside the area', async () => {
    const { controller, view, fire } = setup()
    const cursor = () => (view.container.firstElementChild as HTMLElement).style.cursor
    await controller.select(polygon())
    const hover = (x: number, y: number) => fire('pointer-move', { ...at(x, y), pointerType: 'mouse' }) && cursor()
    expect([hover(4, 4), hover(2, 4), hover(1, 1), hover(5, 5)]).toEqual(['pointer', 'pointer', 'move', ''])
  })

  it('puts the area back when a second finger joins and lets the map pinch from there', async () => {
    const { controller, onChange, fire, shown } = setup()
    await controller.select(polygon())
    const native = { pointerId: 1, pointerType: 'touch' }
    fire('pointer-down', { pointerId: 1, ...at(2, 2), native })
    expect(fire('drag', { action: 'start', origin: at(2.1, 2), ...at(2.1, 2), native })).toHaveBeenCalled()
    expect(fire('drag', { action: 'update', origin: at(2.1, 2), ...at(3, 2), native })).toHaveBeenCalled()
    expect(corners(shown())).toEqual(['1 0', '1 4', '5 0', '5 4'])
    const pinch = { origin: at(2.1, 2), ...at(3, 2), native: { pointerId: 2, pointerType: 'touch' } }
    expect(fire('drag', { ...pinch, action: 'added' })).not.toHaveBeenCalled()
    expect(corners(shown())).toEqual(square)
    expect(fire('drag', { ...pinch, action: 'update' })).not.toHaveBeenCalled()
    expect(fire('drag', { ...pinch, action: 'end' })).not.toHaveBeenCalled()
    expect(corners(shown())).toEqual(square)
    expect(onChange).toHaveBeenCalledOnce()
  })

  it('removes a corner on double-click instead of zooming, keeping at least three', async () => {
    const { controller, onChange, fire, shown } = setup()
    await controller.select(polygon())
    expect(fire('double-click', at(1, 1))).not.toHaveBeenCalled()
    expect(fire('double-click', at(4, 4))).toHaveBeenCalled()
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledTimes(2))
    expect(corners(onChange.mock.lastCall?.[0].geometry)).toEqual(['0 0', '0 4', '4 0'])
    expect(fire('double-click', at(0, 0))).toHaveBeenCalled()
    expect(corners(shown())).toEqual(['0 0', '0 4', '4 0'])
  })

  it('puts the area back on Escape during a drag and keeps the rest of the drag from panning', async () => {
    const { controller, notify, onChange, fire, drag, shown } = setup()
    await controller.select(polygon())
    drag('start', [4, 4])
    drag('update', [4, 4], [6, 6])
    expect(fire('key-down', { key: 'Escape' })).toHaveBeenCalled()
    expect(corners(shown())).toEqual(square)
    expect([drag('update', [4, 4], [7, 7]), drag('end', [4, 4], [7, 7])]).toEqual([true, true])
    expect(corners(shown())).toEqual(square)
    await vi.waitFor(() => expect(notify.mock.lastCall?.[0].status).toBe('ready'))
    expect(onChange).toHaveBeenCalledOnce()
    expect(fire('key-down', { key: 'Escape' })).not.toHaveBeenCalled()
  })

  it('shows a corner dragged across the outline unapplied until it is fixed', async () => {
    const { controller, notify, onChange, dragTo, shown } = setup()
    await controller.select(polygon())
    const selected = onChange.mock.lastCall?.[0].geometry
    dragTo([4, 4], [4, -2])
    expect(notify.mock.lastCall?.[0]).toMatchObject({ status: 'error', error: crossingError, unapplied: true })
    expect(notify.mock.lastCall?.[0].selection.geometry).toBe(selected)
    expect(corners(shown())).toEqual(['0 0', '0 4', '4 -2', '4 0'])
    dragTo([4, -2], [4, 5])
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledTimes(2))
    expect(corners(onChange.mock.lastCall?.[0].geometry)).toEqual(['0 0', '0 4', '4 0', '4 5'])
    expect(notify.mock.lastCall?.[0]).toMatchObject({ status: 'ready', error: null, unapplied: false })
  })

  it('updates an active area when graphics change', async () => {
    const { controller, layer, onChange } = setup()
    await controller.select(polygon())
    layer.add(new Graphic({ geometry: new Point({ longitude: 2, latitude: 2 }) }))
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(2))
    const geometry = layer.graphics.getItemAt(0)?.geometry
    if (geometry?.type !== 'point') throw new Error('Expected point')
    geometry.x = 8
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(1))
    layer.visible = false
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(0))
  })

  it('does not publish an unchanged result after a newer selection has started', async () => {
    const layer = new FeatureLayer({
      source: [],
      objectIdField: 'id',
      geometryType: 'point',
      spatialReference: { wkid: 4326 },
      fields: [{ name: 'id', type: 'oid' }],
    })
    vi.spyOn(layer, 'load').mockResolvedValue(layer)
    const query = vi.spyOn(layer, 'queryObjectIds').mockResolvedValue([1])
    const { controller, notify } = setup(layer)
    await controller.select(polygon())

    let resolveStale: (ids: number[]) => void = () => {}
    let resolveLatest: (ids: number[]) => void = () => {}
    query
      .mockImplementationOnce(() => new Promise((resolve) => (resolveStale = resolve)))
      .mockImplementationOnce(() => new Promise((resolve) => (resolveLatest = resolve)))
    const stale = controller.select(polygon())
    await vi.waitFor(() => expect(query).toHaveBeenCalledTimes(2))
    const latest = controller.select(polygon(5))
    await vi.waitFor(() => expect(query).toHaveBeenCalledTimes(3))

    resolveStale([1])
    await stale
    expect(notify.mock.lastCall?.[0].status).toBe('selecting')

    resolveLatest([1])
    await latest
    expect(notify.mock.lastCall?.[0].status).toBe('ready')
    expect(corners(notify.mock.lastCall?.[0].selection.geometry)).toEqual(['0 0', '0 4', '5 0', '5 4'])
  })

  it('waits for a selected layer to be added before requesting its layer view', async () => {
    const { controller, map, layer, parent, highlight } = setup()
    const whenLayerView = vi.spyOn(parent, 'whenLayerView')
    map.remove(layer)
    const pending = controller.select(polygon())
    await Promise.resolve()
    await Promise.resolve()
    expect(whenLayerView).not.toHaveBeenCalled()

    map.add(layer)
    await pending
    expect(whenLayerView).toHaveBeenCalledWith(layer)
    expect(highlight).toHaveBeenCalledOnce()
  })

  it('refreshes selection when zooming across a layer scale range', async () => {
    const layer = new FeatureLayer({
      source: [new Graphic({ geometry: new Point({ longitude: 2, latitude: 2 }) })],
      objectIdField: 'id',
      geometryType: 'point',
      fields: [{ name: 'id', type: 'oid' }],
      minScale: 1_000,
    })
    vi.spyOn(layer, 'load').mockResolvedValue(layer)
    vi.spyOn(layer, 'queryObjectIds').mockResolvedValue([1])
    const { controller, view, onChange } = setup(layer)
    await controller.select(polygon())
    expect(onChange.mock.lastCall?.[0].count).toBe(1)

    view.scale = 1_500
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(0))
    view.scale = 500
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(1))
  })

  it('refreshes only when a layer or ancestor scale range changes effective visibility', async () => {
    const layer = new FeatureLayer({
      source: [new Graphic({ geometry: new Point({ longitude: 2, latitude: 2 }) })],
      objectIdField: 'id',
      geometryType: 'point',
      fields: [{ name: 'id', type: 'oid' }],
      minScale: 1_000,
    })
    const group = new GroupLayer({ layers: [layer], minScale: 1_000 })
    vi.spyOn(layer, 'load').mockResolvedValue(layer)
    const query = vi.spyOn(layer, 'queryObjectIds').mockResolvedValue([1])
    const { controller, view, onChange } = setup(layer, group)
    await controller.select(polygon())
    expect(query).toHaveBeenCalledOnce()

    view.scale = 750
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(query).toHaveBeenCalledOnce()

    layer.minScale = 600
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(0))
    layer.minScale = 1_000
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(1))

    group.minScale = 600
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(0))
    group.minScale = 1_000
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(1))

    group.maxScale = 800
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(0))
    group.maxScale = 700
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(1))
  })

  it('refreshes committed selection when layers change without replacing an unapplied outline', async () => {
    const { controller, layer, notify, onChange, dragTo, shown } = setup()
    await controller.select(polygon())
    const committed = onChange.mock.lastCall?.[0].geometry

    dragTo([4, 4], [4, -2])
    expect(notify.mock.lastCall?.[0]).toMatchObject({ status: 'error', error: crossingError, unapplied: true })
    const crossingOutline = corners(shown())

    layer.visible = false
    await vi.waitFor(() => expect(notify.mock.lastCall?.[0].selection.count).toBe(0))

    expect(notify.mock.lastCall?.[0]).toMatchObject({ status: 'error', error: crossingError, unapplied: true })
    expect(notify.mock.lastCall?.[0].selection.geometry?.toJSON()).toEqual(committed?.toJSON())
    expect(corners(shown())).toEqual(crossingOutline)
  })

  it('refreshes committed results when a layer changes during a drag ending in a crossing outline', async () => {
    const { controller, layer, notify, onChange, drag, shown } = setup()
    await controller.select(polygon())
    const committed = onChange.mock.lastCall?.[0].geometry

    drag('start', [4, 4])
    drag('update', [4, 4], [4, -2])
    layer.visible = false
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(onChange).toHaveBeenCalledOnce()
    drag('end', [4, 4], [4, -2])

    await vi.waitFor(() => expect(onChange).toHaveBeenCalledTimes(2))
    expect(notify.mock.lastCall?.[0]).toMatchObject({
      status: 'error',
      error: crossingError,
      unapplied: true,
      selection: { count: 0 },
    })
    expect(notify.mock.lastCall?.[0].selection.geometry?.toJSON()).toEqual(committed?.toJSON())
    expect(corners(shown())).toEqual(['0 0', '0 4', '4 -2', '4 0'])
  })

  it('reports a failed refresh without replacing an unapplied outline', async () => {
    const layer = new FeatureLayer({
      source: [new Graphic({ geometry: new Point({ longitude: 2, latitude: 2 }) })],
      objectIdField: 'id',
      geometryType: 'point',
      fields: [{ name: 'id', type: 'oid' }],
    })
    vi.spyOn(layer, 'load').mockResolvedValue(layer)
    const query = vi.spyOn(layer, 'queryObjectIds').mockResolvedValue([1])
    const { controller, notify, onChange, dragTo, shown } = setup(layer)
    const loggedError = vi.spyOn(console, 'error').mockImplementation(() => {})
    await controller.select(polygon())
    const committed = onChange.mock.lastCall?.[0].geometry

    dragTo([4, 4], [4, -2])
    const crossingOutline = corners(shown())
    query.mockRejectedValueOnce(new Error('refresh failed'))
    layer.definitionExpression = 'id = 1'

    await vi.waitFor(() =>
      expect(notify.mock.lastCall?.[0]).toMatchObject({
        status: 'error',
        error: expect.stringContaining('refresh failed'),
        unapplied: true,
      })
    )
    expect(notify.mock.lastCall?.[0].error).toContain('crosses itself')
    expect(notify.mock.lastCall?.[0].selection.geometry?.toJSON()).toEqual(committed?.toJSON())
    expect(corners(shown())).toEqual(crossingOutline)
    expect(loggedError).toHaveBeenCalledWith('Cannot update map selection.', expect.any(Error))

    layer.definitionExpression = 'id = 2'
    await vi.waitFor(() =>
      expect(notify.mock.lastCall?.[0].error).toBe(
        'The outline crosses itself. Drag the points so it encloses one area, or undo.'
      )
    )
  })

  it('updates an active area when a selectable child group is hidden or shown', async () => {
    const layer = new GraphicsLayer({
      graphics: [new Graphic({ geometry: new Point({ longitude: 2, latitude: 2 }) })],
    })
    const group = new GroupLayer({ layers: [layer] })
    const { controller, onChange } = setup(layer, group)

    await controller.select(polygon())
    expect(onChange.mock.lastCall?.[0].count).toBe(1)

    group.visible = false
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(0))
    group.visible = true
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0].count).toBe(1))
  })

  it('waits for the drawing tool and cancels an activation that completes after clear', async () => {
    const { controller, notify, parent } = setup()
    let activate: () => void = () => {}
    sketch.create.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          activate = resolve
        })
    )
    controller.draw()
    expect(notify.mock.lastCall?.[0]).toMatchObject({ mode: 'draw', status: 'loading' })
    controller.clear()
    const cancellations = sketch.cancel.mock.calls.length
    activate()
    await vi.waitFor(() => expect(sketch.cancel.mock.calls.length).toBe(cancellations + 1))
    expect(notify.mock.lastCall?.[0]).toMatchObject({ mode: 'pan', status: 'ready' })
    expect(isSelectionDrawing(parent)).toBe(false)
  })

  it('hides the previous area, its mask and handles while drawing, and restores them on cancel', async () => {
    const { controller, parent, view, graphicsOf } = setup()
    const drawn = (title: string) => graphicsOf(title).filter((graphic) => !!graphic.geometry)
    await controller.select(polygon())
    await vi.waitFor(() => expect(drawn('Selection mask')).toHaveLength(1))
    // Four corners and four edge midpoints.
    expect(drawn('Selection handles')).toHaveLength(8)
    controller.draw()
    expect(isSelectionDrawing(parent)).toBe(true)
    expect(drawn('Selection area')).toHaveLength(0)
    expect(drawn('Selection handles')).toHaveLength(0)
    await vi.waitFor(() => expect(drawn('Selection mask')).toHaveLength(0))
    sketch.events.get('create')?.({ state: 'cancel' })
    expect(drawn('Selection area')).toHaveLength(1)
    expect(drawn('Selection handles')).toHaveLength(8)
    expect(isSelectionDrawing(parent)).toBe(false)
    expect(view.popupEnabled).toBe(false)
    await vi.waitFor(() => expect(drawn('Selection mask')).toHaveLength(1))
  })

  it.each(['controller-first', 'hook-first'] as const)(
    'keeps native popups suppressed until both drawing and nearest-first popup release them (%s)',
    async (firstOwner) => {
      const { controller, parent, view } = setup()
      view.popupEnabled = true
      const element = Object.assign(parent, { viewOnReady: vi.fn(() => Promise.resolve()) }) as ArcgisMap
      const hook = renderHook(({ enabled }) => useNearestFirstPopup(element, enabled), {
        initialProps: { enabled: true },
      })
      const flushHook = () =>
        act(async () => {
          await Promise.resolve()
          await Promise.resolve()
        })

      if (firstOwner === 'controller-first') {
        controller.draw()
        await flushHook()
        controller.cancel()
        expect(view.popupEnabled).toBe(false)
        hook.rerender({ enabled: false })
        expect(view.popupEnabled).toBe(true)
      } else {
        await flushHook()
        controller.draw()
        hook.rerender({ enabled: false })
        expect(view.popupEnabled).toBe(false)
        controller.cancel()
        expect(view.popupEnabled).toBe(true)
      }

      hook.unmount()
    }
  )

  it('finishes freehand drawing with one normalized area and returns to pan', async () => {
    const { controller, notify, onChange, parent } = setup()
    controller.draw()
    await vi.waitFor(() => expect(notify.mock.lastCall?.[0].status).toBe('ready'))
    const geometry = new Polygon({
      spatialReference: { wkid: 4326 },
      rings: [
        [
          [0, 0],
          [0, 2],
          [0, 4],
          [2, 4],
          [4, 4],
          [4, 2],
          [4, 0],
          [2, 0],
          [0, 0],
        ],
      ],
    })
    sketch.events.get('create')?.({ state: 'complete', graphic: new Graphic({ geometry }) })
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledOnce())
    expect(onChange.mock.lastCall?.[0].count).toBe(1)
    expect(onChange.mock.lastCall?.[0].geometry.rings[0]).toHaveLength(5)
    expect(notify.mock.lastCall?.[0]).toMatchObject({ mode: 'pan', status: 'ready' })
    expect(isSelectionDrawing(parent)).toBe(false)
  })

  it('reduces a jittery freehand drawing to a few editable corners', async () => {
    const { controller, notify, onChange } = setup()
    controller.draw()
    await vi.waitFor(() => expect(notify.mock.lastCall?.[0].status).toBe('ready'))
    // A 400 px wide circle at resolution 0.01 traced with 2 px of hand jitter.
    const points = Array.from({ length: 72 }, (_, index) => {
      const angle = (index / 72) * Math.PI * 2
      const radius = 2 + (index % 2 ? 0.02 : -0.02)
      return [2 + Math.cos(angle) * radius, 2 + Math.sin(angle) * radius]
    })
    const geometry = new Polygon({ spatialReference: { wkid: 4326 }, rings: [[...points, points[0]]] })
    sketch.events.get('create')?.({ state: 'complete', graphic: new Graphic({ geometry }) })
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledOnce())
    const corners = onChange.mock.lastCall?.[0].geometry.rings[0].length - 1
    expect(corners).toBeGreaterThanOrEqual(8)
    expect(corners).toBeLessThanOrEqual(16)
  })

  it('merges a drawing that runs past its start into one area, although the sketch splits it', async () => {
    const { controller, notify, onChange } = setup()
    controller.draw()
    await vi.waitFor(() => expect(notify.mock.lastCall?.[0].status).toBe('ready'))
    const points = Array.from({ length: 61 }, (_, i) => {
      const angle = (i / 48) * Math.PI * 2
      const radius = i <= 48 ? 2 : 2.3
      return [2 + Math.cos(angle) * radius, 2 + Math.sin(angle) * radius]
    })
    const geometry = new Polygon({ spatialReference: { wkid: 4326 }, rings: [[...points, points[0]]] })
    drawStroke(points)
    const simplified = simplify(geometry) as Polygon
    expect(simplified.rings.length).toBeGreaterThan(1)
    sketch.events.get('create')?.({ state: 'complete', graphic: new Graphic({ geometry: simplified }) })
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledOnce())
    expect(onChange.mock.lastCall?.[0].geometry.rings).toHaveLength(1)
    expect(notify.mock.lastCall?.[0]).toMatchObject({ mode: 'pan', status: 'ready', error: null })
  })

  it('shows a figure-eight drawing unapplied with an error instead of selecting two areas', async () => {
    const { controller, notify, onChange, fire, graphicsOf, shown } = setup()
    await controller.select(polygon())
    controller.draw()
    await vi.waitFor(() => expect(notify.mock.lastCall?.[0].status).toBe('ready'))
    const points = Array.from({ length: 80 }, (_, i) => {
      const t = (i / 80) * Math.PI * 2
      return [6 + 2 * Math.cos(t), 2 + Math.sin(2 * t)]
    })
    const geometry = new Polygon({ spatialReference: { wkid: 4326 }, rings: [[...points, points[0]]] })
    // The sketch reports each vertex of the stroke, but completes with the stroke split into separate rings,
    // after adding the finished graphic to the area layer.
    drawStroke(points)
    const simplified = simplify(geometry) as Polygon
    expect(simplified.rings).toHaveLength(2)
    const graphic = new Graphic({ geometry: simplified })
    graphicsOf('Selection area').add(graphic)
    sketch.events.get('create')?.({ state: 'complete', graphic })
    expect(notify.mock.lastCall?.[0]).toMatchObject({
      mode: 'pan',
      status: 'error',
      error: crossingError,
      unapplied: true,
    })
    expect(graphicsOf('Selection area').length).toBe(1)
    expect((shown() as Polygon).rings).toHaveLength(1)
    expect(onChange).toHaveBeenCalledOnce()
    expect(fire('key-down', { key: 'Escape' })).toHaveBeenCalled()
    await vi.waitFor(() =>
      expect(notify.mock.lastCall?.[0]).toMatchObject({ mode: 'pan', status: 'ready', error: null, unapplied: false })
    )
    expect(corners(shown())).toEqual(square)
    expect(onChange).toHaveBeenCalledOnce()
  })

  it('retains the previous selection and reports invalid geometry instead of clearing it', async () => {
    const { controller, notify, onChange, remove } = setup()
    const error = vi.spyOn(console, 'error').mockImplementation(() => {})
    await controller.select(polygon())
    await controller.select(polygon(0))
    expect(notify.mock.lastCall?.[0]).toMatchObject({ status: 'error', selection: { count: 1 } })
    expect(onChange).toHaveBeenCalledOnce()
    expect(remove).not.toHaveBeenCalled()
    expect(error).toHaveBeenCalledWith('Cannot update map selection.', expect.any(Error))
  })

  it.each(['clear', 'destroy'] as const)('does not apply a late result after %s', async (action) => {
    const { controller, onChange, highlight, parent } = setup()
    const layer = new FeatureLayer({
      source: [],
      objectIdField: 'id',
      geometryType: 'point',
      spatialReference: { wkid: 4326 },
      fields: [{ name: 'id', type: 'oid' }],
    })
    vi.spyOn(layer, 'load').mockResolvedValue(layer)
    let resolve: (ids: number[]) => void = () => {}
    const query = vi.spyOn(layer, 'queryObjectIds').mockImplementation(
      () =>
        new Promise((done) => {
          resolve = done
        })
    )
    parent.view.map?.add(layer)
    controller.setLayers([layer])
    const pending = controller.select(polygon())
    await vi.waitFor(() => expect(query).toHaveBeenCalled())
    controller[action]()
    if (action === 'destroy') controllers.pop()
    resolve([1])
    await pending
    expect(highlight).not.toHaveBeenCalled()
    expect(onChange).not.toHaveBeenCalled()
  })

  it('does not create highlights until all layer views resolve and cancellation is checked', async () => {
    const first = new GraphicsLayer({
      graphics: [new Graphic({ geometry: new Point({ longitude: 1, latitude: 1 }) })],
    })
    const second = new GraphicsLayer({
      graphics: [new Graphic({ geometry: new Point({ longitude: 2, latitude: 2 }) })],
    })
    const { controller, parent, highlight } = setup(first)
    parent.view.map?.add(second)
    controller.setLayers([first, second])
    type LayerView = Awaited<ReturnType<ArcgisMap['whenLayerView']>>
    let resolveSecond: (layerView: LayerView) => void = () => {}
    const whenLayerView = vi.spyOn(parent, 'whenLayerView').mockImplementation((layer) =>
      layer === second
        ? new Promise<LayerView>((resolve) => {
            resolveSecond = resolve
          })
        : (Promise.resolve({ highlight }) as never)
    )

    const pending = controller.select(polygon())
    await vi.waitFor(() => expect(whenLayerView).toHaveBeenCalledTimes(2))
    controller.clear()
    resolveSecond({ highlight } as never)
    await pending

    expect(highlight).not.toHaveBeenCalled()
  })
})
