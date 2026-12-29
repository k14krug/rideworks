# RideWorks Live — Windows HUD setup

RideWorks Live is a small, read-only Windows strip that shows your Zwift ride data
along the bottom of the screen while the native Zwift HUD is hidden. It reads the
local telemetry API of [Sauce for Zwift](https://www.sauce.llc/products/sauce4zwift/)
and never writes to it.

## What you need

1. **Windows 10/11** with **Python 3.10+**. The installer from
   <https://www.python.org/downloads/windows/> includes `tkinter`, which the HUD
   uses. Tick *Add python.exe to PATH* during setup. The HUD has **no third-party
   Python dependencies**; it speaks the Sauce WebSocket API with the standard
   library.
2. **Sauce for Zwift** installed and running, with its local web server enabled on
   the default port **1080**. Sauce stores your Zwift/Sauce credentials itself; the
   HUD never sees them.
3. **A layout file** exported from RideWorks *Settings → RideWorks Live →
   Export*. Copy `rideworks-live-layout.json` to the Windows PC.

The RideWorks Linux server does **not** need to be running while you ride.

## Run it

From the repository's `tools\live` folder:

```bat
live-hud.cmd --layout C:\RideWorks\rideworks-live-layout.json
```

Options:

| Option | Meaning |
| --- | --- |
| `--layout PATH` | Layout JSON to load (default `.\rideworks-live-layout.json`). |
| `--hidden` | Start hidden; reveal with the hotkey. |
| `--watch` | Reload the layout file when it changes (an invalid file keeps the last good layout). |
| `--monitor N` | Target monitor index (0 = primary). |
| `--hotkey SPEC` | Show/hide hotkey, default `ctrl+alt+h`. |
| `--check` | Validate the layout file and exit. |
| `--dump` | Print the resolved layout and exit. |

You can also run it directly:

```bat
python -m rideworks.live --layout C:\RideWorks\rideworks-live-layout.json
```

## Show / hide

Press **Ctrl+Alt+H** to show or hide the strip, even while Zwift has focus. If
another program already owns that shortcut, the HUD reports the conflict in the
console and you can choose a different `--hotkey`. **Esc** (or **H**) hides the
strip only while it has focus.

## Leaving and restoring clicks

The strip is click-through: mouse clicks pass to the window underneath, and it
does not take focus, so normal Zwift interaction is unaffected. Because of that,
the strip's own controls are not clickable during a ride. To stop the HUD, close
it from the console window (Ctrl+C) or from the Task Manager.

If you need to interact with the strip, start it with `--hidden` and reveal it only
when you are not riding, or run a second copy without click-through for setup.

## Known limitations (verify on your PC)

* **Exclusive fullscreen** is not supported: a true exclusive-fullscreen game
  surface is drawn over topmost windows. Use **borderless/windowed** Zwift. The
  task requires documenting this rather than promising it.
* **Click-through and no-focus-stealing** use the Win32 extended window styles
  `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`. They
  are best-effort and are **not verified on your machine** by the automated tests
  (which run on Linux). Confirm once with Zwift borderless.
* **Multi-monitor / DPI**: the strip is placed on the monitor named by the layout.
  Mixed-DPI setups may place it slightly off; adjust with `--monitor` and the
  layout's monitor index if needed.
* The strip does not scale its own DPI beyond what Tk reports; if text looks small
  on a high-DPI display, increase the layout font size.

## Verified vs unverified

The automated suite verifies layout validation, telemetry parsing, freshness and
derived calculations, the render model, and the HUD's widget rendering under a
virtual X display. It **cannot** verify Windows click-through, focus behaviour, or
real Sauce/Zwift telemetry. Those remain for an actual ride (see
`reports/LIVE-01/implementation.md`).
