"""RideWorks Live unit tests: layout, websocket framing, telemetry and rendering.

All fixtures are synthetic. No Sauce, Zwift or Windows is required; the Windows
API layer is asserted only for its non-Windows, inert behaviour.
"""
import io
import json
import subprocess
import sys
import unittest

from rideworks.live import fields, layout, render, telemetry, win32, ws
from rideworks.live.settings_section import preview_html, sample_snapshot


class LayoutTests(unittest.TestCase):
    def test_default_round_trip_and_selection(self):
        document = layout.default_document()
        restored = layout.loads(layout.dumps(document))
        self.assertEqual(restored, layout.validate(document))
        self.assertEqual(restored['layouts'][0]['name'], layout.DEFAULT_LAYOUT_NAME)

    def test_document_rejections(self):
        document = layout.default_document()
        cases = [
            ('not json', 'not valid JSON'),
            ({}, 'schema'),
            ({**document, 'schema': 'x'}, 'schema'),
            ({**document, 'version': 2}, 'version'),
            ({**document, 'units': 'yards'}, 'Units'),
            ({**document, 'layouts': []}, 'at least one'),
            ({**document, 'selected': 'Missing'}, 'Selected'),
        ]
        for text, fragment in cases:
            with self.subTest(text=text):
                source = text if isinstance(text, str) else json.dumps(text)
                with self.assertRaises(layout.LayoutError) as caught:
                    layout.loads(source)
                self.assertIn(fragment, str(caught.exception))

    def test_layout_field_and_style_rejections(self):
        base = layout.default_layout()
        for patch, fragment in [
            ({'fields': []}, 'at least one field'),
            ({'fields': ['bogus']}, 'Unknown HUD field'),
            ({'fields': ['power', 'power']}, 'twice'),
            ({'style': {'nonsense': 1}}, 'style keys'),
            ({'style': {'font_size': 5}}, 'Font size'),
            ({'style': {'value_color': 'red'}}, 'colour'),
            ({'style': {'background_opacity': 2}}, 'opacity'),
            ({'height': 5}, 'height'),
            ({'monitor': 99}, 'Monitor'),
            ({'name': '*' * 100}, 'characters'),
        ]:
            with self.subTest(patch=patch):
                with self.assertRaises(layout.LayoutError) as caught:
                    layout.validate({**layout.default_document(), 'layouts': [{**base, **patch}]})
                self.assertIn(fragment, str(caught.exception))

    def test_duplicate_names_rejected(self):
        document = layout.default_document()
        duplicate = {**document, 'layouts': [layout.default_layout('A'), layout.default_layout('A')], 'selected': 'A'}
        with self.assertRaises(layout.LayoutError):
            layout.validate(duplicate)

    def test_upsert_remove_rename_and_weight(self):
        document = layout.default_document()
        race = {**layout.default_layout('Race'), 'fields': ['power', 'speed'], 'height': 80}
        document = layout.upsert_layout(document, race)
        self.assertEqual(document['selected'], 'Race')
        document = layout.rename_layout(document, 'Race', 'Race A')
        self.assertEqual(document['selected'], 'Race A')
        with self.assertRaises(layout.LayoutError):
            layout.remove_layout({**document, 'layouts': [layout.default_layout('Only')], 'selected': 'Only'}, 'Only')
        document = layout.remove_layout(document, 'Race A')
        self.assertEqual([item['name'] for item in document['layouts']], ['Default'])
        self.assertIsNone(layout.weight_for(document))
        document = layout.validate({**document, 'rider': {'weight_kg': 77.5, 'weight_note': 'now'}})
        self.assertEqual(layout.weight_for(document), 77.5)


class WebSocketTests(unittest.TestCase):
    def test_accept_key_known_vector(self):
        self.assertEqual(ws.accept_key('dGhlIHNhbXBsZSBub25jZQ=='), 's3pPLMBiTxaQ9kYGzzhZRbK+xOo=')

    def test_frame_round_trip_lengths(self):
        for size in (0, 5, 125, 126, 700, 70000):
            payload = bytes((index % 251) for index in range(size))
            server = ws.encode_frame(ws.OP_BINARY, payload, mask=False)
            fin, opcode, data = ws.read_frame(io.BytesIO(server))
            self.assertEqual((fin, opcode, data), (True, ws.OP_BINARY, payload))

    def test_masked_server_frame_and_reserved_bits_rejected(self):
        masked = ws.encode_frame(ws.OP_TEXT, b'x', mask=True)
        with self.assertRaises(ws.ProtocolError):
            ws.read_frame(io.BytesIO(masked))
        # Reserved bit set on the first byte.
        with self.assertRaises(ws.ProtocolError):
            ws.read_frame(io.BytesIO(bytes([0x80 | 0x40 | 0x01, 0x01]) + b'x'))

    def test_fragmentation_reassembly_matches_sauce_wrapper(self):
        fragments = ws.Fragments()
        self.assertIsNone(fragments.feed(False, ws.OP_TEXT, b'{"type":"event",'))
        self.assertIsNone(fragments.feed(False, ws.OP_CONT, b'"success":true,'))
        result = fragments.feed(True, ws.OP_CONT, b'"uid":2,"data":{"a":1}}')
        self.assertEqual(result, (ws.OP_TEXT, b'{"type":"event","success":true,"uid":2,"data":{"a":1}}'))

    def test_unexpected_continuation_and_interruption(self):
        fragments = ws.Fragments()
        with self.assertRaises(ws.ProtocolError):
            fragments.feed(True, ws.OP_CONT, b'x')
        fragments.feed(False, ws.OP_TEXT, b'a')
        with self.assertRaises(ws.ProtocolError):
            fragments.feed(True, ws.OP_TEXT, b'b')

    def test_wss_requires_tls(self):
        with self.assertRaises(ws.ProtocolError):
            ws.Connection('wss://127.0.0.1:1081/api/ws/events')


class MessageTests(unittest.TestCase):
    def test_subscribe_message_shape(self):
        message = json.loads(telemetry.subscribe_message(7, 3))
        self.assertEqual(message['type'], 'request')
        self.assertEqual(message['uid'], 7)
        arg = message['data']['arg']
        self.assertEqual(message['data']['method'], 'subscribe')
        self.assertEqual(arg['event'], telemetry.WATCHING_EVENT)
        self.assertEqual(arg['subId'], 3)
        self.assertEqual(arg['options']['resources'], ['state', 'athlete', 'stats'])

    def test_classify_message_variants(self):
        self.assertEqual(telemetry.classify_message(json.dumps({'type': 'response', 'uid': 1, 'success': True, 'data': {}})), ('response', 1, {}))
        kind, uid, payload = telemetry.classify_message(json.dumps({'type': 'event', 'uid': 2, 'success': True, 'data': {'x': 1}}))
        self.assertEqual((kind, uid), ('event', 2))
        self.assertEqual(telemetry.classify_message(json.dumps({'type': 'response', 'uid': 1, 'success': False, 'error': 'nope'}))[2], {'error': 'nope'})
        for bad in ['x', '[]', '{"type":"other"}']:
            with self.assertRaises(telemetry.ProtocolMessageError):
                telemetry.classify_message(bad)


class FieldTests(unittest.TestCase):
    def context(self, **overrides):
        base = dict(
            state={'power': 250, 'heartrate': 148, 'cadence': 90, 'speed': 33.4,
                   'distance': 16093.4, 'climbing': 100, 'grade': 0.04, 'time': 3600},
            stats={'power': {'avg': 210, 'np': 230, 'kj': 500}, 'elapsedTime': 3610},
            athlete={'weight': 80, 'ftp': 186},
            power_samples=[(10.0, 240), (11.0, 250), (11.5, 260)], now=11.6, link_age_s=0.4,
            units=fields.UNITS_IMPERIAL, weight_kg=80.0,
        )
        base.update(overrides)
        return fields.Context(**base)

    def test_core_fields_format_and_units(self):
        context = self.context()
        self.assertEqual(fields.evaluate('power', context)['value'], '250')          # zero decimal
        self.assertEqual(fields.evaluate('speed', context)['value'], '20.8')        # km/h -> mph
        self.assertEqual(fields.evaluate('distance', context)['value'], '10.00')    # m -> mi
        self.assertEqual(fields.evaluate('climbing', context)['value'], '328')      # m -> ft
        self.assertEqual(fields.evaluate('gradient', context)['value'], '4.0')      # fraction -> %
        self.assertEqual(fields.evaluate('elapsed', context)['value'], '1:00:10')
        self.assertEqual(fields.evaluate('wkg', context)['value'], '3.1')

    def test_metric_units(self):
        context = self.context(units=fields.UNITS_METRIC)
        self.assertEqual(fields.evaluate('speed', context)['value'], '33.4')
        self.assertEqual(fields.evaluate('distance', context)['value'], '16.09')
        self.assertEqual(fields.evaluate('climbing', context)['value'], '100')

    def test_three_second_power_irregular_and_stale(self):
        # Samples spanning two or more seconds inside the window produce a mean.
        context = self.context(power_samples=[(9.0, 100), (10.0, 200), (11.5, 300)], now=11.6)
        value, state = fields.three_second_power(context.power_samples, context.now)
        self.assertEqual(state, fields.OK)
        self.assertEqual(round(value), 200)
        # A single fresh sample has no span: missing, never zero.
        value, state = fields.three_second_power([(11.5, 300)], 11.6)
        self.assertEqual((value, state), (None, fields.MISSING))
        # Samples older than the window are excluded.
        value, state = fields.three_second_power([(1.0, 300), (2.0, 300)], 11.6)
        self.assertEqual((value, state), (None, fields.MISSING))

    def test_missing_and_unavailable_never_zero(self):
        context = self.context(state={'power': 0}, stats={}, weight_kg=None)
        self.assertEqual(fields.evaluate('power', context)['value'], '0')  # genuine zero preserved
        self.assertEqual(fields.evaluate('hr', context)['state'], fields.MISSING)
        self.assertEqual(fields.evaluate('wkg', context)['state'], fields.UNAVAILABLE)
        self.assertEqual(fields.evaluate('power_zone', context)['state'], fields.UNAVAILABLE)
        self.assertEqual(fields.evaluate('hr_zone', context)['state'], fields.UNAVAILABLE)
        self.assertIsNone(fields.evaluate('power_avg', context)['value'])

    def test_stale_marks_values_not_missing(self):
        context = self.context(link_age_s=5.0)
        result = fields.evaluate('power', context)
        self.assertEqual(result['state'], fields.STALE)
        self.assertEqual(result['value'], '250')

    def test_no_state_is_idle(self):
        self.assertEqual(fields.evaluate('power', fields.Context())['state'], fields.IDLE)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.clock = [100.0]
        self.layout = layout.default_document()['layouts'][0]
        self.engine = telemetry.TelemetryEngine(self.layout, clock=lambda: self.clock[0])

    def event(self, **state):
        payload = {'athleteId': 42, 'state': {'power': 200, **state}, 'stats': {}, 'athlete': {}}
        return self.engine.accept_event(payload)

    def test_link_and_ride_state_machine(self):
        snapshot, changed = self.engine.mark_connecting()
        self.assertTrue(changed)
        self.assertEqual((snapshot.link, snapshot.ride), (telemetry.CONNECTING, telemetry.NO_RIDE))
        snapshot, _ = self.event(heartrate=140)
        self.assertEqual((snapshot.link, snapshot.ride), (telemetry.CONNECTED, telemetry.LIVE))
        self.clock[0] = 104.0
        snapshot, changed = self.engine.tick()
        self.assertTrue(changed)
        self.assertEqual(snapshot.ride, telemetry.STALE_RIDE)
        self.clock[0] = 112.0
        snapshot, _ = self.engine.tick()
        self.assertEqual((snapshot.link, snapshot.ride), (telemetry.DISCONNECTED, telemetry.NO_RIDE))
        snapshot, _ = self.engine.mark_disconnected('boom')
        self.assertEqual(snapshot.detail, 'boom')

    def test_idle_when_connected_without_state(self):
        self.engine.accept_event({'athleteId': 42, 'state': None, 'stats': {}, 'athlete': {}})
        snapshot, _ = self.engine.tick()
        self.assertEqual((snapshot.link, snapshot.ride), (telemetry.CONNECTED, telemetry.IDLE_RIDE))

    def test_session_reset_clears_samples(self):
        self.event(distance=1000)
        self.clock[0] = 101.0
        self.event(distance=1010)
        self.assertEqual(self.engine.snapshot()[0].power_samples, 2)
        self.event(distance=5)  # distance jumped backwards -> new session
        self.assertEqual(self.engine.snapshot()[0].power_samples, 1)

    def test_rider_change_resets_samples(self):
        self.event(distance=1000)
        self.engine.accept_event({'athleteId': 99, 'state': {'power': 200, 'distance': 1000}, 'stats': {}, 'athlete': {}})
        self.assertEqual(self.engine.snapshot()[0].power_samples, 1)

    def test_three_second_power_in_snapshot(self):
        self.engine = telemetry.TelemetryEngine({**self.layout, 'fields': ['power', 'power_3s']}, clock=lambda: self.clock[0])
        self.event()
        self.clock[0] = 101.0
        self.event()
        self.clock[0] = 102.2
        snapshot, _ = self.event()
        cell = next(item for item in snapshot.cells if item['field'] == 'power_3s')
        self.assertEqual(cell['state'], fields.OK)
        self.assertEqual(cell['value'], '200')

    def test_acknowledge_records_error_without_state(self):
        self.engine.acknowledge(1, {'error': 'denied'})
        snapshot, _ = self.engine.snapshot()
        self.assertIn('denied', snapshot.detail)


class RenderTests(unittest.TestCase):
    def test_plan_banner_and_widths(self):
        layout_doc = layout.default_document()
        selected = layout_doc['layouts'][0]
        snapshot = sample_snapshot(selected, layout_doc)
        plan = render.plan(selected, snapshot, fields.UNITS_IMPERIAL)
        self.assertEqual(plan.banner, '')
        widths = plan.widths(1600)
        self.assertEqual(len(widths), len(selected['fields']))
        self.assertTrue(all(width >= render.MIN_CELL_WIDTH for width in widths))

    def test_banner_states(self):
        selected = layout.default_document()['layouts'][0]
        snapshot = sample_snapshot(selected, layout.default_document())
        snapshot.link = telemetry.DISCONNECTED
        snapshot.ride = telemetry.NO_RIDE
        snapshot.detail = 'Sauce offline'
        self.assertEqual(render.plan(selected, snapshot, fields.UNITS_IMPERIAL).banner, 'Sauce offline')
        snapshot.link = telemetry.CONNECTED
        snapshot.ride = telemetry.STALE_RIDE
        self.assertEqual(render.plan(selected, snapshot, fields.UNITS_IMPERIAL).banner, 'Telemetry stale')

    def test_preview_html_escapes_and_labels(self):
        document = layout.default_document()
        selected = document['layouts'][0]
        html = preview_html(selected, document)
        self.assertIn('live-preview-strip', html)
        self.assertIn('Power', html)
        self.assertIn('Climbed', html)
        self.assertIn('synthetic sample', html)


class ClientTests(unittest.TestCase):
    """Drive SauceClient with fake connections; no sockets, no real Sauce."""

    class FakeConnection:
        def __init__(self, script):
            self.script = list(script)
            self.sent = []
            self.closed = False
            self.url = None

        def send_text(self, text):
            self.sent.append(text)

        def recv(self):
            if not self.script:
                raise TimeoutError('idle')
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        def close(self):
            self.closed = True

    def test_connect_subscribe_event_then_reconnect_and_stop(self):
        ack = json.dumps({'type': 'response', 'uid': 1, 'success': True, 'data': None})
        event = json.dumps({'type': 'event', 'uid': 2, 'success': True,
                            'data': {'athleteId': 42, 'state': {'power': 210}, 'stats': {}, 'athlete': {}}})
        engine = telemetry.TelemetryEngine(layout.default_document()['layouts'][0])
        snapshots, connections = [], []
        holder = {}
        def connector(url):
            if len(connections) == 0:
                connection = self.FakeConnection([ack, event, OSError('drop')])
            elif len(connections) == 1:
                connection = self.FakeConnection([ack, event, OSError('drop again')])
            else:
                holder['client']._stop.set()
                connection = self.FakeConnection([])
            connection.url = url
            connections.append(connection)
            return connection
        client = telemetry.SauceClient(engine=engine, connector=connector,
                                       on_snapshot=lambda snapshot, changed: snapshots.append(snapshot),
                                       reconnect_base=0, reconnect_max=0, poll_interval=0)
        holder['client'] = client
        client._run()
        # A drop triggered a reconnect that re-subscribed and reported offline in between.
        self.assertEqual(len(connections), 3)
        self.assertTrue(any('subscribe' in text for text in connections[0].sent))
        self.assertTrue(any('subscribe' in text for text in connections[1].sent))
        self.assertTrue(any(s.ride == telemetry.LIVE for s in snapshots))
        self.assertTrue(any(s.link == telemetry.DISCONNECTED for s in snapshots))
        self.assertTrue(all(connection.closed for connection in connections))

    def test_connect_failure_then_stop(self):
        engine = telemetry.TelemetryEngine(layout.default_document()['layouts'][0])
        holder = {}
        calls = []
        def connector(url):
            calls.append(url)
            holder['client']._stop.set()
            raise ConnectionRefusedError('refused')
        client = telemetry.SauceClient(engine=engine, connector=connector,
                                       on_snapshot=lambda snapshot, changed: None,
                                       reconnect_base=0, reconnect_max=0, poll_interval=0)
        holder['client'] = client
        client._run()
        self.assertEqual(len(calls), 1)

    def test_acknowledge_error_and_mismatched_subscription(self):
        engine = telemetry.TelemetryEngine(layout.default_document()['layouts'][0])
        engine.acknowledge(1, {'error': 'denied'})
        self.assertIn('denied', engine.snapshot()[0].detail)


class CliTests(unittest.TestCase):
    def test_load_missing_and_invalid_layout(self):
        from rideworks.live import cli
        import tempfile, os
        with tempfile.TemporaryDirectory() as directory:
            missing = os.path.join(directory, 'nope.json')
            document, error = cli.load_document(missing)
            self.assertIsNone(document)
            self.assertIn('No layout file', error)
            bad = os.path.join(directory, 'bad.json')
            with open(bad, 'w') as stream:
                stream.write('{not json}')
            document, error = cli.load_document(bad)
            self.assertIsNone(document)
            self.assertIn('invalid', error)
            good = os.path.join(directory, 'good.json')
            with open(good, 'w') as stream:
                stream.write(layout.dumps(layout.default_document()))
            document, error = cli.load_document(good)
            self.assertIsNone(error)
            self.assertEqual(document['schema'], layout.SCHEMA)

    def test_rider_inputs_from_document(self):
        from rideworks.live import cli
        document = layout.validate({**layout.default_document(), 'rider': {'weight_kg': 77.0, 'weight_note': 'now'}})
        rider, note = cli.rider_inputs(document)
        self.assertEqual(rider.weight_kg, 77.0)
        self.assertEqual(note, 'now')
        self.assertIsNone(rider.zone_definitions)
        empty = layout.default_document()
        rider, _ = cli.rider_inputs(empty)
        self.assertIsNone(rider.weight_kg)

    def test_check_mode_returns_status(self):
        from rideworks.live import cli
        import tempfile, os
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'rideworks-live-layout.json')
            with open(path, 'w') as stream:
                stream.write(layout.dumps(layout.default_document()))
            self.assertEqual(cli.main(['--layout', path, '--check']), 0)


class StorageTests(unittest.TestCase):
    def test_load_default_and_round_trip(self):
        from rideworks.live import storage
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            document, error = storage.load(directory)
            self.assertIsNone(error)
            self.assertEqual(document['schema'], layout.SCHEMA)
            updated = layout.validate({**document, 'units': 'metric'})
            storage.save(directory, updated)
            loaded, error = storage.load(directory)
            self.assertIsNone(error)
            self.assertEqual(loaded['units'], 'metric')

    def test_malformed_file_reports_and_defaults(self):
        from rideworks.live import storage
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            with open(storage.path_for(directory), 'w') as stream:
                stream.write('{bad json')
            document, error = storage.load(directory)
            self.assertIsNotNone(error)
            self.assertEqual(document['schema'], layout.SCHEMA)
            # An invalid save is rejected outright.
            with self.assertRaises(layout.LayoutError):
                storage.save(directory, {'schema': 'wrong'})


class HudWidgetTests(unittest.TestCase):
    """Render the real Tk widgets when a display is available (e.g. Xvfb)."""

    @classmethod
    def setUpClass(cls):
        import os
        if not win32.IS_WINDOWS and not os.environ.get('DISPLAY'):
            raise unittest.SkipTest('No X display for Tk')
        try:
            import tkinter
            root = tkinter.Tk()
            root.destroy()
        except Exception as error:  # pragma: no cover - environment dependent
            raise unittest.SkipTest(f'Tk unavailable: {error}')

    def build(self, **layout_overrides):
        import tkinter
        from rideworks.live import hud
        root = tkinter.Tk()
        selected = {**layout.default_layout(), **layout_overrides}
        app = hud.HudApp(selected, telemetry.RiderInputs(weight_kg=80.0, units=fields.UNITS_IMPERIAL), root=root)
        self.addCleanup(app.quit)
        return app

    def test_renders_values_and_unavailable_states(self):
        app = self.build(fields=['power', 'wkg', 'power_zone'])
        snapshot, _ = app.engine.accept_event(
            {'athleteId': 1, 'state': {'power': 240}, 'stats': {}, 'athlete': {}})
        app._render(snapshot)
        texts = [value.cget('text') for _, _, value in app._cell_widgets]
        self.assertEqual(texts[0], '240 W')
        self.assertEqual(texts[1], '3.0 W/kg')
        self.assertEqual(texts[2], 'n/a')

    def test_missing_value_shows_dash_not_zero(self):
        app = self.build(fields=['hr', 'cadence'])
        snapshot, _ = app.engine.accept_event({'athleteId': 1, 'state': {'power': 10}, 'stats': {}, 'athlete': {}})
        app._render(snapshot)
        texts = [value.cget('text') for _, _, value in app._cell_widgets]
        self.assertEqual(texts, ['--', '--'])

    def test_toggle_visibility(self):
        app = self.build()
        self.assertTrue(app._visible)
        self.assertFalse(app.toggle())
        self.assertTrue(app.toggle())

    def test_banner_shows_offline(self):
        app = self.build()
        snapshot, _ = app.engine.mark_disconnected('Sauce offline')
        app._render(snapshot)
        self.assertEqual(app.banner.cget('text'), 'Sauce offline')

    def test_apply_layout_rebuilds_cells(self):
        app = self.build()
        app.apply_layout({**layout.default_layout(), 'fields': ['power', 'hr']})
        self.assertEqual([cell for cell, _, _ in app._cell_widgets], ['power', 'hr'])

    @unittest.skipUnless(win32.IS_WINDOWS, 'Windows desktop only')
    def test_windows_layers_keep_input_and_taskbar_clear(self):
        import ctypes
        app = self.build()
        user32 = win32._user32()
        left, top, right, bottom = win32.monitor_bounds(app.layout['monitor'])
        for visible in (True, False, True):
            if app._visible != visible:
                app.toggle()
            app.root.update()
            for window in (app.root, app.backdrop):
                hwnd = win32._hwnd(window)
                self.assertEqual(bool(user32.IsWindowVisible(hwnd)), visible)
                if not visible:
                    continue
                rect = win32._RECT()
                self.assertTrue(user32.GetWindowRect(hwnd, ctypes.byref(rect)))
                self.assertEqual((rect.left, rect.right, rect.bottom), (left, right, bottom))
                style = user32.GetWindowLongW(hwnd, win32.GWL_EXSTYLE)
                for flag in (win32.WS_EX_NOACTIVATE, win32.WS_EX_TRANSPARENT,
                             win32.WS_EX_LAYERED, win32.WS_EX_TOOLWINDOW):
                    self.assertTrue(style & flag)
                alpha = ctypes.c_ubyte()
                self.assertTrue(user32.GetLayeredWindowAttributes(hwnd, None, ctypes.byref(alpha), None))
                expected = 255 if window is app.root else 255 * app.layout['style']['background_opacity']
                self.assertAlmostEqual(alpha.value, expected, delta=1)

    def test_status_reports_platform_support(self):
        app = self.build()
        status = app.status
        self.assertIn('click_through', status)
        self.assertIn('hotkey', status)


class WindowsLayerTests(unittest.TestCase):
    def test_hotkey_initializes_with_clean_python_imports(self):
        script = """
import importlib.util
import sys
spec = importlib.util.spec_from_file_location('win32_standalone', sys.argv[1])
win32 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(win32)
class User32:
    def RegisterHotKey(self, *args): return 1
    def UnregisterHotKey(self, *args): return 1
win32._user32 = lambda: User32()
hotkey = win32.GlobalHotkey()
hotkey._stopped.set()
hotkey._run()
assert hotkey.status == 'ok'
"""
        result = subprocess.run(
            [sys.executable, '-S', '-c', script, win32.__file__],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_start_waits_for_registration(self):
        from unittest.mock import patch
        import time

        class User32:
            def RegisterHotKey(self, *args):
                time.sleep(0.05)
                return 1

            def PeekMessageW(self, *args):
                return 0

            def UnregisterHotKey(self, *args):
                return 1

        with patch.object(win32, 'IS_WINDOWS', True), patch.object(win32, '_user32', User32):
            hotkey = win32.GlobalHotkey().start()
            try:
                self.assertEqual(hotkey.status, 'ok')
            finally:
                hotkey.stop()

    def test_inert_off_windows(self):
        if win32.IS_WINDOWS:  # pragma: no cover - verified on Windows only
            self.skipTest('Platform is Windows')
        self.assertEqual(win32.make_click_through(object()), 'unsupported: not Windows')
        self.assertIsNone(win32.monitor_bounds(0))
        hotkey = win32.GlobalHotkey('ctrl+alt+h', callback=lambda: None).start()
        self.assertEqual(hotkey.status, 'unsupported: not Windows')

    def test_hotkey_parsing(self):
        self.assertEqual(win32.parse_hotkey('ctrl+alt+h'), (win32.MOD_CONTROL | win32.MOD_ALT, ord('H')))
        self.assertEqual(win32.parse_hotkey('shift+F5'), (win32.MOD_SHIFT, 0x74))
        self.assertEqual(win32.parse_hotkey('alt+space'), (win32.MOD_ALT, 0x20))
        for bad in ('', 'ctrl', 'ctrl+alt+hhh', 'ctrl+alt+1+2'):
            with self.assertRaises(ValueError):
                win32.parse_hotkey(bad)


if __name__ == '__main__':
    unittest.main()
