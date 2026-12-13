# Responsive test report — ProdIntel Analyst

Command (re-runnable):

```bash
cd frontend && npm i -D playwright && npx playwright install chromium
QA_VIEWS=overview,ask,knowledge QA_SETTLE_MS=1000 \
  node qa/viewport-audit.mjs https://prodintel-analyst.vercel.app qa/screenshots
```

The harness records a full-page screenshot per view and viewport, the horizontal overflow in CSS pixels,
touch targets under 32px, and every console or page error. It exits non-zero on overflow or console errors.

## CLS fix, 14 Dec 00:50 IST — measured locally, not yet deployed

Two changes, both in `bda1473`:

1. **The Overview renders its real layout from the first paint.** The separate skeleton branch is gone; the
   tree renders with `stats || EMPTY_STATS`, so a number that has not arrived shows an em dash and nothing is
   added or removed when the data lands.
2. **The prerendered frame is no longer served.** Measured, it bought nothing: without it LCP was 4.5 s
   against 4.4 s with it, while it contributed 0.10 of layout shift when `createRoot` cleared the container.
   The build script is now `vite build`; `scripts/shell.mjs` and `scripts/prerender.mjs` remain in the repo
   unused, so the decision is reversible.

Also fixed on the way: the slow-load notice was rendered in the document flow, so inserting it above the hero
and removing it when data arrived moved everything down and back - 0.11 of measured shift. It is now fixed to
the viewport corner and moves nothing.

Lighthouse mobile, simulated throttling, local build served on the allowlisted origin against the production
API, two clean runs:

| | Deployed `6795c96` | Local `bda1473` |
| --- | --- | --- |
| CLS | 0.441 | 0.025 and 0.025 |
| LCP | 3.3 s | 4.2 s and 4.3 s |
| Performance | 52-57 | 79 and 81 |

Shift probe after the change: one 0.0004 at 381 ms and one 0.025 at 3418 ms (the kpi row settling). The 0.75
structural shift and the 0.10 frame-discard shift are gone.

Not yet verified: the deploy was refused twice by the account-wide deployment cap (payment_required, remaining
0), so this is a local measurement of a committed change, not a live one.

## CLS: what was tried late on 13 Dec, measured, and not shipped

Deployed build `6795c96` measures CLS 0.441 on Lighthouse mobile. Three attempts, all measured locally on the
allowlisted localhost origin against the production API, none deployed:

| Attempt | CLS | LCP | Why it was not shipped |
| --- | --- | --- | --- |
| Reserve loaded heights in a separate skeleton and add the split row to the frame | 0.795 | 4.4 s | Worse than deployed. A separate tree cannot be height-matched: blocks are added and removed, not filled in |
| Render the real Overview tree from first paint with em-dash placeholders | 0.111 | 10.6 s | CLS improved four-fold, but LCP went from 4.4 s to 10.6 s because the app mounts the whole tree, corpus map and donut included, before the hero repaints |
| Hydrate the prerendered frame instead of discarding it | not reached | not reached | Needs the served markup to match the client's first render across the whole shell, not only Overview |

Shift probe on the deployed build, PerformanceObserver at 412x823:

- 685 ms: 0.10, the prerendered footnote is removed when React clears the container
- 3183 ms: 0.04, the kpi grid reflows from 248 px to 211 px
- 3489 ms (skeleton experiment): 0.75, the loading state's own split block removed

The first is the frame being thrown away: `createRoot` clears the container, so every served node is destroyed
and rebuilt. Hydration is the fix for that boundary; the em-dash tree alone leaves a 0.11 floor.

## The invisible-card fault, 13 Dec 22:10 IST

Found by scrolling the whole page and re-measuring, which is now part of the audit.

| Width | Hidden block | Document top | Height | Opacity after a full scroll |
| --- | --- | --- | --- | --- |
| 1366x768 | Corpus map card | 1307 px | 726 px | 0, transform translateY(14px) |
| 390x844 | Corpus map card | 1895 px | 447 px | 0 |
| 1366x768 | kpi grid | 681 px | 118 px | 0, and inside the first viewport |

That is roughly a full viewport of dead space at 1366, where the corpus map should be. Two separate
causes, both confirmed by dumping every `[data-reveal]` node from a build served with the production API:

1. The corpus map mounts only after its data arrives. `useReveal` observed its ref from a mount-time
   effect, when the loading tree had no map card, so the ref was null and the effect never re-ran.
2. The kpi grid is rendered with `revealProps()`, which sets `data-reveal` for the CSS, but nothing ever set
   `data-revealed` for those elements. React also reuses the loading tree's `<div class="kpi-grid">` node, so
   it never arrives as an added node either.

**Fix.** One shared revealer owns every `[data-reveal]` node: it registers the tree at startup, watches for
added nodes, and re-registers anything its sweep finds, which is how a reused node gets picked up. Its
fail-open is scoped to what the visitor can see - a block within 1.5 viewports that is still hidden after
2.5 s is shown, and blocks further down keep their animation until the visitor approaches.

**Assertion.** The audit now scrolls the whole page in 0.8-viewport steps, waits, and requires every
`[data-reveal]` element to have computed opacity 1 and no residual translate, naming each element that
fails. Negative control on the live build `f4649bb`: `reveal FAIL (kpi-grid, card)`, exit 1. Local build of
`30f31e8` on the allowlisted localhost origin with the production API: `reveal ok 2`, exit 0.

## Cold start, measured 13 Dec 21:47 IST

First load after 21 minutes of deliberate silence on the free Render instance:

| Moment | What the page showed |
| --- | --- |
| 5 s | 15 skeletons, no metric values, no explanation |
| 20 s | 15 skeletons, no metric values, no explanation |
| 30.5 s | the frontend's health retry fired, so the first health call had still not answered |
| about 35 s | data on screen |

So a cold visitor waits 20-35 seconds with nothing telling them why. The slow-load notice (`SlowNotice`, in
`db4bccb`) explains it after 2.5 seconds of waiting; it was still waiting on a frontend deploy at the time of
writing. A second attempt at 22:10 was spoiled by my own run waking the instance first, so it is not reported
as a cold number.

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
