type PopupView = { popupEnabled: boolean }

interface Suppression {
  popupEnabled: boolean
  owners: Set<symbol>
}

const suppressions = new WeakMap<PopupView, Suppression>()

/** Disables native popups until every tool that needs suppression releases its ownership. */
export function suppressPopups(view: PopupView) {
  let suppression = suppressions.get(view)
  if (!suppression) {
    suppression = { popupEnabled: view.popupEnabled, owners: new Set() }
    suppressions.set(view, suppression)
    view.popupEnabled = false
  }

  const owner = Symbol()
  suppression.owners.add(owner)
  let released = false
  return () => {
    if (released) return
    released = true
    suppression?.owners.delete(owner)
    if (suppression?.owners.size === 0) {
      view.popupEnabled = suppression.popupEnabled
      suppressions.delete(view)
    }
  }
}
