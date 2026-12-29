"""Shared render model: turn a layout and a snapshot into display cells.

Both the Windows HUD (Tk) and the Settings preview (HTML) consume a
:class:`RenderPlan`, so what the Owner previews is the same ordered set of cells,
units, colours and availability labels that the ride will show. Sizing is a pure
function of the text, which keeps the two renderers in agreement without sharing
widget code.
"""

from .fields import IDLE, UNAVAILABLE, STALE

MIN_CELL_WIDTH = 64
MAX_CELL_WIDTH = 320
CELL_PADDING = 18
# Approximate advance width of the label font as a fraction of font size.
CHAR_WIDTH = 0.62


def _text_width(text, font_size):
    return round(len(text) * font_size * CHAR_WIDTH)


def cell_weight(cell, font_size):
    """Return a sensible share width (px) for one cell."""
    label = cell['label']
    value = cell['value'] if cell['value'] is not None else '--'
    unit = cell.get('unit') or ''
    body = f'{label} {value} {unit}'.strip()
    return max(MIN_CELL_WIDTH, min(MAX_CELL_WIDTH, _text_width(body, font_size) + CELL_PADDING))


def status_text(cell):
    """A short, unmistakable marker for a cell that is not a live number."""
    if cell['state'] == STALE:
        return 'stale'
    if cell['state'] == UNAVAILABLE:
        return 'n/a'
    if cell['state'] == IDLE:
        return '--'
    if cell['value'] is None:
        return '--'
    return ''


class RenderPlan:
    def __init__(self, layout, snapshot, units):
        self.layout = layout
        self.snapshot = snapshot
        self.units = units
        self.style = layout['style']
        self.height = layout['height']
        self.font_size = layout['style']['font_size']
        self.cells = list(snapshot.cells)
        self.weights = [cell_weight(cell, self.font_size) for cell in self.cells]
        self.total_weight = sum(self.weights) or 1

    @property
    def banner(self):
        """A one-line status when the link/ride is not simply live."""
        snap = self.snapshot
        if snap.link == 'connected' and snap.ride == 'live':
            return ''
        if snap.ride == 'stale':
            return 'Telemetry stale'
        if snap.link == 'connecting':
            return 'Connecting to Sauce…'
        if snap.link == 'disconnected':
            return snap.detail or 'Sauce offline'
        if snap.ride == 'idle':
            return snap.detail or 'No ride data'
        return snap.detail or ''

    def widths(self, total_px):
        """Distribute available pixels across cells by weight."""
        result = []
        remaining = max(0, total_px)
        for index, weight in enumerate(self.weights):
            if index == len(self.weights) - 1:
                result.append(max(MIN_CELL_WIDTH, remaining))
            else:
                share = round(total_px * weight / self.total_weight)
                result.append(max(MIN_CELL_WIDTH, share))
                remaining -= share
        return result


def plan(layout, snapshot, units):
    return RenderPlan(layout, snapshot, units)

