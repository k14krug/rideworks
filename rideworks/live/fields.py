"""RideWorks Live field catalog and value semantics.

Every field is one of three origins, which the HUD never blurs:

* ``game``   - reported by Zwift through Sauce ``state`` (power, HR, cadence,
               speed, distance, climbing, ride time, gradient).
* ``sauce``  - calculated by Sauce ``stats`` (average power, normalized power,
               work, elapsed time).
* ``derived``- calculated by RideWorks from fresh timestamped samples
               (three-second power, W/kg).

A field is only offered to a layout when its inputs can be supplied. Missing or
invalid input yields an explicit ``missing`` or ``unavailable`` state; it is
never replaced by zero. Power and heart-rate zones are declared but stay
``unavailable`` because RideWorks has no zone definitions to apply.
"""

from dataclasses import dataclass, field as _field

# Availability, ordered from most to least trustworthy for display.
OK = 'ok'
STALE = 'stale'
MISSING = 'missing'
UNAVAILABLE = 'unavailable'
IDLE = 'idle'

UNITS_IMPERIAL = 'imperial'
UNITS_METRIC = 'metric'

KM_PER_MILE = 1.609344
METRES_PER_FOOT = 0.3048

POWER_WINDOW_SECONDS = 3.0
POWER_MIN_SPAN_SECONDS = 2.0


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    unit: str            # 'w', 'bpm', 'rpm', 'speed', 'distance', 'elevation',
                         # 'duration', 'kj', 'percent', 'wkg', 'zone', 'text'
    group: str
    origin: str          # 'game', 'sauce' or 'derived'
    note: str = ''


CATALOG = (
    Field('power', 'Power', 'w', 'power', 'game'),
    Field('power_3s', 'Power 3s', 'w', 'power', 'derived',
          'Rolling mean of fresh samples inside a 3 s window'),
    Field('power_avg', 'Avg Power', 'w', 'power', 'sauce'),
    Field('power_np', 'NP', 'w', 'power', 'sauce', 'Sauce normalized power'),
    Field('work', 'Work', 'kj', 'power', 'sauce', 'Sauce accumulated kJ'),
    Field('wkg', 'W/kg', 'wkg', 'power', 'derived',
          'Current power divided by a valid current rider weight'),
    Field('power_zone', 'Power Zone', 'zone', 'power', 'derived',
          'Requires RideWorks power-zone definitions, which do not exist yet'),
    Field('hr', 'HR', 'bpm', 'heart', 'game'),
    Field('hr_zone', 'HR Zone', 'zone', 'heart', 'derived',
          'Requires RideWorks heart-rate-zone definitions, which do not exist yet'),
    Field('cadence', 'Cadence', 'rpm', 'cadence', 'game'),
    Field('speed', 'Speed', 'speed', 'motion', 'game', 'Zwift virtual speed'),
    Field('distance', 'Distance', 'distance', 'motion', 'game'),
    Field('climbing', 'Climbed', 'elevation', 'motion', 'game'),
    Field('gradient', 'Gradient', 'percent', 'motion', 'game', 'Sauce smoothed grade'),
    Field('elapsed', 'Elapsed', 'duration', 'time', 'sauce', 'Sauce session elapsed time'),
    Field('ride_time', 'Ride Time', 'duration', 'time', 'game', 'Zwift ride time'),
)

BY_ID = {spec.id: spec for spec in CATALOG}
DEFAULT_FIELDS = ('power', 'hr', 'cadence', 'speed', 'distance', 'climbing', 'elapsed')


@dataclass
class Context:
    """Everything a field evaluation may read. Values are already validated."""

    state: dict | None = None
    stats: dict | None = None
    athlete: dict | None = None
    power_samples: list = _field(default_factory=list)  # [(monotonic, watts)]
    now: float = 0.0
    age_ms: float | None = None                          # Sauce-reported update age
    link_age_s: float | None = None                      # local seconds since last event
    units: str = UNITS_IMPERIAL
    weight_kg: float | None = None
    zone_definitions: dict | None = None


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _duration(seconds):
    total = int(round(seconds))
    if total < 0:
        return None
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f'{hours}:{minutes:02d}:{secs:02d}' if hours else f'{minutes}:{secs:02d}'


def three_second_power(samples, now):
    """Rolling mean of the freshest power samples within the documented window.

    Returns ``(value, state)``. The window is the half-open interval
    ``(now - 3 s, now]``. The result is only trustworthy when the samples in the
    window actually span at least two seconds of fresh telemetry; otherwise the
    window keeps its prior value only while telemetry is merely stale, and is
    reported missing once telemetry has stopped.
    """
    window = [(t, w) for t, w in samples if now - POWER_WINDOW_SECONDS < t <= now and w is not None]
    if len(window) < 2:
        return None, MISSING
    span = window[-1][0] - window[0][0]
    if span < POWER_MIN_SPAN_SECONDS:
        return None, MISSING
    return sum(w for _, w in window) / len(window), OK


def _stale_or(ok_state, ctx):
    """Downgrade a present value to ``stale`` when telemetry has gone quiet."""
    return STALE if ok_state == OK and ctx.link_age_s is not None and ctx.link_age_s > 3.0 else ok_state


def evaluate(field_id, ctx):
    """Return ``dict(value, state, reason)`` for one field.

    ``value`` is a formatted string for display, or ``None`` when the state is
    not ``ok``/``stale``. Formatting here is presentation-only so that both the
    HUD and the Settings preview render identical text.
    """
    spec = BY_ID[field_id]
    state, stats, athlete = ctx.state, ctx.stats, ctx.athlete
    if state is None:
        return dict(value=None, state=IDLE, reason='no ride')

    def game(key, transform=None, unit=None):
        raw = _number(state.get(key))
        if raw is None:
            return None, MISSING
        return transform(raw) if transform else raw, OK

    if field_id == 'power':
        value, st = game('power')
        if st == OK:
            return dict(value=f'{round(value):.0f}', state=_stale_or(OK, ctx), reason=None)
        return dict(value=None, state=st, reason='no power')

    if field_id == 'power_3s':
        value, st = three_second_power(ctx.power_samples, ctx.now)
        if st == OK:
            return dict(value=f'{value:.0f}', state=_stale_or(OK, ctx), reason=None)
        return dict(value=None, state=st, reason='not enough fresh samples')

    if field_id in ('power_avg', 'power_np'):
        stats = stats or {}
        power = stats.get('power') if isinstance(stats, dict) else None
        key = 'avg' if field_id == 'power_avg' else 'np'
        raw = _number(power.get(key)) if isinstance(power, dict) else None
        if raw is None:
            return dict(value=None, state=MISSING, reason='Sauce has no value yet')
        return dict(value=f'{raw:.0f}', state=_stale_or(OK, ctx), reason=None)

    if field_id == 'work':
        stats = stats or {}
        power = stats.get('power') if isinstance(stats, dict) else None
        raw = _number(power.get('kj')) if isinstance(power, dict) else None
        if raw is None:
            raw = _number(stats.get('workKj')) if isinstance(stats, dict) else None
        if raw is None:
            return dict(value=None, state=MISSING, reason='Sauce has no value yet')
        return dict(value=f'{raw:.0f}', state=_stale_or(OK, ctx), reason=None)

    if field_id == 'wkg':
        weight = ctx.weight_kg
        if not _number(weight) or weight <= 0:
            return dict(value=None, state=UNAVAILABLE, reason='no current rider weight')
        raw = _number(state.get('power'))
        if raw is None:
            return dict(value=None, state=MISSING, reason='no power')
        return dict(value=f'{raw / weight:.1f}', state=_stale_or(OK, ctx), reason=None)

    if field_id in ('power_zone', 'hr_zone'):
        if not ctx.zone_definitions:
            return dict(value=None, state=UNAVAILABLE, reason='no RideWorks zone definitions')
        return dict(value=None, state=UNAVAILABLE, reason='no RideWorks zone definitions')

    if field_id == 'hr':
        value, st = game('heartrate')
        if st == OK and value > 0:
            return dict(value=f'{value:.0f}', state=_stale_or(OK, ctx), reason=None)
        return dict(value=None, state=MISSING, reason='no heart rate')

    if field_id == 'cadence':
        value, st = game('cadence')
        if st == OK:
            return dict(value=f'{value:.0f}', state=_stale_or(OK, ctx), reason=None)
        return dict(value=None, state=st, reason='no cadence')

    if field_id == 'speed':
        value, st = game('speed')
        if st != OK:
            return dict(value=None, state=st, reason='no speed')
        if ctx.units == UNITS_IMPERIAL:
            return dict(value=f'{value / KM_PER_MILE:.1f}', state=_stale_or(OK, ctx), reason=None)
        return dict(value=f'{value:.1f}', state=_stale_or(OK, ctx), reason=None)

    if field_id == 'distance':
        value, st = game('distance')
        if st != OK:
            return dict(value=None, state=st, reason='no distance')
        if ctx.units == UNITS_IMPERIAL:
            return dict(value=f'{value / 1609.344:.2f}', state=_stale_or(OK, ctx), reason=None)
        return dict(value=f'{value / 1000:.2f}', state=_stale_or(OK, ctx), reason=None)

    if field_id == 'climbing':
        value, st = game('climbing')
        if st != OK:
            return dict(value=None, state=st, reason='no climbing')
        if ctx.units == UNITS_IMPERIAL:
            return dict(value=f'{value / METRES_PER_FOOT:.0f}', state=_stale_or(OK, ctx), reason=None)
        return dict(value=f'{value:.0f}', state=_stale_or(OK, ctx), reason=None)

    if field_id == 'gradient':
        value, st = game('grade')
        if st != OK:
            return dict(value=None, state=st, reason='no gradient')
        return dict(value=f'{value * 100:.1f}', state=_stale_or(OK, ctx), reason=None)

    if field_id == 'elapsed':
        stats = stats or {}
        raw = _number(stats.get('elapsedTime')) if isinstance(stats, dict) else None
        if raw is None:
            return dict(value=None, state=MISSING, reason='Sauce has no value yet')
        return dict(value=_duration(raw), state=_stale_or(OK, ctx), reason=None)

    if field_id == 'ride_time':
        value, st = game('time')
        if st != OK:
            return dict(value=None, state=st, reason='no ride time')
        return dict(value=_duration(value), state=_stale_or(OK, ctx), reason=None)

    raise KeyError(field_id)


UNIT_SUFFIX = {
    'w': 'W', 'bpm': 'bpm', 'rpm': 'rpm', 'kj': 'kJ', 'percent': '%', 'wkg': 'W/kg',
}

UNITS = {'speed', 'distance', 'elevation'}
UNIT_SUFFIX_BY_SYSTEM = {
    'speed': {UNITS_IMPERIAL: 'mph', UNITS_METRIC: 'km/h'},
    'distance': {UNITS_IMPERIAL: 'mi', UNITS_METRIC: 'km'},
    'elevation': {UNITS_IMPERIAL: 'ft', UNITS_METRIC: 'm'},
}


def unit_suffix(field_id, units):
    spec = BY_ID[field_id]
    if spec.unit in UNIT_SUFFIX_BY_SYSTEM:
        return UNIT_SUFFIX_BY_SYSTEM[spec.unit][units]
    return UNIT_SUFFIX.get(spec.unit, '')
