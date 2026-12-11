import type MapView from '@arcgis/core/views/MapView'

import { adoptStyles } from '@/helpers/adopt-styles'

const PAN_CURSOR_ATTRIBUTE = 'data-omnia-pan-cursor'
const PAN_CURSOR_CSS = `.esri-view-surface[${PAN_CURSOR_ATTRIBUTE}]:not([data-navigating='true']):is(:not([data-cursor]), [data-cursor='default']) { cursor: grab; }`

/**
 * Shows an open hand over the map in pan mode. The rule only fills in for ArcGIS' default cursor, so its own
 * cursors still win, such as the closed hand while navigating and the sketch cursors while drawing.
 */
export function setPanCursor(view: Pick<MapView, 'container'>, enabled: boolean) {
  const surface = view.container?.querySelector<HTMLElement>('.esri-view-surface')
  if (!surface) return
  if (!enabled) {
    surface.removeAttribute(PAN_CURSOR_ATTRIBUTE)
    return
  }
  surface.setAttribute(PAN_CURSOR_ATTRIBUTE, '')
  adoptStyles(surface, PAN_CURSOR_CSS)
}

/** Overrides the map's cursor over the selection and its handles; an empty string gives the map its cursors back. */
export function setSelectionCursor(view: Pick<MapView, 'container'>, cursor: '' | 'pointer' | 'move' | 'grabbing') {
  const surface = view.container?.querySelector<HTMLElement>('.esri-view-surface')
  if (surface && surface.style.cursor !== cursor) surface.style.cursor = cursor
}
