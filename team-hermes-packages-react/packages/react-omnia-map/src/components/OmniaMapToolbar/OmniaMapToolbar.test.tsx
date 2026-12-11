import Polygon from '@arcgis/core/geometry/Polygon'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vite-plus/test'

import { OmniaMapToolbar } from '@/components/OmniaMapToolbar/OmniaMapToolbar'
import { initialSelectionState } from '@/helpers/map-selection-controller'
import type { MapSelectionControls } from '@/hooks/useMapSelection'

vi.mock('@arcgis/map-components/components/arcgis-basemap-gallery', () => ({}))
vi.mock('@arcgis/map-components/components/arcgis-layer-list', () => ({}))

afterEach(() => vi.unstubAllGlobals())

/** A map element whose view never becomes ready unless a view is given. */
function mapElement(view?: object) {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    }
  )
  return Object.assign(document.createElement('arcgis-map'), {
    view,
    viewOnReady: () => (view ? Promise.resolve() : new Promise(() => {})),
  }) as unknown as ArcgisMap
}

function mapView() {
  return {
    canZoomIn: true,
    canZoomOut: false,
    zoomIn: vi.fn(async () => {}),
    zoomOut: vi.fn(async () => {}),
  }
}

function controls(): MapSelectionControls {
  return {
    ...initialSelectionState(),
    ready: false,
    draw: vi.fn(),
    pan: vi.fn(),
    cancel: vi.fn(),
    clear: vi.fn(),
    select: vi.fn(async () => {}),
  }
}

describe('OmniaMapToolbar', () => {
  it('keeps selection optional and disables tools until map and tool activation are ready', async () => {
    const { container, rerender } = render(<OmniaMapToolbar parent={null} />)
    expect(screen.queryByRole('group', { name: 'Selection tools' })).toBeNull()
    await waitFor(() => expect(container.querySelector('arcgis-layer-list')).not.toBeNull())
    expect(screen.getByRole('button', { name: 'Zoom in' }).hasAttribute('disabled')).toBe(true)
    const selection = controls()
    rerender(<OmniaMapToolbar parent={null} selection={selection} />)
    expect(screen.getByRole('button', { name: 'Draw selection' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('status').textContent).toBe('Preparing selection...')
  })

  it('exposes drawing, cancellation, errors and an active empty area', () => {
    const element = mapElement()
    const selection = { ...controls(), ready: true, status: 'ready' as const }
    const { rerender } = render(<OmniaMapToolbar parent={element} selection={selection} />)
    const statusRegion = screen.getByRole('status')
    const alertRegion = screen.getByRole('alert')
    expect(statusRegion.textContent).toBe('')
    expect(alertRegion.textContent).toBe('')
    fireEvent.click(screen.getByRole('button', { name: 'Draw selection' }))
    expect(selection.draw).toHaveBeenCalledOnce()

    rerender(<OmniaMapToolbar parent={element} selection={{ ...selection, mode: 'draw', status: 'loading' }} />)
    expect(screen.getByRole('button', { name: 'Draw selection' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Draw selection' }).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel selection operation' }))
    expect(selection.cancel).toHaveBeenCalledOnce()

    rerender(
      <OmniaMapToolbar
        parent={element}
        selection={{
          ...selection,
          selection: { geometry: new Polygon(), layers: [], count: 0 },
        }}
      />
    )
    expect(screen.getByRole('status').textContent).toBe('0 selected')
    expect(screen.getByRole('button', { name: 'Clear selection' }).hasAttribute('disabled')).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Clear selection' }))
    expect(selection.clear).toHaveBeenCalledOnce()
    rerender(<OmniaMapToolbar parent={element} selection={{ ...selection, status: 'error', error: 'Query failed' }} />)
    expect(screen.getByRole('status')).toBe(statusRegion)
    expect(screen.getByRole('alert')).toBe(alertRegion)
    expect(statusRegion.textContent).toBe('')
    expect(alertRegion.textContent).toBe('Query failed')

    const crossing = { ...selection, status: 'error' as const, error: 'The outline crosses itself.', unapplied: true }
    rerender(<OmniaMapToolbar parent={element} selection={crossing} />)
    expect(screen.getByRole('button', { name: 'Clear selection' }).hasAttribute('disabled')).toBe(false)
  })

  it('explains the handles of a selected area and offers Undo for an outline that crosses itself', () => {
    const element = mapElement()
    const selection = {
      ...controls(),
      ready: true,
      status: 'ready' as const,
      selection: { geometry: new Polygon(), layers: [], count: 3 },
    }
    const hint = /Drag inside the area to move it/
    const { rerender } = render(<OmniaMapToolbar parent={element} selection={selection} />)
    expect(screen.getByRole('status').textContent).toBe('3 selected')
    expect(screen.queryByText(hint)).not.toBeNull()
    expect(screen.queryByRole('button', { name: 'Undo outline change' })).toBeNull()

    rerender(
      <OmniaMapToolbar
        parent={element}
        selection={{ ...selection, status: 'error', error: 'The outline crosses itself.', unapplied: true }}
      />
    )
    expect(screen.getByRole('alert').textContent).toBe('The outline crosses itself.')
    expect(screen.queryByText(hint)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Undo outline change' }))
    expect(selection.cancel).toHaveBeenCalledOnce()

    rerender(<OmniaMapToolbar parent={element} selection={{ ...selection, mode: 'draw' }} />)
    expect(screen.queryByText(hint)).toBeNull()
  })

  it('enables zoom when the view is ready and respects zoom limits', async () => {
    const view = mapView()
    render(<OmniaMapToolbar parent={mapElement(view)} />)
    const zoomIn = screen.getByRole('button', { name: 'Zoom in' })
    expect(zoomIn.hasAttribute('disabled')).toBe(true)
    await waitFor(() => expect(zoomIn.hasAttribute('disabled')).toBe(false))
    expect(screen.getByRole('button', { name: 'Zoom out' }).hasAttribute('disabled')).toBe(true)
    fireEvent.click(zoomIn)
    expect(view.zoomIn).toHaveBeenCalledOnce()
  })

  it('discloses the layer list and closes it with Escape or a press outside the toolbar', async () => {
    render(<OmniaMapToolbar parent={mapElement()} />)
    const button = screen.getByRole('button', { name: 'Layers' })
    const panel = document.getElementById(button.getAttribute('aria-controls') ?? '')
    const layerList = await waitFor(() => {
      const element = panel?.querySelector('arcgis-layer-list')
      expect(element).not.toBeNull()
      return element as Element
    })
    expect(panel?.hidden).toBe(true)
    fireEvent.click(button)
    expect(button.getAttribute('aria-expanded')).toBe('true')
    expect(panel?.hidden).toBe(false)
    fireEvent.keyDown(layerList, { key: 'Escape' })
    expect(panel?.hidden).toBe(true)
    expect(document.activeElement).toBe(button)

    fireEvent.click(button)
    fireEvent.pointerDown(layerList)
    expect(panel?.hidden).toBe(false)
    fireEvent.pointerDown(document.body)
    expect(button.getAttribute('aria-expanded')).toBe('false')
  })

  it('keeps panels open for pointer presses inside an open shadow root', async () => {
    const host = document.createElement('div')
    const shadowRoot = host.attachShadow({ mode: 'open' })
    document.body.append(host)
    const { container } = render(<OmniaMapToolbar parent={mapElement()} />, { container: shadowRoot })
    const button = container.querySelector<HTMLButtonElement>('button[aria-label="Layers"]')
    const panel = container.querySelector<HTMLElement>('[aria-label="Layers"][role="region"]')
    if (!button || !panel) throw new Error('Missing layer controls')

    fireEvent.click(button)
    await act(async () => {
      panel.dispatchEvent(new Event('pointerdown', { bubbles: true, composed: true }))
    })
    expect(button.getAttribute('aria-expanded')).toBe('true')

    await act(async () => {
      document.body.dispatchEvent(new Event('pointerdown', { bubbles: true, composed: true }))
    })
    expect(button.getAttribute('aria-expanded')).toBe('false')
    host.remove()
  })

  it('keeps panels open for pointer presses inside a closed shadow root', async () => {
    const host = document.createElement('div')
    const shadowRoot = host.attachShadow({ mode: 'closed' })
    document.body.append(host)
    const { container } = render(<OmniaMapToolbar parent={mapElement()} />, { container: shadowRoot })
    const button = container.querySelector<HTMLButtonElement>('button[aria-label="Layers"]')
    const panel = container.querySelector<HTMLElement>('[aria-label="Layers"][role="region"]')
    if (!button || !panel) throw new Error('Missing layer controls')

    fireEvent.click(button)
    await act(async () => {
      panel.dispatchEvent(new Event('pointerdown', { bubbles: true, composed: true }))
    })
    expect(button.getAttribute('aria-expanded')).toBe('true')

    await act(async () => {
      document.body.dispatchEvent(new Event('pointerdown', { bubbles: true, composed: true }))
    })
    expect(button.getAttribute('aria-expanded')).toBe('false')
    host.remove()
  })

  it('opens one panel at a time and mounts the basemap gallery on first use', async () => {
    const { container } = render(<OmniaMapToolbar parent={mapElement()} />)
    const layers = screen.getByRole('button', { name: 'Layers' })
    const basemaps = screen.getByRole('button', { name: 'Basemap' })
    const panel = document.getElementById(basemaps.getAttribute('aria-controls') ?? '')
    expect(panel?.hidden).toBe(true)
    expect(container.querySelector('arcgis-basemap-gallery')).toBeNull()

    fireEvent.click(layers)
    fireEvent.click(basemaps)
    expect(layers.getAttribute('aria-expanded')).toBe('false')
    expect(basemaps.getAttribute('aria-expanded')).toBe('true')
    expect(panel?.hidden).toBe(false)
    const gallery = await waitFor(() => {
      const element = panel?.querySelector('arcgis-basemap-gallery')
      expect(element).not.toBeNull()
      return element as Element
    })

    fireEvent.keyDown(gallery, { key: 'Escape' })
    expect(panel?.hidden).toBe(true)
    expect(document.activeElement).toBe(basemaps)
    expect(panel?.querySelector('arcgis-basemap-gallery')).toBe(gallery)
  })

  it('leaves out the basemap gallery when hidden', async () => {
    const { container } = render(<OmniaMapToolbar parent={mapElement()} hideBasemapGallery />)
    expect(screen.queryByRole('button', { name: 'Basemap' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Basemaps', hidden: true })).toBeNull()
    await waitFor(() => expect(container.querySelector('arcgis-layer-list')).not.toBeNull())
  })
})
