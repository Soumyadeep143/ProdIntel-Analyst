// Overlap and touch-target audit for interactive elements.
//
//   BASE=http://localhost:5199 VIEWS=ask,overview \
//     VPS=320x568,390x844,768x1024,1440x900 node qa/overlap-audit.mjs
//
// Overlap is measured on the visible part of each element: a rect clipped by a scrolling
// ancestor cannot be seen, so counting it reports a defect nobody can see. Touch targets are
// measured on the element's own box, because a control half below the fold is scrollable
// rather than undersized.

import { chromium } from 'playwright'
const BASE = process.env.BASE || 'https://prodintel-analyst.vercel.app'
const VIEWS = (process.env.VIEWS || 'overview').split(',')
const VP = (process.env.VPS || '390x844,1440x900').split(',').map(s => s.split('x').map(Number))
const b = await chromium.launch({ channel: 'chrome', args: ['--no-sandbox'] })
for (const [w, h] of VP) {
  const p = await b.newPage({ viewport: { width: w, height: h } })
  for (const v of VIEWS) {
    await p.goto(`${BASE}/#/${v}`, { waitUntil: 'domcontentloaded' })
    await p.waitForSelector('.page', { timeout: 30000 }).catch(() => {})
    await p.waitForTimeout(1200)
    const out = await p.evaluate(() => {
      // A rect clipped by a scrolling ancestor is not visible, so overlap is measured on the
      // visible part only. Counting the clipped part reports a defect nobody can see.
      const visibleRect = e => {
        const r = e.getBoundingClientRect()
        let box = { left: r.left, top: r.top, right: r.right, bottom: r.bottom }
        for (let a = e.parentElement; a; a = a.parentElement) {
          const st = getComputedStyle(a)
          if (st.overflow === 'visible' && st.overflowY === 'visible') continue
          const ar = a.getBoundingClientRect()
          box = { left: Math.max(box.left, ar.left), top: Math.max(box.top, ar.top),
                  right: Math.min(box.right, ar.right), bottom: Math.min(box.bottom, ar.bottom) }
        }
        return { left: box.left, top: box.top, width: Math.max(0, box.right - box.left),
                 height: Math.max(0, box.bottom - box.top), right: box.right, bottom: box.bottom }
      }
      const els = [...document.querySelectorAll('a, button')].filter(e => {
        const r = visibleRect(e)
        const st = getComputedStyle(e)
        return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none'
      })
      const label = e => (e.innerText || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 30)
      const pairs = []
      for (let i = 0; i < els.length; i++) {
        for (let j = i + 1; j < els.length; j++) {
          const a = visibleRect(els[i]), c = visibleRect(els[j])
          const ox = Math.max(0, Math.min(a.right, c.right) - Math.max(a.left, c.left))
          const oy = Math.max(0, Math.min(a.bottom, c.bottom) - Math.max(a.top, c.top))
          if (ox <= 0 || oy <= 0) continue
          const overlap = ox * oy
          const smaller = Math.min(a.width * a.height, c.width * c.height)
          const pct = smaller ? (overlap / smaller) * 100 : 0
          if (pct > 5) pairs.push({ a: label(els[i]), b: label(els[j]), pct: Math.round(pct) })
        }
      }
      pairs.sort((x, y) => y.pct - x.pct)
      // Smallness is the element's own box, not the part visible at rest: a control half below
      // the fold is scrollable, not undersized.
      const small = els.map(e => { const r = e.getBoundingClientRect(); return { t: label(e), w: Math.round(r.width), h: Math.round(r.height) } })
        .filter(o => (o.w < 24 || o.h < 24) && o.w > 0)
      const openapi = [...document.querySelectorAll('a')].filter(e => /openapi docs/i.test(e.innerText || ''))
        .map(e => ({ w: Math.round(e.getBoundingClientRect().width), h: Math.round(e.getBoundingClientRect().height) }))
      return { worst: pairs.slice(0, 4), pairs: pairs.length, small: small.slice(0, 6), openapi }
    })
    console.log(`${w}x${h} ${v}: overlaps=${out.pairs} worst=${JSON.stringify(out.worst)} small=${JSON.stringify(out.small)} openapi=${JSON.stringify(out.openapi)}`)
  }
  await p.close()
}
await b.close()
