import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import type { Meta, StoryObj } from '@storybook/react-vite'
import { useMemo, useState } from 'react'

import { OmniaMap, OmniaMapToolbar } from '@/components'
import { BathymetryExample } from '@/stories/BathymetryExample'
import { PUBLIC_WEB_MAP_ID, PUBLIC_BASE_MAPS, snippet } from '@/stories/helpers.ts'
import {
  OffshoreWindExample,
  OFFSHORE_WIND_REFERENCE_LAYER_TITLES,
  OPENSTREETMAP_WIND_LAYER_TITLE,
} from '@/stories/OffshoreWindExample'
import {
  DEFAULT_VISIBLE_REFERENCE_LAYERS,
  ReferenceLayersExample,
  type ReferenceLayersArgs,
} from '@/stories/ReferenceLayersExample'
import referenceLayersExampleSource from '@/stories/ReferenceLayersExample.tsx?raw'
import { createPlacesLayer, NORWEGIAN_CITIES, SODIR_REFERENCE_LAYER_TITLES, US_CITIES } from '@/stories/sample-data'
import sampleDataSource from '@/stories/sample-data.ts?raw'

// Fill the story canvas (fullscreen layout, so no scrollbar). Docs sizes its iframe to the content, so a `vh` height
// there feeds back on itself and the map never settles; use a fixed height like the other map stories instead.
const STORY_MAP_HEIGHT = '95vh'
const DOCS_MAP_HEIGHT = 480

const meta: Meta<typeof OmniaMap> = {
  title: 'Map/OmniaMap',
  component: OmniaMap,
  parameters: { layout: 'fullscreen' },
  decorators: [
    (Story, { viewMode, args }) => (
      <Story
        args={{ ...args, style: { height: viewMode === 'docs' ? DOCS_MAP_HEIGHT : STORY_MAP_HEIGHT, ...args.style } }}
      />
    ),
  ],
  args: {
    basemap: 'gray-vector',
    center: '10,62',
    zoom: 4,
  },
  argTypes: {
    basemap: {
      description: 'A well-known basemap id, or a `Basemap` instance. Ignored when `itemId` is set.',
      control: 'select',
      options: PUBLIC_BASE_MAPS,
    },
    layers: {
      description: 'Consumer-owned ArcGIS `Layer` instances, reconciled by identity. Memoize the array.',
      control: false,
    },
    initialFitToLayers: {
      description:
        'Zoom to the extent of `layers` once, when the view is ready. Overrides `center`/`zoom`/`extent`. Pass a subset of `layers` to fit to those only.',
      control: 'boolean',
      table: { defaultValue: { summary: 'true' }, type: { summary: 'boolean | readonly Layer[]' } },
    },
    hideWebMapLayers: {
      description:
        "Hide the web map's own operational layers, leaving only `layers`. Applied when each layer view is created.",
      control: 'boolean',
      table: { defaultValue: { summary: 'false' } },
    },
    onMapClick: {
      description: 'Called with the map point of every click on the view.',
      control: false,
    },
    onLayerClick: {
      description: 'Called on every click with the topmost layer from `layers` under the pointer, or null.',
      control: false,
    },
    ref: {
      description: 'Ref to the underlying `<arcgis-map>` element.',
      control: false,
    },
  },
} satisfies Meta<typeof OmniaMap>

export default meta
type Story = StoryObj<typeof meta>

export const Basic: Story = {
  render: (args) => <BasicExample {...args} />,
  parameters: snippet(`const layers = useMemo(() => [new GraphicsLayer({ title: 'Cities', graphics })], [graphics])

<OmniaMap basemap="topo-vector" center="10,62" zoom={4} layers={layers} style={{ height: 480 }} />`),
}

function BasicExample(args: Story['args']) {
  const layers = useMemo(() => [createPlacesLayer(NORWEGIAN_CITIES, { title: 'Cities' })], [])
  return <OmniaMap {...args} layers={layers} />
}

function LayerClickExample(args: Story['args']) {
  const layers = useMemo(() => [createPlacesLayer(NORWEGIAN_CITIES, { title: 'Cities' })], [])
  const [clicked, setClicked] = useState<string | null>(null)

  return (
    <>
      <OmniaMap
        {...args}
        layers={layers}
        onLayerClick={(layer, hit) => setClicked(layer ? `${layer.title}: ${hit?.graphic.attributes.name}` : null)}
      />
      <p>Clicked: {clicked ?? 'nothing (click a city)'}</p>
    </>
  )
}

export const LayerClick: Story = {
  render: (args) => <LayerClickExample {...args} />,
  parameters: snippet(`<OmniaMap
  basemap="topo-vector"
  layers={layers}
  onLayerClick={(layer, hit) => console.log(layer?.title, hit?.graphic.attributes)}
/>`),
}

function InitialFitExample(args: Story['args']) {
  const [initialFit, setInitialFit] = useState(args?.initialFitToLayers ?? true)
  const layers = useMemo(() => [createPlacesLayer(NORWEGIAN_CITIES, { title: 'Cities' })], [])
  // The fit happens only on mount, so we remount when the control changes, using the key prop.
  return (
    <>
      <div className="flex gap-2">
        <button onClick={() => setInitialFit(!initialFit)}>Toggle Initial Fit</button>
        <span>|</span>
        <span>Initial Fit: {initialFit ? 'On' : 'Off'}</span>
      </div>
      <OmniaMap key={String(initialFit)} {...args} initialFitToLayers={initialFit} layers={layers} />
    </>
  )
}

export const InitialFitToLayers: Story = {
  args: { center: '0,0', zoom: 2, initialFitToLayers: true },
  render: (args) => <InitialFitExample {...args} />,
  parameters: snippet(`const [initialFit, setInitialFit] = useState(args?.initialFitToLayers ?? true)
const layers = useMemo(() => [createPlacesLayer(NORWEGIAN_CITIES, { title: 'Cities' })], [])
// The fit happens once, so remount when the control changes.
return (
  <>
    <div className="flex gap-2">
      <button onClick={() => setInitialFit(!initialFit)}>Toggle Initial Fit</button>
      <span>| Initial Fit: {initialFit ? 'On' : 'Off'}</span>
    </div>
    <OmniaMap key={String(initialFit)} {...args} initialFitToLayers={initialFit} layers={layers} />
  </>
)`),
}

function HideWebMapLayersExample(args: Story['args']) {
  const layers = useMemo(() => [createPlacesLayer(US_CITIES, { title: 'Cities' })], [])
  // Hiding is applied when each layer view is created, so remount when the control changes.
  return <OmniaMap key={String(args?.hideWebMapLayers)} {...args} layers={layers} />
}

export const HideWebMapLayers: Story = {
  args: {
    basemap: undefined,
    itemId: PUBLIC_WEB_MAP_ID,
    hideWebMapLayers: true,
  },
  render: (args) => <HideWebMapLayersExample {...args} />,
  parameters: snippet(
    `<OmniaMap itemId="<your web map id>" hideWebMapLayers layers={layers} style={{ height: 480 }} />`
  ),
}

function OnMapControlsExample(args: Story['args']) {
  const [parent, setParent] = useState<ArcgisMap | null>(null)
  const cities = useMemo(() => createPlacesLayer(NORWEGIAN_CITIES.slice(0, 3), { title: 'Cities' }), [])
  const hubs = useMemo(
    () => createPlacesLayer(NORWEGIAN_CITIES.slice(3), { title: 'Northern hubs', color: '#d9534f' }),
    []
  )
  const layers = useMemo(() => [cities, hubs], [cities, hubs])

  return (
    <OmniaMap {...args} ref={setParent} itemId={PUBLIC_WEB_MAP_ID} layers={layers} hideWebMapLayers>
      <OmniaMapToolbar parent={parent} />
    </OmniaMap>
  )
}

export const OnMapControls: Story = {
  render: (args) => <OnMapControlsExample {...args} />,
  parameters: snippet(`import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { OmniaMap, OmniaMapToolbar } from '@team-hermes/react-omnia-map'

const [parent, setParent] = useState<ArcgisMap | null>(null)

<OmniaMap ref={setParent} itemId="<your web map id>" layers={layers} hideWebMapLayers>
  <OmniaMapToolbar parent={parent} />
</OmniaMap>`),
}

const REFERENCE_LAYERS_SOURCE = `// File: sample-data.ts
${sampleDataSource}
// File: ReferenceLayersExample.tsx (save beside sample-data.ts)
${referenceLayersExampleSource
  .replace("from '@/index'", "from '@team-hermes/react-omnia-map'")
  .replace("from '@/stories/sample-data'", "from './sample-data'")}`

export const ReferenceLayers: StoryObj<ReferenceLayersArgs> = {
  parameters: {
    controls: { exclude: ['ref', 'layers', 'initialFitToLayers'] },
    docs: { source: { code: REFERENCE_LAYERS_SOURCE, language: 'tsx' } },
  },
  args: {
    basemap: 'gray-vector',
    visibleReferenceLayers: DEFAULT_VISIBLE_REFERENCE_LAYERS,
  },
  argTypes: {
    visibleReferenceLayers: {
      description: 'Story-only: toggles `visible` on the Sodir reference layers.',
      control: 'check',
      options: SODIR_REFERENCE_LAYER_TITLES,
    },
  },
  render: (args) => <ReferenceLayersExample {...args} />,
}

export const Bathymetry: Story = {
  args: { center: '4,60', zoom: 3 },
  parameters: {
    docs: {
      description: {
        story:
          'Natural Earth (zoom 0–6) and EMODnet bathymetry (zoom 7–12) streamed directly from public PMTiles archives using HTTP range requests. No local tile server required.',
      },
    },
  },
  render: (args) => <BathymetryExample {...args} />,
}

export const BathymetryWithReferenceLayers: StoryObj<ReferenceLayersArgs> = {
  args: {
    basemap: 'gray-vector',
    center: '4,60',
    zoom: 3,
    visibleReferenceLayers: [
      'Borders and areas / Quadrants',
      'Borders and areas / Quadrants (SBM)',
      'Borders and areas / Blocks',
      'Hydrocarbon / Discovery, active - by HC type',
      'Facilities and pipelines / Pipelines',
      'Facilities and pipelines / Facilities, in place',
      'Wellbores / Wellbores, all',
      'Wellbores / CO2-storage wellbores',
      'Borders and areas / Sub areas',
    ],
  },
  argTypes: {
    visibleReferenceLayers: {
      description: 'Toggles SODIR petroleum layers shown over bathymetry.',
      control: 'check',
      options: SODIR_REFERENCE_LAYER_TITLES,
    },
  },
  render: (args) => <BathymetryExample {...args} includeReferenceLayers />,
}

export const BathymetryWithOffshoreWind: StoryObj<ReferenceLayersArgs> = {
  args: {
    basemap: 'gray-vector',
    center: '2,55',
    zoom: 11,
    visibleReferenceLayers: [
      'Facilities and pipelines / Pipelines',
      'Facilities and pipelines / Facilities, in place',
      ...OFFSHORE_WIND_REFERENCE_LAYER_TITLES,
    ],
  },
  argTypes: {
    visibleReferenceLayers: {
      description: 'Toggle SODIR petroleum and worldwide OSM wind layers over bathymetry.',
      control: 'check',
      options: [...SODIR_REFERENCE_LAYER_TITLES, ...OFFSHORE_WIND_REFERENCE_LAYER_TITLES],
    },
  },
  parameters: {
    docs: {
      description: {
        story:
          'Combines Natural Earth and EMODnet bathymetry with SODIR reference layers and worldwide OSM wind turbines, wind-farm areas, and subsea cables. Turbine icons are loaded for the current map extent from zoom 11. Underwater cables are not consistently linked to individual wind farms in OSM.',
      },
    },
  },
  render: (args) => <BathymetryExample {...args} includeReferenceLayers includeOffshoreWind />,
}

export const OffshoreWind: StoryObj<ReferenceLayersArgs> = {
  args: {
    basemap: 'gray-vector',
    center: '2,55',
    zoom: 11,
    visibleReferenceLayers: [
      OPENSTREETMAP_WIND_LAYER_TITLE,
      'OpenInfraMap / Wind-farm areas worldwide',
      'OpenInfraMap / Subsea power cables',
    ],
  },
  argTypes: {
    visibleReferenceLayers: {
      description: 'Toggle worldwide mapped wind turbines, wind-farm areas, and subsea cables.',
      control: 'check',
      options: OFFSHORE_WIND_REFERENCE_LAYER_TITLES,
    },
  },
  parameters: {
    docs: {
      description: {
        story:
          'OpenStreetMap provides wind-turbine icons for the current map extent from zoom 11. OpenInfraMap vector tiles provide worldwide wind-farm areas and underwater power cables. Pan and zoom to explore other regions. OSM does not consistently link underwater cables to individual wind farms. Data © OpenStreetMap contributors (ODbL); map tiles © Open Infrastructure Map.',
      },
    },
  },
  render: (args) => <OffshoreWindExample {...args} />,
}
