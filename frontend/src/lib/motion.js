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

// Scroll reveals.
//
// The previous version observed one node from a mount-time effect, and elements built
// with revealProps() had no observer at all. Both left real content at opacity 0 for
// ever: the corpus map mounts only after its data arrives, and the kpi grid carries
// data-reveal but nothing ever flipped it. One revealer now owns every [data-reveal]
// node, including ones added later, so the hidden state cannot outlive the wiring.
const NEAR_VIEWPORTS = 1.5
const FAIL_OPEN_MS = 2500

let started = false
const firstSeen = new WeakMap()

function revealNow(node) {
  node.dataset.revealed = 'true'
}

function startRevealer() {
  if (started || typeof window === 'undefined' || typeof document === 'undefined') return
  started = true

  if (prefersReducedMotion() || typeof IntersectionObserver === 'undefined') {
    document.querySelectorAll('[data-reveal]').forEach(revealNow)
    return
  }

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          revealNow(entry.target)
          observer.unobserve(entry.target)
        }
      })
    },
    { threshold: 0.15, rootMargin: '0px 0px -40px 0px' },
  )

  const register = (node) => {
    if (!node || node.nodeType !== 1 || !node.matches('[data-reveal]')) return
    if (node.dataset.revealed === 'true') return
    if (!firstSeen.has(node)) firstSeen.set(node, Date.now())
    observer.observe(node)
  }

  const registerTree = (root) => {
    if (!root || root.nodeType !== 1) return
    register(root)
    root.querySelectorAll('[data-reveal]').forEach(register)
  }

  registerTree(document.body)
  // Nodes that mount later, which is exactly what the corpus map does once its data
  // arrives, are observed as they appear instead of being missed by a one-off pass.
  new MutationObserver((records) => {
    records.forEach((record) => record.addedNodes.forEach(registerTree))
  }).observe(document.body, { childList: true, subtree: true })

  // Safety net, scoped to what the visitor is actually looking at: a block within one
  // and a half viewports that is still hidden after 2.5s is shown, while blocks further
  // down keep their animation until the visitor scrolls near them.
  const sweep = () => {
    const viewport = window.innerHeight || 800
    let remaining = 0
    document.querySelectorAll('[data-reveal]:not([data-revealed="true"])').forEach((node) => {
      // A node React reused from the loading tree never arrives as an addedNode, so the
      // MutationObserver cannot see it. Pick it up here and give it an age to fail open on.
      if (!firstSeen.has(node)) {
        firstSeen.set(node, Date.now())
        observer.observe(node)
      }
      const rect = node.getBoundingClientRect()
      const near = rect.top < viewport * NEAR_VIEWPORTS && rect.bottom > -viewport * 0.5
      const age = Date.now() - (firstSeen.get(node) || Date.now())
      if (near && age >= FAIL_OPEN_MS) revealNow(node)
      else remaining += 1
    })
    if (remaining === 0 && timer) {
      clearInterval(timer)
      timer = null
    }
  }
  let timer = setInterval(sweep, 1200)
  window.addEventListener('scroll', sweep, { passive: true })
  window.addEventListener('resize', sweep, { passive: true })
}

// Kept for callers that attach a ref; the shared revealer does the work.
export function useReveal() {
  const ref = useRef(null)
  useEffect(() => {
    startRevealer()
    return undefined
  }, [])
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

// Called once from the app shell so a view that only uses revealProps() still reveals.
export function useRevealer() {
  useEffect(() => {
    startRevealer()
    return undefined
  }, [])
}
