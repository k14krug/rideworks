"""Serve disposable RideWorks data for the LIVE-01 Settings browser check.

Each start uses a brand-new temporary data directory, so the check always begins
from the built-in default layout.
"""
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(root), str(root / 'tests')]

from rideworks.live import layout, storage
from rideworks.settings import Settings
from rideworks.web import create_server


def main():
    data_dir = tempfile.mkdtemp(prefix='live-settings-')
    if '--malformed' in sys.argv:
        # Write a corrupt layout file so the panel must fall back and explain it.
        with open(storage.path_for(data_dir), 'w') as stream:
            stream.write('{ this is not valid json')
    settings = Settings(data_dir, credentials=lambda: None)
    with create_server(data_dir, port=18776, settings_factory=lambda root: settings) as server:
        print(f'Synthetic Settings ready on http://127.0.0.1:18776/settings (data {data_dir})', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()

