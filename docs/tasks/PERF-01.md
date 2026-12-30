# PERF-01 — 20-minute Peak trend

## Purpose and background
Owner handoff, 2026-12-30: add Peak trend to 20-Minute History and use the identical series on Home 20-minute Performance. This supersedes the earlier Home rolling-42-day presentation only; preserve the existing trusted 20-minute metric and eligibility.

## Requirements Used
- AGENTS.md; docs/PRODUCT_REQUIREMENTS.md (PR-001, PR-004, PR-006, PR-008, PR-010, PR-012, PERF-001 and dashboard requirements).
- docs/tasks/P2-03.md and docs/PHASE_2_ACCEPTANCE.md (trusted history); docs/tasks/HOME-UI-02.md (Home card); docs/tasks/FTP-01.md (existing history interaction); docs/tasks/PC-04.md (preserve strict 20-minute results).
- Owner handoff reproduced in the requirements below takes precedence over older presentation decisions.

## Execution Control
Allowed Invocation: `/TASK only`
Use normal Dev task branch and draft PR. One implementation unit, followed by HARD — Analyst technical review and HARD — Owner running Dev visual/interaction acceptance. No merge before both gates; production deployment separately authorized. LIVE-01 remains discontinued.

## Scope and required implementation
- Add Peak trend alongside Rolling 42-day, Monthly best and Yearly best; default to Peak trend. Monthly best otherwise unchanged, except shared axis behavior below. Preserve existing range/evidence controls, eligibility, source selection, provenance and strict 20-minute calculations.
- Group eligible rides in the selected range into calendar months in America/Los_Angeles. For known instants use actual ride timestamp and correct local calendar month, including DST. Preserve unknown-timezone rides using their source date, explicitly labeled timezone unknown; do not invent an instant. Date-only plotting coordinates must not be represented as known timestamps.
- Select each month's best eligible ride. Plot at actual ride timestamp when known. Preserve every monthly winner as a vertex. Between consecutive winners insert intermediate eligible rides as necessary to form an upper envelope: no intervening eligible ride may lie above a connecting segment. Do not use one global hull that removes monthly winners. Real down months remain visible. Use straight segments, not smoothing that changes the envelope. Use deterministic tie handling consistent with existing behavior where available; document it. For coincident plotting coordinates retain winner/provenance and avoid division by zero; do not fabricate times. If existing data representation makes these requirements materially incompatible, stop and report.
- Break the line across months with no eligible rides. Each uninterrupted run starts and ends at its first and last monthly winners; no extension to tail rides. A single winner remains inspectable.
- Every vertex (monthly winner or inserted ride) supports click, hover and keyboard provenance inspection: date/time (date only and timezone unknown when appropriate), title, watts and activity link. Preserve existing source/provenance disclosures.
- In Trend only, tightly fit y-axis to visible line values in all four view modes, with readable padding and ticks. Handle flat/single-point and empty ranges honestly. In Trend + rides retain existing scale or padded scale covering rides and trend, preserving low-power context. Restore correct scale on toggling and range/mode changes.
- Home uses the same Peak trend series for last 12 months, defaults to Trend only, tight scale. Share series calculation and range/as-of semantics with full view; avoid separate approximations. Home supports per-vertex mouse and keyboard inspection and links directly to 1-year Peak trend view. Keep card free of instructional text; retain concise numeric/date metadata and View Performance navigation. Preserve unrelated Home cards.

## Non-goals and inputs
No changes to eligibility, power calculation, source priority, historical records, FTP, other Power Curve views, schema, imports, sync, HUD or production. Use existing eligible history and synthetic fixtures. No private activity records, screenshots, databases, credentials or source archives in Git. Read-only local Dev checks as useful. Counts 1,079 total / 143 one-year are illustrative Dec 30 snapshots, never permanent assertions.

## Verification and acceptance
- Synthetic fixtures with actual ride dates/times (including month boundaries, DST and unknown timezone), multiple rides per month, ties, intermediate chord violations, monthly winners that a global hull would discard, empty-month breaks, single-month runs, and tail rides. Assert every monthly winner retained, no intervening eligible ride above any segment within each run, correct endpoints, no bridge over empty months, no invented timestamps. Test eligibility/filtering and range boundaries using dynamic counts or fixtures.
- Verify all four modes' Trend only axis fits visible line; Trend + rides includes low-power evidence and restores scale on toggles; range changes, empty/flat/single-point states. Monthly best values and existing modes otherwise unchanged.
- Verify Home/full-view series vertices, breaks, provenance and tight axis behavior for identical range and fixed as-of time; Home direct navigation selects 1-year Peak trend. Check click, hover, keyboard focus/inspection and activity links for both monthly and intermediate vertices on both surfaces. Verify readable desktop/mobile rendering and no instructional text on Home.
- Run focused tests, full regression suite and browser interaction checks. Preserve existing trusted 20-minute results and source/eligibility rules, unrelated views and data. Record actual results and any unverified checks in reports/PERF-01/implementation.md; update TASKS.md and STATUS.md per lifecycle, push draft PR for Analyst review. Owner then reviews running Dev app. No claim of acceptance before gates.

## Stop and report
Follow AGENTS.md mandatory stops. In particular stop for material ambiguity in source-date handling, eligibility, range/as-of semantics or conflicting provenance; any required schema/data mutation or scope expansion; verification failures suggesting a design or analytical problem. Fix ordinary implementation defects within scope. No production action.

## Analyst clarification — 2026-12-30 (issue #72)
For unknown-timezone/date-only rides, use noon on the source calendar date on the America/Los_Angeles chart axis solely as a plotting/interpolation coordinate, not a recorded instant. Preserve original date and unknown-timezone provenance; never display the synthetic time as actual. Include date-only rides by inclusive local calendar dates at range start and as-of end, even for partial-day boundaries. The envelope guarantee applies to plotted coordinates, not every hypothetical actual instant. This resolves the reported ambiguity and authorizes continuation on the existing branch/PR #73. Use straightforward synthetic checks; do not expand testing into exhaustive hypothetical time permutations. Ordinary low-impact presentation edge cases may be resolved pragmatically within these rules; stop only for material changes to behavior, eligibility, data or scope. Existing acceptance gates remain.
