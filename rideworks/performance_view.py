"""Cheap presentation summaries of persisted trusted results; no native reads.

The rolling signal is the raw maximum in (t - 42 days, t], tied by earliest
Activity start then ID. Events occur at ride starts and exact 42-day expiry.
An unknown-zone Activity date cannot establish membership in a clock window;
that result remains in source-dated period views and lifetime evidence, explicitly.
"""
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
import heapq
from math import ceil, floor
from zoneinfo import ZoneInfo


PERFORMANCE_ZONE = ZoneInfo('America/Los_Angeles')


def _stamp(point):
    return datetime.fromisoformat(point['start_time']) if point['absolute_time'] else None


def months_before(stamp, count):
    month_index = stamp.year * 12 + stamp.month - 1 - count
    year, month = divmod(month_index, 12)
    month += 1
    return stamp.replace(year=year, month=month, day=min(stamp.day, monthrange(year, month)[1]))


def strongest(points, indexes):
    return min(indexes, key=lambda i: (-points[i]['average_watts'], points[i]['date_key'], points[i]['activity_id']), default=None)


def power_domain(values):
    """Return a padded, readable domain for visible trend values."""
    if not values:
        return dict(low=0, high=10, step=5)
    low, high = min(values), max(values)
    padding = max(5, (high - low) * .1)
    step = max(5, ceil((high - low + 2 * padding) / 25) * 5)
    bottom = max(0, floor((low - padding) / step) * step)
    top = max(bottom + step, ceil((high + padding) / step) * step)
    return dict(low=bottom, high=top, step=step)


def peak_trend(points, *, start, as_of):
    """Monthly-winner-preserving ceiling on the LA calendar chart axis."""
    if as_of.tzinfo is None or (start is not None and start.tzinfo is None):
        raise ValueError('Performance range boundaries require established timezones')
    start_day = start.astimezone(PERFORMANCE_ZONE).date() if start else None
    end_day = as_of.astimezone(PERFORMANCE_ZONE).date()
    candidates = []
    for index, point in enumerate(points):
        if point['absolute_time']:
            stamp = datetime.fromisoformat(point['start_time'])
            if stamp > as_of or (start is not None and stamp < start):
                continue
            day = stamp.astimezone(PERFORMANCE_ZONE).date()
        else:
            day = date.fromisoformat(point['date_day'])
            if day > end_day or (start_day is not None and day < start_day):
                continue
            # Noon is a chart coordinate only, never the source ride time.
            stamp = datetime.combine(day, time(12), PERFORMANCE_ZONE)
        candidates.append(dict(index=index, coordinate=stamp.timestamp() * 1000,
                               month=day.strftime('%Y-%m')))
    candidates.sort(key=lambda item: (item['coordinate'], points[item['index']]['date_key'],
                                      points[item['index']]['activity_id']))
    by_month = {}
    for item in candidates:
        by_month.setdefault(item['month'], []).append(item)
    winners = []
    for month, items in sorted(by_month.items()):
        index = strongest(points, [item['index'] for item in items])
        winner = next(item for item in items if item['index'] == index)
        winners.append(winner | dict(monthly=True))

    def ordinal(month):
        return int(month[:4]) * 12 + int(month[5:])

    def ceiling(left, right):
        between = [item for item in candidates
                   if left['coordinate'] < item['coordinate'] < right['coordinate']]
        # At coincident coordinates only the strongest can exceed a segment.
        unique = {}
        for item in between:
            x = item['coordinate']
            previous = unique.get(x)
            if previous is None or strongest(points, [previous['index'], item['index']]) == item['index']:
                unique[x] = item
        stack = [left]
        for item in [*unique.values(), right]:
            while len(stack) >= 2:
                a, b = stack[-2:]
                cross = ((b['coordinate'] - a['coordinate']) *
                         (points[item['index']]['average_watts'] - points[a['index']]['average_watts']) -
                         (points[b['index']]['average_watts'] - points[a['index']]['average_watts']) *
                         (item['coordinate'] - a['coordinate']))
                if cross < 0:
                    break
                stack.pop()
            stack.append(item)
        return stack

    segments = []
    for winner in winners:
        if not segments or ordinal(winner['month']) != ordinal(segments[-1][-1]['month']) + 1:
            segments.append([winner])
        else:
            segments[-1].extend(ceiling(segments[-1][-1], winner)[1:])
    values = [points[item['index']]['average_watts'] for segment in segments for item in segment]
    minimum = min([start.timestamp() * 1000 if start else as_of.timestamp() * 1000] +
                  [item['coordinate'] for item in candidates])
    maximum = max([as_of.timestamp() * 1000] + [item['coordinate'] for item in candidates])
    return dict(visible=[item['index'] for item in candidates],
                coordinates={str(item['index']): item['coordinate'] for item in candidates}, segments=segments,
                minimum=minimum, maximum=maximum, domain=power_domain(values))


def performance_view(points, *, as_of=None):
    as_of = as_of or datetime.now(timezone.utc)
    if as_of.tzinfo is None:
        raise ValueError('Performance as-of time must have an established timezone')
    as_of = as_of.astimezone(timezone.utc)
    window = timedelta(days=42)
    timed = [(i, _stamp(p)) for i, p in enumerate(points) if p['absolute_time']]
    timed = [(i, t) for i, t in timed if t <= as_of]
    events = {}
    for i, stamp in timed:
        events.setdefault(stamp, []).append(i)
        if stamp + window <= as_of:
            events.setdefault(stamp + window, [])
    heap, steps = [], []
    stamps = dict(timed)
    previous = object()
    for stamp, arrivals in sorted(events.items()):
        for i in arrivals:
            heapq.heappush(heap, (-points[i]['average_watts'], stamps[i], points[i]['activity_id'], i))
        while heap and heap[0][1] <= stamp - window:
            heapq.heappop(heap)
        selected = heap[0][-1] if heap else None
        if selected != previous:
            steps.append(dict(at=stamp.isoformat(), index=selected))
            previous = selected
    current = strongest(points, [i for i, stamp in timed if as_of - window < stamp <= as_of])
    latest = max(range(len(points)), key=lambda i: (points[i]['date_key'], points[i]['activity_id']), default=None)
    year_cutoff = months_before(as_of, 12)
    year = strongest(points, [i for i, stamp in timed if year_cutoff <= stamp <= as_of])
    lifetime = strongest(points, range(len(points)))
    ages = {str(i): int((as_of - stamp).total_seconds() // 86400) for i, stamp in timed}
    return dict(as_of=as_of.isoformat(), rolling_days=42,
                range_starts={key: months_before(as_of, months).isoformat()
                              for key, months in [('3mo',3),('6mo',6),('1yr',12),('3yr',36)]},
                rolling=steps, summaries=dict(current=current, latest=latest, year=year, lifetime=lifetime),
                ages_days=ages, unknown_timezones=sum(not p['absolute_time'] for p in points))
