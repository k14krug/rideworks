"""Server-rendered Settings section for RideWorks Live layouts.

The panel is edited entirely with small HTML forms; JavaScript only does local,
cosmetic work (ordering, colour sync, export link). The authoritative document is
always re-validated on the server by :mod:`rideworks.live.layout`, so a tampered
or stale form cannot persist a broken layout.

Saving a layout writes the *same* JSON document that ``Export`` downloads and the
HUD reads, so what Settings shows is what the HUD runs.
"""

from html import escape

from . import fields as fld
from . import layout as layout_mod
from .fields import UNITS_IMPERIAL, UNITS_METRIC


def _option(value, text, *, selected=False):
    mark = ' selected' if selected else ''
    return f'<option value="{escape(value, quote=True)}"{mark}>{escape(text)}</option>'


def sample_snapshot(layout, document):
    """A representative, clearly-labeled preview snapshot (not a real ride)."""
    from .telemetry import TelemetryEngine
    engine = TelemetryEngine(layout)
    # A fixed synthetic sample so the preview shows units and formatting.
    state = {'power': 232, 'heartrate': 148, 'cadence': 91, 'speed': 34.6,
             'distance': 18400.0, 'climbing': 96, 'grade': 0.031, 'time': 2712}
    stats = {'power': {'avg': 214, 'np': 238, 'kj': 612}, 'elapsedTime': 2880}
    snapshot, _ = engine.accept_event({'athleteId': None, 'state': state, 'stats': stats,
                                       'athlete': {'weight': 77, 'ftp': 186}})
    return snapshot


def preview_html(layout, document):
    """Render a CSP-safe HTML approximation of the strip plus its style data.

    No inline ``style`` attributes are emitted: the module Content-Security-Policy
    is ``style-src 'self'`` (and ``script-src 'self'``), so the live preview is
    driven from ``static/live.js`` through the CSS Object Model using the JSON in
    the ``live-preview-data`` block.
    """
    from ..home import safe_json
    from .render import plan, status_text
    snapshot = sample_snapshot(layout, document)
    plan_ = plan(layout, snapshot, document.get('units', UNITS_IMPERIAL))
    cells = []
    for cell in plan_.cells:
        status = status_text(cell)
        if cell['value'] is not None:
            shown = f"{escape(cell['value'])} <span class=\"live-preview-unit\">{escape(cell['unit'])}</span>"
            value_class = 'live-preview-value'
        else:
            shown = escape(status)
            value_class = 'live-preview-value live-preview-off'
        cells.append(
            f'<div class="live-preview-cell" data-state="{escape(cell["state"], quote=True)}">'
            f'<span class="live-preview-label">{escape(cell["label"])}</span>'
            f'<span class="{value_class}">{shown}</span></div>')
    style = layout['style']
    data = {
        'font_size': style['font_size'],
        'height': layout['height'],
        'background_opacity': style['background_opacity'],
        'value_color': style['value_color'],
        'label_color': style['label_color'],
        'background': style['background'],
        'text_color': style['text_color'],
        'width': plan_.total_weight,
    }
    return (f'<div class="live-preview" aria-label="Layout preview">'
            f'<div class="live-preview-strip" id="live-preview-strip">'
            + ''.join(cells) + '</div>'
            f'<p class="live-preview-note">Preview uses a synthetic sample ride, not your live data. '
            'Widths scale to the strip; the HUD fills the whole bottom edge.</p></div>'
            f'<script id="live-preview-data" type="application/json">{safe_json(data)}</script>')


def field_checklist(layout, *, target_name):
    chosen = set(layout['fields'])
    ordered = list(layout['fields'])
    rows = []
    for index, field_id in enumerate(ordered):
        spec = fld.BY_ID[field_id]
        origin = {'game': 'Zwift', 'sauce': 'Sauce', 'derived': 'RideWorks'}[spec.origin]
        first = ' disabled' if index == 0 else ''
        last = ' disabled' if index == len(ordered) - 1 else ''
        rows.append(
            f'<li class="live-field" data-field="{escape(field_id, quote=True)}">'
            f'<span class="live-field-grip" aria-hidden="true">⠿</span>'
            f'<span class="live-field-name">{escape(spec.label)} <small>{escape(origin)}</small></span>'
            f'<input type="hidden" name="{escape(target_name)}" value="{escape(field_id, quote=True)}">'
            f'<button type="submit" name="move_up" value="{escape(field_id, quote=True)}" class="secondary live-field-move" '
            f'aria-label="Move {escape(spec.label)} earlier"{first}>↑</button>'
            f'<button type="submit" name="move_down" value="{escape(field_id, quote=True)}" class="secondary live-field-move" '
            f'aria-label="Move {escape(spec.label)} later"{last}>↓</button>'
            f'<button type="submit" name="remove_field" value="{escape(field_id, quote=True)}" '
            f'class="secondary live-field-remove" aria-label="Remove {escape(spec.label)}">Remove</button>'
            f'</li>')
    unused = [spec for spec in fld.CATALOG if spec.id not in chosen]
    options = ''.join(
        f'<option value="{escape(spec.id, quote=True)}">{escape(spec.label)}'
        f' · {escape({"game": "Zwift", "sauce": "Sauce", "derived": "RideWorks"}[spec.origin])}'
        f'{" (unavailable: no definitions)" if spec.id in ("power_zone", "hr_zone") else ""}</option>'
        for spec in unused)
    add = ''
    if unused:
        add = (f'<div class="live-field-add"><label for="live-add-field">Add field</label>'
               f'<select id="live-add-field" name="add_field">{options}</select>'
               f'<button type="submit" name="add_submit" value="1" class="secondary">Add</button></div>')
    return '<ul class="live-fields" id="live-fields">' + ''.join(rows) + '</ul>' + add


def style_form(layout, document):
    style = layout['style']
    scope = escape(layout['name'], quote=True)
    hidden = f'<input type="hidden" name="layout" value="{scope}">'
    colors = ''.join(
        f'<label>{escape(label)}<input type="color" name="{key}" value="{escape(style[key], quote=True)}" '
        f'data-live-color="{key}"></label>'
        for key, label in (('value_color', 'Value'), ('label_color', 'Label'),
                           ('background', 'Background')))
    return f'''<div class="live-style-panel">{hidden}
<div class="live-style-controls">
<label>Font size · px<input type="number" name="font_size" min="{layout_mod.MIN_FONT}" max="{layout_mod.MAX_FONT}" step="1" value="{style['font_size']}"></label>
<label>Background opacity<input type="number" name="background_opacity" min="0" max="1" step="0.05" value="{style['background_opacity']:.2f}"></label>
<label>Monitor index<input type="number" name="monitor" min="0" max="{layout_mod.MAX_MONITOR}" step="1" value="{layout['monitor']}"></label>
</div><div class="live-style-colors">{colors}</div>
<p class="live-hint">Strip height follows the font size so values always fit ({layout['height']} px now).</p>
<button type="submit" name="save_style" value="1">Save appearance</button></div>'''


def layout_tabs(document, nonce, tz=''):
    tabs = []
    tz_field = f'<input type="hidden" name="tz" value="{escape(tz, quote=True)}">' if tz else ''
    for layout in document['layouts']:
        current = layout['name'] == document['selected']
        action = 'live/noop' if current else 'live/select'
        aria = ' aria-current="true"' if current else ''
        tabs.append(
            f'<form method="post" action="/settings/{action}" class="live-tab{" is-current" if current else ""}">'
            f'<input type="hidden" name="nonce" value="{escape(nonce, quote=True)}">{tz_field}'
            f'<input type="hidden" name="selected" value="{escape(layout["name"], quote=True)}">'
            f'<button type="submit"{aria}>{escape(layout["name"])}'
            f'<small>{len(layout["fields"])} fields</small></button></form>')
    return ''.join(tabs)


def section(data_dir, nonce, query_tz, document, notice, error, *, import_text='', preview=True):
    """Build the whole RideWorks Live panel."""
    selected = layout_mod.selected_layout(document)
    units = document.get('units', UNITS_IMPERIAL)
    weight = layout_mod.weight_for(document)
    rider = document.get('rider', {})
    hidden = f'<input type="hidden" name="nonce" value="{escape(nonce, quote=True)}">'
    if query_tz:
        hidden += f'<input type="hidden" name="tz" value="{escape(query_tz, quote=True)}">'
    status = ''
    if notice:
        status += f'<p role="status" class="live-notice">{escape(notice)}</p>'
    if error:
        status += f'<p role="alert" class="live-error">{escape(error)}</p>'
    weight_note = rider.get('weight_note') or ''
    if weight is None:
        weight_state = 'No current rider weight set; W/kg shows as unavailable.'
    else:
        weight_state = (f'Current rider weight {weight:g} kg'
                        + (f' · {escape(weight_note)}' if weight_note else '')
                        + '. Used for W/kg only; not a stored history.')
    preview_block = preview_html(selected, document) if preview else ''
    from_html = (f'<textarea id="live-import-text" name="import_text" rows="6" '
                 f'aria-label="Paste a layout document">{escape(import_text)}</textarea>')
    return f'''<section class="panel live-settings" id="rideworks-live" aria-labelledby="live-heading">
<h2 id="live-heading">RideWorks Live</h2>
<p>Configure the bottom-edge HUD that reads Sauce for Zwift on your Windows PC. Fields, order, size and colours are saved here and exported as one layout file the HUD loads locally. No Strava or Sauce credentials are stored in the layout.</p>
{status}
<div class="live-tabs" role="tablist" aria-label="Saved layouts">{layout_tabs(document, nonce, query_tz)}</div>
<form method="post" action="/settings/live/save" class="live-editor editor-first">{hidden}
<input type="hidden" name="layout" value="{escape(selected['name'], quote=True)}">
<div class="live-editor-head"><h3>{escape(selected['name'])}</h3>
<label class="live-units">Units<select name="units">{_option(UNITS_IMPERIAL, 'Imperial (mi, mph, ft)', selected=units == UNITS_IMPERIAL)}{_option(UNITS_METRIC, 'Metric (km, km/h, m)', selected=units == UNITS_METRIC)}</select></label>
<button type="submit" name="save_units" value="1" class="secondary">Save units</button></div>
</form>
<form method="post" action="/settings/live/field" class="live-editor">{hidden}
<input type="hidden" name="layout" value="{escape(selected['name'], quote=True)}">
<h3>Fields and order</h3>
<p class="live-hint">Move fields earlier or later with ↑/↓. The strip lays fields left to right in this order.</p>
{field_checklist(selected, target_name='fields')}
</form>
<form method="post" action="/settings/live/style" class="live-editor">{hidden}
<h3>Appearance</h3>
{style_form(selected, document)}
</form>
<form method="post" action="/settings/live/new" class="live-editor live-inline">{hidden}
<label for="live-new-name">New layout from this one</label>
<input id="live-new-name" name="name" maxlength="{layout_mod.MAX_NAME}" required>
<button type="submit">Add layout</button>
</form>
<form method="post" action="/settings/live/manage" class="live-editor live-inline">{hidden}
<input type="hidden" name="layout" value="{escape(selected['name'], quote=True)}">
<button type="submit" name="action" value="duplicate" class="secondary">Duplicate</button>
<button type="submit" name="action" value="delete" class="secondary" formnovalidate data-live-confirm="Delete this layout?">Delete</button>
<label for="live-rename-name">Rename to</label>
<input id="live-rename-name" name="rename" maxlength="{layout_mod.MAX_NAME}">
<button type="submit" name="action" value="rename" class="secondary">Rename</button>
</form>
{preview_block}
<section class="live-rider" aria-label="Rider inputs">
<h3>Rider inputs</h3>
<p id="live-weight-state">{weight_state}</p>
<form method="post" action="/settings/live/rider" class="live-inline">{hidden}
<label for="live-weight">Current weight · kg</label>
<input id="live-weight" name="weight_kg" type="number" min="20" max="400" step="0.1" value="{'' if weight is None else format(weight, 'g')}">
<label for="live-weight-note">Note</label>
<input id="live-weight-note" name="weight_note" maxlength="120" value="{escape(weight_note, quote=True)}">
<button type="submit">Save weight</button>
<button type="submit" name="clear_weight" value="1" class="secondary">Clear weight</button>
</form>
<p class="live-hint">Power zones need RideWorks zone definitions. W/kg is power ÷ this weight. Neither is invented when an input is missing.</p>
</section>
<section class="live-export" aria-label="Export and import">
<h3>Export and import</h3>
<p>The exported file has no credentials and works while the RideWorks server is offline. Re-export after changing FTP or weight so offline values are not stale.</p>
<div class="live-export-actions">
<a class="live-export-link" href="/settings/live/export" download="{escape(layout_mod.EXPORT_FILENAME, quote=True)}">Export {escape(layout_mod.EXPORT_FILENAME)}</a>
</div>
<form method="post" action="/settings/live/import" class="live-import">{hidden}
<label for="live-import-file">Import a layout file · choose a file to fill the box below</label>
<input id="live-import-file" name="import_file" type="file" accept="application/json,.json">
<label for="live-import-text">Or paste layout JSON</label>
{from_html}
<button type="submit">Import layout</button>
</form>
</section>
</section>'''
