# Responsive test report — ProdIntel Analyst

Command (re-runnable):

```bash
cd frontend && npm i -D playwright && npx playwright install chromium
QA_VIEWS=overview,ask,knowledge QA_SETTLE_MS=1000 \
  node qa/viewport-audit.mjs https://prodintel-analyst.vercel.app qa/screenshots
```

The harness records a full-page screenshot per view and viewport, the horizontal overflow in CSS pixels,
touch targets under 32px, and every console or page error. It exits non-zero on overflow or console errors.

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
