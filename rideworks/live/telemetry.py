"""Sauce for Zwift telemetry engine for the RideWorks Live HUD.

The engine is deliberately transport-free so it can be driven from unit tests by
feeding decoded Sauce messages. :class:`SauceClient` adds the socket, the
reconnect loop and the subscription, and calls back with each new snapshot.

Verified against Sauce ``main`` at commit
``c06ca7881c09069a988b87fc8fedc5cc8da2d0d2`` (see the LIVE-01 implementation
report for the exact source references):

* the live WebSocket path is ``/api/ws/events``;
* a subscription is
  ``{"type":"request","uid":R,"data":{"method":"subscribe","arg":{
  "event":"athlete/watching/v2","subId":S,
  "options":{"resources":["state","athlete","stats"]}}}}``;
* the acknowledgement echoes the request ``uid``; events carry ``uid`` = ``subId``;
* events are the same object returned by the REST ``athlete/v2`` formatter, and
  Sauce emits each event as three fragmented frames;
* ``state`` is ``null`` once Sauce has no recent sample (about 15 s), and private
  events can hide FTP.

Nothing here writes to Sauce; the client only subscribes and reads.
"""

import json
import threading
import time
from dataclasses import dataclass, field as _field

from . import fields as fld
from .fields import UNAVAILABLE, IDLE, Context

WS_PATH = '/api/ws/events'
DEFAULT_URL = 'ws://127.0.0.1:1080/api/ws/events'
WATCHING_EVENT = 'athlete/watching/v2'

# Freshness thresholds (seconds).
LINK_STALE_AFTER = 3.0        # no event for this long => values marked stale
LINK_OFFLINE_AFTER = 10.0     # no event for this long => link "disconnected"
SAMPLE_RETENTION = 5.0        # keep last few seconds of power samples

CONNECTING = 'connecting'
CONNECTED = 'connected'
DISCONNECTED = 'disconnected'

LIVE = 'live'
IDLE_RIDE = 'idle'
STALE_RIDE = 'stale'
NO_RIDE = 'none'


@dataclass
class RiderInputs:
    """Explicit, current rider inputs supplied by Settings or the layout file."""

    weight_kg: float | None = None
    units: str = fld.UNITS_IMPERIAL
    zone_definitions: dict | None = None


class ProtocolMessageError(ValueError):
    """A Sauce message was not a recognizable response or event."""


def subscribe_message(request_uid, sub_id, *, event=WATCHING_EVENT, source='stats',
                      resources=('state', 'athlete', 'stats')):
    """Build the subscribe frame Sauce expects."""
    return json.dumps({
        'type': 'request',
        'uid': request_uid,
        'data': {
            'method': 'subscribe',
            'arg': {
                'event': event,
                'subId': sub_id,
                'source': source,
                'options': {'resources': list(resources)},
            },
        },
    })


def classify_message(raw):
    """Return ``(kind, uid, payload)`` for a decoded Sauce message.

    ``kind`` is ``'response'``, ``'event'`` or raises
    :class:`ProtocolMessageError`. ``payload`` is the ``data`` on success, or the
    ``error`` text on an unsuccessful response.
    """
    try:
        message = json.loads(raw)
    except (ValueError, TypeError) as error:
        raise ProtocolMessageError('Sauce message was not JSON.') from error
    if not isinstance(message, dict):
        raise ProtocolMessageError('Sauce message was not an object.')
    kind = message.get('type')
    if kind not in ('response', 'event'):
        raise ProtocolMessageError(f'Unexpected Sauce message type: {kind!r}')
    if message.get('success') is False:
        return kind, message.get('uid'), {'error': message.get('error', 'request failed')}
    return kind, message.get('uid'), message.get('data')


@dataclass
class Snapshot:
    """A single, display-ready evaluation of the current layout."""

    link: str = CONNECTING
    ride: str = NO_RIDE
    cells: list = _field(default_factory=list)
    detail: str = ''
    athlete_id: object = None
    link_age_s: float | None = None
    power_samples: int = 0


class TelemetryEngine:
    """Turn decoded Sauce events into an evolving snapshot.

    ``clock`` returns monotonic seconds and is injectable for deterministic
    tests. :meth:`tick` advances time without a new message so staleness is
    reflected even when telemetry has stopped.
    """

    def __init__(self, layout, rider=None, *, clock=time.monotonic):
        self._clock = clock
        self._layout = layout
        self._rider = rider or RiderInputs()
        self._messages = 0
        self._failed = None
        self._last_event_at = None
        self._samples = []
        self._state = None
        self._stats = None
        self._athlete = None
        self._age_ms = None
        self._athlete_id = None
        self._last_distance = None
        self._last_world_time = None
        self._last_ui = None

    # -- configuration -----------------------------------------------------
    def set_layout(self, layout):
        self._layout = layout
        self._last_ui = None

    def set_rider(self, rider):
        self._rider = rider or RiderInputs()
        self._last_ui = None

    # -- ingestion ---------------------------------------------------------
    def acknowledge(self, uid, payload):
        if isinstance(payload, dict) and payload.get('error'):
            self._failed = str(payload['error'])

    def accept_event(self, payload, *, now=None):
        """Feed one event payload (the ``athlete/watching/v2`` object)."""
        if not isinstance(payload, dict):
            return self.snapshot(now=now)
        self._messages += 1
        self._failed = None
        now = self._clock() if now is None else now
        self._last_event_at = now
        athlete_id = payload.get('athleteId')
        if self._athlete_id is not None and athlete_id is not None and athlete_id != self._athlete_id:
            # A different rider is being watched; never mix their samples.
            self._reset_samples()
        self._athlete_id = athlete_id if athlete_id is not None else self._athlete_id
        state = payload.get('state') if isinstance(payload.get('state'), dict) else None
        self._state = state
        self._stats = payload.get('stats') if isinstance(payload.get('stats'), dict) else None
        self._athlete = payload.get('athlete') if isinstance(payload.get('athlete'), dict) else None
        age = payload.get('age')
        self._age_ms = age if isinstance(age, (int, float)) and not isinstance(age, bool) and age >= 0 else None
        if state:
            distance = state.get('distance')
            world_time = state.get('worldTime')
            if self._is_session_reset(distance, world_time):
                self._reset_samples()
            self._last_distance = distance if isinstance(distance, (int, float)) else self._last_distance
            self._last_world_time = world_time if isinstance(world_time, (int, float)) else self._last_world_time
            power = state.get('power')
            if isinstance(power, (int, float)) and not isinstance(power, bool):
                self._samples.append((now, float(power)))
                cutoff = now - SAMPLE_RETENTION
                self._samples = [item for item in self._samples if item[0] >= cutoff]
        return self.snapshot(now=now)

    def tick(self, *, now=None):
        return self.snapshot(now=now)

    def mark_connecting(self):
        self._failed = None
        self._last_event_at = None
        self._state = self._stats = self._athlete = None
        self._athlete_id = None
        self._reset_samples()
        return self.snapshot()

    def mark_disconnected(self, reason=''):
        self._failed = reason or None
        self._state = self._stats = self._athlete = None
        self._last_event_at = None
        self._reset_samples()
        return self.snapshot()

    # -- helpers -----------------------------------------------------------
    def _reset_samples(self):
        self._samples = []
        self._last_distance = None
        self._last_world_time = None

    def _is_session_reset(self, distance, world_time):
        if isinstance(distance, (int, float)) and isinstance(self._last_distance, (int, float)):
            if distance + 50 < self._last_distance:
                return True
        if isinstance(world_time, (int, float)) and isinstance(self._last_world_time, (int, float)):
            if world_time < self._last_world_time:
                return True
        return False

    def _link_state(self, now):
        if self._last_event_at is None:
            return DISCONNECTED if self._failed else CONNECTING
        age = now - self._last_event_at
        if age >= LINK_OFFLINE_AFTER:
            return DISCONNECTED
        return CONNECTED

    def snapshot(self, *, now=None):
        now = self._clock() if now is None else now
        link = self._link_state(now)
        link_age = None if self._last_event_at is None else max(0.0, now - self._last_event_at)
        if link == CONNECTED and self._state:
            if link_age is not None and link_age > LINK_STALE_AFTER:
                ride = STALE_RIDE
            else:
                ride = LIVE
        elif link == CONNECTED:
            ride = IDLE_RIDE
        else:
            ride = NO_RIDE
        detail = ''
        if link == DISCONNECTED:
            detail = self._failed or 'Sauce has no recent data.'
        elif ride == STALE_RIDE:
            detail = 'Telemetry is stale; values are not fresh.'
        elif ride == IDLE_RIDE:
            detail = 'Connected to Sauce; no ride data yet.'
        context = Context(
            state=self._state if ride in (LIVE, STALE_RIDE) else None,
            stats=self._stats,
            athlete=self._athlete,
            power_samples=list(self._samples),
            now=now,
            age_ms=self._age_ms,
            link_age_s=link_age,
            units=self._rider.units,
            weight_kg=self._rider.weight_kg,
            zone_definitions=self._rider.zone_definitions,
        )
        cells = [self._cell(field_id, context) for field_id in self._layout['fields']]
        ui = (link, ride, tuple((c['field'], c['value'], c['state']) for c in cells), detail,
              self._athlete_id, round(link_age, 1) if link_age is not None else None)
        changed = ui != self._last_ui
        self._last_ui = ui
        return Snapshot(link=link, ride=ride, cells=cells, detail=detail,
                        athlete_id=self._athlete_id, link_age_s=link_age,
                        power_samples=len(self._samples)), changed

    @staticmethod
    def _cell(field_id, context):
        spec = fld.BY_ID[field_id]
        result = fld.evaluate(field_id, context)
        return {
            'field': field_id,
            'label': spec.label,
            'unit': fld.unit_suffix(field_id, context.units),
            'origin': spec.origin,
            'value': result['value'],
            'state': result['state'],
            'reason': result['reason'],
            'unavailable': result['state'] == UNAVAILABLE,
            'missing': result['state'] in (fld.MISSING, IDLE),
        }


class SauceClient:
    """Own the Sauce WebSocket connection in a background thread.

    ``on_snapshot(snapshot, changed)`` is called whenever the derived snapshot
    changes; ``on_link(link)`` is called on connection transitions. Errors never
    propagate to the caller thread; the client reconnects with backoff until
    :meth:`stop` is called, so a Sauce restart does not interrupt the HUD.
    """

    def __init__(self, url=DEFAULT_URL, *, engine, on_snapshot=None, on_link=None,
                 connector=None, reconnect_base=0.5, reconnect_max=15.0, poll_interval=0.25):
        self.url = url
        self.engine = engine
        self.on_snapshot = on_snapshot or (lambda snapshot, changed: None)
        self.on_link = on_link or (lambda link: None)
        self._connector = connector
        self._reconnect_base = reconnect_base
        self._reconnect_max = reconnect_max
        self._poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread = None
        self._link = CONNECTING
        self._sub_id = 2
        self._request_uid = 1

    @property
    def link(self):
        return self._link

    def _set_link(self, link):
        if link != self._link:
            self._link = link
            try:
                self.on_link(link)
            except Exception:
                pass

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name='rideworks-live-sauce', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=5)

    def _environ(self):
        if self._connector is not None:
            return self._connector(self.url)
        from .ws import Connection
        return Connection(self.url)

    def _run(self):
        backoff = self._reconnect_base
        while not self._stop.is_set():
            self._set_link(CONNECTING)
            snapshot, _ = self.engine.mark_connecting()
            self.on_snapshot(snapshot, True)
            try:
                connection = self._environ()
            except Exception as error:
                self._failed(error)
                if self._sleep(backoff):
                    return
                backoff = min(backoff * 2, self._reconnect_max)
                continue
            backoff = self._reconnect_base
            try:
                self._serve(connection)
            except Exception as error:
                self._failed(error)
            finally:
                try:
                    connection.close()
                except Exception:
                    pass
            if self._stop.is_set():
                return
            if self._sleep(backoff):
                return
            backoff = min(backoff * 2, self._reconnect_max)

    def _serve(self, connection):
        connection.send_text(subscribe_message(self._request_uid, self._sub_id))
        self._set_link(CONNECTED)
        snapshot, _ = self.engine.tick()
        self.on_snapshot(snapshot, True)
        while not self._stop.is_set():
            try:
                raw = connection.recv()
            except TimeoutError:
                snapshot, changed = self.engine.tick()
                if changed:
                    self.on_snapshot(snapshot, True)
                continue
            try:
                kind, uid, payload = classify_message(raw)
            except ProtocolMessageError:
                continue
            if kind == 'response':
                if uid == self._request_uid:
                    self.engine.acknowledge(uid, payload)
                continue
            if uid != self._sub_id:
                continue
            snapshot, changed = self.engine.accept_event(payload)
            if changed:
                self.on_snapshot(snapshot, True)

    def _failed(self, error):
        self._set_link(DISCONNECTED)
        snapshot, _ = self.engine.mark_disconnected(str(error) or 'Connection lost.')
        self.on_snapshot(snapshot, True)

    def _sleep(self, duration):
        """Sleep but stay responsive to :meth:`stop`. Returns True if stopped."""
        end = time.monotonic() + duration
        while time.monotonic() < end:
            if self._stop.wait(self._poll_interval):
                return True
        return self._stop.is_set()
