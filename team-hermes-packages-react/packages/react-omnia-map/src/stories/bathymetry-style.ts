type ArcGISStyleLayer = {
  id: string
  paint?: Record<string, unknown>
  layout?: Record<string, unknown>
  [key: string]: unknown
}
type ArcGISStyle = {
  layers: ArcGISStyleLayer[]
  sources?: Record<string, Record<string, unknown>>
  [key: string]: unknown
}

// Natural Earth contours overlap. Draw shallow to deep regardless of feature order in each tile.
const NATURAL_EARTH_DEPTHS = [0, -200, -1000, -2000, -3000, -4000, -5000, -6000, -7000, -8000, -9000, -10000]

const depthColors = [
  'interpolate',
  ['linear'],
  ['get', 'depth_m'],
  -4150,
  '#5c7180',
  -2000,
  '#7d918c',
  -500,
  '#a8b9b4',
  -50,
  '#d6e0dd',
]
export function createBathymetryStyle(globalUrl: string, offshoreUrl: string) {
  const paint = { 'fill-antialias': false, 'fill-color': depthColors }
  return {
    version: 8,
    sources: { global: { type: 'vector', url: globalUrl }, offshore: { type: 'vector', url: offshoreUrl } },
    layers: [
      ...NATURAL_EARTH_DEPTHS.map((depth) => ({
        id: 'bathymetry_global_' + Math.abs(depth),
        type: 'fill',
        source: 'global',
        'source-layer': 'bathymetry_global',
        filter: ['==', 'depth_m', depth],
        minzoom: 0,
        maxzoom: 7,
        paint: { ...paint, 'fill-opacity': 0.22 },
      })),
      {
        id: 'bathymetry_offshore',
        type: 'fill',
        source: 'offshore',
        'source-layer': 'bathymetry_offshore',
        minzoom: 7,
        paint: { ...paint, 'fill-opacity': 0.55 },
      },
    ],
  }
}
export function applyBathymetryPaletteToArcGISStyle(arcgisStyle: ArcGISStyle): ArcGISStyle {
  const expression = depthColors
  const depthStops: Array<[number, string]> = []
  for (let index = 3; index < expression.length; index += 2) {
    const depth = expression[index]
    const color = expression[index + 1]
    if (typeof depth === 'number' && typeof color === 'string' && /^#[0-9a-f]{6}$/i.test(color)) {
      depthStops.push([depth, color])
    }
  }
  if (depthStops.length < 2) throw new Error('EMODnet depth palette has no usable color stops')

  const shallowDepth = depthStops[depthStops.length - 1]![0]
  const deepDepth = depthStops[0]![0]
  const depthColorExpression: unknown[] = ['interpolate', ['linear'], ['get', '_symbol']]
  for (const [depth, color] of [...depthStops].reverse()) {
    const symbol = ((shallowDepth - depth) / (shallowDepth - deepDepth)) * 5
    depthColorExpression.push(symbol, color)
  }

  let matchedDepthLayers = 0
  const layers = arcgisStyle.layers.map((layer) => {
    if (layer.id === 'Marine area/bathymetry depth 1') {
      return { ...layer, paint: { ...layer.paint, 'fill-color': depthStops[depthStops.length - 1]![1] } }
    }
    if (/^Bathymetry\/depth [2-7](?:\s|$)/.test(layer.id)) {
      matchedDepthLayers += 1
      return { ...layer, paint: { ...layer.paint, 'fill-color': depthColorExpression } }
    }
    return layer
  })

  if (matchedDepthLayers !== 6)
    throw new Error(`Expected six ArcGIS bathymetry depth layers, found ${matchedDepthLayers}`)
  return { ...arcgisStyle, layers }
}

export function prepareWorldBasemapStyle(style: ArcGISStyle, styleUrl: string): ArcGISStyle {
  const resolveResource = (resource: unknown) => {
    if (typeof resource !== 'string') return resource
    return new URL(resource, styleUrl).href
      .replaceAll('%7Bfontstack%7D', '{fontstack}')
      .replaceAll('%7Brange%7D', '{range}')
  }
  const globalNameSources = new Set([
    'City large scale',
    'Marine area/label',
    'Marine park/label',
    'Water area/label',
    'Water line/label',
    'Water point',
  ])
  const roadSourceLayers = new Set(['Road', 'Road tunnel', 'Railroad', 'Trail or path'])

  return {
    ...style,
    sprite: resolveResource(style.sprite),
    glyphs: resolveResource(style.glyphs),
    sources: Object.fromEntries(
      Object.entries(style.sources ?? {}).map(([id, source]) => [id, { ...source, url: resolveResource(source.url) }])
    ),
    layers: style.layers.map((layer) => {
      let prepared = layer
      if (globalNameSources.has(String(layer['source-layer']))) {
        prepared = { ...prepared, layout: { ...prepared.layout, 'text-field': '{_name_global}' } }
      }
      const paint = { ...prepared.paint }
      if (layer.type === 'fill' && !isWaterFillLayer(layer)) {
        if (paint['fill-color'] !== undefined) paint['fill-color'] = warmGrayFillColor(paint['fill-color'])
      }
      if (layer.type === 'line' && roadSourceLayers.has(String(layer['source-layer']))) {
        if (paint['line-color'] !== undefined) paint['line-color'] = grayscaleColor(paint['line-color'])
        if (paint['line-casing-color'] !== undefined)
          paint['line-casing-color'] = grayscaleColor(paint['line-casing-color'])
      }
      if (Object.keys(paint).length > 0) prepared = { ...prepared, paint }
      return prepared
    }),
  }
}

function isWaterFillLayer(layer: ArcGISStyleLayer): boolean {
  if (layer.id === 'Special area of interest/Water') return true
  return /^(Water area|Water point|Water line|Marine area|Marine waterbody|Bathymetry)\b/i.test(
    String(layer['source-layer'] ?? '')
  )
}

function warmGrayFillColor(value: unknown): unknown {
  if (typeof value === 'string') {
    const match = /^#([0-9a-f]{6})$/i.exec(value)
    if (!match) return value
    const hex = match[1]!
    const red = Number.parseInt(hex.slice(0, 2), 16)
    const green = Number.parseInt(hex.slice(2, 4), 16)
    const blue = Number.parseInt(hex.slice(4, 6), 16)
    const luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    const gray = Math.round(210 + luminance * (36 / 255))
    const channel = (amount: number) => Math.min(255, amount).toString(16).padStart(2, '0')
    return `#${channel(gray + 2)}${channel(gray + 1)}${channel(gray)}`
  }
  if (Array.isArray(value)) return value.map(warmGrayFillColor)
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, child]) => [key, warmGrayFillColor(child)]))
  }
  return value
}

function grayscaleColor(value: unknown): unknown {
  if (typeof value === 'string') {
    const match = /^#([0-9a-f]{6})$/i.exec(value)
    if (!match) return value
    const color = match[1]!
    const red = Number.parseInt(color.slice(0, 2), 16)
    const green = Number.parseInt(color.slice(2, 4), 16)
    const blue = Number.parseInt(color.slice(4, 6), 16)
    const gray = Math.round(0.2126 * red + 0.7152 * green + 0.0722 * blue)
      .toString(16)
      .padStart(2, '0')
    return `#${gray}${gray}${gray}`
  }
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const stops = (value as Record<string, unknown>).stops
    if (Array.isArray(stops)) {
      return {
        ...(value as Record<string, unknown>),
        stops: stops.map((stop) =>
          Array.isArray(stop) && stop.length > 1 ? [stop[0], grayscaleColor(stop[1])] : stop
        ),
      }
    }
  }
  return value
}

export function splitWorldBasemapStyle(style: ArcGISStyle) {
  return {
    background: { ...style, layers: style.layers.filter((layer) => layer.type !== 'symbol') },
    labels: { ...style, layers: style.layers.filter((layer) => layer.type === 'symbol') },
  }
}

export async function loadWorldBasemapStyle(signal: AbortSignal) {
  const styleUrl =
    'https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer/resources/styles/root.json'

  const response = await fetch(styleUrl, { signal })
  if (!response.ok) throw new Error('World Basemap: HTTP ' + response.status)
  return applyBathymetryPaletteToArcGISStyle(prepareWorldBasemapStyle(await response.json(), styleUrl))
}
