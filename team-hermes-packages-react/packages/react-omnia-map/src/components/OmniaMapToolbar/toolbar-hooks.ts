import { watch } from '@arcgis/core/core/reactiveUtils'
import type MapView from '@arcgis/core/views/MapView'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { useEffect, useId, useLayoutEffect, useRef, useState, type RefObject } from 'react'

import { keepPopupClear, type PopupClearance } from '@/helpers/popup-clearance'

/**
 * Registers an ArcGIS component on first use, so apps that render OmniaMap without the toolbar neither bundle nor load
 * it. Render the element once this returns true; React then sets its properties instead of attributes.
 */
export function useRegisteredComponent(register: () => Promise<unknown>, enabled = true) {
  const [registered, setRegistered] = useState(false)
  useEffect(() => {
    if (!enabled || registered) return
    let canceled = false
    register().then(
      () => {
        if (!canceled) setRegistered(true)
      },
      (error: unknown) => console.error('Cannot load an ArcGIS component for the map toolbar.', error)
    )
    return () => {
      canceled = true
    }
  }, [register, enabled, registered])
  return registered
}

/** The ready view and its zoom limits, mirroring the native ArcGIS Zoom component. */
export function useMapZoom(parent: ArcgisMap | null) {
  const [view, setView] = useState<MapView | null>(null)
  const [zoom, setZoom] = useState({ canZoomIn: false, canZoomOut: false })

  useEffect(() => {
    if (!parent) return
    let canceled = false
    // viewOnReady rejects when the map fails to load; the controls then stay disabled.
    parent.viewOnReady().then(
      () => {
        if (!canceled) setView(parent.view)
      },
      () => {}
    )
    return () => {
      canceled = true
      setView(null)
    }
  }, [parent])

  useEffect(() => {
    if (!view) return
    const handle = watch(
      () => [view.canZoomIn, view.canZoomOut] as const,
      ([canZoomIn, canZoomOut]) => setZoom({ canZoomIn, canZoomOut }),
      { initial: true }
    )
    return () => {
      handle.remove()
      setZoom({ canZoomIn: false, canZoomOut: false })
    }
  }, [view])

  // Zooming rejects when a newer navigation or user interaction interrupts it.
  return {
    view,
    ...zoom,
    zoomIn: () => view?.zoomIn().catch(() => {}),
    zoomOut: () => view?.zoomOut().catch(() => {}),
  }
}

type Panel = 'layers' | 'basemaps'

/** Disclosures for the layer list and basemaps, one open at a time. Escape and presses outside `root` close them. */
export function usePanels(root: RefObject<HTMLElement | null>) {
  const [open, setOpen] = useState<Panel | null>(null)
  // The basemap gallery fetches from the portal, so it mounts on first open and then stays.
  const [basemapsOpened, setBasemapsOpened] = useState(false)
  const buttons = { layers: useRef<HTMLButtonElement>(null), basemaps: useRef<HTMLButtonElement>(null) }
  const id = useId()

  useEffect(() => {
    if (!open) return
    const insidePresses = new WeakSet<PointerEvent>()
    const markInside = (event: PointerEvent) => {
      insidePresses.add(event)
    }
    const closeOutside = (event: PointerEvent) => {
      const toolbarRoot = root.current
      if (!toolbarRoot) {
        setOpen(null)
        return
      }
      const path = event.composedPath()
      if (path.includes(toolbarRoot)) return

      const rootNode = toolbarRoot.getRootNode()
      if (rootNode instanceof ShadowRoot && path.includes(rootNode.host)) {
        queueMicrotask(() => {
          if (!insidePresses.has(event)) setOpen(null)
        })
        return
      }
      setOpen(null)
    }
    const toolbarRoot = root.current
    toolbarRoot?.addEventListener('pointerdown', markInside, true)
    // Capture phase, so map interactions that stop propagation still close the panel.
    document.addEventListener('pointerdown', closeOutside, true)
    return () => {
      toolbarRoot?.removeEventListener('pointerdown', markInside, true)
      document.removeEventListener('pointerdown', closeOutside, true)
    }
  }, [open, root])

  const onKeyDown = (event: { key: string }) => {
    if (event.key !== 'Escape' || !open) return
    setOpen(null)
    buttons[open].current?.focus()
  }
  const toggle = (panel: Panel) => {
    setOpen((current) => (current === panel ? null : panel))
    if (panel === 'basemaps') setBasemapsOpened(true)
  }
  return { open, basemapsOpened, buttons, panelId: (panel: Panel) => `${id}-${panel}`, toggle, onKeyDown }
}

/**
 * Keeps the view's popup clear of the toolbar's controls and status, which `<arcgis-map>` paints above it.
 * The panels are left out: they are short-lived, and moving the popup when they close could move it under the pointer.
 */
export function usePopupClearance(
  view: MapView | null,
  root: RefObject<HTMLElement | null>,
  controls: RefObject<HTMLElement | null>,
  status: RefObject<HTMLElement | null>
) {
  const clearance = useRef<PopupClearance | null>(null)
  useLayoutEffect(() => {
    if (!view || !root.current) return
    const handle = keepPopupClear(view, root.current, () => [controls.current, status.current])
    clearance.current = handle
    return () => {
      handle.remove()
      clearance.current = null
    }
  }, [view, root, controls, status])
  // Status messages and wrapping change the toolbar's size between renders.
  useLayoutEffect(() => {
    clearance.current?.update()
  })
}

/** The element's content width, kept current as it resizes; undefined until there is an element. */
export function useElementWidth(element: HTMLElement | null) {
  const [width, setWidth] = useState<number>()
  useEffect(() => {
    if (!element) return
    setWidth(element.clientWidth)
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [element])
  return width
}
