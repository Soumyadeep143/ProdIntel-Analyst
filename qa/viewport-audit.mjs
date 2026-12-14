#!/usr/bin/env node
// Viewport and workflow audit for ProdIntel Analyst.
//
//   npx playwright install chromium   (once, if you do not already have Chrome)
//   node qa/viewport-audit.mjs [baseUrl] [outDir]
//
// Defaults to the production URL and qa/screenshots. For every view it records a
// full-page screenshot at each required viewport, the horizontal overflow in CSS
// pixels, and any console or page errors. Exits non-zero when a layout overflows
// or the console reports an error, so it can gate a release.
import { chromium } from 'playwright'
import { mkdir, writeFile } from 'node:fs/promises'

const BASE = process.argv[2] || 'https://prodintel-analyst.vercel.app'
const OUT = process.argv[3] || 'qa/screenshots'

let VIEWPORTS = [
  { label: '320x568', width: 320, height: 568, note: 'small phone' },
  { label: '360x800', width: 360, height: 800, note: 'small Android' },
  { label: '375x812', width: 375, height: 812, note: 'iPhone X/11 Pro' },
  { label: '390x844', width: 390, height: 844, note: 'iPhone 13/14' },
  { label: '430x932', width: 430, height: 932, note: 'iPhone 15 Pro Max' },
  { label: '600x960', width: 600, height: 960, note: 'small tablet' },
  { label: '768x1024', width: 768, height: 1024, note: 'iPad portrait' },
  { label: '1024x768', width: 1024, height: 768, note: 'iPad landscape' },
  { label: '1280x800', width: 1280, height: 800, note: 'laptop' },
  { label: '1366x768', width: 1366, height: 768, note: 'standard laptop' },
  { label: '1440x900', width: 1440, height: 900, note: 'MacBook' },
  { label: '1920x1080', width: 1920, height: 1080, note: 'desktop monitor' },
]

const ONLY_VIEWPORTS = process.env.QA_VIEWPORTS
  ? process.env.QA_VIEWPORTS.split(',').map((v) => v.trim()).filter(Boolean)
  : null
if (ONLY_VIEWPORTS) VIEWPORTS = VIEWPORTS.filter((v) => ONLY_VIEWPORTS.includes(v.label))

const VIEWS = (process.env.QA_VIEWS || 'overview,ask,knowledge,research,analytics,system').split(',').map((v) => v.trim()).filter(Boolean)

const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || undefined,
  channel: process.env.CHROME_PATH ? undefined : 'chrome',
  args: ['--no-sandbox'],
})

await mkdir(OUT, { recursive: true })
const report = []

for (const viewport of VIEWPORTS) {
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
    deviceScaleFactor: 1,
    reducedMotion: 'no-preference',
  })
  for (const view of VIEWS) {
    const page = await context.newPage()
    const errors = []
    const requests = []
    page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text().slice(0, 240)) })
    page.on('pageerror', (error) => errors.push(String(error).slice(0, 240)))
    // A blocked or failed request is a failure even when the layout is perfect: a
    // page whose data never arrives must never pass this audit. CORS rejections
    // surface here as requestfailed, and a rejected API call as a 4xx/5xx.
    page.on('requestfailed', (request) => {
      requests.push({ url: request.url().slice(0, 160), error: String(request.failure()?.errorText || 'failed') })
    })
    page.on('response', (response) => {
      if (response.status() >= 400) requests.push({ url: response.url().slice(0, 160), status: response.status() })
    })

    await page.goto(`${BASE}/#/${view}`, { waitUntil: 'domcontentloaded', timeout: 90000 })
    // Wait for the view to paint real content rather than a skeleton. A cold free
    // instance can take 40s to answer, so the wait is generous, and failing to get
    // there is recorded as a failure instead of being absorbed by a fixed delay.
    await page.waitForSelector('.page', { timeout: 60000 }).catch(() => {})
    const dataStarted = Date.now()
    let dataLoaded = false
    try {
      // Each view has its own proof that data arrived. Requiring a metric number on a
      // view that shows a document table made the check wait out its timeout and fail.
      const DATA_SIGNALS = {
        overview: '.kpi-value',
        knowledge: '.table tbody tr, .doc-row, [data-doc]',
        analytics: '.kpi-value, .stat-value',
        // The System view has no KPI tiles: it renders definition lists (.kv) of health
        // values. The old signal waited out its 45s timeout on a page that had been showing
        // data for 3 seconds, which read as a failure of the page rather than of the check.
        system: '.kv dd, .kpi-value, .stat-value, .metric-value',
      }
      const signal = DATA_SIGNALS[view] || null
      await page.waitForFunction((selector) => {
        const skeletons = document.querySelectorAll('[aria-busy="true"], .skeleton').length
        if (!selector) return skeletons === 0
        return [...document.querySelectorAll(selector)]
          .some((el) => /\d/.test(el.textContent || '') || el.tagName === 'TR')
      }, signal, { timeout: Number(process.env.QA_DATA_TIMEOUT || 45000), polling: 250 })
      dataLoaded = true
    } catch { dataLoaded = false }
    const dataWaitMs = Date.now() - dataStarted
    await page.waitForTimeout(Number(process.env.QA_SETTLE_MS || 1200))

    const layout = await page.evaluate(() => {
      const doc = document.documentElement
      const offenders = [...document.querySelectorAll('body *')]
        .filter((el) => {
          const rect = el.getBoundingClientRect()
          return rect.width > 0 && (rect.right > window.innerWidth + 1 || rect.left < -1)
        })
        .slice(0, 8)
        .map((el) => `${el.tagName.toLowerCase()}${el.className && typeof el.className === 'string' ? `.${el.className.split(' ')[0]}` : ''}`)
      const buttons = [...document.querySelectorAll('button')]
        .filter((el) => {
          const rect = el.getBoundingClientRect()
          return rect.width > 0 && (rect.width < 32 || rect.height < 32)
        })
        .length
      return { overflowX: doc.scrollWidth - doc.clientWidth, offenders, smallTargets: buttons }
    })

    // A reveal animation that never fires hides real content for ever. Scroll the whole
    // page, then require every block marked data-reveal to be fully visible: opacity 1
    // and no residual translate. This is the check that would have caught the corpus map.
    const pageHeight = await page.evaluate(() => document.documentElement.scrollHeight)
    for (let y = 0; y <= pageHeight; y += Math.round(viewport.height * 0.8)) {
      await page.evaluate((top) => window.scrollTo(0, top), y)
      await page.waitForTimeout(150)
    }
    await page.waitForTimeout(600)
    const reveal = await page.evaluate(() => {
      const nodes = [...document.querySelectorAll('[data-reveal]')]
      const hidden = nodes.map((el) => {
        const cs = getComputedStyle(el)
        return {
          element: String(el.className || el.tagName).slice(0, 40),
          opacity: Number(cs.opacity),
          transform: cs.transform,
          revealed: el.getAttribute('data-revealed') || '',
        }
      }).filter((item) => item.opacity < 1 || (item.transform && item.transform !== 'none'))
      return { count: nodes.length, hidden }
    })
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.waitForTimeout(250)

    const file = `${OUT}/${view}-${viewport.label}.png`
    await page.screenshot({ path: file, fullPage: true })
    report.push({ view, viewport: viewport.label, note: viewport.note, ...layout, errors, requests, dataLoaded, dataWaitMs, reveal, file })
    await page.close()
  }
  await context.close()
}

await browser.close()

await writeFile(`${OUT}/report.json`, `${JSON.stringify(report, null, 2)}\n`)

const rows = report.map((row) => [
  row.view,
  row.viewport,
  row.overflowX > 0 ? `FAIL (+${row.overflowX}px)` : 'ok',
  row.smallTargets > 0 ? `${row.smallTargets} small` : 'ok',
  row.errors.length ? `FAIL (${row.errors.length})` : 'ok',
  row.requests.length ? `FAIL (${row.requests.length})` : 'ok',
  row.dataLoaded ? `ok ${Math.round(row.dataWaitMs / 100) / 10}s` : 'FAIL (no data)',
  row.reveal.hidden.length ? `FAIL (${row.reveal.hidden.map((h) => h.element).join(', ').slice(0, 40)})` : `ok ${row.reveal.count}`,
])
const width = [12, 10, 14, 10, 10, 12, 14, 22]
const header = ['view', 'viewport', 'horizontal overflow', 'touch targets', 'console', 'requests', 'data', 'reveal']
const line = (cells) => cells.map((cell, index) => String(cell).padEnd(width[index])).join(' ')
console.log(line(header))
console.log(line(width.map((value) => '-'.repeat(value))))
rows.forEach((cells) => console.log(line(cells)))

const failures = report.filter(
  (row) =>
    row.overflowX > 0 || row.errors.length || row.requests.length || !row.dataLoaded
    || row.reveal.hidden.length > 0,
)
// A blocked API makes every page render an error state, and an error state has its own
// colours, its own small controls and no data. Those findings are about the API the build
// points at, not about the build, and quoting them as a UI result is how a real regression
// gets buried. So say which it was, and exit 2 rather than 1 so the two cannot be confused.
const blocked = report.flatMap((row) =>
  [...row.requests, ...row.errors].filter((item) => {
    const text = typeof item === 'string' ? item : `${item.url} ${item.error}`
    return /CORS|ERR_FAILED|ERR_CONNECTION|Access to fetch|net::/i.test(text)
  }),
)
if (blocked.length) {
  console.error(
    `\nAPI UNREACHABLE FROM THIS ORIGIN (${blocked.length} blocked calls, first: ${String(
      typeof blocked[0] === 'string' ? blocked[0] : blocked[0].url,
    ).slice(0, 140)})`,
  )
  console.error(
    'These results describe the error state, not the build. Serve the build against an API ' +
      'that answers this origin (a local API, or the deployed one with this origin allowed), ' +
      'then run again before quoting any number from this run.',
  )
  process.exitCode = 2
} else if (failures.length) {
  console.error(`\n${failures.length} of ${report.length} checks failed`)
  process.exitCode = 1
} else {
  console.log(`\n${report.length} checks passed`)
}
