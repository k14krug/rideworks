# MILE-01 — Mileage by Year

## Result

The new `/mileage` page uses the existing cycling-distance selection,
browser-calendar aggregation and goal arithmetic. It provides a full-year
cumulative chart with selectable recorded years, a current-year summary and an
annual history table. Recorded totals and unavailable distances are labeled;
prior-year lines stop at the last recorded distance rather than asserting
complete coverage. Home retains its compact three-year chart and links to the
new page.

The annual goal editor moved from Settings to Mileage by Year. Historical,
current and next-year explicit goals use the existing validation, storage and
POST protections. An absent year inherits the most recent earlier explicit
goal at read time; future goals are excluded and inherited values are labeled
without writing extra rows. Clearing an explicit target may reveal an earlier
inherited target. The pre-existing Settings POST endpoint remains supported
for existing callers, but Settings no longer displays the editor.

## Verification

Synthetic data only; no private activity data was committed.

```bash
PYTHONPATH=tests .venv/bin/python -m unittest tests.test_rideworks_dashboard tests.test_rideworks_calendar_defaults tests.test_home_trends tests.test_rideworks_proxy
.venv/bin/python -m unittest discover -s tests
node --check rideworks/static/settings.js
node --check tools/verify_mile_01_browser.js
git diff --check
```

The full regression run passed 699 tests; a subsequently added missing-versus-
zero case was included in the final 68-test focused run. Tests cover three-year
rollover, leap alignment, inherited/explicit/future/unset goals, no automatic
goal writes, existing-goal preservation, page/Home mileage and weekly pace
parity, partial evidence, the full-year axis and the current-year as-of cutoff.
Pylance found no syntax errors in the changed application Python modules.

The focused Chromium check passed navigation, Home compactness, full-year and
historical selection, inherited and explicit goals, next-year save, invalid
input, Settings removal and 1440/390/320 px layouts. Reproduce with a new
disposable directory and an existing local Chromium Playwright configuration:

```bash
PYTHONPATH=.venv/lib/python3.10/site-packages .venv/bin/python tools/preview_home.py --mile-01-years --data-dir "$DATA_DIR"
PYTHONPATH=.venv/lib/python3.10/site-packages .venv/bin/python -m rideworks --data-dir "$DATA_DIR" serve --port 18822
npx --offline --yes --package @playwright/cli playwright-cli -s=mile01 open http://127.0.0.1:18822/ --config="$PLAYWRIGHT_CONFIG"
npx --offline --yes --package @playwright/cli playwright-cli -s=mile01 run-code --filename tools/verify_mile_01_browser.js
npx --offline --yes --package @playwright/cli playwright-cli -s=mile01 close
```

## Owner comparison-year refinement

The chosen comparison years are saved locally in the current browser and
restored when returning to Mileage by Year, including after a browser restart.
Explicit comparison URLs retain precedence without overwriting the saved
selection. Empty selections are retained; unavailable years and browser
storage failures are reported. This adds no server-side preference or schema.

The 44-test focused dashboard/calendar suite and JavaScript syntax checks
passed. Synthetic Chromium checks covered revisits, reloads, a new tab,
explicit URLs, empty and unavailable selections, storage failure, and a real
browser restart with a disposable persistent profile. A focused test also
verified a selection of 22 recorded years.

## Owner chart-width refinement

The full-year chart now uses the available card width while preserving its
calendar alignment and compact Home chart. On narrow screens the chart remains
readable in its horizontal scroll area. The 44-test focused dashboard/calendar
suite passed, including a full-year leap/common-year alignment check. Synthetic
Chromium checks verified that the plot fills at least 90% of the card at 1440
and 1920 px, and scrolls without page overflow at 390 and 320 px.

## Owner sidebar and Power terminology refinements

The sidebar now shows Mileage and initially opened Power views in a
click-activated flyout; the later hover refinement is described below.
The Power section, Home card and related links and breadcrumb use consistent
Power labels; existing URLs and calculations remain unchanged. The native
disclosure remains available without JavaScript.

The 17 directly affected Python tests passed. A synthetic Chromium run passed
160 checks across desktop and narrow layouts, including pointer movement,
outside dismissal, keyboard and touch, view switching, and no-JavaScript
navigation. JavaScript syntax and Pylance syntax checks passed.

A broader 53-test focused run had one unrelated date-sensitive failure:
`test_goal_only_in_mileage_and_no_native_mileage_tooltips` expects a weekly pace
on December 31, when the existing goal calculation correctly returns no
remaining weekly pace. The other 52 tests passed. No goal logic was changed.

## Owner mileage chart styling

The Home and full-year charts now connect recorded cumulative observations with
rounded straight segments. Shared year colors remain stable as comparisons
change; the current year is emphasized. Rounded, padded axes retain a zero
baseline for the full-year view and a useful Home zoom. Recorded endpoint
tooltips, mileage totals and calendar windows remain unchanged.

The 35-test focused calendar, mileage, Home and navigation run passed.
Synthetic Chromium checks verified four distinct year colors, matching Home
and full-page colors, stable colors after selection changes, axis ticks,
recorded endpoint hover and keyboard values, and desktop/mobile layouts.
Four colors also rendered without JavaScript; a 100-year synthetic check found
100 distinct RGB values. Both charts were visually inspected with synthetic
data; CSP remains enforced.

## Owner Power hover and annual-goal refinements

Power now opens immediately on pointer hover and remains open across the
trigger and flyout. Click, keyboard, touch, outside dismissal, Escape and the
native no-JavaScript disclosure remain available.

The goal editor saves its visible year and target together, with explicit or
inherited state updated for the selected year. The clear action identifies and
targets its selected explicit year. Without JavaScript, the loaded state and
clear button identify their year and the target must be entered before saving.
Annual History includes explicit goal-only years with dashes for unavailable
mileage and achievement; it does not add inherited-only future years.

Focused verification passed 26 mileage, goal, calendar and Home-chart tests,
and 180 synthetic browser navigation checks across desktop and narrow
viewports. Synthetic browser checks also covered goal changes, reload,
historical and future history rows, inheritance, validation, clearing and
no-JavaScript saves. A separate writable copy of the Dev review snapshot
confirmed historical and next-year saves after reload and unchanged earlier
goals. The previous 2027 goal was present in the original review snapshot,
which was not modified by these checks. Pylance and JavaScript syntax checks
passed.

The reported year-end failure predates MILE-01: at `a16f203`, the existing
test unconditionally expected weekly pace, while `needed_weekly` returned
`None` on December 31 with remaining mileage and Home rendered “Year ended;
weekly goal pace unavailable.” The existing year-end goal-state test passes;
no unrelated goal logic or test expectation was changed.

## Owner Training State hover refinement

The Training State hover now shows only the hovered day's Fitness and recorded
ride names. Clicking or tapping a single-ride date opens its activity; a date
with multiple rides offers accessible activity links; a date without a ride
does nothing. Drag and keyboard date selection, the date input, chart series
and selected-day details remain available. Enter or Space activates the
selected date's ride or activity choice.

The 44 focused Training State and Home-trend Python tests passed. A synthetic
Chromium check passed 57 assertions covering exact hover values and names,
zero/one/multiple rides, activity routes, drag, keyboard, touch, chart controls,
dismissal and scrolling. Synthetic hover and choice presentation were visually
inspected; JavaScript and Pylance syntax checks passed.

The separately approved Power destinations and individual headings are
addressed below.

## Owner Power destinations and headings

The Power flyout now links to 20-Minute History, Power Curve and FTP. Each
destination has its own heading and browser title, including when switching
between history and curve without a page reload or navigating back. The
redundant FTP link on the 20-minute page was removed; FTP functionality, URLs
and Home terminology are unchanged.

The 19 focused navigation and FTP tests passed. Synthetic Chromium passed
284 checks for all three destinations across desktop and narrow viewports,
including hover, click, keyboard, touch, browser history and no-JavaScript
navigation. JavaScript and Pylance syntax checks passed.

## Owner Activities best 20-minute power column

Activities now shows Best 20m Pwr immediately after Activity avg Pwr. It reuses
the current persisted Performance results already read for the page-wide
freshness banner, including the same eligibility, rounding and stale-result
checks; it does not recalculate or load power streams. Ineligible, missing and
stale results display a dash.

The 52 focused Activities and Performance tests passed, including eligible,
zero-watt, short, missing-power, stale and API eligibility cases, and existing
filter, sort and pagination tests. Synthetic Chromium checks confirmed desktop
column alignment, API values, unavailable values, narrow-screen labels,
filtering and activity navigation. Pylance syntax and signature checks passed.

## Gates and limitations

The Owner reports Analyst technical acceptance and confirms Owner acceptance on
2026-12-31. The chart intentionally labels source-history coverage as potentially
incomplete; no live data changes, sync, schema migration or production
deployment were performed.
