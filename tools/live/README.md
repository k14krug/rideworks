# RideWorks Live — Windows HUD setup

RideWorks Live is a small, read-only Windows strip that shows your Zwift ride data
along the bottom of the screen while the native Zwift HUD is hidden. It reads the
local telemetry API of [Sauce for Zwift](https://www.sauce.llc/products/sauce4zwift/)
and never writes to it.

## What you need

1. **Windows 10/11** with **Python 3.10+**. The installer from
   <https://www.python.org/downloads/windows/> includes `tkinter`, which the HUD
   uses. Tick *Add python.exe to PATH* during setup. When running from the full
   checkout, install its dependencies with `python -m pip install .` from the
   checkout root. The separately prepared standalone test bundle contains only
   the HUD and does not require third-party Python packages.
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

## Show, hide and stop

Keep the native Zwift HUD visible during initial testing. Check the console for
click-through and hotkey status. Use **Ctrl+Alt+H** to toggle both layers when
registration succeeds. Close the console to stop. For a bounded test add
`--exit-after 90000` to close the strip after 90 seconds.

## Windows behavior and limits

The strip uses the bottom of the selected monitor's work area above the taskbar.
The background follows the layout opacity while the text stays solid. Use
distinct text and background colors because Windows keys out the background
color. Both layers are topmost and pass clicks through. Use windowed or
borderless Zwift. Exclusive fullscreen is unsupported.

See `reports/LIVE-01/implementation.md` for Windows evidence and outstanding
ride checks. The original downloaded proof of concept predates these fixes.
