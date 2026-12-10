export {
  OmniaMapsAuthContextProvider,
  type OmniaMapsAuthenticationStatus,
  useOmniaMapsAuth,
} from '@/contexts/omnia-maps-auth-context'
export { getLayersExtent } from '@/helpers/layers-extent'
export { useLayerHighlight } from '@/hooks/useLayerHighlight'
export { useNearestFirstPopup } from '@/hooks/useNearestFirstPopup'
export { useMapSelection, type MapSelectionControls, type MapSelectionOptions } from '@/hooks/useMapSelection'
export type { MapSelection, MapLayerSelection, SelectableMapLayer } from '@/helpers/selection-layers'
export { usePanLayersIntoView } from '@/hooks/usePanLayersIntoView'
export * from '@/components'
