# LIVE-01 — RideWorks Live implementation report

RideWorks Live is a small, read-only Windows HUD that shows Zwift ride data in a
customizable bottom-edge strip while the native Zwift HUD is hidden. It consumes
the local telemetry API of [Sauce for Zwift](https://www.sauce.llc/products/sauce4zwift/)
and never writes to it. Layouts are edited in the existing RideWorks Settings,
exported as one JSON document, and loaded locally by the HUD.

Branch `task/live-01-zwift-hud`. Allowed Invocation `/TASK only`. This stops at
the **HARD — Analyst technical review** gate; the **HARD — Owner Windows ride /
Dev acceptance** gate remains open, and no production deployment is authorized.

## Windows follow-up on the rider PC, 2026-12-29

This section supersedes the initial Windows findings below. Python 3.12.10,
Tk and a checkout-local virtual environment with the declared dependencies
were used. The original downloaded launcher still runs old code.

* A timed opaque strip away from the taskbar painted correctly. The old style
  helper set the extended style to zero to read it, then enabled layering
  without initializing alpha. A probe observed alpha zero. Full monitor bounds
  also put the strip over the taskbar. These defects explain the symptoms
  plausibly. The original taskbar hang was not deliberately replayed.
* Read styles without clearing them. Use a color-keyed topmost text layer
  above a separate topmost backdrop with the requested alpha. Both pass
  clicks through. Use pixel font sizes and the work area. Stop on failure
  to obtain bounds or apply input styles. Tk could activate its first wrapper
  even while withdrawn. Release it before display. A momentary activation
  during creation remains possible.
* With Zwift running, the installed Sauce endpoint acknowledged the subscription
  and supplied ride events. One sample had eight distinct world times in
  12.08 seconds. A local screen crop showed the live strip with zero power,
  speed and cadence, distance, gradient, average power and advancing elapsed
  time. This is a short connection and display test. It does not validate
  sensor accuracy, freshness, all fields or sustained performance.
* At 150% scaling the primary strip occupied logical y=1312..1392, above
  the 1440 desktop edge. The left display used x=-2560 and bottom y=1627.
  Checked opacity 0.65 and an opaque backdrop. WindowFromPoint and GetAncestor
  resolved through the strip to Zwift and separately to Shell_TrayWnd below.
  Foreground handle matched before and after startup and programmatic
  hide/show in the final probes. No private captures or telemetry committed.
* The listener now waits for registration and prints the Windows error.
  RegisterHotKey returned access denied in the Codex sandbox. Test Ctrl+Alt+H
  outside that sandbox. Confirm physical taskbar and Zwift clicks, startup
  focus, readability, both window modes and sustained riding before acceptance.
  Preserve the native Zwift HUD for these tests.
* From the checkout with the virtual environment active, run
  `python -m rideworks.live --layout reports/LIVE-01/example-layout.json --exit-after 90000`.
  Close the console for immediate termination. A 3500 ms timed exit and
  `--check` passed. `python -m unittest discover -s tests -p test_live_hud.py`
  ran 47 tests with 44 passes including real Windows widgets and delayed
  registration, one non-Windows skip and two errors in server Settings paths.
  Preview imports fcntl via home/web/strava. Storage opens a directory for
  fsync, denied on Windows. Neither path runs in the desktop HUD. Linux
  environments and server code were left alone. Full regression results
  below are historical.

## Technology, dependencies and licenses

* **HUD technology:** Python 3 + Tkinter with Win32 window-style calls through
  `ctypes` (`WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE |
  WS_EX_TOOLWINDOW`, and `RegisterHotKey`). Approved by the Analyst clarification
  (2026-12-29) conditional on real Windows click-through/no-focus verification.
* **Runtime dependencies:** none added to the application. Tkinter ships with
  the Windows python.org distribution; the Sauce WebSocket client uses the
  standard library. The full checkout imports the parent `rideworks` package and
  therefore needs its declared Python dependencies. The separate standalone
  test bundle uses a minimal parent package and needs only Python 3.10+ with
  Tkinter; it does not use the Linux `.venv`.
* **Sauce for Zwift:** GPL-3.0. RideWorks does not copy, link or derive from its
  code; it only reads the documented local WebSocket API, so no GPL obligation
  attaches to RideWorks under the usual separate-program reading (not legal
  advice). No Sauce code or mods are vendored.
* **`sauce4zwift-python-client`:** read only for the subscription message shape;
  not installed or copied.
* **Exact reference pinned:** `SauceLLC/sauce4zwift` `main` commit
  `c06ca7881c09069a988b87fc8fedc5cc8da2d0d2` (re-checked 2026-12-29; unchanged).

## Sauce API verification

Verified against the pinned source, not a live Sauce install:

| Fact | Source |
| --- | --- |
| Live WebSocket path `/api/ws/events`; default `127.0.0.1:1080` | `src/webserver.mjs:260`, `:585` |
| Subscribe request `{type:"request",uid,data:{method:"subscribe",arg:{event,subId,source,options}}}` | `src/webserver.mjs:120-137` |
| Ack echoes request `uid`; events carry `uid = subId` | `src/webserver.mjs:31-50, 135` |
| Each event is pushed as **three fragmented frames** (`fin=false,false,true`) | `src/webserver.mjs:171-174` |
| No local API token on the HTTP/WS routes | `src/webserver.mjs:393-404` |
| `athlete/watching/v2` resources: `state`, `athlete`, `stats` | `src/stats.mjs:958-975, 4461-4521` |
| `state` is `null` ~15 s after the last sample | `src/stats.mjs:4289-4350` |
| Private events can null `athlete.ftp` | `src/stats.mjs:2460-2462` |
| `state.speed` is km/h; `grade` is a fraction; `distance`/`climbing` in metres | `src/zwift.mjs:353-370`, `src/stats.mjs:3274-3292` |
| Sauce has no 3-second power; configured periods are 5/15/60/300/1200/3600 s | `src/stats.mjs:22, 94-111` |

The client subscribes to `athlete/watching/v2` with resources `state`, `athlete`
and `stats`, treats the ack (`uid == requestUid`) separately from events
(`uid == subId`), and reassembles the three-frame messages before parsing. Sauce
only sends masked-free server frames; a masked frame or reserved bit is rejected.

## Field mapping, units, calculation and freshness

Field catalogue in `rideworks/live/fields.py`. Every field declares its origin:
`game` (Zwift via Sauce), `sauce` (Sauce-calculated) or `derived` (RideWorks).

| Field | Origin | Sauce source | Notes |
| --- | --- | --- | --- |
| Power | game | `state.power` | Current W. |
| Power 3s | derived | RideWorks rolling mean | Documented below. |
| Avg Power | sauce | `stats.power.avg` | |
| NP | sauce | `stats.power.np` | Sauce normalized power. |
| Work | sauce | `stats.power.kj` (fallback `stats.workKj`) | kJ. |
| W/kg | derived | `state.power / weight_kg` | Only with a valid current rider weight. |
| Power Zone | derived | — | **Unavailable**: no RideWorks zone definitions exist. |
| HR | game | `state.heartrate` | Hidden if ≤ 0. |
| HR Zone | derived | — | **Unavailable**: no RideWorks HR-zone definitions exist. |
| Cadence | game | `state.cadence` | rpm. |
| Speed | game | `state.speed` | km/h from Sauce; shown mph (imperial) or km/h (metric). Virtual speed. |
| Distance | game | `state.distance` | metres; shown mi or km. |
| Climbed | game | `state.climbing` | metres; shown ft or m. |
| Gradient | game | `state.grade` | Sauce fraction × 100 → %. |
| Elapsed | sauce | `stats.elapsedTime` | Session elapsed time. |
| Ride Time | game | `state.time` | Zwift ride time. |

**Units.** Imperial (mi, mph, ft) or metric (km, km/h, m), chosen in Settings and
carried in the layout document. This follows the existing RideWorks convention
(annual goal in miles, activity distances in miles).

**Three-second power.** Rolling mean of received `state.power` samples in the
half-open window `(now - 3 s, now]`, reported only when samples span at least
2 s. The current implementation timestamps arrivals but does not reject repeated
source timestamps or apply Sauce's reported age. Consequently repeated or stale
source samples can be counted as fresh. This needs Analyst technical review;
do not rely on the result for training.

**Freshness / staleness.**

* No event for > 3 s → every value is marked `stale` (orange) and a
  "Telemetry stale" banner appears; values are not silently kept as live.
* No event for > 10 s → link `disconnected`, values clear to `--`, banner shows.
* An event with no `state` → `idle` ("No ride data yet"). Continued events
  carrying old source data can appear live because source age is not enforced.
* A genuine zero (e.g. `power: 0`) is shown as `0`, distinct from `--`
  (`missing`) and `n/a` (`unavailable`).

**Missing vs unavailable.** Missing sensors show `--`; power/HR zones and a
W/kg with no valid weight show `n/a`. A field never substitutes zero for missing
input; `fields.evaluate` is covered by tests that assert this.

**Rider inputs.** Weight is a new, optional, live-only current value stored in the
layout's `rider` block (Settings → RideWorks Live → Rider inputs); it is not a
weight-history feature and does not touch historical data. Power zones and HR
zones stay unavailable because **RideWorks has no power- or heart-rate-zone
definitions anywhere** (verified by repository-wide search), which the JIT
clarification says to report rather than invent. Deferred: new HR-zone threshold
configuration.

**Offline staleness of derived values.** The exported layout carries the weight
used for W/kg and the units; it does not carry an FTP snapshot, so the HUD does
not show FTP-derived values offline. Settings states to re-export after changing
FTP or weight so the offline file is not stale.

**Session/rider isolation.** A sufficient decrease in `distance`, a decrease in
`worldTime`, or a change of `athleteId` resets the retained power samples. These
are heuristics and have not established complete session isolation.

## Layout export/import contract

One JSON document, schema `rideworks-live-layout`, version 1
(`rideworks/live/layout.py`). See `reports/LIVE-01/example-layout.json`.

```
{
  "schema": "rideworks-live-layout", "version": 1,
  "units": "imperial" | "metric",
  "selected": "<layout name>",
  "layouts": [
    {"name": "...", "fields": ["power", ...],
     "style": {"font_size": 10..120, "text_color", "value_color", "label_color",
               "background" (all #rrggbb), "background_opacity": 0..1},
     "height": derived from font_size, "monitor": 0..8}
  ],
  "rider": {"weight_kg": 20..400 | null, "weight_note": "..."}
}
```

Validation is strict and total: unknown keys, unknown fields, duplicate names,
bad colours, out-of-range numbers and non-string names all raise `LayoutError`.
Settings re-validates the document on every action; the HUD loads it once at
startup and, with `--watch`, reloads on change; an invalid reload keeps the last
valid layout and shows the error. No credentials are ever written to the document
(a test asserts the export contains no `client_secret`/`token`/`password` keys).

`height` is derived from `font_size` (`max(40, 2·font + 16)`), so a large font
cannot be clipped by a short strip. The Settings preview and the HUD render from
the same `render.RenderPlan` (field order, units, status text).

## Settings UI

`rideworks/live/settings_section.py` renders a **RideWorks Live** panel in the
existing Settings page; `rideworks/live/settings_actions.py` handles its actions.
The panel edits named layouts (add/select/rename/duplicate/delete), field order
(add/remove/move), appearance (font size, colours, opacity, monitor), units and
rider weight, previews the strip, and exports/imports the JSON document.

* Edits go through ordinary origin/nonce-checked form POSTs; the document is
  re-validated and written atomically to `data/live-layouts.json` (additive local
  file, existing `.strava-settings.json` convention; no schema change, no
  activity persistence).
* Export is a read-only `GET /settings/live/export` returning the document as an
  attachment; import accepts pasted JSON (the panel keeps the trusted-form
  boundary and cannot upload a file; a file picker fills the box client-side).
* The module Content-Security-Policy (`style-src 'self'`, `script-src 'self'`) is
  honoured: no inline styles or inline event handlers are emitted; the preview is
  styled from `static/live.js` through the CSS Object Model.

## Windows component and packaging

* `rideworks/live/hud.py` — the Tk strip (borderless, topmost, bottom-edge,
  monitor placement, event-driven refresh).
* `rideworks/live/win32.py` — guarded Win32 helpers; inert on non-Windows. Click-
  through/always-on-top/no-activate via extended window styles; global hotkey via
  `RegisterHotKey`; monitor bounds via `EnumDisplayMonitors`.
* `rideworks/live/cli.py` and `python -m rideworks.live` (also `rideworks live`)
  — options `--layout`, `--url`, `--monitor`, `--hotkey`, `--hidden`, `--watch`,
  `--check`, `--dump`.
* `tools/live/live-hud.cmd` — Windows launcher; `tools/live/README.md` — setup
  steps and limitations.

Full checkout setup on Windows: install Python 3.10+ with Tkinter and the
checkout's declared dependencies, copy an exported layout, and run
`live-hud.cmd --layout <path>`. For the initial test, a separate minimal ZIP
includes the HUD, example layout and double-click launcher without requiring a
package installation. Close its console to stop. **Ctrl+Alt+H** is intended to
show/hide the HUD but has not been verified on Windows.

## Verification

All fixtures are synthetic; no Sauce, Zwift, credentials or personal telemetry
were used.

* **Full Python suite:** `env -u DEBUG .venv/bin/python -m unittest discover -s
  tests` → 734 tests, OK (baseline 690 + 44 new).
* **Initial Windows test preparation:** added an explicit `ctypes.wintypes`
  import needed by the hotkey listener, with an isolated-import regression test;
  corrected the checkout launcher root path. The focused HUD suite passes
  45 tests under Xvfb. A standalone bundle passed a clean-Python synthetic
  WebSocket subscription, fragmented-message and HUD-rendering check on Linux.
* **New unit tests** (`tests/test_live_hud.py`, 44 with an X display, 38 without):
  layout validation/round trip; RFC6455 framing, masking and fragmentation
  reassembly; subscription shape and message classification; field formatting in
  both unit systems; 3-second power with irregular samples; missing/unavailable/
  stale/idle never becoming zero; engine link/ride state machine; session and
  rider-change reset; Sauce client subscribe→event→disconnect→reconnect; CLI
  layout load/check; atomic storage; Win32 inert behaviour and hotkey parsing;
  real Tk widget rendering on a display.
* **HUD rendering evidence (Linux, Xvfb):**
  `reports/LIVE-01/verification/hud_evidence.py` drives the real Tk HUD against
  the synthetic Sauce WebSocket server (`sauce_stub.py`, which uses the real
  three-frame push) and injected engines. Images: `hud-{live,stale,offline,
  missing,metric}.png` (+ `-crop`). Observed: live values from the socket,
  computed Power 3s, `0 kJ` and genuine `0` shown as zero, missing HR/cadence as
  `--`, `Telemetry stale` banner, `Sauce has no recent data.` offline banner with
  cleared values, and imperial vs metric units.
* **Settings browser check (Chromium):** `run-browser.js` starts a disposable
  server and runs `settings-browser.js`. 11 checks pass: default preview fields,
  add NP, reorder, save appearance (font 36 px, opacity 0.35), save weight,
  persist after reload, two layouts with switching, export (JSON attachment, no
  secret-like keys), invalid import rejected with last valid layout retained,
  valid import accepted, and no horizontal overflow at 1440 and 390 px.
  Screenshots: `live-settings-1440.png`, `live-settings-390.png`.

## Initial limitations before Windows follow-up

**Initial Windows proof-of-concept (Owner, 2026-12-29):** the launcher remained
open, but no RideWorks overlay was visible and Ctrl+Alt+H appeared to have no
effect. The console reported `unsupported: not Windows`; a simulated delayed
registration reproduces that message even when registration later succeeds,
because status is read before the listener finishes registering. The screenshot
does not establish the cause of the missing overlay or the registration outcome.
Windows acceptance and Analyst review remain open.

Verified here: layout/telemetry/render/HUD-widget behaviour on Linux, and the
Settings panel in Chromium. **Not verified (no Windows, Sauce or Zwift on this
host) — for Ken to check on the rider PC:**

1. Windows click-through and no-focus-stealing under Zwift (windowed and
   borderless). Exclusive fullscreen is **not** supported and is documented, not
   promised.
2. Live Sauce telemetry values and observed update cadence during a real ride.
3. Global hotkey show/hide while Zwift has focus, and startup/shutdown.
4. Monitor placement, DPI and multi-monitor selection on the target display.
5. Practical CPU/GPU use during a ride and no interference with Zwift.
6. Exact Sauce-installed-version field names/units (verified from pinned source
   `c06ca78`, not a live install).
7. Freshness of source samples and three-second power: repeated source timestamps
   and Sauce's reported age are not checked. Background opacity is not applied.
   Neither is suitable for acceptance on the current evidence.

The best-effort `make_click_through` function returns `ok`/`unsupported`, but
the current launcher does not print that result. Per the JIT, if click-through
or focus cannot meet normal windowed/borderless riding, that is a **HARD
Analyst** stop rather than an acceptance.

## Files changed

New: `rideworks/live/` (`__init__`, `fields`, `layout`, `render`, `telemetry`,
`ws`, `hud`, `win32`, `cli`, `storage`, `settings_section`, `settings_actions`,
`__main__`), `rideworks/static/live.js`, `tests/test_live_hud.py`,
`tools/live/live-hud.cmd`, `tools/live/README.md`, `reports/LIVE-01/`.
Modified: `rideworks/settings.py`, `rideworks/web.py`, `rideworks/__main__.py`,
`rideworks/static/style.css`, `pyproject.toml`, `TASKS.md`, `STATUS.md`.

No existing historical schema, import, analysis or deployment behavior changed;
no production access.
