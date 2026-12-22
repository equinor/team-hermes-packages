import Basemap from '@arcgis/core/Basemap'
import esriConfig from '@arcgis/core/config'
import VectorTileLayer from '@arcgis/core/layers/VectorTileLayer'
import type { RequestInterceptor } from '@arcgis/core/request/types'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { PMTiles } from 'pmtiles'
import { useEffect, useMemo, useState } from 'react'

import { OmniaMap, useNearestFirstPopup } from '@/index'
import { createBathymetryStyle, loadWorldBasemapStyle, splitWorldBasemapStyle } from '@/stories/bathymetry-style'
import {
  createOffshoreWindReferenceLayers,
  useVectorTileLayerPopup,
  useOpenStreetMapWindPoints,
} from '@/stories/OffshoreWindExample'
import { DEFAULT_VISIBLE_REFERENCE_LAYERS, type ReferenceLayersArgs } from '@/stories/ReferenceLayersExample'
import { createPlacesLayer, createSodirReferenceLayers, NORWEGIAN_CITIES } from '@/stories/sample-data'
function registerArchive(name: string, signal: AbortSignal) {
  const archive = new PMTiles(`https://offshorebathymetry.blob.core.windows.net/tiles/${name}.pmtiles`)
  const base = `${window.location.origin}/bathymetry/${crypto.randomUUID()}`
  // ArcGIS requests TileJSON and XYZ tiles; only the archive's byte ranges go over the network.
  const interceptor: RequestInterceptor = {
    urls: `${base}/`,
    async before({ url, requestOptions }) {
      const path = new URL(url).pathname
      if (path.endsWith('/tiles.json')) return archive.getTileJson(base)
      const match = path.match(/\/(\d+)\/(\d+)\/(\d+)\.mvt$/)
      if (!match) throw new Error(`Unexpected bathymetry request: ${path}`)
      const tile = await archive.getZxy(
        Number(match[1]),
        Number(match[2]),
        Number(match[3]),
        requestOptions.signal ?? signal
      )
      return tile?.data ?? new ArrayBuffer(0)
    },
  }
  const interceptors = esriConfig.request.interceptors
  interceptors.push(interceptor)
  signal.addEventListener(
    'abort',
    () => {
      const index = interceptors.indexOf(interceptor)
      if (index >= 0) interceptors.splice(index, 1)
    },
    { once: true }
  )
  return `${base}/tiles.json`
}

export function BathymetryExample({
  includeReferenceLayers = false,
  includeOffshoreWind = false,
  visibleReferenceLayers = DEFAULT_VISIBLE_REFERENCE_LAYERS,
  ...args
}: ReferenceLayersArgs & {
  includeReferenceLayers?: boolean
  includeOffshoreWind?: boolean
}) {
  const [overlayLayers, setOverlayLayers] = useState<VectorTileLayer[]>([])
  const [basemap, setBasemap] = useState<Basemap>()
  const [error, setError] = useState<string>()
  const [mapElement, setMapElement] = useState<ArcgisMap | null>(null)
  const sodirLayers = useMemo(
    () => (includeReferenceLayers ? createSodirReferenceLayers() : []),
    [includeReferenceLayers]
  )
  const offshoreWindLayers = useMemo(
    () => (includeOffshoreWind ? createOffshoreWindReferenceLayers() : []),
    [includeOffshoreWind]
  )
  const referenceLayers = useMemo(() => [...sodirLayers, ...offshoreWindLayers], [sodirLayers, offshoreWindLayers])
  const cities = useMemo(
    () => (includeReferenceLayers ? createPlacesLayer(NORWEGIAN_CITIES, { title: 'Cities' }) : undefined),
    [includeReferenceLayers]
  )

  useEffect(() => {
    for (const layer of referenceLayers) {
      layer.visible = visibleReferenceLayers.includes(layer.title ?? '')
    }
  }, [referenceLayers, visibleReferenceLayers])

  useNearestFirstPopup(mapElement, includeReferenceLayers && !includeOffshoreWind)
  useVectorTileLayerPopup(mapElement, includeOffshoreWind ? referenceLayers : [])
  useOpenStreetMapWindPoints(mapElement, offshoreWindLayers)

  useEffect(() => {
    const controller = new AbortController()
    let tileLayer: VectorTileLayer | undefined
    let bathymetryBaseLayer: VectorTileLayer | undefined
    let labelsLayer: VectorTileLayer | undefined
    async function load() {
      try {
        const baseStyle = await loadWorldBasemapStyle(controller.signal)
        if (controller.signal.aborted) return
        const style = createBathymetryStyle(
          registerArchive('global', controller.signal),
          registerArchive('offshore-bathymetry', controller.signal)
        )

        const { background, labels } = splitWorldBasemapStyle(baseStyle)
        bathymetryBaseLayer = new VectorTileLayer({
          style: background,
          title: 'World Basemap v2',
          visible: true,
        })
        tileLayer = new VectorTileLayer({
          style,
          title: 'Natural Earth + EMODnet bathymetry',
          visible: true,
        })
        labelsLayer = new VectorTileLayer({
          style: labels,
          title: 'World Basemap v2 labels',
          visible: true,
        })
        await Promise.all([bathymetryBaseLayer.load(), tileLayer.load(), labelsLayer.load()])
        if (!controller.signal.aborted) {
          setBasemap(new Basemap({ baseLayers: [bathymetryBaseLayer] }))
          setOverlayLayers([tileLayer, labelsLayer])
        }
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : String(cause))
      }
    }
    void load()
    return () => {
      controller.abort()
      tileLayer?.destroy()
      bathymetryBaseLayer?.destroy()
      labelsLayer?.destroy()
    }
  }, [])
  const layers = useMemo(() => {
    const [bathymetryLayer, labelsLayer] = overlayLayers
    return [
      ...(bathymetryLayer ? [bathymetryLayer] : []),
      ...referenceLayers,
      ...(cities ? [cities] : []),
      ...(labelsLayer ? [labelsLayer] : []),
    ]
  }, [overlayLayers, referenceLayers, cities])

  useEffect(() => {
    if (!mapElement) return
    let canceled = false
    void mapElement.viewOnReady().then(
      () => {
        if (!canceled && !mapElement.view.spatialReference.isWebMercator) {
          setError('Bathymetry requires a Web Mercator map view')
        }
      },
      (cause: unknown) => {
        if (!canceled) setError(String(cause))
      }
    )
    return () => {
      canceled = true
    }
  }, [mapElement])

  return (
    <>
      {error && <p role="alert">Bathymetry unavailable: {error}</p>}
      {!basemap && !error && <p role="status">Loading bathymetry layers...</p>}
      {basemap && (
        <OmniaMap
          {...args}
          basemap={basemap}
          layers={layers}
          initialFitToLayers={false}
          ref={setMapElement}
          onarcgisViewLayerviewCreateError={(event) => {
            args?.onarcgisViewLayerviewCreateError?.(event)
            setError(String(event.detail.error))
          }}
        />
      )}
    </>
  )
}
