// jsdom has no layout: give every element a size, so charts draw as they would in the app.
class FixedResizeObserver {
  constructor(private callback: ResizeObserverCallback) {}
  observe(target: Element) {
    const contentRect = { width: 640, height: 240, top: 0, left: 0, right: 640, bottom: 240, x: 0, y: 0 } as DOMRectReadOnly
    this.callback([{ target, contentRect } as ResizeObserverEntry], this as unknown as ResizeObserver)
  }
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver = FixedResizeObserver as unknown as typeof ResizeObserver
Object.defineProperties(HTMLElement.prototype, {
  clientWidth: { configurable: true, get: () => 640 },
  clientHeight: { configurable: true, get: () => 240 },
  offsetWidth: { configurable: true, get: () => 640 },
  offsetHeight: { configurable: true, get: () => 240 },
})
Element.prototype.getBoundingClientRect = () =>
  ({ width: 640, height: 240, top: 0, left: 0, right: 640, bottom: 240, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect
window.matchMedia ??= ((query: string) =>
  ({ matches: false, media: query, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false }) as MediaQueryList)
