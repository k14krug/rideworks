"""Command-line entry point for the RideWorks Live HUD.

Usage on the Windows PC::

    python -m rideworks.live --layout C:\\path\\rideworks-live-layout.json

The HUD reads the layout file once at startup and, when ``--watch`` is given,
reloads it if it changes. An invalid reload never replaces the last valid
layout; the failure is shown in the strip instead.
"""

import argparse
import os
import sys
from pathlib import Path

from . import layout as layout_mod
from . import telemetry as telemetry_mod
from .fields import UNITS_IMPERIAL

DEFAULT_LAYOUT_FILE = 'rideworks-live-layout.json'
DEFAULT_HOTKEY = 'ctrl+alt+h'


def layout_path(explicit=None):
    if explicit:
        return Path(explicit)
    from_env = os.environ.get('RIDEWORKS_LIVE_LAYOUT')
    if from_env:
        return Path(from_env)
    return Path.cwd() / DEFAULT_LAYOUT_FILE


def load_document(path):
    """Return ``(document, error)``. ``document`` is ``None`` when unusable."""
    try:
        text = Path(path).read_text(encoding='utf-8')
    except OSError:
        return None, f'No layout file at {path}; using the built-in default.'
    try:
        return layout_mod.loads(text), None
    except layout_mod.LayoutError as error:
        return None, f'Layout file is invalid: {error}'


def rider_inputs(document):
    """Build explicit rider inputs from a validated document.

    Weight is only ever the Owner-supplied current value in the document; no
    historical weight is inferred. Zone definitions are reported as absent
    because RideWorks has no power or heart-rate zone definitions to apply.
    """
    weight = layout_mod.weight_for(document)
    note = document.get('rider', {}).get('weight_note', '')
    return telemetry_mod.RiderInputs(
        weight_kg=weight,
        units=document.get('units', UNITS_IMPERIAL),
        zone_definitions=None,
    ), note


def _watch(app, path):
    """Reload the layout file on change; keep the last valid layout on error."""
    state = {'mtime': None}

    def check():
        try:
            mtime = Path(path).stat().st_mtime
        except OSError:
            mtime = None
        if mtime != state['mtime']:
            state['mtime'] = mtime
            document, error = load_document(path)
            if document is not None:
                app.apply_layout(layout_mod.selected_layout(document))
                rider, _ = rider_inputs(document)
                app.rider = rider
                app.units = rider.units
                app.engine.set_rider(rider)
                app._last_error = None
            else:
                app.banner.configure(text=error or 'Layout reload failed')
        app.root.after(1500, check)

    app.root.after(1500, check)


def build_parser():
    parser = argparse.ArgumentParser(prog='rideworks live',
                                     description='RideWorks Live Windows HUD (read-only Sauce telemetry)')
    parser.add_argument('--layout', help=f'Layout JSON (default: ./{DEFAULT_LAYOUT_FILE})')
    parser.add_argument('--url', default=telemetry_mod.DEFAULT_URL,
                        help=f'Sauce WebSocket URL (default: {telemetry_mod.DEFAULT_URL})')
    parser.add_argument('--monitor', type=int, default=None, help='Monitor index (overrides the layout)')
    parser.add_argument('--hotkey', default=DEFAULT_HOTKEY,
                        help=f'Global show/hide hotkey (default: {DEFAULT_HOTKEY})')
    parser.add_argument('--hidden', action='store_true', help='Start hidden')
    parser.add_argument('--watch', action='store_true', help='Reload the layout file when it changes')
    parser.add_argument('--check', action='store_true',
                        help='Validate the layout file and exit without opening a window')
    parser.add_argument('--dump', action='store_true', help='Print the resolved layout and exit')
    parser.add_argument('--exit-after', type=int, default=0, metavar='MS',
                        help='Close after MS milliseconds (verification only)')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    path = layout_path(args.layout)
    document, error = load_document(path)
    if document is None:
        if args.check:
            print(error, file=sys.stderr)
            return 1
        print(error or 'Using the built-in default layout.', file=sys.stderr)
        document = layout_mod.default_document()

    if args.check:
        print(f'Valid: {path} · {len(document["layouts"])} layout(s) · selected {document["selected"]!r}')
        return 0

    selected = layout_mod.selected_layout(document)
    if args.monitor is not None:
        selected = {**selected, 'monitor': args.monitor}
    if args.dump:
        print(layout_mod.dumps({**document, 'selected': selected['name']}))
        return 0

    rider, note = rider_inputs(document)
    if rider.weight_kg is None:
        print('No current rider weight in the layout; W/kg will show as unavailable.', file=sys.stderr)

    from . import hud as hud_mod
    app = hud_mod.HudApp(selected, rider, units=rider.units, url=args.url, show=not args.hidden)
    status = app.apply_hotkey(args.hotkey) if args.hotkey else 'disabled'
    print(f"Click-through {app.status['click_through']} | Hotkey {args.hotkey} {status}", flush=True)
    print('Close this console to stop RideWorks Live.', flush=True)
    if args.watch:
        _watch(app, path)
    if args.exit_after:
        app.root.after(args.exit_after, app.root.quit)
    app.run()
    return 0


if __name__ == '__main__':  # pragma: no cover
    raise SystemExit(main())
