import { isAbortError } from '@arcgis/core/core/promiseUtils'
import type Polygon from '@arcgis/core/geometry/Polygon'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { useEffect, useRef, useState } from 'react'

import {
  initialSelectionState,
  MapSelectionController,
  type MapSelectionState,
} from '@/helpers/map-selection-controller'
import { emptySelection, type MapSelection, type SelectableMapLayer } from '@/helpers/selection-layers'

export interface MapSelectionOptions {
  /** Memoize the array and reuse the app-owned layers. FeatureLayers must be client-side point layers. */
  layers: readonly SelectableMapLayer[]
  onSelectionChange?: (selection: MapSelection) => void
}

export interface MapSelectionControls extends MapSelectionState {
  ready: boolean
  draw: () => void
  pan: () => void
  cancel: () => void
  clear: () => void
  select: (geometry: Polygon) => Promise<void>
}

export function useMapSelection(parent: ArcgisMap | null, options: MapSelectionOptions): MapSelectionControls {
  const [state, setState] = useState(initialSelectionState)
  const [ready, setReady] = useState(false)
  const controller = useRef<MapSelectionController | null>(null)
  const latest = useRef(options)
  latest.current = options
  const lastSelection = useRef<MapSelection>(emptySelection())

  useEffect(() => {
    let canceled = false
    setState(initialSelectionState())
    setReady(false)
    if (lastSelection.current.geometry) latest.current.onSelectionChange?.(emptySelection())
    lastSelection.current = emptySelection()
    if (!parent) return
    void parent
      .viewOnReady()
      .then(() => {
        if (canceled) return
        const instance = new MapSelectionController(parent, setState, (selection) => {
          lastSelection.current = selection
          latest.current.onSelectionChange?.(selection)
        })
        controller.current = instance
        instance.setLayers(latest.current.layers)
        setReady(true)
      })
      .catch((error: unknown) => {
        if (canceled || isAbortError(error)) return
        console.error('Cannot initialize map selection.', error)
        setState({ ...initialSelectionState(), status: 'error', error: String(error) })
      })
    return () => {
      canceled = true
      controller.current?.destroy()
      controller.current = null
    }
  }, [parent])

  useEffect(() => controller.current?.setLayers(options.layers), [options.layers])

  // Stable across renders, so the actions can be passed to memoized children and effect dependencies.
  const [actions] = useState(() => ({
    draw: () => controller.current?.draw(),
    pan: () => controller.current?.pan(),
    cancel: () => controller.current?.cancel(),
    clear: () => controller.current?.clear(),
    select: async (geometry: Polygon) => {
      if (!controller.current) throw new Error('The map selection tool is not ready.')
      await controller.current.select(geometry)
    },
  }))

  return { ...state, ready, ...actions }
}
