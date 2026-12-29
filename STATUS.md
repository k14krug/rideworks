# STATUS.md

**Product:** RideWorks.
**Current task:** LIVE-01 — RideWorks Live customizable Zwift HUD.
**State:** `ready_for_review` — HARD Analyst technical review; initial Windows proof-of-concept authorized before final technical acceptance; Windows ride/Dev acceptance pending.
**Branch:** `task/live-01-zwift-hud`.
**PR:** [#71](https://github.com/k14krug/rideworks/pull/71) (draft).
**Verification:** 734 Python tests previously passed; focused HUD suite passes 45 tests under Xvfb. The first Windows proof-of-concept did not show an overlay, and the Owner reported that the shortcut had no apparent effect. The console's platform warning can be misleading. Windows click-through/focus and live telemetry remain unverified. See the [implementation report](reports/LIVE-01/implementation.md).
**Next action:** Isolate whether the overlay appears on the Windows desktop; HARD Analyst technical review remains required, including source-sample freshness and background opacity. No production deployment authorized for LIVE-01.
