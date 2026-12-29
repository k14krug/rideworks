"""Settings actions for RideWorks Live layouts.

The live panel is a small controller layered on the existing ``Settings`` object.
Every action re-validates the authoritative document through
:mod:`rideworks.live.layout` and writes it atomically through
:mod:`rideworks.live.storage`. No action touches activity data or the schema.

Forms are ordinary ``application/x-www-form-urlencoded`` posts handled by the
existing Settings POST path, so origin, host and nonce checks already apply. That
means the panel cannot upload a file; import instead accepts pasted JSON text,
which keeps the trusted-form boundary unchanged while still covering the
malformed-layout recovery the task requires.
"""

from . import layout as layout_mod
from . import storage
from .fields import UNITS_IMPERIAL, UNITS_METRIC

ACTIONS = {
    'select', 'noop', 'save', 'field', 'style', 'new', 'manage', 'rider', 'import',
}
MAX_NAME_ITEMS = layout_mod.MAX_FIELDS + 1
MAX_IMPORT_BYTES = 96_000


class LiveError(ValueError):
    """A RideWorks Live settings action was invalid."""


def _single(values, key, *, required=True):
    items = values.get(key, [])
    if len(items) > 1:
        raise LiveError(f'Duplicate value for {key}.')
    if not items:
        if required:
            raise LiveError(f'Missing value for {key}.')
        return None
    return items[0]


def _selected(document, values):
    name = _single(values, 'layout', required=False)
    if name is None:
        return layout_mod.selected_layout(document), name
    for layout in document['layouts']:
        if layout['name'] == name:
            return layout, name
    raise LiveError('That layout no longer exists. Reload Settings.')


class LiveSettings:
    """Stateful helpers attached to a :class:`rideworks.settings.Settings`."""

    def __init__(self):
        self.notice = None
        self.error = None
        self.import_text = ''

    # -- rendering ---------------------------------------------------------
    def content(self, settings, query=''):
        from . import settings_section
        from ..goals import query_zone
        document, load_error = storage.load(settings.data_dir)
        zone = query_zone(query)
        tz = zone.key if zone else ''
        notice = self.notice
        error = self.error
        self.notice = self.error = None
        if load_error and not error:
            error = load_error
        text, self.import_text = self.import_text, ''
        return settings_section.section(
            settings.data_dir, settings.nonce, tz, document, notice, error,
            import_text=text)

    # -- actions -----------------------------------------------------------
    def handle(self, settings, action, values):
        document, load_error = storage.load(settings.data_dir)
        if load_error:
            # A corrupt file is replaced by the validated default only on an
            # explicit save; otherwise the panel keeps showing the error.
            pass
        handler = getattr(self, '_action_' + action)
        return handler(settings, document, values)

    def _commit(self, settings, document, notice):
        storage.save(settings.data_dir, document)
        self.notice = notice
        return None

    def _action_noop(self, settings, document, values):
        return None

    def _action_select(self, settings, document, values):
        name = _single(values, 'selected')
        if name not in {item['name'] for item in document['layouts']}:
            raise LiveError('That layout no longer exists.')
        return self._commit(settings, {**document, 'selected': name}, f'Showing {name}.')

    def _action_save(self, settings, document, values):
        layout, _ = _selected(document, values)
        units = _single(values, 'units', required=False) or document['units']
        if units not in (UNITS_IMPERIAL, UNITS_METRIC):
            raise LiveError('Units must be imperial or metric.')
        return self._commit(settings, {**document, 'units': units}, 'Units saved.')

    def _action_field(self, settings, document, values):
        layout, _ = _selected(document, values)
        if 'add_submit' in values:
            addition = _single(values, 'add_field')
            if addition in layout['fields']:
                raise LiveError('That field is already shown.')
            if len(layout['fields']) >= layout_mod.MAX_FIELDS:
                raise LiveError('This layout already shows every field.')
            updated = layout_mod.upsert_layout(document, {**layout, 'fields': [*layout['fields'], addition]})
            return self._commit(settings, updated, f'Added {addition}.')
        if 'remove_field' in values:
            removal = _single(values, 'remove_field')
            if removal not in layout['fields']:
                raise LiveError('That field is not shown.')
            if len(layout['fields']) == 1:
                raise LiveError('A layout needs at least one field.')
            fields = [item for item in layout['fields'] if item != removal]
            updated = layout_mod.upsert_layout(document, {**layout, 'fields': fields})
            return self._commit(settings, updated, f'Removed {removal}.')
        for key, direction in (('move_up', -1), ('move_down', 1)):
            if key in values:
                submitted = values.get('fields', [])
                if len(submitted) > MAX_NAME_ITEMS or len(set(submitted)) != len(submitted):
                    raise LiveError('Invalid field order submitted.')
                if set(submitted) != set(layout['fields']):
                    raise LiveError('The field order changed. Reload Settings and try again.')
                field_id = _single(values, key)
                if field_id not in submitted:
                    raise LiveError('That field is not shown.')
                index = submitted.index(field_id)
                target = index + direction
                if not 0 <= target < len(submitted):
                    return None
                reordered = list(submitted)
                reordered[index], reordered[target] = reordered[target], reordered[index]
                updated = layout_mod.upsert_layout(document, {**layout, 'fields': reordered})
                return self._commit(settings, updated, 'Field order saved.')
        raise LiveError('Unknown field action.')

    def _action_style(self, settings, document, values):
        layout, _ = _selected(document, values)
        style = dict(layout['style'])
        for key in ('font_size', 'background_opacity', 'monitor'):
            raw = _single(values, key, required=False)
            if raw is None:
                continue
            try:
                style[key] = float(raw) if key == 'background_opacity' else int(raw)
            except ValueError:
                raise LiveError(f'{key} must be a number.') from None
        for key in ('value_color', 'label_color', 'background', 'text_color'):
            raw = _single(values, key, required=False)
            if raw is not None:
                style[key] = raw
        monitor = style.pop('monitor')
        # Strip height follows font size, so an accepted font change cannot clip values.
        from .layout import default_height
        height = default_height(style['font_size'])
        updated = layout_mod.upsert_layout(document, {**layout, 'style': style, 'height': height, 'monitor': monitor})
        return self._commit(settings, updated, f'Appearance saved; strip height {height} px.')

    def _action_new(self, settings, document, values):
        base, _ = _selected(document, values)
        name = _single(values, 'name').strip()
        if name in {item['name'] for item in document['layouts']}:
            raise LiveError('A layout with that name already exists.')
        if len(document['layouts']) >= layout_mod.MAX_LAYOUTS:
            raise LiveError('Delete a layout before adding another.')
        if not name:
            raise LiveError('Enter a layout name.')
        return self._commit(settings, layout_mod.upsert_layout(document, {**base, 'name': name}),
                            f'Added layout {name}.')

    def _action_manage(self, settings, document, values):
        layout, name = _selected(document, values)
        action = _single(values, 'action')
        if action == 'duplicate':
            copy_name = name
            index = 2
            names = {item['name'] for item in document['layouts']}
            while copy_name in names:
                copy_name = f'{name} {index}'[:layout_mod.MAX_NAME]
                index += 1
            if len(document['layouts']) >= layout_mod.MAX_LAYOUTS:
                raise LiveError('Delete a layout before duplicating.')
            return self._commit(settings, layout_mod.upsert_layout(document, {**layout, 'name': copy_name}),
                                f'Duplicated as {copy_name}.')
        if action == 'delete':
            if len(document['layouts']) == 1:
                raise LiveError('A layout document needs at least one layout.')
            return self._commit(settings, layout_mod.remove_layout(document, name), f'Deleted {name}.')
        if action == 'rename':
            new_name = _single(values, 'rename').strip()
            if not new_name:
                raise LiveError('Enter a new name to rename.')
            if new_name in {item['name'] for item in document['layouts']} and new_name != name:
                raise LiveError('A layout with that name already exists.')
            return self._commit(settings, layout_mod.rename_layout(document, name, new_name),
                                f'Renamed to {new_name}.')
        raise LiveError('Unknown layout action.')

    def _action_rider(self, settings, document, values):
        rider = dict(document.get('rider', {'weight_kg': None, 'weight_note': ''}))
        if 'clear_weight' in values:
            rider = {'weight_kg': None, 'weight_note': ''}
            return self._commit(settings, {**document, 'rider': rider}, 'Weight cleared; W/kg is unavailable.')
        raw = _single(values, 'weight_kg', required=False)
        note = _single(values, 'weight_note', required=False) or ''
        if raw is not None and raw.strip():
            try:
                rider['weight_kg'] = float(raw)
            except ValueError:
                raise LiveError('Weight must be a number in kilograms.') from None
        else:
            rider['weight_kg'] = None
        rider['weight_note'] = note
        return self._commit(settings, {**document, 'rider': rider}, 'Rider weight saved.')

    def export_payload(self, settings):
        """Return the validated layout document as export bytes (read-only GET)."""
        document, _ = storage.load(settings.data_dir)
        return (layout_mod.dumps(document) + '\n').encode('utf-8')

    def _action_import(self, settings, document, values):
        text = _single(values, 'import_text', required=False) or ''
        if not text.strip():
            raise LiveError('Paste a layout document to import.')
        if len(text.encode('utf-8')) > MAX_IMPORT_BYTES:
            raise LiveError('That layout document is too large.')
        try:
            imported = layout_mod.loads(text)
        except layout_mod.LayoutError as error:
            self.import_text = text
            raise LiveError(f'Layout not imported: {error}') from None
        self.import_text = ''
        return self._commit(settings, imported, 'Layout imported.')
