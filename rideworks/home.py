"""Home presentation using the existing RideWorks shell and evidence boundary."""
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from calendar import month_abbr, monthrange
from decimal import Decimal
from html import escape
import json
from math import ceil, floor, isfinite, log10
from urllib.parse import urlencode

from .dashboard import dashboard
from .goals import query_zone
from .performance_view import PERFORMANCE_ZONE, months_before, power_domain
from .web import browser_time, detail_rows, duration, local_time, shell


def safe_json(value):
    return json.dumps(value,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')


def miles(value):
    return 'Unavailable' if value is None else f'{value:,.1f} mi'


def training_overview(data, training, current_ftp, bests):
    """Present existing model, dated FTP, mileage and cached observed power."""
    days = [d for d in training['days'] if d['day'] <= data['today']
            and d.get('fitness') is not None and isfinite(d['fitness'])]
    latest = days[-1] if days else None
    fitness = f'{latest["fitness"]:,.1f}' if latest else 'Unavailable'
    change = latest.get('changes7', {}).get('fitness') if latest else None
    if change is not None and isfinite(change):
        delta = f'{change:+.1f}' if round(change, 1) else '0.0'
        fitness_note = f'{delta} points vs. 7 days ago'
    else:
        fitness_note = '7-day change unavailable'
    if latest and latest['day'] != data['today']:
        fitness_note = f'As of {escape(latest["day"])} · {fitness_note.replace("ago", "earlier")}'
    if latest and latest.get('early_history_provisional'):
        fitness_note += ' · Early history provisional'
    ftp = current_ftp.get('value')
    ftp_text = f'{ftp:,} W' if ftp is not None else 'Unavailable'
    last, previous = data['last7']['miles'], data['prior7']['miles']
    if last is None or previous is None:
        mileage_note = 'Previous 7-day comparison unavailable'
    else:
        difference = last - previous
        mileage_note = (f'{difference:+,.1f} mi vs. previous 7 days' if round(difference, 1)
                        else '0.0 mi vs. previous 7 days')
    if data['last7'].get('distance_unavailable') or data['prior7'].get('distance_unavailable'):
        mileage_note += ' · Some distances unavailable'
    def metric(name, title, value, note):
        unavailable = ' class="metric-unavailable"' if value == 'Unavailable' else ''
        return f'<div class="home-status-row" id="home-{name}"><span>{title}</span><strong{unavailable}>{value}</strong><span class="home-status-context">{note}</span></div>'
    fitness_html = metric('fitness', '<a href="/training-state">Fitness (42-day)</a>', fitness, fitness_note)
    ftp_html = metric('ftp', 'FTP', ftp_text, '<a href="/performance/ftp">View FTP History</a>')
    mileage_html = metric('last7', 'Last 7 days', miles(last), mileage_note)
    labels = ((5,'5 seconds'), (60,'1 minute'), (300,'5 minutes'), (1200,'20 minutes'))
    power_rows = ''.join(f'<div class="home-power-best"><span>{label}</span><strong>{bests["points"][seconds]["rounded_watts"]:,} W</strong></div>'
                         if seconds in bests['points'] else
                         f'<div class="home-power-best"><span>{label}</span><strong class="metric-unavailable">Unavailable</strong></div>'
                         for seconds,label in labels)
    warning = '<span class="home-power-pending" title="Some recent power profiles need an update; bests may be incomplete."> · Update needed</span>' if bests['pending'] else ''
    return f'<section class="panel home-summary" aria-labelledby="home-overview-title"><h2 id="home-overview-title">Training Overview</h2><div class="home-overview-grid"><section class="home-current-status" aria-labelledby="home-current-title"><h3 id="home-current-title">Current status</h3>{fitness_html}{ftp_html}{mileage_html}</section><section class="home-power-bests" aria-labelledby="home-power-bests-title"><h3 id="home-power-bests-title" title="Qualifying observed Virtual Ride power">90-day Power Bests{warning}</h3>{power_rows}</section></div></section>'


def recent_race_watts(store, recent):
    """Read current race evidence only for the bounded Home cohort."""
    identities = [row['activity_id'] for row in recent]
    if not identities:
        return {}
    placeholders = ','.join('?' for _ in identities)
    return {row['activity_id']: json.loads(row['values_json']).get('avg_watts')
            for row in store.connection.execute(
                f'SELECT activity_id, values_json FROM race_results WHERE activity_id IN ({placeholders})',
                identities)}


def recent_ride_link(row):
    """Link the ride title to its activity review."""
    title = escape(row['title'])
    identity = escape(row['activity_id'], quote=True)
    return f'<a class="home-recent-ride" href="/activities/{identity}">{title}</a>'


def weekly_chart(weeks):
    values = [value for w in weeks for value in (w['bar_miles'],w['needed_miles_per_week']) if value is not None]
    maximum = max(values,default=0) or 1
    bars, points, lines = [], [], []
    path = ''
    for i, week in enumerate(weeks):
        value, needed = week['bar_miles'], week['needed_miles_per_week']
        height = 120*(value or 0)/maximum
        day = datetime.fromisoformat(week['start']).strftime('%b %d')
        label = miles(value)
        kind = week['bar_kind']
        partial = ' home-mileage-current' if week['current'] else ''
        context = 'actual, partial week' if week['current'] else 'actual'
        bars.append(f'<g data-week="{week["start"]}" data-bar-kind="{kind}" data-mileage-value="{label}" tabindex="0" role="img" aria-label="Week of {day}, {context}: {label}" aria-describedby="mileage-tooltip"><rect class="home-mileage-hit" x="{40+i*45}" y="18" width="38" height="125"/><rect class="home-mileage-bar home-mileage-{kind}{partial}" x="{45+i*45}" y="{140-height:.3f}" width="26" height="{height:.3f}"/>')
        if value is None:
            bars.append(f'<text x="{58+i*45}" y="132" text-anchor="middle">—</text>')
        if i % 3 == 0 or i == 11:
            bars.append(f'<text x="{58+i*45}" y="160" text-anchor="middle">{day}</text>')
        bars.append('</g>')
        if needed is None:
            if path: lines.append(f'<path class="home-needed-line" d="{path}"/>'); path = ''
        else:
            px, py = 58+i*45, 140-120*needed/maximum
            path += f'{"L" if path else "M"}{px},{py:.3f} '
            label = miles(needed)
            points.append(f'<g data-needed-week="{week["start"]}" data-mileage-value="{label}" tabindex="0" role="img" aria-label="Week of {day}, needed average: {label}" aria-describedby="mileage-tooltip"><circle class="home-mileage-hit" cx="{px}" cy="{py:.3f}" r="10"/><circle class="home-needed-point" cx="{px}" cy="{py:.3f}" r="3.5"/></g>')
    if path: lines.append(f'<path class="home-needed-line" d="{path}"/>')
    return f'''<svg class="home-chart" id="home-mileage-chart" viewBox="0 0 600 180" role="group" aria-label="Completed weekly cycling miles and needed average miles per week toward the annual goal">
<line class="chart-grid" x1="40" x2="585" y1="140" y2="140"/><line class="chart-grid" x1="40" x2="585" y1="20" y2="20"/>
<text x="35" y="143" text-anchor="end">0</text><text x="35" y="24" text-anchor="end">{maximum:.0f}</text>{''.join(bars)}{''.join(lines)}{''.join(points)}</svg>
<output id="mileage-tooltip" class="home-mileage-tooltip" role="status" hidden></output>'''


def annual_mileage_chart(series, today, *, full_year=False, color_years=None):
    """Show a calendar-clamped window of cumulative recorded yearly mileage."""
    current = date.fromisoformat(today)
    first, last = (1, 12) if full_year else (max(1, current.month-3), min(12, current.month+1))
    count = last-first+1
    width = 1200 if full_year else 600
    left, right = 80, width-25
    plot_width = right-left
    palette = ('#2563eb', '#d97706', '#0d9488', '#be123c', '#7c3aed', '#15803d',
               '#be185d', '#92400e', '#0369a1', '#4d7c0f', '#9333a5', '#b45309',
               '#0f766e', '#c2410c', '#4338ca', '#9f1239', '#3f6212', '#a21caf',
               '#155e75', '#a16207', '#6d28d9', '#b91c1c', '#047857', '#475569')
    year_indexes = {year: i for i, year in enumerate(color_years if color_years is not None
                                                     else (s['year'] for s in series))}
    def color(year):
        index = year_indexes[year]
        return palette[index] if index < len(palette) else f'hsl({(index*137.508)%360:.3f} 65% 38%)'

    def position(day):
        # Month fractions align March in leap and common years; Jan 1 of the
        # next year denotes the right boundary of a December window.
        return left+plot_width*((day.month-first)+(day.day-1)/monthrange(day.year,day.month)[1])/count

    visible = []
    for s in series:
        start = date(s['year'], first, 1)
        end = date(s['year']+1, 1, 1) if last == 12 else date(s['year'], last+1, 1)
        points = [(date.fromisoformat(p['day']), p['miles']) for p in s['points']]
        if not points or points[-1][0] < start:
            visible.append([])
            continue
        before = [p for p in points if p[0] <= start]
        clipped = [(start, before[-1][1])] if before else []
        clipped.extend(p for p in points if start < p[0] < end)
        if points[-1][0] >= end:
            prior = [p for p in points if p[0] < end]
            clipped.append((end, prior[-1][1]))
        visible.append(clipped)

    legend = ''.join(
        f'<span class="home-annual-legend-{year_indexes[s["year"]]}" data-year="{s["year"]}"><svg class="home-annual-legend-swatch" aria-hidden="true"><rect width="3" height="100%" fill="{color(s["year"])}"/></svg><b>{s["year"]}</b><span>{miles(s["points"][-1]["miles"]) + (" YTD" if s["year"] == current.year else " recorded") if s["points"] else "No data"}</span></span>'
        for s in series)
    legend_html = f'<div class="home-annual-legend">{legend}</div>'
    if not any(visible):
        return '<p class="home-annual-empty">No recorded cycling distances in this window.</p>'+legend_html
    observed_min = min(value for points in visible for _, value in points)
    observed_max = max(value for points in visible for _, value in points)
    span = observed_max-(0 if full_year else observed_min)
    pad = max(span*.05, abs(observed_max)*.005, .1) if span else max(abs(observed_max)*.05, 1)
    lower = 0 if full_year else max(0, observed_min-pad)
    upper = observed_max+pad
    rough = (upper-lower)/5
    magnitude = 10**floor(log10(rough))
    step = next(multiplier*magnitude for multiplier in (1, 2, 2.5, 5, 10)
                if multiplier*magnitude >= rough)
    first_tick = floor(lower/step)
    last_tick = ceil(upper/step)
    minimum, maximum = first_tick*step, last_tick*step
    decimals = max(0, -Decimal(str(step)).normalize().as_tuple().exponent)
    def x(day, year):
        return right if day.year > year else position(day)
    def y(value):
        return 260-225*(value-minimum)/(maximum-minimum)
    axes = []
    for tick in range(first_tick, last_tick+1):
        value = tick*step
        pos = y(value)
        axes.append(f'<line class="chart-grid" x1="{left}" x2="{right}" y1="{pos:.3f}" y2="{pos:.3f}"/>')
        axes.append(f'<text x="72" y="{pos+4:.3f}" text-anchor="end">{value:,.{decimals}f}</text>')
    for month in range(first,last+1):
        px = left+plot_width*(month-first+.5)/count
        axes.append(f'<text class="home-annual-month" x="{px:.3f}" y="286" text-anchor="middle">{month_abbr[month]}</text>')
    paths = []
    for index in reversed(range(len(series))):
        s, points = series[index], visible[index]
        if not points:
            continue
        vertices = [point for i, point in enumerate(points)
                    if i == 0 or i == len(points)-1 or
                    not points[i-1][1] == point[1] == points[i+1][1]]
        path = f'M{x(vertices[0][0],s["year"]):.3f},{y(vertices[0][1]):.3f} '
        for day, value in vertices[1:]:
            path += f'L{x(day,s["year"]):.3f},{y(value):.3f} '
        year_index = year_indexes[s['year']]
        current_class = ' home-annual-current' if s['year'] == current.year else ''
        paths.append(f'<path class="home-annual-line home-annual-{year_index}{current_class}" data-year="{s["year"]}" stroke="{color(s["year"])}" d="{path}"/>')
        last_day = date.fromisoformat(s['points'][-1]['day'])
        if points[-1][0] == last_day and last_day.month <= last:
            value = points[-1][1]
            px, py = x(last_day,s['year']), y(value)
            description = f'{s["year"]}: {miles(value)} recorded through {last_day.isoformat()}'
            paths.append(f'<g tabindex="0" role="img" aria-label="{description}" aria-describedby="annual-tooltip" data-annual-value="{description}"><circle class="home-annual-hit" cx="{px:.3f}" cy="{py:.3f}" r="12"/><circle class="home-annual-point home-annual-{year_index}" fill="{color(s["year"])}" cx="{px:.3f}" cy="{py:.3f}" r="4"/></g>')
            if s['year'] == current.year:
                anchor = 'start' if px < 200 else 'end'
                paths.append(f'<text class="home-annual-endpoint" x="{px:.3f}" y="{max(18,py-10):.3f}" text-anchor="{anchor}">{value:,.1f}</text>')
    missing = sum(s['distance_unavailable'] for s in series)
    coverage = f' {missing} cycling Activities lack distance.' if missing else ''
    axis_note = 'The vertical axis starts at zero.' if full_year else 'The vertical axis may start above zero to show the visible range.'
    return f'''<svg class="home-chart home-annual-chart" id="home-annual-chart" viewBox="0 0 {width} 300" role="group" aria-labelledby="annual-chart-title annual-chart-desc" data-y-min="{minimum}" data-y-max="{maximum}"><title id="annual-chart-title">Recorded cumulative cycling mileage by year</title><desc id="annual-chart-desc">Calendar months align across years. Lines connect recorded cumulative distances; history may be incomplete. Prior years end at the last known distance.{coverage} {axis_note} Endpoints provide dates and values. Goal pace is arithmetic, not a training recommendation.</desc>{''.join(axes)}{''.join(paths)}</svg><output id="annual-tooltip" class="home-mileage-tooltip" role="status" hidden></output>{legend_html}'''


def home_trend_window(today, zone):
    start = months_before(today, 6)
    midnight = lambda day: datetime.combine(day, time.min, tzinfo=zone).timestamp()
    return start, midnight(start), midnight(start + timedelta(days=1)), midnight(today + timedelta(days=1))


def trend_axes(end, zone, low, high, *, whole=False):
    """Shared Home SVG frame; calendar ticks do not resample source values."""
    _, first, _, last = home_trend_window(end, zone)
    parts = [f'<line class="chart-grid" x1="80" x2="570" y1="{y}" y2="{y}"/>' for y in (36,156)]
    for value, py in ((high,40),(low,160)):
        label = f'{value:.0f}' if whole else f'{value:.1f}'
        parts.append(f'<text x="72" y="{py}" text-anchor="end">{label}</text>')
    for offset in range(6, -1, -1):
        tick = months_before(end,offset)
        stamp = datetime.combine(tick, time.min, tzinfo=zone).timestamp()
        px = 80+490*(stamp-first)/(last-first)
        anchor = 'start' if offset == 6 else 'end' if offset == 0 else 'middle'
        label = tick.strftime('%b')
        label_class = 'home-axis-month'
        if offset not in (0,6): label_class += ' home-axis-intermediate'
        parts.append(f'<line class="chart-grid" x1="{px:.3f}" x2="{px:.3f}" y1="36" y2="156"/><text class="{label_class}" x="{px:.3f}" y="186" text-anchor="{anchor}">{label}</text>')
    return ''.join(parts)


def fitness_chart(data, zone: tzinfo = timezone.utc):
    """Present accepted daily Fitness, using the full page's calendar cutoff."""
    end = date.fromisoformat(data['today'])
    start, first, _, last = home_trend_window(end, zone)
    days = [d for d in data['days'] if start.isoformat() < d['day'] <= end.isoformat()]
    known = [d for d in days if d['fitness'] is not None and isfinite(d['fitness'])]
    if not known:
        return '<p class="empty">No usable Fitness history in the last six months.</p>'
    values = [d['fitness'] for d in known]
    padding = max((max(values)-min(values))*.1,.5)
    low, high = max(0,min(values)-padding), max(values)+padding
    x = lambda day: 80+490*(datetime.combine(day,time.min,tzinfo=zone).timestamp()-first)/(last-first)
    parts, path, previous = [], '', None
    for day in days:
        stamp = date.fromisoformat(day['day'])
        value = day['fitness']
        if value is None or not isfinite(value):
            if path: parts.append(f'<path class="home-power-line" d="{path}"/>')
            path, previous = '', None
            continue
        if previous is not None and stamp-previous != timedelta(days=1):
            parts.append(f'<path class="home-power-line" d="{path}"/>')
            path = ''
        px = x(stamp)
        py = 156-120*(value-low)/(high-low)
        path += f'{"L" if path else "M"}{px:.3f},{py:.3f} '
        # A dot also makes isolated source days visible without bridging gaps.
        parts.append(f'<circle class="home-power-point home-fitness-point" data-day="{day["day"]}" data-value="{value}" cx="{px:.3f}" cy="{py:.3f}" r="1.5"/>')
        previous = stamp
    if path: parts.append(f'<path class="home-power-line" d="{path}"/>')
    latest = known[-1]
    px = x(date.fromisoformat(latest['day']))
    py = 156-120*(latest['fitness']-low)/(high-low)
    label = f'{latest["fitness"]:.1f}'
    # Short histories can end at the left edge. Keep their label in the frame.
    anchor = 'start' if px < 150 else 'end'
    parts.append(f'<g class="home-chart-endpoint" data-day="{latest["day"]}" data-value="{latest["fitness"]}"><circle class="home-power-point" cx="{px:.3f}" cy="{py:.3f}" r="4"/><text x="{px:.3f}" y="{py-12:.3f}" text-anchor="{anchor}">{label}</text></g>')
    note = f'<p class="home-trend-note">Latest available: {latest["day"]}.</p>' if latest['day'] != data['today'] else ''
    provisional = ' Early history is provisional.' if any(d.get('early_history_provisional') for d in days) else ''
    return f'''<svg class="home-chart home-trend-chart" id="home-fitness-chart" viewBox="0 0 600 200" role="img" aria-labelledby="fitness-chart-title fitness-chart-desc" data-range-start="{start}" data-range-end="{end}" data-y-min="{low}" data-y-max="{high}">
<title id="fitness-chart-title">Fitness (42-day) over the last six months</title><desc id="fitness-chart-desc">Latest available Fitness: {label} on {latest['day']}. Model of selected daily cycling stress, not measured physiology or readiness. Unscored rides can understate load; dates without records are not confirmed rest.{provisional}</desc>
{trend_axes(end,zone,low,high)}{''.join(parts)}</svg>{note}'''


def power_chart(performance, zone):
    peak, points = performance['peak'], performance['points']
    today = datetime.fromisoformat(performance['range_end']).astimezone(zone).date()
    start, first, visible_start, last = home_trend_window(today, zone)

    def coordinate(vertex):
        point = points[vertex['index']]
        if point['absolute_time']:
            return vertex['coordinate']/1000
        return datetime.combine(date.fromisoformat(point['date_day']), time(12), tzinfo=zone).timestamp()

    segments, values = [], []
    for segment in peak['segments']:
        positioned = [(vertex, coordinate(vertex), points[vertex['index']]['average_watts']) for vertex in segment]
        visible = [watts for _, stamp, watts in positioned if visible_start <= stamp < last]
        for (_, a, a_watts), (_, b, b_watts) in zip(positioned, positioned[1:]):
            if a != b:
                for boundary in (visible_start, last):
                    if min(a,b) < boundary < max(a,b):
                        visible.append(a_watts + (b_watts-a_watts)*(boundary-a)/(b-a))
        if visible:
            segments.append(positioned)
            values.extend(visible)
    if not values:
        return '<p class="empty">No eligible 20-minute results in this range.</p>'
    domain = power_domain(values)
    low, high = domain['low'], domain['high']
    x = lambda stamp: 80+490*(stamp-first)/(last-first)
    y = lambda watts: 156-120*(watts-low)/(high-low)
    paths, markers = [], []
    for segment in segments:
        path = ''
        for vertex, stamp, watts in segment:
            point = points[vertex['index']]
            px, py = x(stamp), y(watts)
            path += f'{"L" if path else "M"}{px:.3f},{py:.3f} '
            if not visible_start <= stamp < last:
                continue
            if point['absolute_time']:
                local_date = datetime.fromisoformat(point['start_time']).astimezone(PERFORMANCE_ZONE)
                label_date = local_date.strftime('%b %d, %Y %H:%M %Z')
            else:
                local_date = date.fromisoformat(point['date_day'])
                label_date = point['date_day'] + ' · timezone unknown'
            label = f'{label_date} · {point["title"]} · {point["rounded_watts"]} W'
            hover = f'{point["rounded_watts"]} W · {local_date.strftime("%m/%d/%y")}'
            markers.append(f'''<a href="/activities/{escape(point['activity_id'], quote=True)}" class="home-power-vertex" data-point-index="{vertex['index']}" data-coordinate="{vertex['coordinate']}" data-power-value="{hover}" data-watts="{point['rounded_watts']}" aria-label="{escape(label, quote=True)}"><circle class="home-power-point" cx="{px:.3f}" cy="{py:.3f}" r="4"/></a>''')
        paths.append(f'<path class="home-power-line" clip-path="url(#home-power-clip)" d="{path}"/>')
    return f'''<svg class="home-chart home-trend-chart" id="home-power-chart" viewBox="0 0 600 200" role="group" aria-labelledby="power-chart-title power-chart-desc" data-range-start="{start}" data-range-end="{today}" data-y-min="{low}" data-y-max="{high}"><title id="power-chart-title">20-minute Peak trend over the last six months</title><desc id="power-chart-desc">Monthly bests and intermediate peaks; missing months break the line.</desc>
<defs><clipPath id="home-power-clip"><rect x="{x(visible_start):.3f}" y="36" width="{570-x(visible_start):.3f}" height="120"/></clipPath></defs>
{trend_axes(today,zone,low,high,whole=True)}{''.join(paths)}{''.join(markers)}</svg>
<output id="home-power-tooltip" class="home-mileage-tooltip" role="tooltip" hidden></output>'''


def home_page(store, query='', *, cache_writes=None, strava_settings=None):
    own_cache_writes = cache_writes is None
    pending = ([], []) if own_cache_writes else cache_writes
    with store._transaction(write=True):
        html = _home_page(store, query, cache_writes=pending, strava_settings=strava_settings)
        if own_cache_writes:
            from .planning import write_history_caches
            write_history_caches(store, pending)
        return html


def _home_page(store, query='', *, cache_writes, strava_settings):
    zone = query_zone(query,'home_tz')
    if zone is None:
        return shell('Home','''<div class="home-redesign"><header><h1>Home</h1></header><section class="panel"><h2>Cycling mileage and Power</h2><p>Invalid timezone. Supply one valid timezone or omit the parameter to use America/Los_Angeles.</p><p><a href="/activities">Activities</a> · <a href="/performance">Power</a></p></section></div>''',active='home')
    data = dashboard(store,zone.key)
    goal, ytd, performance = data['goal'], data['ytd'], data['performance']
    target = data['target_miles']
    settings = '/mileage?'+urlencode({'tz':zone.key})+'#annual-goal'
    progress = f'<p><a href="{settings}">Set annual goal</a></p>'
    if target is not None:
        display_target = format(Decimal(target),',f')
        if goal:
            needed = goal['needed_miles_per_week']
            progress = f'<p class="home-annual-remaining">{miles(goal["remaining_miles"])} to goal</p>'
            if goal['remaining_miles'] == 0:
                progress += '<p>Yearly goal reached.</p>'
            elif needed is None:
                progress += '<p>Year ended; weekly goal pace unavailable.</p>'
            else:
                progress += f'<p>Ride {ceil(needed):,} miles/week to meet yearly goal of {escape(display_target)} miles.</p>'
        else:
            progress = '<p>Remaining miles unavailable; no supported YTD distance.</p>'
    annual_chart = annual_mileage_chart(data['annual_series'], data['today'],
                                        color_years=[s['year'] for s in data['annual_history']])
    comparison = performance['recent']
    insights = []
    if comparison and comparison['available']:
        diff = comparison['current']['rounded_watts']-comparison['prior']['rounded_watts']
        text = f'Latest eligible best-20: {abs(diff)} W {"above" if diff>0 else "below"} the previous six-week best.' if diff else 'Latest eligible best-20 matches the previous six-week best.'
        insights.append(text)
    insight_panel = '<details class="home-insights"><summary>Recent performance context</summary>'+''.join(f'<p>{escape(text)}</p>' for text in insights)+'<p>The best-20 comparison uses the accepted (Activity start − 42 days, Activity start) window, excluding both endpoints and the current ride. Details are available in Activity Review.</p></details>' if insights else ''
    # Defer both cache batches until the full response has been rendered.
    from .planning import plan
    from .planning_page import today_card
    plan_data = plan(store,zone.key,as_of=datetime.fromisoformat(data['as_of']),cache_writes=cache_writes)
    advisor = today_card(plan_data,compact=True,include_completed=False,home_visual=True)
    from .strava_effort import chip, for_store as relative_effort_ratings
    ratings = relative_effort_ratings(store) if data['recent'] else {}
    from .segments import tracked_counts, tracked_link
    segment_counts = tracked_counts(store, [row['activity_id'] for row in data['recent']])
    race_watts = recent_race_watts(store, data['recent'])
    rows = []
    for row in data['recent']:
        watts = race_watts.get(row['activity_id'])
        race_power = '—' if watts is None else f'{watts} W'
        rows.append(f'''<tr class="home-recent-row" data-activity-id="{row['activity_id']}"><td data-label="Date">{browser_time(row,compact=True)}</td><td class="home-effort">{chip(ratings.get(row['activity_id']))}</td><td data-label="Ride">{recent_ride_link(row)}</td><td data-label="Distance">{miles(row['distance']/1609.344 if row['distance'] is not None else None)}</td><td data-label="Duration">{duration(row['duration'])}</td><td data-label="Avg Pwr" class="home-avg-power">{'Unavailable' if row['average_power'] is None else f'{row["average_power"]:,g} W'}</td><td data-label="Race Avg W" class="home-race-power" title="Zwift screenshot race average">{escape(race_power)}</td><td data-label="Segments">{tracked_link(row['activity_id'], segment_counts.get(row['activity_id'], 0))}</td></tr>''')
    recent = f'<div class="home-recent-list"><table class="home-recent-table"><thead><tr><th>Date</th><th><abbr title="Strava Relative Effort">Effort</abbr></th><th>Ride</th><th>Distance</th><th>Duration</th><th>Avg Pwr</th><th>Race Avg W</th><th>Segments</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>' if rows else '<p class="empty">No cycling Activities yet.</p>'
    week_rows = ''.join(f'<tr><td>{w["start"]}</td><td>{miles(w["miles"])}</td><td>{miles(g["needed_miles_per_week"])}</td><td>{w["file_count"]}</td><td>{w["api_count"]}</td><td>{w["distance_unavailable"]}</td></tr>' for w,g in zip(data['weeks'],data['weekly_goal']))
    details = [('Browser timezone',zone.key),('YTD start',ytd['start']),('As of',data['as_of']),
        ('YTD contributing Activities',ytd['contributing_activities']),('YTD file distance',miles(ytd['file_miles'])),
        ('YTD file contribution count',ytd['file_count']),('YTD API distance',miles(ytd['api_miles'])),
        ('YTD API contribution count',ytd['api_count']),('YTD distance unavailable',ytd['distance_unavailable']),
        ('Cycling Activities without supported date',data['diagnostics']['date_unavailable']),
        ('Cycling source dates with unknown timezone',data['diagnostics']['timezone_unknown']),
        ('Last 7 days start',data['last7']['start']),('Previous 7 days start',data['prior7']['start']),
        ('Previous 7 days distance',miles(data['prior7']['miles'])),
        ('This week actual distance',miles(data['this_week']['miles'])),
        ('Included classifications',str(data['diagnostics']['included_classifications'])),
        ('Excluded classifications',str(data['diagnostics']['excluded_classifications']))]
    if goal:
        details += [('Calendar days elapsed',goal['calendar_days_elapsed']),('Calendar days in year',goal['calendar_days_in_year']),
                    ('Linear target to date (mi)',goal['target_to_date']),('Pace difference (mi)',goal['pace_difference']),
                    ('Remaining calendar days after today',goal['remaining_calendar_days']),
                    ('Needed average miles per week',goal['needed_miles_per_week'])]
    sync_status = 'Last sync: '+local_time(data['successful_sync'],compact=True) if data['successful_sync'] else 'No successful sync recorded'
    sync = f'<p class="home-sync">{sync_status} · <a href="/settings">Settings</a></p>'
    if strava_settings:
        notice = escape(strava_settings.home_sync_notice or '')
        if strava_settings.home_connection():
            sync += f'''<form id="home-strava-sync" method="post" action="/settings/strava/sync">
<input type="hidden" name="nonce" value="{escape(strava_settings.nonce, quote=True)}">
<button type="submit">Sync now</button></form>
<p id="home-strava-check" role="status">Checking Strava for new rides…</p>'''
        else:
            sync += '<p id="home-strava-check">Strava connection unavailable. See Settings.</p>'
        sync = f'<div class="home-strava">{sync}<p id="home-sync-outcome" role="status">{notice}</p></div>'
    from .training_state import training_state
    from .training_state_page import training_home
    training_data = training_state(store, zone.key, as_of=datetime.fromisoformat(data['as_of']), cache_writes=cache_writes[0])
    training = training_home(store, zone.key, data=training_data)
    from .power_curve import recent_bests
    bests = recent_bests(store, datetime.fromisoformat(data['as_of']))
    overview = training_overview(data, training_data, plan_data['current_ftp'], bests)
    compact = {k:v for k,v in data.items() if k not in ('recent','annual_history')}
    compact['recent'] = [{k:r[k] for k in ('activity_id','title','activity_type','start_time','absolute_time','date_text','distance','duration','distance_source','duration_source','average_power','average_power_source')} for r in data['recent']]
    return shell('Home',f'''<div class="home-redesign"><header class="home-heading"><div><h1>Home</h1><p>{data['year']} cycling mileage · Virtual Ride + outdoor Ride</p></div>{sync}</header>
<div class="home-lead">{overview}{advisor}</div>
<div class="home-layout"><section class="panel home-recent"><div class="home-panel-heading"><h2>Recent Activities</h2><a href="/activities">View all Activities</a></div>{recent}</section><div class="home-companions">{training}<section class="panel home-performance home-trend"><div class="home-panel-heading"><h2>20-Minute Power</h2><a href="/performance?view=peak&amp;range=1yr&amp;rides=0">View Power History</a></div><p class="home-trend-subtitle">Peak trend · Last 6 months</p>{power_chart(performance,zone)}</section></div></div>
<div class="home-progress-layout"><section class="panel home-mileage"><div class="home-panel-heading"><h2>Mileage Progress</h2><span>Last 12 weeks · miles</span></div>{weekly_chart(data['weekly_goal'])}<p class="home-mileage-legend"><span class="legend-actual">Bars = actual miles</span><span class="legend-needed">Line = needed average/week</span></p><p>Outlined current week is partial · actual Monday-through-today mileage.</p></section><section class="panel home-goal-progress"><div class="home-panel-heading"><h2>Mileage by Year</h2><a href="/mileage?{urlencode({'tz':zone.key})}">View Mileage</a></div>{annual_chart}<div class="home-annual-goal">{progress}</div></section></div>
<section class="panel home-supporting" aria-labelledby="home-supporting-title"><h2 id="home-supporting-title">Context &amp; supporting details</h2>{insight_panel}<details class="home-weekly-details"><summary>Weekly distances</summary><p>Monday–Sunday weeks; outlined current bar is actual Monday-through-today mileage. Needed pace uses remaining mileage and calendar days after each Sunday; current pace uses today. Required points apply to the goal year.</p><div class="home-evidence-table"><table><thead><tr><th>Week of</th><th>Actual mi</th><th>Needed mi/week</th><th>File</th><th>API</th><th>Missing</th></tr></thead><tbody>{week_rows}</tbody></table></div></details>
<details class="home-diagnostics"><summary>Mileage evidence &amp; calendar boundaries</summary>{detail_rows(details)}<p>File-backed understood distance precedes current API summary distance. Unspecified CSV units are excluded. Known zero distance counts. Supported dates with unknown timezone use their source date; missing dates are excluded from period totals. Future Activities are excluded from totals. Weekly periods are local calendar buckets; YTD includes evidence through the as-of instant. Mileage is recalculated from retained source summaries. Needed weekly average is remaining goal mileage divided by remaining calendar days after today, times seven; it is arithmetic goal progress, not a training recommendation. Recent Avg Pwr prefers file session or a single TCX lap summary, then current API summary; CSV watts and raw streams are not used.</p></details></section>
<script id="dashboard-data" type="application/json">{safe_json(compact)}</script><script src="/static/planning.js" defer></script><script src="/static/home.js" defer></script></div>''',active='home')
