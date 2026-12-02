import { useEffect, useLayoutEffect, useRef, type RefObject } from "react"

/**
 * Consume wheel gestures over one element (QA F05).
 *
 * React registers `onWheel` as a passive listener, so `preventDefault()` there cannot stop the page from scrolling
 * while the viewer zooms or steps through slices. This attaches a native non-passive listener scoped to the element,
 * always calls the latest handler, and removes the listener on unmount. Wheel input outside the element still
 * scrolls the page normally.
 */
export function useNonPassiveWheel<T extends HTMLElement>(
  ref: RefObject<T | null>,
  handler: (event: WheelEvent) => void,
): void {
  const latest = useRef(handler)
  useLayoutEffect(() => {
    latest.current = handler
  })
  useEffect(() => {
    const element = ref.current
    if (!element) return
    const listener = (event: WheelEvent) => {
      event.preventDefault()
      latest.current(event)
    }
    element.addEventListener("wheel", listener, { passive: false })
    return () => element.removeEventListener("wheel", listener)
  }, [ref])
}
