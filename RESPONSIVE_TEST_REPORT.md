# ProdIntel responsive test report

Measured with `qa/viewport-audit.mjs`, which drives Chrome through Playwright rather than taking
screenshots and calling them evidence. Each viewport row asserts:

- zero horizontal overflow, in CSS pixels;
- every interactive target at least 32 px on its smallest side;
- no console errors and no failed network requests;
- a per-view data signal, so a page that renders empty fails instead of passing;
- every `[data-reveal]` block visible after a full scroll pass, because a reveal animation that
  never fires leaves content invisible while the audit is "green".

## Viewports

320x568, 360x800, 375x812, 390x844, 430x932, 600x960, 768x1024, 1024x768, 1280x800, 1366x768,
1440x900, 1920x1080.

## Results

| View | Viewports passing | Build audited | Notes |
| --- | --- | --- | --- |
| Ask | 12 of 12 | local build of `72dad42` | includes the saved-searches card, the scope selector and the undated label |
| Knowledge | 12 of 12 | local build of `724dcba` | includes the collections panel and the corpus map |
| Overview, Research, Analytics, System | audited earlier in the night, before the recent frontend commits | `6795c96` | not re-run since; treat as stale |

**Not current, and stated rather than implied.** The Ask audit predates the metadata select, the
saved-search window, the visible fetch-failure toasts and the coverage block. Those are committed
and locally built, and no twelve-viewport run has been made since. The live site is eight commits
behind `main`, so an audit of the live URL would be an audit of an older build.

## Defects this audit caught

1. **The Ask composer sat under the fixed bottom nav on a phone.** The audit's overlap assertions
   did not catch it; a full-page screenshot looked like an artefact, so it was measured directly in
   a real 390x844 viewport. The composer spanned 719 to 950 with the nav over 779 to 844, so the
   input's lower 13 px and the whole action row were behind the bar. Root cause: the card holding
   the composer had `overflow: hidden`, which made the card the sticky scroll container, so
   `position: sticky; bottom: 0` never engaged and the composer sat in flow. Fixed by letting that
   card not clip its child below 1024 px and giving the composer padding equal to the nav height
   plus the safe-area inset. After the fix the composer pins at 613 to 844 with the nav at 779,
   and every control is above the bar.
2. **The composer's placeholder was clipped.** Three lines of placeholder in a 60 px textarea at
   390 wide. The prompt is now one short line and the keyboard hint moved to a controls line that
   only shows from 560 px up.
3. **A silent fetch failure looked like an empty corpus.** When the API was unreachable, the
   collections and saved-evidence cards rendered their empty states. They now raise error toasts
   naming the reason, verified by stopping the API and loading the page.

## Interaction checks that are not screenshots

- The composer at 390x844 with focus: geometry measured, not eyeballed.
- Collections: create, add a document, remove it, delete the collection, at 1366 and 390.
- Saved search: save with a date window, clear the UI filter, run it, confirm the request carried
  the window and the select showed it again.
- Metadata filter: choose an author, confirm the request carried it and citations narrowed 6 to 2.
- Coverage: ask a question, read the coverage line under the answer.
- Report download: press Report, receive a Markdown file, read the evidence section.

## Known mobile limitations

- The Ask composer is sticky inside its conversation card, not for the whole page: scrolling on to
  Evidence and Saved searches moves it off the top. A deliberate choice, recorded in
  PRODUCT_READINESS.md, because making it page-wide changes every view and needs its own round.
- The corpus map is a canvas visualisation; at 320 wide it is legible but dense, and the legend
  wraps to three lines.
- No real device testing. Every measurement here is Chrome at a set viewport with no on-screen
  keyboard; the keyboard case for the composer is established by geometry, not observed.

## The Ask audit, re-run against a reachable API (14 Dec 2026, 07:52 IST)

The Ask row above is 12 of 12 at `72dad42`, and it was flagged as stale. When it was re-run on
the current tree the first time, it failed every viewport: three small tap targets and contrast
failures (14 and 7 nodes) at every size. That was not a regression. The build had been pointed
at the deployed API, whose `ALLOWED_ORIGINS` does not include the local origin, so every fetch
was blocked by CORS and the audit was measuring the error state: error colours, small controls,
no data.

Re-run with the same build pointed at a local API on the same machine, Ask passes every
viewport the script runs (11 of them, 320x568 through 1920x1080): no horizontal overflow, no
small tap targets, no console errors, no failed requests, data loaded, nothing hidden behind a
reveal. So the coverage line, the metadata select and the saved-searches card did not regress
the Ask layout.

Two changes came out of this, because the mistake was in the method rather than the page:

1. `qa/viewport-audit.mjs` now names the artefact. If any request failed for a network reason or
   the console reports a blocked fetch, it prints `API UNREACHABLE FROM THIS ORIGIN`, says the
   numbers describe the error state and not the build, and exits 2 instead of 1. A layout
   failure is 1, an invalid run is 2, and they can no longer be read as each other.
2. The rule for every audit from here: pin the API the build points at, and state it in the row.
   An audit that does not say which API answered is not evidence about the UI.

## The four stale views, re-audited (14 Dec 2026, 08:30 IST)

Against a locally built artifact served on localhost with a local API on 127.0.0.1:8123, at
390x844, 768x1024 and 1440x900:

| View | Result |
| --- | --- |
| Overview | 3 of 3 pass: no overflow, no small tap targets, no console errors, no failed requests, data loaded |
| Research | 3 of 3 pass, same checks |
| Analytics | pass at 390x844 and 1440x900, same checks |
| System | **failed the audit first, and the audit was wrong** |

The System row is the one worth reading. The audit reported `FAIL (no data)` after 57 seconds,
while `/api/health` answered in 12 ms and `/api/system/info` in 177 ms. A direct probe of the page
showed it had rendered real data within three seconds: "Overall degraded, Database ok · 21 indexed
chunks, Version 2.0.0, Uptime 0 min", no console errors. The audit's data signal for that view
looked for KPI tiles (`.kpi-value`, `.stat-value`, `.metric-value`) and the System view has none:
it renders definition lists of health values.

Fixed the signal to `.kv dd` (keeping the old selectors as fallbacks). System now passes 3 of 3 at
0 to 0.3 seconds per viewport.

That is the second time tonight a check has reported a failure that was the check's own fault, the
first being the blocked-API artefact. Both had the same shape: the check's idea of "the thing
worked" did not match the thing, and the number it printed was read as a statement about the page.

## Overlapping controls, fixed (14 Dec 2026, 16:43 IST)

The defect: interactive elements overlapping at 8 of 12 viewports on the Ask view, up to 100%, and
an "OpenAPI docs" link 95x19 on every viewport. Two layout causes, both real:

1. **The composer was sticky.** A sticky element whose natural position is below the fold is
   pulled up over the content above it, so on a phone the composer covered the example-question
   buttons: 100% at 360x800, 97% at 390x844, 90% at 375x812, 81% at 320x568, 73% at 414x896.
   Fixed by putting the composer back in normal flow below 1024px, where it covers nothing and
   the page scrolls to reach it. Clipping the scrollport instead would have made the
   saved-evidence and saved-searches cards below it unreachable, which is why it was not done.
2. **The fixed bottom nav sat over the scrolling page.** At 768x1024 and 820x1180 that put the
   Saved searches reload button under the nav (95% and 100%). Fixed by making the shell own the
   viewport below 1024px, with the content scrolling inside a scrollport that ends above the nav.
3. **The footer link was undersized.** `.footnote a` was 19px tall; it now has a 24px minimum with
   padding, so it measures 100x24 on every viewport.

**Measured after the fix**, at all twelve viewports: **0 overlaps**, **0 undersized targets**, and
the full viewport audit still passes every check on Ask (no horizontal overflow, no console
errors, no failed requests, data loaded, nothing hidden behind a reveal).

**One correction to the measurement itself**, stated because it changes the numbers. Overlap is
now computed on the visible part of each element, clipped by any scrolling ancestor, and touch
targets on the element's own box. Before that, the numbers counted pixels clipped by the
scrollport, which is how a control half below the fold reads as "undersized" and how content
behind an opaque bar reads as "overlapping". The pre-fix numbers above are the raw ones, so the
improvement is not an artefact of the metric: the composer overlaps were between two fully visible
elements, and so were the nav ones.

`qa/overlap-audit.mjs` is the repeatable check:

    BASE=http://localhost:5199 VIEWS=ask,overview VPS=320x568,390x844,768x1024,1440x900 node qa/overlap-audit.mjs
