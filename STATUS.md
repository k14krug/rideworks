# STATUS.md

**Product:** RideWorks.
**Current task:** LIVE-01 — RideWorks Live customizable Zwift HUD.
**State:** `in_progress` — HARD Analyst technical review; initial Windows proof-of-concept authorized before final technical acceptance; Windows ride/Dev acceptance pending.
**Branch:** `task/live-01-zwift-hud`.
**PR:** [#71](https://github.com/k14krug/rideworks/pull/71) (draft).
**Verification:** Windows HUD rendered live Sauce values above the taskbar. Native hit tests reached Zwift and the taskbar. Both displays and programmatic hide/show checked. Windows focused suite had 44 passes, two Settings errors and one platform skip. See the [implementation report](reports/LIVE-01/implementation.md).
**Next action:** Confirm physical input, startup focus and Ctrl+Alt+H outside the sandbox. Bryce to review Windows evidence and outstanding source freshness. No merge or deployment.
