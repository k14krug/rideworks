# PERF-01 implementation

## Result

The shared Peak trend calculation retains each Los Angeles calendar month's
winner and inserts a straight-line ceiling between consecutive monthly winners.
Missing months break the series. Raw-watt ties use the existing earliest
source-date/Activity-ID rule. Date-only results use noon on their source date
solely as a chart coordinate; partial range boundaries include their local
calendar dates, and the UI labels their timezone unknown. This implements the
Analyst clarification for #72 without claiming a recorded instant.

Home and 20-Minute History consume the same calculation and padded Peak trend
domain. All four history views fit Trend-only values; Trend + rides retains the
zero-based evidence scale. Home links to 1-year Peak trend and supports vertex
inspection. Eligibility, source selection, persisted power, and Power Curve
calculations were not changed.

## Verification

Synthetic fixtures only; no personal source data, database, or screenshots
were committed or used. The following commands passed:

```bash
PYTHONPATH=tests .venv/bin/python -m unittest tests.test_rideworks_performance_view tests.test_home_trends tests.test_rideworks_performance tests.test_rideworks_dashboard
.venv/bin/python -m unittest discover -s tests
node --check rideworks/static/performance.js
node --check rideworks/static/home.js
node --check tools/verify_perf_01_browser.js
git diff --check
```

The full regression run passed 696 tests. Focused tests cover true dates,
monthly anchors, intermediate ceiling violations, gaps, ties and coincident
coordinates, Los Angeles/DST date-only boundaries, flat/empty domains, and
fixed-as-of Home/history series parity. Pylance reported no Python syntax
errors in the four changed application modules.

Browser acceptance used the existing synthetic preview generator and installed
Chromium. To reproduce, choose a new disposable data directory and use a
Playwright CLI configuration for the local Chromium executable:

```bash
PYTHONPATH=.venv/lib/python3.10/site-packages .venv/bin/python tools/preview_home.py --perf-01-peaks --data-dir "$DATA_DIR"
PYTHONPATH=.venv/lib/python3.10/site-packages .venv/bin/python -m rideworks --data-dir "$DATA_DIR" serve --port 18822
npx --offline --yes --package @playwright/cli playwright-cli -s=perf01 open http://127.0.0.1:18822/performance --config="$PLAYWRIGHT_CONFIG"
npx --offline --yes --package @playwright/cli playwright-cli -s=perf01 run-code --filename tools/verify_perf_01_browser.js
npx --offline --yes --package @playwright/cli playwright-cli -s=perf01 close
```

The browser check passed all four Trend-only/Trend + rides scale toggles and
restoration, shared-series/domain parity, source disclosure, keyboard and
hover inspection, activity navigation, Home's direct history link, and
1440/390/320 px layout. Manual browser checks also exercised pointer clicks
on both charts. No browser errors were observed.

## Owner hover refinement

Home and 20-Minute History show only watts and an MM/DD/YY date beside the
cursor. Known instants use the Los Angeles date; unknown-timezone results use
their source date. Home vertices retain accessible full labels and activity
links. History shows selected-result provenance for keyboard inspection rather
than updating the below-chart readout on hover; clicking or pressing Enter
opens the activity.

Verification used the synthetic fixture and existing browser script above.
All 696 regression tests, 78 focused tests, JavaScript syntax checks, Pylance
syntax checks for the changed Python modules, and Chromium checks passed.
Browser checks covered both tooltips, date-only and Los Angeles day boundaries,
click and keyboard navigation, source disclosure, axis toggles, and
1440/390/320 px layouts. A separate local Dev-history snapshot was prepared for
Owner preview; no personal data or snapshot was committed.

## Gates

The Analyst recorded technical acceptance and Owner running-Dev acceptance on
PR #73 on 2026-12-30. Mechanical closeout and merge are authorized; production
deployment remains held until separately authorized.
