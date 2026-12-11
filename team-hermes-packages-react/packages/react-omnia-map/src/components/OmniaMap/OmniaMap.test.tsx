import Point from '@arcgis/core/geometry/Point'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import Map from '@arcgis/core/Map'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { act, fireEvent, render } from '@testing-library/react'
import { describe, expect, it, vi } from 'vite-plus/test'

import { OmniaMap } from '@/components/OmniaMap/OmniaMap'
import { registerSelectionHandles, selectionOverlayLayers, setSelectionDrawing } from '@/helpers/selection-interaction'

type HitTestResult = Awaited<ReturnType<ArcgisMap['hitTest']>>

vi.mock('@/initialize-arcgis-components', () => ({}))
vi.mock('@/hooks/useInitialFitToLayers', () => ({ useInitialFitToLayers: vi.fn() }))
vi.mock('@/hooks/useReconcileLayers', () => ({ useReconcileLayers: vi.fn() }))

describe('OmniaMap selection integration', () => {
  it('hides only non-consumer operational layers, leaving selection overlays visible', () => {
    const own = new GraphicsLayer()
    const reference = new GraphicsLayer()
    const overlay = new GraphicsLayer()
    selectionOverlayLayers.add(overlay)
    const { container } = render(<OmniaMap layers={[own]} hideWebMapLayers />)
    const element = container.querySelector<ArcgisMap>('arcgis-map')
    if (!element) throw new Error('Missing map')
    element.map = new Map({ layers: [own, reference, overlay] })
    for (const layer of [own, reference, overlay]) {
      fireEvent(element, new CustomEvent('arcgisViewLayerviewCreate', { detail: { layer } }))
    }
    expect(own.visible).toBe(true)
    expect(reference.visible).toBe(false)
    expect(overlay.visible).toBe(true)
  })

  it('suppresses clicks and in-flight hit results during selection without changing normal clicks', async () => {
    const onMapClick = vi.fn()
    const onLayerClick = vi.fn()
    const nativeClick = vi.fn()
    const layer = new GraphicsLayer()
    const { container } = render(
      <OmniaMap layers={[layer]} onMapClick={onMapClick} onLayerClick={onLayerClick} onarcgisViewClick={nativeClick} />
    )
    const element = container.querySelector<ArcgisMap>('arcgis-map')
    if (!element) throw new Error('Missing map')
    let finish: (result: HitTestResult) => void = () => {}
    const hitTest = vi.fn(
      () =>
        new Promise<HitTestResult>((resolve) => {
          finish = resolve
        })
    )
    element.hitTest = hitTest
    const click = () => fireEvent(element, new CustomEvent('arcgisViewClick', { detail: { mapPoint: new Point() } }))
    click()
    expect(onMapClick).toHaveBeenCalledOnce()
    expect(nativeClick).toHaveBeenCalledOnce()
    setSelectionDrawing(element, true)
    click()
    expect(hitTest).toHaveBeenCalledOnce()
    expect(onMapClick).toHaveBeenCalledOnce()
    await act(async () => finish({ results: [] }))
    expect(onLayerClick).not.toHaveBeenCalled()
    setSelectionDrawing(element, false)
    click()
    setSelectionDrawing(element, true)
    setSelectionDrawing(element, false)
    await act(async () => finish({ results: [] }))
    expect(onLayerClick).not.toHaveBeenCalled()
    click()
    await act(async () => finish({ results: [] }))
    expect(onLayerClick).toHaveBeenCalledWith(null, null)
  })

  it('discards an in-flight hit result when a selection handle is clicked', async () => {
    const onLayerClick = vi.fn()
    const { container } = render(<OmniaMap onLayerClick={onLayerClick} layers={[new GraphicsLayer()]} />)
    const element = container.querySelector<ArcgisMap>('arcgis-map')
    if (!element) throw new Error('Missing map')
    let finish: (result: HitTestResult) => void = () => {}
    element.hitTest = vi.fn(
      () =>
        new Promise<HitTestResult>((resolve) => {
          finish = resolve
        })
    )
    fireEvent(element, new CustomEvent('arcgisViewClick', { detail: { mapPoint: new Point() } }))
    const unregister = registerSelectionHandles(element, () => true)
    fireEvent(element, new CustomEvent('arcgisViewClick', { detail: { mapPoint: new Point() } }))
    unregister()
    await act(async () => finish({ results: [] }))
    expect(onLayerClick).not.toHaveBeenCalled()
  })
})
