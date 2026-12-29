"""Layout contract shared by RideWorks Settings, the exporter and the HUD.

A layout document is a small, self-describing JSON object. It is the *only*
interface between the RideWorks web application and the Windows HUD, so it is
versioned, strictly validated and free of secrets.

Document shape (schema ``rideworks-live-layout``, version 1)::

    {
      "schema": "rideworks-live-layout",
      "version": 1,
      "units": "imperial",
      "selected": "Race",
      "layouts": [
        {
          "name": "Race",
          "fields": ["power", "power_3s", "hr", "cadence", "speed"],
          "style": {"font_size": 30, "value_color": "#ffffff", ...},
          "height": 72,
          "monitor": 0
        }
      ],
      "rider": {"weight_kg": 77.0, "weight_note": "current, set 2026-12-29"}
    }

Validation is strict and total: any malformed document raises
:class:`LayoutError` and the caller keeps its previous valid layout. Unknown
fields, unknown style keys, out-of-range numbers and non-string names are all
rejected rather than silently dropped, so a corrupted export is visible instead
of partially applied.
"""

import json
import re
from copy import deepcopy

from .fields import BY_ID, DEFAULT_FIELDS, UNITS_IMPERIAL, UNITS_METRIC

SCHEMA = 'rideworks-live-layout'
VERSION = 1
EXPORT_FILENAME = 'rideworks-live-layout.json'
DEFAULT_LAYOUT_NAME = 'Default'

MAX_LAYOUTS = 24
MAX_NAME = 40
MAX_FIELDS = len(BY_ID)
MAX_HEIGHT = 400
MIN_HEIGHT = 40
MIN_FONT = 10
MAX_FONT = 120
MAX_MONITOR = 8

_HEX = re.compile(r'#[0-9a-fA-F]{6}\Z')
_COLOR_KEYS = ('text_color', 'value_color', 'label_color', 'background')
_DEFAULT_STYLE = {
    'font_size': 28,
    'text_color': '#f2f5f7',
    'value_color': '#ffd24a',
    'label_color': '#9fb0bf',
    'background': '#0b0e12',
    'background_opacity': 0.65,
}


class LayoutError(ValueError):
    """A layout document, layout or style value failed validation."""


def _fail(message):
    raise LayoutError(message)


def _number(value, *, low, high, message):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(message)
    if value < low or value > high:
        _fail(message)
    return value


def _color(value, message):
    if not isinstance(value, str) or _HEX.fullmatch(value) is None:
        _fail(message)
    return value.lower()


def _name(value):
    if not isinstance(value, str):
        _fail('Layout name must be text.')
    text = value.strip()
    if not text or len(text) > MAX_NAME:
        _fail(f'Layout name must be 1 to {MAX_NAME} characters.')
    if any(ord(ch) < 32 for ch in text):
        _fail('Layout name must not contain control characters.')
    return text


def _fields(value):
    if not isinstance(value, list) or not value:
        _fail('A layout needs at least one field.')
    if len(value) > MAX_FIELDS:
        _fail('Too many fields in one layout.')
    ordered = []
    for item in value:
        if not isinstance(item, str) or item not in BY_ID:
            _fail(f'Unknown HUD field: {item!r}.')
        if item in ordered:
            _fail(f'Field appears twice: {item}.')
        ordered.append(item)
    return ordered


def _style(value):
    if not isinstance(value, dict):
        _fail('Layout style must be an object.')
    unknown = set(value) - set(_DEFAULT_STYLE)
    if unknown:
        _fail(f'Unknown layout style keys: {", ".join(sorted(unknown))}.')
    style = dict(_DEFAULT_STYLE)
    style.update({key: value[key] for key in value})
    style['font_size'] = _number(style['font_size'], low=MIN_FONT, high=MAX_FONT,
                                 message=f'Font size must be {MIN_FONT} to {MAX_FONT}.')
    for key in _COLOR_KEYS:
        style[key] = _color(style[key], f'{key} must be a #rrggbb colour.')
    style['background_opacity'] = _number(style['background_opacity'], low=0.0, high=1.0,
                                          message='Background opacity must be between 0 and 1.')
    return style


def _layout(value):
    if not isinstance(value, dict):
        _fail('Each layout must be an object.')
    unknown = set(value) - {'name', 'fields', 'style', 'height', 'monitor'}
    if unknown:
        _fail(f'Unknown layout keys: {", ".join(sorted(unknown))}.')
    style = _style(value.get('style', {}))
    raw_height = value.get('height', default_height(style['font_size']))
    return dict(
        name=_name(value.get('name', '')),
        fields=_fields(value.get('fields', [])),
        style=style,
        height=round(_number(raw_height, low=MIN_HEIGHT, high=MAX_HEIGHT,
                             message=f'Layout height must be {MIN_HEIGHT} to {MAX_HEIGHT} px.')),
        monitor=int(_number(value.get('monitor', 0), low=0, high=MAX_MONITOR,
                            message=f'Monitor index must be 0 to {MAX_MONITOR}.')),
    )


def _rider(value):
    if value is None:
        return {'weight_kg': None, 'weight_note': ''}
    if not isinstance(value, dict):
        _fail('Rider object must be an object.')
    unknown = set(value) - {'weight_kg', 'weight_note'}
    if unknown:
        _fail(f'Unknown rider keys: {", ".join(sorted(unknown))}.')
    weight = value.get('weight_kg')
    if weight is not None:
        weight = _number(weight, low=20.0, high=400.0, message='Rider weight must be 20 to 400 kg.')
    note = value.get('weight_note', '')
    if not isinstance(note, str):
        _fail('Weight note must be text.')
    if any(ord(ch) < 32 and ch not in '\t' for ch in note):
        _fail('Weight note must not contain control characters.')
    return {'weight_kg': weight, 'weight_note': note[:120]}


def default_style():
    return dict(_DEFAULT_STYLE)


def default_height(font_size):
    """A readable strip height that always fits the value font plus its label."""
    return max(MIN_HEIGHT, min(MAX_HEIGHT, round(font_size * 2.0) + 16))


def default_layout(name=DEFAULT_LAYOUT_NAME):
    style = default_style()
    return {
        'name': _name(name),
        'fields': list(DEFAULT_FIELDS),
        'style': style,
        'height': default_height(style['font_size']),
        'monitor': 0,
    }


def default_document():
    return {
        'schema': SCHEMA,
        'version': VERSION,
        'units': UNITS_IMPERIAL,
        'selected': DEFAULT_LAYOUT_NAME,
        'layouts': [default_layout()],
        'rider': {'weight_kg': None, 'weight_note': ''},
    }


def validate(document):
    """Return a normalized, deep-copied document or raise :class:`LayoutError`."""
    if not isinstance(document, dict):
        _fail('Layout document must be a JSON object.')
    unknown = set(document) - {'schema', 'version', 'units', 'selected', 'layouts', 'rider'}
    if unknown:
        _fail(f'Unknown document keys: {", ".join(sorted(unknown))}.')
    if document.get('schema') != SCHEMA:
        _fail(f'Not a RideWorks live layout document (schema {document.get("schema")!r}).')
    if document.get('version') != VERSION:
        _fail(f'Unsupported layout version {document.get("version")!r}; expected {VERSION}.')
    units = document.get('units', UNITS_IMPERIAL)
    if units not in (UNITS_IMPERIAL, UNITS_METRIC):
        _fail('Units must be "imperial" or "metric".')
    raw_layouts = document.get('layouts')
    if not isinstance(raw_layouts, list) or not raw_layouts:
        _fail('A layout document needs at least one layout.')
    if len(raw_layouts) > MAX_LAYOUTS:
        _fail(f'At most {MAX_LAYOUTS} layouts are supported.')
    layouts = [_layout(item) for item in raw_layouts]
    names = [layout['name'] for layout in layouts]
    if len(set(names)) != len(names):
        _fail('Layout names must be unique.')
    selected = document.get('selected', names[0])
    if not isinstance(selected, str) or selected not in names:
        _fail('Selected layout must name one of the layouts.')
    return {
        'schema': SCHEMA,
        'version': VERSION,
        'units': units,
        'selected': selected,
        'layouts': layouts,
        'rider': _rider(document.get('rider')),
    }


def loads(text):
    """Parse JSON text then validate it."""
    try:
        document = json.loads(text)
    except (ValueError, TypeError) as error:
        raise LayoutError('Layout is not valid JSON.') from error
    return validate(document)


def dumps(document, *, indent=2):
    """Serialize a validated document with stable key order."""
    return json.dumps(validate(document), indent=indent, sort_keys=False, allow_nan=False)


def selected_layout(document):
    for layout in document['layouts']:
        if layout['name'] == document['selected']:
            return layout
    return document['layouts'][0]


def weight_for(document):
    """Return the valid current rider weight in kg, else ``None``."""
    weight = document.get('rider', {}).get('weight_kg')
    return weight if isinstance(weight, (int, float)) and not isinstance(weight, bool) and weight > 0 else None


def upsert_layout(document, layout):
    """Return a new document with ``layout`` added or replaced by name."""
    # Validate the single layout in isolation so an existing bad name cannot mask it.
    candidate = _layout(layout)
    layouts = [item for item in document['layouts'] if item['name'] != candidate['name']]
    layouts.append(candidate)
    updated = {**document, 'layouts': layouts, 'selected': candidate['name']}
    return validate(updated)


def remove_layout(document, name):
    layouts = [item for item in document['layouts'] if item['name'] != name]
    if len(layouts) == len(document['layouts']):
        _fail('No such layout.')
    if not layouts:
        _fail('A layout document needs at least one layout.')
    selected = document['selected'] if document['selected'] != name else layouts[0]['name']
    return validate({**document, 'layouts': layouts, 'selected': selected})


def rename_layout(document, old, new):
    if old == new:
        return validate(deepcopy(document))
    layouts = []
    for item in document['layouts']:
        layouts.append({**item, 'name': new} if item['name'] == old else item)
    selected = new if document['selected'] == old else document['selected']
    return validate({**document, 'layouts': layouts, 'selected': selected})
