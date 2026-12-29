"""RideWorks Live: a read-only Windows HUD driven by Sauce for Zwift telemetry.

The package is deliberately import-safe on any platform: only :mod:`rideworks.live.hud`
touches Tk, and only :mod:`rideworks.live.win32` touches the Windows API. Layout
validation, telemetry parsing and the render model are pure and unit-testable.
"""
