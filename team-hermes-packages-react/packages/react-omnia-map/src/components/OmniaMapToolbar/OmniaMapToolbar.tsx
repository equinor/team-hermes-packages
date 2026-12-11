import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map'
import {
  add,
  chevron_down,
  chevron_up,
  gesture,
  layers,
  map as mapIcon,
  minimize,
  pan_tool,
  replay,
} from '@equinor/eds-icons'
import { useRef, type CSSProperties } from 'react'

import { EdsIcon, SegmentedGroup, TEAL, ToolButton } from '@/components/OmniaMapToolbar/toolbar-controls'
import {
  useElementWidth,
  useMapZoom,
  usePanels,
  usePopupClearance,
  useRegisteredComponent,
} from '@/components/OmniaMapToolbar/toolbar-hooks'
import type { MapSelectionControls } from '@/hooks/useMapSelection'

export interface OmniaMapToolbarProps {
  parent: ArcgisMap | null
  selection?: MapSelectionControls
  /** Hides the Basemap button, for example when the portal offers no basemap gallery. */
  hideBasemapGallery?: boolean
  slot?: 'top-right' | 'top-left' | 'bottom-right' | 'bottom-left'
  style?: CSSProperties
}

const PANEL_STYLE: CSSProperties = {
  marginTop: 6,
  width: 300,
  maxWidth: '100%',
  maxHeight: 'min(60vh, 360px)',
  overflow: 'auto',
  background: 'white',
  borderRadius: 6,
  boxShadow: '0 2px 8px #0003',
}

const LIVE_REGION_STYLE: CSSProperties = {
  position: 'absolute',
  width: 1,
  height: 1,
  padding: 0,
  margin: -1,
  overflow: 'hidden',
  clip: 'rect(0, 0, 0, 0)',
  whiteSpace: 'nowrap',
  border: 0,
}

/** The status line for the selection tool: an error, what it is doing, or how much is selected. */
function selectionStatus(selection: MapSelectionControls | undefined) {
  if (!selection) return ''
  if (selection.error !== null) return selection.error
  if (selection.status === 'loading') return 'Preparing selection...'
  if (selection.status === 'selecting') return 'Selecting...'
  if (selection.mode === 'draw') return 'Drag to draw an area. Escape cancels.'
  if (selection.selection.geometry) return `${selection.selection.count.toLocaleString('en-US')} selected`
  return ''
}

const registerLayerList = () => import('@arcgis/map-components/components/arcgis-layer-list')
const registerBasemapGallery = () => import('@arcgis/map-components/components/arcgis-basemap-gallery')

/** Optional, self-styled controls; OmniaMap's default layout is unchanged. */
export function OmniaMapToolbar({
  parent,
  selection,
  hideBasemapGallery = false,
  slot = 'top-right',
  style,
}: OmniaMapToolbarProps) {
  const zoom = useMapZoom(parent)
  const root = useRef<HTMLDivElement>(null)
  const controlsRow = useRef<HTMLDivElement>(null)
  const statusBubble = useRef<HTMLDivElement>(null)
  const panels = usePanels(root)
  const layerListRegistered = useRegisteredComponent(registerLayerList)
  const basemapGalleryRegistered = useRegisteredComponent(registerBasemapGallery, !hideBasemapGallery)
  usePopupClearance(zoom.view, root, controlsRow, statusBubble)
  const mapWidth = useElementWidth(parent)
  const canCancel = selection !== undefined && (selection.mode === 'draw' || selection.unapplied)
  const disabled = !parent || (selection ? !selection.ready || selection.status === 'loading' : false)
  const status = selectionStatus(selection)
  const showEditHint =
    selection?.mode === 'pan' &&
    selection.selection.geometry !== null &&
    !selection.error &&
    selection.status !== 'loading'
  return (
    <div
      ref={root}
      slot={slot}
      onKeyDown={panels.onKeyDown}
      style={{
        maxWidth: mapWidth ? Math.max(0, mapWidth - 32) : '100%',
        font: '14px system-ui, sans-serif',
        ...style,
      }}
    >
      <div role="status" style={LIVE_REGION_STYLE}>
        {selection?.error ? '' : status}
      </div>
      <div role="alert" style={LIVE_REGION_STYLE}>
        {selection?.error ? status : ''}
      </div>
      <div
        ref={controlsRow}
        role="group"
        aria-label="Map controls"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          gap: 14,
          padding: '8px 10px',
          background: 'white',
          borderRadius: 8,
          boxShadow: '0 1px 4px #0003',
        }}
      >
        <div style={{ display: 'flex', gap: 6 }}>
          <ToolButton
            ref={panels.buttons.layers}
            label="Layers"
            variant="chip"
            expanded={panels.open === 'layers'}
            controls={panels.panelId('layers')}
            disabled={!parent}
            onClick={() => panels.toggle('layers')}
          >
            <EdsIcon data={layers} />
            <EdsIcon data={panels.open === 'layers' ? chevron_up : chevron_down} size={20} />
          </ToolButton>
          {!hideBasemapGallery && (
            <ToolButton
              ref={panels.buttons.basemaps}
              label="Basemap"
              variant="chip"
              expanded={panels.open === 'basemaps'}
              controls={panels.panelId('basemaps')}
              disabled={!parent}
              onClick={() => panels.toggle('basemaps')}
            >
              <EdsIcon data={mapIcon} />
              <EdsIcon data={panels.open === 'basemaps' ? chevron_up : chevron_down} size={20} />
            </ToolButton>
          )}
        </div>
        {selection && (
          <SegmentedGroup label="Selection tools">
            <ToolButton label="Pan" active={selection.mode === 'pan'} disabled={disabled} onClick={selection.pan}>
              <EdsIcon data={pan_tool} />
            </ToolButton>
            <ToolButton
              label="Draw selection"
              active={selection.mode === 'draw'}
              disabled={disabled}
              onClick={selection.draw}
            >
              <EdsIcon data={gesture} />
            </ToolButton>
            <ToolButton
              label="Clear selection"
              disabled={
                disabled ||
                (!selection.selection.geometry &&
                  !selection.unapplied &&
                  selection.mode === 'pan' &&
                  selection.status !== 'selecting')
              }
              onClick={selection.clear}
            >
              <EdsIcon data={replay} />
            </ToolButton>
          </SegmentedGroup>
        )}
        <SegmentedGroup label="Zoom">
          <ToolButton label="Zoom in" disabled={!zoom.canZoomIn} onClick={zoom.zoomIn}>
            <EdsIcon data={add} />
          </ToolButton>
          <ToolButton label="Zoom out" disabled={!zoom.canZoomOut} onClick={zoom.zoomOut}>
            <EdsIcon data={minimize} />
          </ToolButton>
        </SegmentedGroup>
      </div>
      <div
        id={panels.panelId('layers')}
        role="region"
        aria-label="Layers"
        hidden={panels.open !== 'layers'}
        style={PANEL_STYLE}
      >
        {layerListRegistered && <arcgis-layer-list referenceElement={parent ?? undefined} />}
      </div>
      {!hideBasemapGallery && (
        <div
          id={panels.panelId('basemaps')}
          role="region"
          aria-label="Basemaps"
          hidden={panels.open !== 'basemaps'}
          style={PANEL_STYLE}
        >
          {panels.basemapsOpened && basemapGalleryRegistered && (
            <arcgis-basemap-gallery referenceElement={parent ?? undefined} />
          )}
        </div>
      )}
      {(status || canCancel) && (
        // Inline-size containment keeps long messages from widening the toolbar; they wrap at its width instead.
        <div style={{ contain: 'inline-size', marginTop: 6 }}>
          <div
            ref={statusBubble}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 12,
              width: 'fit-content',
              maxWidth: '100%',
              padding: canCancel ? '4px 8px 4px 12px' : '8px 12px',
              borderRadius: 6,
              background: 'white',
              border: `1px solid ${selection?.error ? '#b30000' : TEAL}`,
              color: '#242424',
              boxSizing: 'border-box',
            }}
          >
            <div style={{ flex: '1 1 auto', minWidth: 0, lineHeight: 1.35 }}>
              <div>{status}</div>
              {showEditHint && (
                <div style={{ marginTop: 2, fontSize: 12, color: '#6f6f6f' }}>
                  Drag inside the area to move it, or drag a point to reshape it. Double-click a point to remove it.
                </div>
              )}
            </div>
            {canCancel && (
              <ToolButton
                label={selection.mode === 'draw' ? 'Cancel selection operation' : 'Undo outline change'}
                variant="ghost"
                onClick={selection.cancel}
                style={{ flexShrink: 0 }}
              >
                {selection.mode === 'draw' ? 'Cancel' : 'Undo'}
              </ToolButton>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
