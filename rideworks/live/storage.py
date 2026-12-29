"""Additive local storage for RideWorks Live layouts.

Layouts live in one small JSON file in the existing data directory, matching the
``.strava-settings.json`` display-state convention. No schema change and no
activity persistence: this file only holds presentation configuration. Writes are
atomic (temporary file, ``fsync``, ``os.replace``) so a crash cannot leave a
half-written layout that the HUD would have to guess about.
"""

import os
import tempfile
from pathlib import Path

from . import layout as layout_mod

FILENAME = 'live-layouts.json'


def path_for(data_dir):
    return Path(data_dir) / FILENAME


def load(data_dir):
    """Return ``(document, error)``.

    A missing file yields the built-in default with no error. A malformed file
    yields the built-in default *and* the exact error, so Settings can explain
    what is wrong instead of silently discarding the Owner's work.
    """
    path = path_for(data_dir)
    if not path.exists():
        return layout_mod.default_document(), None
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as error:
        return layout_mod.default_document(), f'Layouts file is unreadable ({error}); showing the built-in default.'
    try:
        return layout_mod.loads(text), None
    except layout_mod.LayoutError as error:
        return layout_mod.default_document(), f'Layouts file is invalid ({error}); showing the built-in default.'


def save(data_dir, document):
    """Validate then atomically persist a document."""
    normalized = layout_mod.validate(document)
    path = path_for(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.live-layouts-', dir=str(path.parent))
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            stream.write(layout_mod.dumps(normalized))
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        directory = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return normalized
