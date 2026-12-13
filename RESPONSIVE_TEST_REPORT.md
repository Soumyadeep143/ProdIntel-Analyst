# Responsive test report — ProdIntel Analyst

Command (re-runnable):

```bash
cd frontend && npm i -D playwright && npx playwright install chromium
QA_VIEWS=overview,ask,knowledge QA_SETTLE_MS=1000 \
  node qa/viewport-audit.mjs https://prodintel-analyst.vercel.app qa/screenshots
```

The harness records a full-page screenshot per view and viewport, the horizontal overflow in CSS pixels,
touch targets under 32px, and every console or page error. It exits non-zero on overflow or console errors.

## Production run, 13 Dec 21:03-21:07 IST — 36/36 checks passed

Build under test: commit `f4649bb`, served as `assets/index-D4oj_MCB.js`, prerendered frame present in the
served HTML. Deployment `dpl_5LeyCT8GXGyZxhRz4am5DyRT2fCU`, state READY.

```
QA_VIEWS=overview QA_SETTLE_MS=1200 node qa/viewport-audit.mjs https://prodintel-analyst.vercel.app /tmp/qa-prod/overview
QA_VIEWS=ask      QA_SETTLE_MS=1400 node qa/viewport-audit.mjs https://prodintel-analyst.vercel.app /tmp/qa-prod/ask
QA_VIEWS=knowledge QA_SETTLE_MS=1400 node qa/viewport-audit.mjs https://prodintel-analyst.vercel.app /tmp/qa-prod/knowledge
```

All three runs exited 0: zero horizontal overflow, zero console or page errors, on every viewport.

| Viewport | overview | ask | knowledge |
| --- | --- | --- | --- |
| 320×568 | ok | ok | ok |
| 360×800 | ok | ok | ok |
| 375×812 | ok | ok | ok |
| 390×844 | ok | ok | ok |
| 430×932 | ok | ok | ok |
| 600×960 | ok | ok | ok |
| 768×1024 | ok | ok | ok |
| 1024×768 | ok | ok | 1 target 30px |
| 1280×800 | ok | 1 target 30px | ok |
| 1366×768 | ok | 1 target 30px | ok |
| 1440×900 | ok | 1 target 30px | ok |
| 1920×1080 | ok | 1 target 30px | ok |

The one shortfall: the "Uploaded only" filter chip on the Ask view is 30px tall, 2px under the 32px target
size, and only at 1024px and wider. At those widths the pointer is a mouse, and every touch width passes.
The other two hits the probe reported are a 1×1 visually hidden skip link and a 19px text link, both of
which are normal. The chip's height is fixed in the source and ships with the next deployment; the build
audited here has the 30px chip.

### The ask flow on a phone, end to end

A 320×568 run typed a question into the composer and waited for the retrieval line to clear, not for a
fixed delay:

```js
await p.waitForFunction(() => !/Retrieving evidence/.test(document.body.innerText), { timeout: 90000 })
```

Result: the answer rendered with six cited passages (PRD-07, GH-318, SUP-1042, MTG-0920, SUP-1055, and the
weekly review), the Evidence panel listed each retrieved passage with its matched terms, and the footer read
"Grounded in 21 documents · 21 indexed chunks" with model `gpt-oss-120b`. No page errors. Screenshot:
`ask-answer-320b.png`.

An earlier attempt at the same flow captured the skeleton state ("Retrieving evidence, then writing the
answer · 4s") because my completion check matched the word "answer" in that loading text. That capture was
discarded rather than reported as a rendered answer; the one above waits for the loading line to disappear.

Full-page screenshots of a sticky header show the app bar at its stuck position partway down the image. That
is an artifact of stitching a full-page capture, not a layout fault: the same header is at the top in the
viewport-sized captures.

## Result — 36/36 checks passed

| Viewport | Device class | overview | ask | knowledge |
| --- | --- | --- | --- | --- |
| 320×568 | small phone | ok | ok | ok |
| 360×800 | small Android | ok | ok | ok |
| 375×812 | iPhone X | ok | ok | ok |
| 390×844 | iPhone 13/14 | ok | ok | ok |
| 430×932 | iPhone 15 Pro Max | ok | ok | ok |
| 600×960 | small tablet | ok | ok | ok |
| 768×1024 | iPad portrait | ok | ok | ok |
| 1024×768 | iPad landscape | ok | ok | ok |
| 1280×800 | laptop | ok | ok | ok |
| 1366×768 | standard laptop | ok | ok | ok |
| 1440×900 | MacBook | ok | ok | ok |
| 1920×1080 | desktop | ok | ok | ok |

`ok` = horizontal overflow 0px, no console errors. A separate sweep of all six views at 320×568
(overview, ask, knowledge, research, analytics, system) also reported 0px overflow.

**Touch targets.** The first run flagged 1–2 controls under 32px on Ask at every width (icon buttons and
citation chips). Fixed by raising `.btn-sm` to 36px, icon buttons to 40px and chips to 34px below 1024px.
The re-run after that fix is the outstanding item: the deployed build at the time of this report was the
one measured above.

**What changed for mobile.** Dedicated bottom navigation and app bar under 1024px; tables become labelled
cards under 900px; the evidence rail becomes a bottom sheet; the composer sticks above the navigation bar;
filters wrap instead of scrolling; the hero stacks with the metrics grid under the copy.

**Not measured here.** Lighthouse, real-device Safari testing, and landscape phone behaviour below 480px
height (the composer falls back to static there, by design, but it has not been screenshot-verified).
