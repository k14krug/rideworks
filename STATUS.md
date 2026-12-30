# STATUS.md

**Product:** RideWorks.
**Current task:** PERF-01 — 20-minute Peak trend.
**State:** `blocked` — Analyst clarification required for date-only interpolation and range boundaries; see #72.
**Branch:** `task/perf-01-peak-trend`.
**PR:** #73 (draft, blocked).
**Verification:** Synthetic chord-boundary calculation documented in [PERF-01 report](reports/PERF-01/implementation.md); implementation not started.
**Next action:** Analyst to resolve #72 and update [PERF-01](docs/tasks/PERF-01.md) as needed before implementation resumes. No merge or production deployment authorized.
**Prior HUD task:** LIVE-01 discontinued by Owner; PR #71 closed unmerged. Do not resume without explicit Owner authorization.
**Previous accepted task:** SEG-02 done; PR #70 merged as `38a16be`. Owner-approved production cutover remains unverified; verified backup before schema migration and read-only smoke check before Sync/import remain required. No host action performed here.
