import { expect, test } from 'vite-plus/test'

import {
  applyBathymetryPaletteToArcGISStyle,
  createBathymetryStyle,
  prepareWorldBasemapStyle,
  splitWorldBasemapStyle,
} from '@/stories/bathymetry-style'

test('draws nested contours shallow first and switches archives at zoom 7', () => {
  const { layers } = createBathymetryStyle('global.json', 'offshore.json')
  const visible = (zoom: number) =>
    layers.filter((layer) => zoom >= layer.minzoom && (!('maxzoom' in layer) || zoom < layer.maxzoom))
  const contours = visible(6.99)
  expect(contours.map((layer) => 'filter' in layer && layer.filter[2])).toEqual([
    0, -200, -1000, -2000, -3000, -4000, -5000, -6000, -7000, -8000, -9000, -10000,
  ])
  expect(contours.every((layer) => layer['source-layer'] === 'bathymetry_global')).toBe(true)
  expect(visible(7)).toMatchObject([{ 'source-layer': 'bathymetry_offshore' }])
  expect(layers.every((layer) => !layer.paint['fill-antialias'])).toBe(true)
})
test('gives 10–50 m and 1000–2000 m comparable contrast', () => {
  const ramp = createBathymetryStyle('global.json', 'offshore.json').layers.at(-1)!.paint['fill-color']
  function rgb(depth: number) {
    const index = ramp.indexOf(-depth)
    expect(index).toBeGreaterThan(2)
    const hex = String(ramp[index + 1])
    return [1, 3, 5].map((start) => Number.parseInt(hex.slice(start, start + 2), 16))
  }
  function contrast(a: number, b: number) {
    const deeper = rgb(b)
    return Math.hypot(...rgb(a).map((value, i) => value - deeper[i]))
  }
  expect(contrast(10, 50)).toBeGreaterThan(20)
  expect(Math.abs(contrast(10, 50) - contrast(1000, 2000))).toBeLessThan(2)
})

test('maps the local depth ramp onto World Basemap v2 sea classes only', () => {
  const lake = { id: 'Water area/Lake', paint: { 'fill-color': '#b8e6ff' } }
  const hubStyle = {
    layers: [
      { id: 'Marine area/bathymetry depth 1', paint: { 'fill-color': '#e7f9ff' } },
      ...Array.from({ length: 6 }, (_, index) => ({
        id: `Bathymetry/depth ${index + 2}`,
        paint: { 'fill-color': '#b8e6ff' },
      })),
      lake,
    ],
  }

  const styled = applyBathymetryPaletteToArcGISStyle(hubStyle)
  const depthRamp = styled.layers[1]?.paint?.['fill-color']

  expect(styled.layers[0]?.paint?.['fill-color']).not.toBe('#e7f9ff')
  expect(depthRamp).toHaveLength(15)
  expect(depthRamp).toContainEqual(['get', '_symbol'])
  expect(styled.layers[7]).toBe(lake)
})

test('resolves public World Basemap resources and uses global geographic names', () => {
  const styleUrl =
    'https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer/resources/styles/root.json'
  const style = {
    sprite: '../sprites/sprite',
    glyphs: '../fonts/{fontstack}/{range}.pbf',
    sources: { esri: { type: 'vector', url: '../../' } },
    layers: [
      {
        id: 'Admin0 point/large',
        type: 'symbol',
        'source-layer': 'Admin0 point',
        layout: { 'text-field': '{_name}' },
      },
      {
        id: 'City small scale/large',
        type: 'symbol',
        'source-layer': 'City small scale',
        layout: { 'text-field': '{_name}' },
      },
      {
        id: 'City large scale/large',
        type: 'symbol',
        'source-layer': 'City large scale',
        layout: { 'text-field': '{_name}' },
      },
      {
        id: 'Marine waterbody/label/large',
        type: 'symbol',
        'source-layer': 'Marine waterbody/label',
        layout: { 'text-field': '{_name}' },
      },
      {
        id: 'Water point/Sea or ocean',
        type: 'symbol',
        'source-layer': 'Water point',
        layout: { 'text-field': '{_name}' },
      },
      { id: 'Road/label/Local', type: 'symbol', 'source-layer': 'Road/label', layout: { 'text-field': '{_name}' } },
    ],
  }

  const prepared = prepareWorldBasemapStyle(style, styleUrl)

  expect(prepared.sprite).toBe(
    'https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer/resources/sprites/sprite'
  )
  expect(prepared.glyphs).toBe(
    'https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer/resources/fonts/{fontstack}/{range}.pbf'
  )
  expect(prepared.sources?.esri?.url).toBe(
    'https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer/'
  )
  expect(prepared.layers[0]?.layout?.['text-field']).toBe('{_name}')
  expect(prepared.layers[1]?.layout?.['text-field']).toBe('{_name}')
  expect(prepared.layers[2]?.layout?.['text-field']).toBe('{_name_global}')
  expect(prepared.layers[3]?.layout?.['text-field']).toBe('{_name}')
  expect(prepared.layers[4]?.layout?.['text-field']).toBe('{_name_global}')
  expect(prepared.layers[5]?.layout?.['text-field']).toBe('{_name}')
  expect(style.layers[0]?.layout?.['text-field']).toBe('{_name}')
})

test('grays land and road styling while preserving bathymetry fills', () => {
  const style = {
    layers: [
      { id: 'Land/Not ice', type: 'fill', 'source-layer': 'Land', paint: { 'fill-color': '#f7f6d5' } },
      { id: 'Land/Ice', type: 'fill', 'source-layer': 'Land', paint: { 'fill-color': '#FFFFFF' } },
      {
        id: 'Vegetation small scale/Low density',
        type: 'fill',
        'source-layer': 'Vegetation small scale',
        paint: { 'fill-color': '#A6C269' },
      },
      { id: 'Bathymetry/depth 3', type: 'fill', 'source-layer': 'Bathymetry', paint: { 'fill-color': '#BAE6F7' } },
      { id: 'Water area/Lake', type: 'fill', 'source-layer': 'Water area', paint: { 'fill-color': '#b8e6ff' } },
      {
        id: 'Road/Freeway Motorway/line',
        type: 'line',
        'source-layer': 'Road',
        paint: { 'line-color': '#E69973', 'line-casing-color': '#B36D54' },
      },
    ],
  }

  const prepared = prepareWorldBasemapStyle(
    style,
    'https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer/resources/styles/root.json'
  )

  expect(prepared.layers.filter((layer) => layer.type === 'fill').map((layer) => layer.paint?.['fill-color'])).toEqual(
    ['#f6f5f4', '#f8f7f6', '#eeedec', '#BAE6F7', '#b8e6ff']
  )
  expect(prepared.layers[5]?.paint).toEqual({ 'line-color': '#a7a7a7', 'line-casing-color': '#7a7a7a' })
})

test('replaces the yellow coastline without changing its width or zoom range', () => {
  const style = {
    layers: [
      {
        id: 'Coastline',
        type: 'line',
        maxzoom: 9,
        paint: {
          'line-color': {
            stops: [
              [7, '#d6d6bc'],
              [9, '#DCF3FC'],
            ],
          },
          'line-width': 1,
        },
      },
    ],
  }

  const prepared = prepareWorldBasemapStyle(
    style,
    'https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer/resources/styles/root.json'
  )

  expect(prepared.layers[0]).toMatchObject({ maxzoom: 9, paint: { 'line-color': '#cbd8d8', 'line-width': 1 } })
})

test('splits basemap geometry from labels so labels can be rendered above overlays', () => {
  const style = {
    layers: [
      { id: 'Land', type: 'fill' },
      { id: 'Coastline', type: 'line' },
      { id: 'Country names', type: 'symbol' },
    ],
  }

  const split = splitWorldBasemapStyle(style)

  expect(split.background.layers.map((layer) => layer.id)).toEqual(['Land', 'Coastline'])
  expect(split.labels.layers.map((layer) => layer.id)).toEqual(['Country names'])
  expect(style.layers).toHaveLength(3)
})
