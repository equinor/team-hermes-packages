const sheets = new WeakMap<Document, Map<string, CSSStyleSheet>>()

/**
 * Adopts `cssText` once into the document or shadow root containing `node`, so rules reach the ArcGIS view wherever
 * the map is rendered. Skipped where constructable stylesheets are unavailable, such as in jsdom.
 */
export function adoptStyles(node: Node, cssText: string) {
  const root = node.getRootNode()
  const document = node.ownerDocument
  const window = document?.defaultView
  if (!document || !window || !(root instanceof window.Document || root instanceof window.ShadowRoot)) return
  if (!Array.isArray(root.adoptedStyleSheets)) return
  let documentSheets = sheets.get(document)
  if (!documentSheets) {
    documentSheets = new Map()
    sheets.set(document, documentSheets)
  }
  let sheet = documentSheets.get(cssText)
  if (!sheet) {
    sheet = new window.CSSStyleSheet()
    sheet.replaceSync(cssText)
    documentSheets.set(cssText, sheet)
  }
  if (!root.adoptedStyleSheets.includes(sheet)) root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet]
}
