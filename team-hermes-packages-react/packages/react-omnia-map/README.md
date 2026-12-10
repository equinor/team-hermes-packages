# @team-hermes/react-omnia-map

A React wrapper around the ArcGIS `<arcgis-map>` web component for Team Hermes projects. It accepts every `<arcgis-map>` prop and child, and adds reactive `layers`, click helpers and fit-to-layers behavior.

Documentation and live examples are in the Storybook of this repository (see the `Map` section).

## Installation

```sh
npm install @team-hermes/react-omnia-map @arcgis/core @arcgis/map-components
```

Peer dependencies: `react` and `react-dom` (^19), `@arcgis/core` and `@arcgis/map-components` (^5.1).

- **React 19 is required.** `OmniaMap` passes props and event handlers (such as `onarcgisViewClick`) straight to the `<arcgis-map>` custom element, which only React 19 supports. React 18 and older are not supported.
- **The ArcGIS packages are peers** so your app and this package share a single copy. Two copies would break `instanceof` checks on layers, register the custom element twice, and double the bundle size.

### Types

The package's type declarations already reference `@arcgis/map-components/types/react`, so the props of `OmniaMap` are typed without any setup. If you also use `<arcgis-map>` or other ArcGIS components directly in your own JSX (for example widgets slotted into the map), reference the ArcGIS React types once in your app, for example in `src/arcgis.d.ts`:

```ts
/// <reference types="@arcgis/map-components/types/react" />
```

## Usage

```tsx
import Point from '@arcgis/core/geometry/Point'
import Graphic from '@arcgis/core/Graphic'
import GraphicsLayer from '@arcgis/core/layers/GraphicsLayer'
import { OmniaMap } from '@team-hermes/react-omnia-map'
import { useMemo } from 'react'

export function Example() {
  const layers = useMemo(
    () => [
      new GraphicsLayer({
        graphics: [
          new Graphic({
            geometry: new Point({ longitude: 10.75, latitude: 59.91 }),
            symbol: { type: 'simple-marker', color: '#007079', size: 12 },
          }),
        ],
      }),
    ],
    []
  )

  return <OmniaMap basemap="topo-vector" layers={layers} style={{ height: 480 }} />
}
```

- `layers` are ArcGIS `Layer` instances you own. They are reconciled by identity, so memoize the array.
- `initialFitToLayers` (default `true`) zooms to the layers once, when the view is ready. Pass a subset of `layers` to fit to those only, e.g. to leave wide reference layers out.
- `hideWebMapLayers` hides the web map's own operational layers, leaving only `layers`.
- `onMapClick` and `onLayerClick` report clicks on the map and on your layers.
- Style the map with `className` / `style`. There is no CSS or UI-kit dependency.
- Custom widgets are not registered for you. Import the ones you slot into the map, for example `import '@arcgis/map-components/components/arcgis-zoom'`. The optional `OmniaMapToolbar` registers its own controls.

### Optional area selection and toolbar

`useMapSelection` adds freehand selection without changing existing `OmniaMap` usage. Pass only the layers that may be selected; reference layers and the basemap are excluded. The optional toolbar sits at the top right: layers and basemap buttons, the selection tools (pan, draw, clear) and zoom as segmented groups. It uses icons from the Equinor Design System (`@equinor/eds-icons`), bundled into this package. Its ArcGIS layer list and basemap gallery are loaded only when the toolbar is rendered. Pan shows an open-hand cursor, closed while dragging. Omit `selection` to use only layers, basemaps and zoom. Layers opens the ArcGIS layer list and Basemap the ArcGIS basemap gallery in a panel below the toolbar, one at a time; Escape or a press outside closes it. The gallery lists the default portal's basemaps (`esriConfig.portalUrl`) and loads on first open; set `hideBasemapGallery` to leave it out. Zoom buttons respect the view's zoom limits. The toolbar keeps the map popup clear of itself, since slotted elements paint above the popup: a docked popup starts below the toolbar, and a floating popup with the default `alignment: 'auto'` picks an uncovered placement. A screenshot button is not included yet.

```tsx
import type FeatureLayer from '@arcgis/core/layers/FeatureLayer'
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import { OmniaMap, OmniaMapToolbar, useMapSelection, type MapSelection } from '@team-hermes/react-omnia-map'
import { useMemo, useState } from 'react'

export function SelectableWellsMap({
  wells,
  onSelectionChange,
}: {
  wells: FeatureLayer
  onSelectionChange: (selection: MapSelection) => void
}) {
  const [parent, setParent] = useState<ArcgisMap | null>(null)
  const layers = useMemo(() => [wells], [wells])
  const selection = useMapSelection(parent, { layers, onSelectionChange })

  return (
    <OmniaMap ref={setParent} basemap="gray-vector" layers={layers} style={{ height: 480 }}>
      <OmniaMapToolbar parent={parent} selection={selection} />
    </OmniaMap>
  )
}
```

Drag to draw; the previous area and its mask are hidden while drawing, and releasing replaces the previous area and returns to pan. Escape or Cancel, shown with the status below the toolbar while drawing, restores the previous area. There is no separate edit mode: while panning, the area shows handles. Drag a corner to reshape it, drag an edge midpoint to add a corner, drag inside the area to move it, and double-click a corner to remove it. Dragging outside the area pans the map; a second finger puts a touch drag back and pinches the map instead. Pressing a handle opens no popup, while clicks inside the area still do. Each change is applied on release; Escape during a drag puts the area back. An outline that crosses itself is never selected as several areas: a drawing or change that crosses, such as a figure eight, is shown unapplied with an error and Undo, while the selection keeps the last valid area. Drag its corners apart to fix it, or press Undo or Escape to restore the last valid area. Clear removes the area. Invalid areas and query/projection failures retain the previous valid selection and expose an error.

The hook exposes `ready`, `status` (`loading`, `ready`, `selecting`, `error`), `error`, `mode` (`pan` or `draw`), `unapplied`, `selection`, and `draw`, `pan`, `cancel`, `clear`, `select(polygon)` actions. Wait for `ready` before calling actions; `loading` also covers tool activation. `unapplied` is true while a crossing outline is shown but not applied; `cancel` then restores the last valid area. `select` uses the same validation, projection and highlighting as a drawn area, but accepts multi-part polygons. Errors are exposed through `status`/`error`; a resolved call is not a success indicator. Treat results as read-only.

| Result                               | Meaning                                               |
| ------------------------------------ | ----------------------------------------------------- |
| `selection.geometry === null`        | No area filter.                                       |
| Polygon with `selection.count === 0` | Active area with no matches; not a cleared filter.    |
| `type: 'feature'` layer result       | Layer reference and `objectIds`, not copied features. |
| `type: 'graphics'` layer result      | Layer reference and matching `graphics`.              |

`onSelectionChange` reports committed changes, including clear, not intermediate pointer movement or loading/error states. Geometry is an ArcGIS `Polygon` in the view's spatial reference. Freehand loops drawn the same way, such as drawing past the start, are merged into one area, and small loops turning back are dropped. The area is then generalized once, ignoring hand jitter up to 2.5% of the drawing's diagonal (at least one screen pixel), so a typical drawing keeps about 10–20 editable corners. Finally it is validated, and the same final boundary is used for the outline, outside mask, queries and callback. Points on the boundary and touching/intersecting lines or polygons count.

#### Data and scale

- Use a **client-side point `FeatureLayer`** with `source`, `objectIdField`, fields and spatial reference for large point datasets. Service-backed and non-point FeatureLayers are rejected. `GraphicsLayer` supports smaller point, line and polygon datasets.
- Queries use the complete supplied local FeatureLayer, not the rendered LayerView cache. Results are complete only relative to the data the app actually loaded. There is no selection cap, sampling or coordinate-based deduplication.
- Keep unique, stable object IDs and a separate mapping to your domain keys. Multiple wellbores at identical coordinates remain separate objects. ArcGIS object IDs are **not necessarily Elasticsearch IDs**.
- Supply one agreed position per wellbore. Report missing/invalid coordinates in your app; do not replace them with `(0,0)`, or discard a genuinely valid `(0,0)`.
- Reuse layer instances. Update loaded FeatureLayers through `applyEdits`, not direct mutation of `source`. Selection recalculates on edits, visibility, definition expressions, GraphicsLayer collection/geometry changes, and replacement of selectable layers.
- Candidates may follow other app filters but should not be reduced by the map's own area filter: otherwise expanding the next area cannot recover excluded candidates.
- Matching spatial references, WGS84/Web Mercator conversion and ArcGIS projection operators are supported. Projection failures are explicit, not silently skipped candidates.

Storybook includes a lightweight demo, mixed geometry demo and a separate scale story with **163,958 synthetic points**. The synthetic wellbores cluster around made-up fields offshore Norway, with scattered exploration wells and sidetracks at coincident positions. Open the scale story explicitly; it is not loaded by the regular docs page.

Controls are keyboard focusable, but freehand drawing and handle editing target **desktop mouse/touchpad**. A host app needing a completely keyboard-accessible workflow must provide an equivalent alternative such as list/table selection. Full touch editing, server-side selection and an Elasticsearch filter/query contract are outside this API.

### Hooks and helpers

- `useLayerHighlight(mapElement, layers)` highlights the graphics of `GraphicsLayer`s.
- `usePanLayersIntoView(mapElement, layers, { delayMs })` pans the view so the layers' graphics become visible.
- `useNearestFirstPopup(mapElement, enabled = true)` opens the click popup with the hit features ordered by planar distance to the click, closest first, instead of by layer order. Polygons are measured to their outlines so large surrounding areas do not outrank nearby points. It supports matching spatial references and WGS84/Web Mercator conversion; unmeasurable features sort last, preserving their original order. Disabling or unmounting restores the previous popup setting.
- `getLayersExtent(layers, padding = 0.2)` returns the extent of the layers, padded by 20% by default, or `null`.

Get `mapElement` through the `ref` of `OmniaMap`.

## Authentication

`OmniaMap` is auth-unaware and always renders. For private web maps, wrap your app in `OmniaMapsAuthContextProvider` and gate rendering with `useOmniaMapsAuth()` in your own wrapper:

```tsx
<OmniaMapsAuthContextProvider appId="<your app id>">
  <App />
</OmniaMapsAuthContextProvider>
```

Sign-in redirects the page by default. Pass `popup` to use a popup window instead (needed inside iframes). This requires an `oauth-callback.html` page served at the root of your own app's origin, registered as a redirect URI on your OAuth2 application. Don't register a URL on a host shared with other projects.

## Write an app-level wrapper

The intended consumption model is a small wrapper in your app that gates on authentication, builds layers from your domain data, and memoizes them:

```tsx
export function WellsMap({ wells }: { wells: Well[] }) {
  const { authenticationStatus, handleSignIn } = useOmniaMapsAuth()
  const layers = useMemo(() => [new GraphicsLayer({ graphics: wells.map(toGraphic) })], [wells])

  if (authenticationStatus === 'checking' || authenticationStatus === 'signing-in') return <Spinner />
  if (authenticationStatus === 'signed-out') return <button onClick={handleSignIn}>Sign in</button>

  return <OmniaMap itemId="<your web map id>" layers={layers} style={{ height: '100%' }} />
}
```
