# HOME-UI-09 — Shared six-month Home chart window

## Scope
Owner requested 2026-12-31: Home Training State and 20-Minute Power cards display the same rolling six-calendar-month period ending on the current local calendar date. Use a common start/end and align month ticks where practical. Preserve existing chart semantics, peak trend construction and eligibility, hover/navigation, training-state calculation history and model state; clip display only, retaining appropriate boundary context without inventing observations. Dedicated pages and their controls remain unchanged. Update visible range labels. No storage, API or dependency changes.

## Execution
/TASK HOME-UI-09 only; register TASKS and STATUS from refreshed main, normal task branch and draft PR. HARD Analyst technical review then HARD Owner running Dev acceptance. Focused tests for common window, month-end/year rollover, sparse observations and unchanged dedicated-page ranges; browser check both Home cards. Proportional verification. No production deployment or next task without authorization.
