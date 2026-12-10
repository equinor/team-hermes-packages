import Point from '@arcgis/core/geometry/Point'
import Graphic from '@arcgis/core/Graphic'
import FeatureLayer from '@arcgis/core/layers/FeatureLayer'

/** Synthetic field areas offshore Norway: centre (longitude, latitude), radius in degrees and number of templates. */
const FIELDS = [
  { center: [3.6, 60.65], radius: 0.12, templates: 8 },
  { center: [2.15, 61.2], radius: 0.15, templates: 9 },
  { center: [2.75, 60.5], radius: 0.1, templates: 6 },
  { center: [1.95, 58.45], radius: 0.1, templates: 5 },
  { center: [2.45, 58.9], radius: 0.08, templates: 3 },
  { center: [3.2, 56.5], radius: 0.12, templates: 7 },
  { center: [2.6, 57.1], radius: 0.08, templates: 3 },
  { center: [7.1, 64.95], radius: 0.15, templates: 7 },
  { center: [6.6, 64.3], radius: 0.08, templates: 3 },
  { center: [8, 66], radius: 0.08, templates: 3 },
  { center: [6.6, 67.05], radius: 0.06, templates: 2 },
]

/** Rough coastline: the easternmost offshore longitude at each latitude, between 55.5°N and 64°N. */
const COAST = [
  [55.5, 7.9],
  [57.7, 7.9],
  [58.1, 6.3],
  [58.7, 5.3],
  [59.3, 4.8],
  [60.8, 4.5],
  [61.7, 4.6],
  [62.2, 4.8],
  [62.9, 6.3],
  [63.6, 7.8],
  [64, 8.4],
]

/** Whether a position lies at sea within the story's bounds (0–9°E, 55.5–68°N). */
function offshore([x, y]: number[]) {
  if (x < 0.2 || x > 8.6 || y < 55.7 || y > 67.8) return false
  const next = COAST.findIndex(([latitude]) => latitude >= y)
  if (next <= 0) return true
  const [[southLatitude, southLongitude], [northLatitude, northLongitude]] = [COAST[next - 1], COAST[next]]
  const fraction = (y - southLatitude) / (northLatitude - southLatitude)
  return x < southLongitude + fraction * (northLongitude - southLongitude)
}

/** Seeded pseudo-random numbers in [0, 1) (mulberry32), so every render shows the same wellbores. */
function seededRandom(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let value = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    value = (value + Math.imul(value ^ (value >>> 7), 61 | value)) ^ value
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296
  }
}

/**
 * Longitude/latitude pairs resembling wellbores offshore Norway: clusters around field templates, exploration wells
 * scattered around the fields, and sidetracks sharing their well's position. Synthetic, not real wellbore locations.
 */
export function createWellborePositions(count: number) {
  const random = seededRandom(20_240_601)
  const offset = (x: number, y: number, distance: number) => {
    const angle = 2 * Math.PI * random()
    // Degrees of longitude shrink towards the pole; scale them to keep clusters round.
    return [x + (distance * Math.cos(angle)) / Math.cos((y * Math.PI) / 180), y + distance * Math.sin(angle)]
  }
  const disc = (x: number, y: number, radius: number) => offset(x, y, radius * Math.sqrt(random()))
  // Normally distributed around a field and cut off at 2.5 standard deviations, so dense data thins out gradually.
  const scatter = (x: number, y: number, spread: number) => {
    for (;;) {
      const distance = spread * Math.sqrt(-2 * Math.log(1 - random()))
      const position = offset(x, y, distance)
      if (distance <= 2.5 * spread && offshore(position)) return position
    }
  }
  const templates = FIELDS.flatMap(({ center: [x, y], radius, templates: amount }) =>
    Array.from({ length: amount }, (_, index) => (index === 0 ? [x, y] : disc(x, y, radius)))
  )
  const positions: number[][] = []
  while (positions.length < count) {
    let position
    if (positions.length > 0 && random() < 0.2) {
      const { center, radius } = FIELDS[Math.floor(random() * FIELDS.length)]
      position = scatter(center[0], center[1], 0.35 + radius * 2)
    } else {
      const [x, y] = positions.length === 0 ? templates[0] : templates[Math.floor(random() * templates.length)]
      position = disc(x, y, 0.03)
    }
    const sidetracks = random()
    const wellbores = sidetracks < 0.65 ? 1 : sidetracks < 0.9 ? 2 : 3
    for (let index = 0; index < wellbores && positions.length < count; index++) positions.push(position)
  }
  return positions
}

/** Deterministic synthetic data, including distinct wellbores at identical positions. */
export function createSelectionPoints(count = 400) {
  return new FeatureLayer({
    title: 'Synthetic wellbores',
    objectIdField: 'OBJECTID',
    geometryType: 'point',
    spatialReference: { wkid: 4326 },
    fields: [
      { name: 'OBJECTID', type: 'oid' },
      { name: 'wellboreKey', type: 'string' },
    ],
    source: createWellborePositions(count).map(
      ([longitude, latitude], index) =>
        new Graphic({
          geometry: new Point({ longitude, latitude }),
          attributes: { OBJECTID: index + 1, wellboreKey: `synthetic-${index + 1}` },
        })
    ),
    renderer: {
      type: 'simple',
      symbol: { type: 'simple-marker', size: 6, color: '#007079', outline: { color: 'white', width: 0.5 } },
    },
    popupTemplate: { title: '{wellboreKey}', content: 'Synthetic data, not a real wellbore.' },
  })
}
