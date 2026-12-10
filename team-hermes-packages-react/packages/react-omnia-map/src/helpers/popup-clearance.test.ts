import Accessor from '@arcgis/core/core/Accessor'
import type MapView from '@arcgis/core/views/MapView'
import { describe, expect, it, vi } from 'vite-plus/test'

import { clearAlignment, dockedClearance, keepPopupClear, type Box } from '@/helpers/popup-clearance'

const view = { width: 1000, height: 800, padding: { top: 0, right: 0, bottom: 0, left: 0 } }
/** A toolbar in the top-right corner, like `slot="top-right"`. */
const toolbar: Box = { left: 480, top: 16, right: 984, bottom: 76 }

describe('clearAlignment', () => {
  it("keeps ArcGIS' automatic alignment when it is clear of the obstacles", () => {
    expect(clearAlignment({ x: 300, y: 500, width: 340, height: 300, view, obstacles: [toolbar] })).toBe('auto')
  })

  it('moves the popup below the anchor when the toolbar covers the space above it', () => {
    // ArcGIS would pick top-center, spanning y 64-364 and reaching into the toolbar's keep-out area (y 8-84).
    expect(clearAlignment({ x: 600, y: 380, width: 340, height: 300, view, obstacles: [toolbar] })).toBe(
      'bottom-center'
    )
  })

  it('prefers a clear placement inside the view near the edges', () => {
    // At the right edge ArcGIS picks top-left, which reaches up under the toolbar; bottom-center would leave the view.
    expect(clearAlignment({ x: 900, y: 380, width: 340, height: 300, view, obstacles: [toolbar] })).toBe('bottom-left')
  })

  it('hides as little as possible when no placement is clear', () => {
    // Just below the toolbar every placement meets it or leaves the view; bottom-left covers the least.
    expect(clearAlignment({ x: 600, y: 60, width: 340, height: 300, view, obstacles: [toolbar] })).toBe('bottom-left')
  })
})

describe('dockedClearance', () => {
  it('clears obstacles from the nearer edge and keeps ArcGIS margins as a minimum', () => {
    expect(dockedClearance([], view)).toBeUndefined()
    expect(dockedClearance([toolbar], { ...view, padding: { ...view.padding, top: 20 } })).toEqual({
      edge: 'top',
      margin: 64,
    })
    expect(dockedClearance([{ left: 0, top: 700, right: 300, bottom: 790 }], view)).toEqual({
      edge: 'bottom',
      margin: 108,
    })
    expect(dockedClearance([{ left: 0, top: 0, right: 300, bottom: 4 }], view)).toEqual({ edge: 'top', margin: 15 })
  })
})

function rect({ left, top, right, bottom }: Box) {
  return () => ({ x: left, y: top, left, top, right, bottom, width: right - left, height: bottom - top }) as DOMRect
}

function setup() {
  const FakeView = Accessor.createSubclass({
    properties: { popup: {}, container: {}, width: {}, height: {}, padding: {} },
  })
  const container = document.createElement('div')
  container.getBoundingClientRect = rect({ left: 0, top: 0, right: view.width, bottom: view.height })
  const fake = new FakeView() as unknown as {
    popup: unknown
    container: HTMLElement
    width: number
    height: number
    padding: object
  }
  Object.assign(fake, { popup: {}, container, width: view.width, height: view.height, padding: {} })
  const obstacle = document.createElement('div')
  obstacle.getBoundingClientRect = rect(toolbar)
  const popupContainer = document.createElement('div')
  popupContainer.getBoundingClientRect = rect({ left: 0, top: 0, right: 340, bottom: 300 })
  const popup = {
    alignment: 'auto' as unknown,
    container: popupContainer,
    destroyed: false,
    dockEnabled: false,
    visible: true,
    reposition: vi.fn(),
    viewModel: { screenLocation: { x: 600, y: 380 } },
  }
  const clearance = keepPopupClear(fake as unknown as MapView, document.createElement('div'), () => [obstacle])
  return { fake, container, obstacle, popup, clearance }
}

describe('keepPopupClear', () => {
  it('aligns the popup once created and restores automatic alignment when removed', () => {
    const { fake, popup, clearance } = setup()
    fake.popup = popup
    expect(typeof popup.alignment).toBe('function')
    expect((popup.alignment as () => string)()).toBe('bottom-center')
    popup.viewModel.screenLocation = { x: 300, y: 600 }
    expect((popup.alignment as () => string)()).toBe('auto')

    clearance.remove()
    expect(popup.alignment).toBe('auto')
  })

  it('leaves alignments set by the app alone', () => {
    const { fake, popup, clearance } = setup()
    popup.alignment = 'top-left'
    fake.popup = popup
    expect(popup.alignment).toBe('top-left')
    clearance.remove()
    expect(popup.alignment).toBe('top-left')
  })

  it('reserves room for a docked popup and repositions an open popup when the toolbar changes', () => {
    const { fake, container, obstacle, popup, clearance } = setup()
    fake.popup = popup
    expect(container.getAttribute('data-omnia-popup-clearance')).toBe('top')
    expect(container.style.getPropertyValue('--omnia-popup-clearance')).toBe('84px')

    clearance.update()
    expect(popup.reposition).not.toHaveBeenCalled()
    obstacle.getBoundingClientRect = rect({ ...toolbar, bottom: 140 })
    clearance.update()
    expect(popup.reposition).toHaveBeenCalledOnce()
    expect(container.style.getPropertyValue('--omnia-popup-clearance')).toBe('148px')

    clearance.remove()
    expect(container.hasAttribute('data-omnia-popup-clearance')).toBe(false)
    expect(container.style.getPropertyValue('--omnia-popup-clearance')).toBe('')
  })
})
