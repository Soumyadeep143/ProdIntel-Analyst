# QA scripts

## viewport-audit.mjs

Loads every view at twelve viewports from 320 px to 1920 px, and for each pair records a full-page
screenshot, the horizontal overflow in CSS pixels, the number of touch targets smaller than 32 px, and any
console or page error. It exits non-zero when a layout overflows or the console reports an error, so it can
gate a release.

```bash
npm install --no-save playwright          # not a project dependency, only needed to run the audit
npx playwright install chromium
node qa/viewport-audit.mjs https://prodintel-analyst.vercel.app /tmp/qa-out
```

Environment variables:

| Variable | Purpose |
| --- | --- |
| `QA_VIEWS` | Comma-separated views to check (default `overview,ask,knowledge,research,analytics,system`). Split the run into groups when the free-tier cold start makes one pass too slow. |
| `QA_SETTLE_MS` | Wait after load before measuring, so lazy views and the count-up animation finish (default 2200). |
| `CHROME_PATH` | Use an installed Chrome instead of Playwright's bundled Chromium. |

Output is `<out>/report.json` plus one PNG per view and viewport.
