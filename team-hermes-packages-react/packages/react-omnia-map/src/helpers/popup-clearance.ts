import { watch } from '@arcgis/core/core/reactiveUtils'
import type MapView from '@arcgis/core/views/MapView'
import type Popup from '@arcgis/core/widgets/Popup'

import { adoptStyles } from '@/helpers/adopt-styles'

/** A rectangle in view pixels, relative to the view's top-left corner. */
export interface Box {
  left: number
  top: number
  right: number
  bottom: number
}

export type PopupAlignment = 'top-center' | 'bottom-center' | 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right'

export interface PopupViewGeometry {
  width: number
  height: number
  padding: { top: number; right: number; bottom: number; left: number }
}

export interface PopupPlacement {
  /** The anchor, `popup.viewModel.screenLocation`. */
  x: number
  y: number
  width: number
  /** The tallest the popup may grow, as ArcGIS plans for it. */
  height: number
  view: PopupViewGeometry
  obstacles: Box[]
}

export interface PopupClearance {
  /** Measures the obstacles again; call after they may have moved or changed size. */
  update(): void
  remove(): void
}

/** `Popup._pointerOffsetInPx`: the distance between the anchor and the popup. */
const POINTER_OFFSET = 16
/** Space kept between the popup and an obstacle. */
const GAP = 8
/** ArcGIS' own top and bottom margins for docked popups, which the clearance never reduces. */
const DOCKED_MARGIN = { top: 15, bottom: 30 }
const ALIGNMENTS: PopupAlignment[] = [
  'top-center',
  'bottom-center',
  'top-left',
  'top-right',
  'bottom-left',
  'bottom-right',
]
const CLEARANCE_ATTRIBUTE = 'data-omnia-popup-clearance'
const CLEARANCE_PROPERTY = '--omnia-popup-clearance'
const DOCKED_CSS = (['top', 'bottom'] as const)
  .map(
    (edge) =>
      `[${CLEARANCE_ATTRIBUTE}='${edge}'] .esri-popup.esri-popup--is-docked { margin-${edge}: var(${CLEARANCE_PROPERTY}); }`
  )
  .join('\n')

/** Where ArcGIS places a floating popup with this alignment. */
export function popupBox(
  alignment: PopupAlignment,
  { x, y, width, height }: Pick<PopupPlacement, 'x' | 'y' | 'width' | 'height'>
): Box {
  const [vertical, horizontal] = alignment.split('-')
  const left =
    horizontal === 'center' ? x - width / 2 : horizontal === 'left' ? x - POINTER_OFFSET - width : x + POINTER_OFFSET
  const top = vertical === 'top' ? y - POINTER_OFFSET - height : y + POINTER_OFFSET
  return { left, top, right: left + width, bottom: top + height }
}

/** The alignment ArcGIS picks for `alignment: 'auto'`, mirroring `Popup._calculateAutoAlignment`. */
export function automaticAlignment({ x, y, width, height, view }: PopupPlacement): PopupAlignment {
  const halfWidth = (width + POINTER_OFFSET) / 2
  const reach = height + POINTER_OFFSET
  const { padding } = view
  const top = y - reach < padding.top
  if (x - halfWidth < padding.left) return top ? 'bottom-right' : 'top-right'
  if (x + halfWidth > view.width - padding.right) return top ? 'bottom-left' : 'top-left'
  if (top) return y + reach > view.height - padding.bottom ? 'top-center' : 'bottom-center'
  return 'top-center'
}

function overlap(a: Box, b: Box) {
  const width = Math.min(a.right, b.right) - Math.max(a.left, b.left)
  const height = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)
  return width > 0 && height > 0 ? width * height : 0
}

/**
 * Keeps ArcGIS' choice (`'auto'`) while it clears the obstacles. Otherwise returns the first alignment that is clear
 * and inside the view, or the one hiding the least of the popup.
 */
export function clearAlignment(placement: PopupPlacement): PopupAlignment | 'auto' {
  const { view } = placement
  const keepOut = placement.obstacles.map((box) => ({
    left: box.left - GAP,
    top: box.top - GAP,
    right: box.right + GAP,
    bottom: box.bottom + GAP,
  }))
  const covered = (box: Box) => keepOut.reduce((area, obstacle) => area + overlap(box, obstacle), 0)
  if (covered(popupBox(automaticAlignment(placement), placement)) === 0) return 'auto'
  const bounds = {
    left: view.padding.left,
    top: view.padding.top,
    right: view.width - view.padding.right,
    bottom: view.height - view.padding.bottom,
  }
  let best: PopupAlignment | 'auto' = 'auto'
  let lowest = Infinity
  for (const alignment of ALIGNMENTS) {
    const box = popupBox(alignment, placement)
    const cost = covered(box) + (box.right - box.left) * (box.bottom - box.top) - overlap(box, bounds)
    if (cost === 0) return alignment
    if (cost < lowest) {
      best = alignment
      lowest = cost
    }
  }
  return best
}

/** The margin that keeps a docked popup clear, from whichever of the top or bottom edges the obstacles are nearer. */
export function dockedClearance(
  obstacles: Box[],
  view: PopupViewGeometry
): { edge: 'top' | 'bottom'; margin: number } | undefined {
  if (obstacles.length === 0) return
  const fromTop = Math.max(...obstacles.map((box) => box.bottom)) - view.padding.top
  const fromBottom = view.height - view.padding.bottom - Math.min(...obstacles.map((box) => box.top))
  return fromTop <= fromBottom
    ? { edge: 'top', margin: Math.max(DOCKED_MARGIN.top, fromTop + GAP) }
    : { edge: 'bottom', margin: Math.max(DOCKED_MARGIN.bottom, fromBottom + GAP) }
}

/**
 * Keeps the view's popup clear of the obstacles, which are elements slotted into `<arcgis-map>`. Slotted elements
 * always paint above the popup, so a docked popup gets a margin past them and a floating popup with
 * `alignment: 'auto'` picks a clear alignment. Alignments set by the app are left alone.
 */
export function keepPopupClear(
  view: MapView,
  root: Element,
  obstacles: () => Iterable<Element | null | undefined>
): PopupClearance {
  let adopted: Popup | undefined
  let styled: HTMLElement | undefined
  let measured = ''

  const geometry = (): PopupViewGeometry => ({
    width: view.width,
    height: view.height,
    padding: {
      top: view.padding?.top ?? 0,
      right: view.padding?.right ?? 0,
      bottom: view.padding?.bottom ?? 0,
      left: view.padding?.left ?? 0,
    },
  })

  const obstacleBoxes = () => {
    const origin = view.container?.getBoundingClientRect()
    const boxes: Box[] = []
    if (!origin) return boxes
    for (const element of obstacles()) {
      const rect = element?.getBoundingClientRect()
      if (!rect?.width || !rect.height) continue
      boxes.push({
        left: rect.left - origin.left,
        top: rect.top - origin.top,
        right: rect.right - origin.left,
        bottom: rect.bottom - origin.top,
      })
    }
    return boxes
  }

  const align = () => {
    const container = adopted?.container
    const anchor = adopted?.viewModel?.screenLocation
    if (!container || !anchor) return 'auto'
    const { width, height } = container.getBoundingClientRect()
    const main = container.querySelector('.esri-popup__main-container')
    const style = main ? getComputedStyle(main) : undefined
    const tallest = Math.max(height, parseFloat(style?.maxHeight ?? '') || 0, parseFloat(style?.height ?? '') || 0)
    return clearAlignment({
      x: anchor.x,
      y: anchor.y,
      width,
      height: tallest,
      view: geometry(),
      obstacles: obstacleBoxes(),
    })
  }

  const release = () => {
    if (adopted && !adopted.destroyed && adopted.alignment === align) adopted.alignment = 'auto'
    adopted = undefined
  }

  // view.popup is a plain properties object until the first openPopup() creates the widget.
  const handle = watch(
    () => view.popup,
    (popup) => {
      if (popup === adopted) return
      release()
      if (typeof popup?.reposition !== 'function' || popup.alignment !== 'auto') return
      adopted = popup
      popup.alignment = align
    },
    { initial: true, sync: true }
  )

  const unstyle = () => {
    styled?.removeAttribute(CLEARANCE_ATTRIBUTE)
    styled?.style.removeProperty(CLEARANCE_PROPERTY)
    styled = undefined
  }

  const update = () => {
    const container = view.container
    if (styled !== container) unstyle()
    const boxes = obstacleBoxes()
    const clearance = container ? dockedClearance(boxes, geometry()) : undefined
    if (container && clearance) {
      adoptStyles(container, DOCKED_CSS)
      container.setAttribute(CLEARANCE_ATTRIBUTE, clearance.edge)
      container.style.setProperty(CLEARANCE_PROPERTY, `${clearance.margin}px`)
      styled = container
    } else {
      unstyle()
    }
    const key = JSON.stringify(boxes)
    if (key === measured) return
    measured = key
    if (adopted?.visible && !adopted.dockEnabled) adopted.reposition()
  }

  const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(() => update()) : undefined
  if (view.container) observer?.observe(view.container)
  observer?.observe(root)
  update()

  return {
    update,
    remove() {
      observer?.disconnect()
      handle.remove()
      release()
      unstyle()
    },
  }
}
