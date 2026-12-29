# STATUS.md

**Product:** RideWorks.
**Current task:** LIVE-01 — RideWorks Live customizable Zwift HUD.
**State:** `ready_for_review` — HARD Analyst technical review; initial Windows proof-of-concept authorized before final technical acceptance; Windows ride/Dev acceptance pending.
**Branch:** `task/live-01-zwift-hud`.
**PR:** [#71](https://github.com/k14krug/rideworks/pull/71) (draft).
**Verification:** 734 Python tests previously passed; focused HUD suite now passes 45 tests under Xvfb. A standalone bundle rendered synthetic telemetry after a verified masked subscription. Windows click-through/focus, real Sauce telemetry and a live ride are **unverified** here. See the [implementation report](reports/LIVE-01/implementation.md).
**Next action:** Initial Windows proof-of-concept and HARD Analyst technical review; source-sample freshness and background opacity require review. No production deployment authorized for LIVE-01.
