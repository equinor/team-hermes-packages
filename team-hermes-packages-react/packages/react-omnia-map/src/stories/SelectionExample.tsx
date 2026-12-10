import Polygon from '@arcgis/core/geometry/Polygon'
import Polyline from '@arcgis/core/geometry/Polyline'
import Graphic from '@arcgis/core/Graphic'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { useMemo, useState } from 'react'

import { OmniaMap } from '@/components/OmniaMap/OmniaMap'
import { OmniaMapToolbar } from '@/components/OmniaMapToolbar/OmniaMapToolbar'
import { useMapSelection } from '@/hooks/useMapSelection'
import { useNearestFirstPopup } from '@/hooks/useNearestFirstPopup'
import { createSelectionPoints } from '@/stories/selection-data'

function polygon(ring: number[][]) {
  return new Polygon({ spatialReference: { wkid: 4326 }, rings: [ring] })
}

function box(west: number, east: number, south: number, north: number) {
  return polygon([
    [west, south],
    [west, north],
    [east, north],
    [east, south],
    [west, south],
  ])
}

/** A stepped outline, like a licence on the block grid. */
function licence([x, y]: number[]) {
  return polygon([
    [x - 0.4, y - 0.2],
    [x - 0.4, y + 0.25],
    [x + 0.5, y + 0.25],
    [x + 0.5, y],
    [x + 0.3, y],
    [x + 0.3, y - 0.2],
    [x - 0.4, y - 0.2],
  ])
}

const ALL = box(0, 9, 55.5, 68)
const NORTH_SEA = box(0, 6, 55.5, 62.5)
const EMPTY = box(11, 12, 57, 67)
const LICENCES = [
  [3.6, 60.65],
  [2.15, 61.2],
  [1.95, 58.45],
  [3.2, 56.5],
  [7.1, 64.95],
  [8, 66],
]

export function SelectionExample({ count = 400, graphics = false, hideWebMapLayers = false }) {
  const [parent, setParent] = useState<ArcgisMap | null>(null)
  const [elapsed, setElapsed] = useState<number | null>(null)
  const [dataError, setDataError] = useState<string | null>(null)
  const points = useMemo(() => createSelectionPoints(count), [count])
  const shapes = useMemo(
    () =>
      new GraphicsLayer({
        title: 'Selectable local shapes',
        graphics: [
          new Graphic({
            attributes: { name: 'Pipeline' },
            geometry: new Polyline({
              spatialReference: { wkid: 4326 },
              paths: [
                [
                  [2.15, 61.2],
                  [3.6, 60.65],
                  [4.85, 60.55],
                ],
              ],
            }),
            symbol: { type: 'simple-line', color: '#b04d00', width: 3 },
          }),
          new Graphic({
            attributes: { name: 'Prospect' },
            geometry: box(6.8, 7.6, 65.3, 65.7),
            symbol: { type: 'simple-fill', color: [0, 112, 121, 0.2], outline: { color: '#007079', width: 1 } },
          }),
        ],
      }),
    []
  )
  const reference = useMemo(
    () =>
      new GraphicsLayer({
        title: 'Synthetic licences (not selectable)',
        graphics: LICENCES.map(
          (center) =>
            new Graphic({
              geometry: licence(center),
              symbol: { type: 'simple-fill', color: [110, 110, 110, 0.08], outline: { color: '#8c8c8c', width: 1 } },
            })
        ),
      }),
    []
  )
  const selectable = useMemo(() => (graphics ? [points, shapes] : [points]), [points, shapes, graphics])
  const layers = useMemo(() => [reference, ...selectable], [reference, selectable])
  const fitLayers = useMemo(() => [points], [points])
  const selection = useMapSelection(parent, { layers: selectable })
  useNearestFirstPopup(parent)

  async function applyArea(geometry: Polygon) {
    const start = performance.now()
    await selection.select(geometry)
    setElapsed(performance.now() - start)
  }

  async function movePoint() {
    try {
      const feature = new Graphic({
        attributes: { OBJECTID: 1 },
        geometry: { type: 'point', longitude: 8, latitude: 64 },
      })
      const result = await points.applyEdits({ updateFeatures: [feature] })
      const error = result.updateFeatureResults[0]?.error
      if (error) throw error
      setDataError(null)
    } catch (error) {
      console.error('Cannot update synthetic point.', error)
      setDataError(String(error))
    }
  }

  const ids = selection.selection.layers
    .flatMap((item) =>
      item.type === 'feature'
        ? item.objectIds.slice(0, 8).map(String)
        : item.graphics.map((graphic) => String(graphic.attributes.name))
    )
    .slice(0, 8)

  return (
    <div style={{ fontFamily: 'system-ui, sans-serif', height: '100vh', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: 10, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <strong>{count.toLocaleString('en-US')} synthetic wellbores</strong>
        <button disabled={!selection.ready} onClick={() => void applyArea(ALL)}>
          Select all points
        </button>
        <button disabled={!selection.ready} onClick={() => void applyArea(NORTH_SEA)}>
          Select North Sea
        </button>
        <button disabled={!selection.ready} onClick={() => void applyArea(EMPTY)}>
          Select empty area
        </button>
        <button disabled={!selection.ready} onClick={() => void movePoint()}>
          Move first point east
        </button>
        {elapsed !== null && <span>Last selection: {elapsed.toFixed(1)} ms (query and highlight setup)</span>}
      </div>
      <OmniaMap
        ref={setParent}
        basemap="gray-vector"
        layers={layers}
        // The points enclose the shapes. Fitting waits for the first layer with geometry, so list only the points.
        initialFitToLayers={fitLayers}
        hideWebMapLayers={hideWebMapLayers}
        style={{ flex: 1, minHeight: 360 }}
      >
        <OmniaMapToolbar parent={parent} selection={selection} />
      </OmniaMap>
      <div aria-live="polite" style={{ padding: 10, color: '#242424', background: 'white' }}>
        <output>
          {selection.status === 'selecting'
            ? 'Updating selection...'
            : selection.selection.geometry
              ? `${selection.selection.count} selected`
              : 'No area filter'}
        </output>
        {ids.length > 0 && <span> — first object IDs: {ids.join(', ')} (not Elasticsearch IDs)</span>}
        {dataError && <p role="alert">{dataError}</p>}
      </div>
    </div>
  )
}
