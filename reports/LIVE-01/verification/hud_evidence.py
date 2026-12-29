"""Produce RideWorks Live HUD evidence images under a virtual X display.

Runs the real Tk HUD against the synthetic Sauce stub and against injected
engines, then saves one PNG per required state: live, stale, offline, missing
fields and metric units. Run with, for example::

    Xvfb :99 -screen 0 3840x2160x24 &
    DISPLAY=:99 .venv/bin/python reports/LIVE-01/verification/hud_evidence.py

These images verify the HUD's rendering and state handling on Linux. They are
**not** evidence of Windows click-through, focus or real Sauce telemetry.
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import ImageGrab
import tkinter

from rideworks.live import layout, telemetry, hud
from sauce_stub import SauceStub

OUT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 3840, 2160
STRIP_HEIGHT = layout.default_height(layout.default_style()['font_size'])

FULL_FIELDS = ['power', 'power_3s', 'power_avg', 'power_np', 'work', 'hr', 'cadence',
               'speed', 'distance', 'climbing', 'gradient', 'elapsed', 'wkg', 'power_zone']


def build(selected, rider=None):
    root = tkinter.Tk()
    return hud.HudApp(selected, rider or telemetry.RiderInputs(weight_kg=77.0, units='imperial'), root=root)


def capture(name, app, render):
    """Render the real widgets once, screenshot the bottom strip, then close."""
    root = app.root

    def step():
        try:
            render(app)
            root.update_idletasks()
            root.update()
            image = ImageGrab.grab(bbox=(0, HEIGHT - STRIP_HEIGHT, WIDTH, HEIGHT))
            image.save(OUT / f'{name}.png')
            image.crop((0, 0, 1600, STRIP_HEIGHT)).save(OUT / f'{name}-crop.png')
            print(f'saved {name}.png {image.size}', flush=True)
        except Exception as error:  # keep the run going and always close
            print(f'{name} FAILED: {type(error).__name__}: {error}', flush=True)
        finally:
            root.after(150, app.quit)

    root.after(300, step)
    root.after(15000, app.quit)   # watchdog so a stuck callback cannot hang the run
    app.root.mainloop()


def sample_event():
    return {'athleteId': 42,
            'state': {'power': 224, 'heartrate': 148, 'cadence': 90, 'speed': 33.4, 'distance': 16093,
                      'climbing': 100, 'grade': 0.03, 'time': 3600},
            'stats': {'elapsedTime': 3610, 'power': {'avg': 210, 'np': 232, 'kj': 612}}}


def main():
    full = {**layout.default_layout(), 'fields': FULL_FIELDS}

    # 1. Live telemetry from the synthetic Sauce stub (the HUD's own client runs).
    stub = SauceStub(port=1080, interval=0.2).start()
    time.sleep(0.4)
    capture('hud-live', build(full).start(), lambda app: None)
    stub.stop()

    # 2. Stale (connected but telemetry stopped).
    clock = [1000.0]
    engine = telemetry.TelemetryEngine(full, clock=lambda: clock[0])
    engine.accept_event(sample_event())
    clock[0] = 1005.0
    stale, _ = engine.tick()
    capture('hud-stale', build(full), lambda app: app._render(stale))

    # 3. Offline (Sauce unreachable).
    offline, _ = engine.mark_disconnected('Sauce has no recent data.')
    capture('hud-offline', build(full), lambda app: app._render(offline))

    # 4. Missing sensors (no HR or cadence) -> dashes, never zero.
    missing, _ = telemetry.TelemetryEngine(full).accept_event(
        {'athleteId': 42, 'state': {'power': 224, 'speed': 33.0, 'distance': 1000, 'grade': 0.0},
         'stats': {'elapsedTime': 65, 'power': {'avg': 210, 'np': 232, 'kj': 4}}})
    capture('hud-missing', build({**full, 'fields': ['power', 'hr', 'cadence']}),
            lambda app: app._render(missing))

    # 5. Metric units.
    metric, _ = telemetry.TelemetryEngine(full).accept_event(sample_event())
    capture('hud-metric', build(full, telemetry.RiderInputs(weight_kg=77.0, units='metric')),
            lambda app: app._render(metric))

    print('evidence complete', flush=True)


if __name__ == '__main__':
    main()
