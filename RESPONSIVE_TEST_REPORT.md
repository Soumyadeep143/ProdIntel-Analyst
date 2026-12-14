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
