import { useEffect, useRef, useState } from 'react'

// Motion helpers. Everything here degrades to "no animation" when the user asks
// for reduced motion, and every observer cleans up after itself.

export function prefersReducedMotion() {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export function useReducedMotion() {
  const [reduced, setReduced] = useState(prefersReducedMotion)
  useEffect(() => {
    if (!window.matchMedia) return undefined
    const query = window.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = (event) => setReduced(event.matches)
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [])
  return reduced
}

// Reveals an element once it scrolls into view by flipping data-revealed.
export function useReveal({ threshold = 0.15, once = true } = {}) {
  const ref = useRef(null)
  useEffect(() => {
    const node = ref.current
    if (!node) return undefined
    if (prefersReducedMotion() || typeof IntersectionObserver === 'undefined') {
      node.dataset.revealed = 'true'
      return undefined
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.dataset.revealed = 'true'
            if (once) observer.unobserve(entry.target)
          } else if (!once) {
            entry.target.dataset.revealed = 'false'
          }
        })
      },
      { threshold, rootMargin: '0px 0px -40px 0px' },
    )
    observer.observe(node)
    // Fail open. A reveal that never fires hides content for ever, which is exactly
    // what happened to the corpus map: the card sat at opacity 0 for every visitor.
    // If the observer has not reported this node shortly after mount, show it anyway.
    const failsafe = setTimeout(() => {
      if (node.dataset.revealed !== 'true') node.dataset.revealed = 'true'
    }, 2500)
    return () => {
      clearTimeout(failsafe)
      observer.disconnect()
    }
  }, [threshold, once])
  return ref
}

// Counts a number up to its value, but never away from it on first paint: the
// first render shows the real value, and the animation only runs when the number
// changes afterwards. A screenshot taken at any moment therefore shows the truth.
export function useCountUp(value, { duration = 900, decimals = 0 } = {}) {
  const [display, setDisplay] = useState(value)
  const previous = useRef(typeof value === 'number' ? value : 0)
  const mounted = useRef(false)

  useEffect(() => {
    const target = Number(value)
    if (!Number.isFinite(target)) {
      setDisplay(value)
      return undefined
    }
    if (!mounted.current) {
      mounted.current = true
      previous.current = target
      setDisplay(value)
      return undefined
    }
    if (prefersReducedMotion() || target === previous.current) {
      setDisplay(value)
      previous.current = target
      return undefined
    }
    const origin = previous.current
    previous.current = target
    const start = performance.now()
    let frame = 0
    const tick = (now) => {
      const progress = Math.min(1, (now - start) / duration)
      const eased = 1 - Math.pow(1 - progress, 3)
      const next = origin + (target - origin) * eased
      setDisplay(decimals ? Number(next.toFixed(decimals)) : Math.round(next))
      if (progress < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [value, duration, decimals])

  return display
}

// Locks background scroll while a sheet or dialog is open.
export function useScrollLock(active) {
  useEffect(() => {
    if (!active) return undefined
    const { overflow, paddingRight } = document.body.style
    const gap = window.innerWidth - document.documentElement.clientWidth
    document.body.style.overflow = 'hidden'
    if (gap > 0) document.body.style.paddingRight = `${gap}px`
    return () => {
      document.body.style.overflow = overflow
      document.body.style.paddingRight = paddingRight
    }
  }, [active])
}

export const revealProps = (index = 0) => ({
  'data-reveal': '',
  style: { '--reveal-delay': `${Math.min(index * 55, 320)}ms` },
})
