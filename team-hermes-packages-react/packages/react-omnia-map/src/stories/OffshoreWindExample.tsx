import { watch } from '@arcgis/core/core/reactiveUtils'
import Point from '@arcgis/core/geometry/Point'
import Graphic from '@arcgis/core/Graphic'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import type Layer from '@arcgis/core/layers/Layer'
import VectorTileLayer from '@arcgis/core/layers/VectorTileLayer'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { useEffect, useMemo, useState } from 'react'

import { OmniaMap } from '@/components'
import { sortByDistanceTo } from '@/hooks/useNearestFirstPopup'
import type { ReferenceLayersArgs } from '@/stories/ReferenceLayersExample'
const OSM_MAP_API = 'https://api.openstreetmap.org/api/0.6/map'
const WEB_MERCATOR_RADIUS = 6378137

const OPENINFRA_POWER_TILES = 'https://openinframap.org/map/power/{z}/{x}/{y}.pbf'
const OPENINFRA_ATTRIBUTION = '© OpenStreetMap contributors (ODbL) | Open Infrastructure Map'
export const OPENSTREETMAP_WIND_LAYER_TITLE = 'OpenStreetMap / Wind turbines worldwide'

const OFFSHORE_WIND_LAYER_TITLES = [
  OPENSTREETMAP_WIND_LAYER_TITLE,
  'OpenInfraMap / Wind-farm areas worldwide',
  'OpenInfraMap / Subsea power cables',
] as const

export const OFFSHORE_WIND_REFERENCE_LAYER_TITLES = [...OFFSHORE_WIND_LAYER_TITLES]

function createOpenInfraLayer(title: string, layers: Array<Record<string, unknown>>) {
  return new VectorTileLayer({
    title,
    visible: false,
    style: {
      version: 8,
      sources: {
        power: {
          type: 'vector',
          tiles: [OPENINFRA_POWER_TILES],
          maxzoom: 17,
          attribution: OPENINFRA_ATTRIBUTION,
        },
      },
      layers,
    },
  })
}

/** Global offshore wind and subsea infrastructure from OpenStreetMap vector tiles. */
export function createOffshoreWindReferenceLayers() {
  const turbines = new GraphicsLayer({
    title: OFFSHORE_WIND_LAYER_TITLES[0],
    visible: false,
  })
  const areas = createOpenInfraLayer(OFFSHORE_WIND_LAYER_TITLES[1], [
    {
      id: 'offshore-wind-farm-area',
      type: 'fill',
      source: 'power',
      'source-layer': 'power_plant',
      filter: ['==', ['get', 'source'], 'wind'],
      paint: { 'fill-color': '#00a89d', 'fill-opacity': 0.16 },
    },
    {
      id: 'offshore-wind-farm-outline',
      type: 'line',
      source: 'power',
      'source-layer': 'power_plant',
      filter: ['==', ['get', 'source'], 'wind'],
      paint: { 'line-color': '#00766f', 'line-width': 1.5 },
    },
  ])
  const cables = createOpenInfraLayer(OFFSHORE_WIND_LAYER_TITLES[2], [
    {
      id: 'subsea-power-cables',
      type: 'line',
      source: 'power',
      'source-layer': 'power_line',
      filter: ['==', ['get', 'location'], 'underwater'],
      paint: {
        'line-color': '#385f72',
        'line-width': 1,
        'line-opacity': 0.75,
      },
    },
  ])
  return [areas, cables, turbines]
}

export function OffshoreWindExample({ visibleReferenceLayers = [], ...mapProps }: ReferenceLayersArgs) {
  const [mapElement, setMapElement] = useState<ArcgisMap | null>(null)
  const layers = useMemo(() => createOffshoreWindReferenceLayers(), [])

  useEffect(() => {
    for (const layer of layers) {
      layer.visible = visibleReferenceLayers.includes(layer.title ?? '')
    }
  }, [layers, visibleReferenceLayers])
  useVectorTileLayerPopup(mapElement, layers)
  useOpenStreetMapWindPoints(mapElement, layers)

  return (
    <OmniaMap
      basemap="gray-vector"
      center="2,55"
      zoom={11}
      {...mapProps}
      ref={setMapElement}
      layers={layers}
      initialFitToLayers={false}
    />
  )
}

export function useVectorTileLayerPopup(mapElement: ArcgisMap | null, layers: readonly Layer[]) {
  useEffect(() => {
    if (!mapElement || layers.length === 0) return
    const view = mapElement.view
    const previousPopupEnabled = view.popupEnabled
    view.popupEnabled = false
    let latestClick = 0
    let pending: AbortController | undefined
    const clickHandle = view.on('click', (event) => {
      pending?.abort()
      const controller = new AbortController()
      pending = controller
      const click = ++latestClick
      void (async () => {
        const response = await view.hitTest({ x: event.x, y: event.y }, { include: layers })
        if (controller.signal.aborted || click !== latestClick) return
        const hits = response.results.filter((result) => result.type === 'graphic')
        const windHit = hits.find(
          (hit) =>
            hit.type === 'graphic' &&
            OFFSHORE_WIND_REFERENCE_LAYER_TITLES.includes(
              hit.layer?.title as (typeof OFFSHORE_WIND_REFERENCE_LAYER_TITLES)[number]
            )
        )
        if (windHit?.type === 'graphic') {
          const layer = windHit.layer
          if (!layer) return
          const isTurbine = layer.title === OPENSTREETMAP_WIND_LAYER_TITLE
          const isCable = layer.title === 'OpenInfraMap / Subsea power cables'
          const fieldNames = isTurbine
            ? ['ref', 'output', 'operator', 'osm_id']
            : isCable
              ? ['name', 'operator', 'voltage', 'osm_id']
              : ['name', 'output', 'operator', 'osm_id']
          const attributes = { ...windHit.graphic.attributes }
          const numberFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 })
          for (const [fieldName, unit] of [
            ['output', 'MW'],
            ['voltage', 'kV'],
          ] as const) {
            const value = Number(attributes[fieldName])
            if (attributes[fieldName] != null && Number.isFinite(value)) {
              attributes[fieldName] = `${numberFormat.format(value)} ${unit}`
            }
          }
          const labels: Record<string, string> = {
            ref: 'Turbine reference',
            output: 'Capacity',
            voltage: 'Voltage',
            name: 'Name',
            operator: 'Operator',
            osm_id: 'OSM ID',
          }
          const fieldInfos = fieldNames
            .filter((name) => attributes[name] != null)
            .map((name) => ({ fieldName: name, label: labels[name] ?? name }))
          const popupGraphic = windHit.graphic.clone()
          popupGraphic.attributes = attributes
          popupGraphic.popupTemplate = {
            title: isTurbine ? 'Wind turbine {ref}' : isCable ? 'Subsea cable {name}' : 'Wind farm {name}',
            content: [{ type: 'fields', fieldInfos }],
          }
          await view.openPopup({
            features: [popupGraphic],
            location: windHit.mapPoint ?? undefined,
          })
          return
        }
        const popupFeatures = []
        try {
          const featureIterator = view.fetchPopupFeatures(
            { x: event.x, y: event.y },
            { pointerType: 'mouse', signal: controller.signal }
          )
          for await (const feature of featureIterator) popupFeatures.push(feature)
        } catch (error) {
          if (!controller.signal.aborted) throw error
          return
        }
        if (controller.signal.aborted || click !== latestClick) return
        if (popupFeatures.length === 0) {
          view.closePopup()
          return
        }
        await view.openPopup({
          features: sortByDistanceTo(event.mapPoint, popupFeatures),
          location: event.mapPoint,
        })
      })().catch((error: unknown) => {
        if (!controller.signal.aborted) console.error('Cannot identify map feature.', error)
      })
    })
    return () => {
      latestClick++
      pending?.abort()
      clickHandle.remove()
      view.popupEnabled = previousPopupEnabled
    }
  }, [mapElement, layers])
}

export function useOpenStreetMapWindPoints(mapElement: ArcgisMap | null, layers: readonly Layer[]) {
  const turbineLayer = layers.find((layer) => layer.title === OPENSTREETMAP_WIND_LAYER_TITLE)

  useEffect(() => {
    if (!mapElement || !(turbineLayer instanceof GraphicsLayer)) return
    const graphicsLayer = turbineLayer
    const view = mapElement.view
    const cache = new Map<string, Graphic[]>()
    let timer: number | undefined
    let controller: AbortController | undefined
    let lastQueryKey = ''

    async function loadWindPoints() {
      if (!graphicsLayer.visible || view.zoom < 11) {
        controller?.abort()
        graphicsLayer.graphics.removeAll()
        lastQueryKey = ''
        return
      }
      const extent = view.extent
      const toLongitude = (x: number) => (x / WEB_MERCATOR_RADIUS) * (180 / Math.PI)
      const toLatitude = (y: number) =>
        (2 * Math.atan(Math.exp(y / WEB_MERCATOR_RADIUS)) - Math.PI / 2) * (180 / Math.PI)
      const bounds = [
        Math.floor(toLongitude(extent.xmin) * 10) / 10,
        Math.floor(toLatitude(extent.ymin) * 10) / 10,
        Math.ceil(toLongitude(extent.xmax) * 10) / 10,
        Math.ceil(toLatitude(extent.ymax) * 10) / 10,
      ]
      const area = (bounds[2]! - bounds[0]!) * (bounds[3]! - bounds[1]!)
      if (area <= 0 || area > 0.2) {
        controller?.abort()
        graphicsLayer.graphics.removeAll()
        lastQueryKey = ''
        return
      }
      const queryKey = bounds.map((value) => value.toFixed(1)).join(',')
      controller?.abort()
      if (queryKey === lastQueryKey) return
      const cached = cache.get(queryKey)
      if (cached) {
        graphicsLayer.graphics.removeAll()
        graphicsLayer.addMany(cached)
        lastQueryKey = queryKey
        return
      }
      const requestController = new AbortController()
      controller = requestController
      try {
        const response = await fetch(`${OSM_MAP_API}?bbox=${bounds.join(',')}`, {
          signal: requestController.signal,
        })
        if (!response.ok) throw new Error(`OpenStreetMap API returned HTTP ${response.status}`)
        const xml = new DOMParser().parseFromString(await response.text(), 'application/xml')
        if (requestController.signal.aborted) return
        const graphics = [...xml.querySelectorAll('node')]
          .filter((node) => {
            const tags = new Map(
              [...node.querySelectorAll('tag')].map((tag) => [tag.getAttribute('k'), tag.getAttribute('v')])
            )
            return tags.get('power') === 'generator' && tags.get('generator:source') === 'wind'
          })
          .map((node) => {
            const tags = Object.fromEntries(
              [...node.querySelectorAll('tag')].map((tag) => [
                tag.getAttribute('k') ?? '',
                tag.getAttribute('v') ?? '',
              ])
            )
            const osmId = node.getAttribute('id') ?? ''
            return new Graphic({
              geometry: new Point({
                longitude: Number(node.getAttribute('lon')),
                latitude: Number(node.getAttribute('lat')),
              }),
              attributes: {
                osm_id: osmId,
                ref: tags.ref ?? tags.name ?? `OSM ${osmId}`,
                name: tags.name,
                operator: tags.operator,
                output: tags['generator:output:electricity'] ?? tags['generator:output'],
              },
              symbol: {
                type: 'simple-marker',
                style: 'triangle',
                color: '#146c70',
                size: 16,
                outline: { color: '#ffffff', width: 1 },
              },
            })
          })
        if (requestController.signal.aborted) return
        graphicsLayer.graphics.removeAll()
        graphicsLayer.addMany(graphics)
        cache.set(queryKey, graphics)
        if (cache.size > 24) cache.delete(cache.keys().next().value!)
        lastQueryKey = queryKey
      } catch (error) {
        if (!requestController.signal.aborted) {
          console.warn('Cannot load OpenStreetMap wind turbines for the current extent.', error)
        }
      }
    }

    const scheduleLoad = () => {
      if (timer !== undefined) window.clearTimeout(timer)
      timer = window.setTimeout(() => void loadWindPoints(), 400)
    }
    const handle = watch(() => [view.extent, graphicsLayer.visible], scheduleLoad, { initial: true })
    return () => {
      if (timer !== undefined) window.clearTimeout(timer)
      controller?.abort()
      handle.remove()
      graphicsLayer.graphics.removeAll()
    }
  }, [mapElement, turbineLayer])
}
