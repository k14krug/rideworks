"""Mileage history and explicit annual goal editing."""
from html import escape
from urllib.parse import parse_qs

from .dashboard import mileage_with_goal
from .goals import annual_goal, effective_annual_goal
from .home import annual_mileage_chart, miles
from .web import shell


def mileage_page(store, zone, settings, query='', *, as_of=None):
    data = mileage_with_goal(store, zone, as_of=as_of)
    year = data['year']
    params = parse_qs(query, keep_blank_values=True, max_num_fields=100)
    goal_years = params.get('goal_year', [str(year)])
    if len(goal_years) != 1 or not goal_years[0].isascii() or not goal_years[0].isdecimal() or len(goal_years[0]) > 4:
        raise ValueError('Invalid goal year.')
    goal_year = int(goal_years[0])
    if not 1 <= goal_year <= year + 1:
        raise ValueError('Choose a historical year, the current year, or next year.')

    history = data['annual_history']
    available = {s['year'] for s in history}
    if 'compare' in params:
        selections = params.get('years', [])
        if any(not value.isascii() or not value.isdecimal() or len(value) > 4 or int(value) not in available for value in selections):
            raise ValueError('Choose available comparison years.')
        selected = {int(value) for value in selections}
    else:
        selected = {year, year-1, year-2}
    series = [s for s in history if s['year'] in selected]
    choices = ''.join(
        f'<label><input type="checkbox" name="years" value="{s["year"]}"'
        f'{" checked" if s["year"] in selected else ""}> {s["year"]}</label>'
        for s in history)

    effective = data['effective_goal']
    target = effective['target_miles'] if effective else None
    target_text = (f'{escape(target)} mi' + (f' (inherited from {effective["year"]})' if effective['inherited'] else '')
                   if effective else 'Unset')
    progress = data['goal']
    remaining = miles(progress['remaining_miles']) if progress else 'Unavailable'
    weekly = (miles(progress['needed_miles_per_week']) + '/week'
              if progress and progress['needed_miles_per_week'] is not None else 'Unavailable')
    recorded = miles(data['ytd']['miles']) if data['ytd']['contributing_activities'] else 'No recorded distance'

    rows = []
    for item in history:
        if not item['points']:
            continue
        goal = effective_annual_goal(store, item['year'])
        total = item['points'][-1]['miles']
        goal_text = (f'{escape(goal["target_miles"])} mi' +
                     (f' (inherited from {goal["year"]})' if goal['inherited'] else '')) if goal else 'Unset'
        percent = f'{100 * total / float(goal["target_miles"]):,.1f}%' if goal else 'Unavailable'
        coverage = ' · some distances unavailable' if item['distance_unavailable'] else ''
        rows.append(f'<tr><th scope="row">{item["year"]}</th><td>{miles(total)} recorded{coverage}</td>'
                    f'<td>{goal_text}</td><td>{percent}</td></tr>')
    table = ''.join(rows) or '<tr><td colspan="4">No recorded cycling distances.</td></tr>'

    explicit = annual_goal(store, goal_year)
    goal = effective_annual_goal(store, goal_year)
    value = explicit['target_miles'] if explicit else ''
    state = (f'Target: {escape(goal["target_miles"])} mi' +
             (f' · inherited from {goal["year"]}' if goal['inherited'] else ' · explicitly saved')) if goal else 'No annual target set.'
    hidden = (f'<input type="hidden" name="nonce" value="{escape(settings.nonce, quote=True)}">'
              f'<input type="hidden" name="tz" value="{escape(zone, quote=True)}">'
              f'<input type="hidden" name="year" value="{goal_year}">')
    clear = (f'<form method="post" data-settings-action action="/mileage/goal">{hidden}'
             '<input type="hidden" name="clear" value="1"><button type="submit" class="secondary">Clear explicit goal</button></form>') if explicit else ''
    notice = f'<p role="status">{escape(settings.goal_notice)}</p>' if settings.goal_notice else ''
    chart = annual_mileage_chart(series, data['today'], full_year=True,
                                 color_years=[s['year'] for s in history])
    return shell('Mileage by Year', f'''<div class="mileage-page">
<header><h1>Mileage by Year</h1><p>Recorded cycling mileage · {escape(zone)}</p></header>
<section class="panel mileage-summary"><h2>{year} mileage</h2><dl>
<div><dt>Recorded YTD</dt><dd>{recorded}</dd></div><div><dt>Effective goal</dt><dd>{target_text}</dd></div>
<div><dt>Remaining</dt><dd>{remaining}</dd></div><div><dt>Needed average</dt><dd>{weekly}</dd></div></dl>
<p>Goal pace is arithmetic, not a training recommendation. Recorded history may be incomplete.</p></section>
<section class="panel mileage-chart"><h2>Cumulative mileage by year</h2>
<form method="get" class="mileage-years"><input type="hidden" name="tz" value="{escape(zone, quote=True)}">
<input type="hidden" name="compare" value="1"><fieldset><legend>Compare years</legend>{choices}</fieldset><button type="submit">Update chart</button></form>
<p id="mileage-selection-notice" role="status" hidden></p>
<div class="mileage-chart-scroll">{chart}</div></section>
<section class="panel mileage-history"><h2>Annual history</h2><p>Totals are recorded distances; missing source history is not proof of zero mileage.</p>
<div class="performance-evidence-table"><table><thead><tr><th>Year</th><th>Mileage</th><th>Effective goal</th><th>Achieved</th></tr></thead><tbody>{table}</tbody></table></div></section>
<section class="panel annual-goal" id="annual-goal"><h2>Annual cycling mileage goal · {goal_year}</h2>
<form method="get"><input type="hidden" name="tz" value="{escape(zone, quote=True)}">
<label for="goal-year">Goal year</label> <input id="goal-year" type="number" name="goal_year" min="1" max="{year+1}" required value="{goal_year}"> <button type="submit">Choose year</button></form>
<p id="annual-goal-state">{state}</p>{notice}
<div class="goal-actions"><form method="post" data-settings-action action="/mileage/goal">{hidden}
<label for="target-miles">Annual target (miles)</label><input id="target-miles" name="target_miles" type="number" step="any" min="0" max="100000" required value="{escape(value, quote=True)}">
<button type="submit">Save annual goal</button></form>{clear}</div>
<p>Enter a positive target up to 100,000 mi. A year without an explicit goal inherits the most recent earlier goal.</p></section>
<script src="/static/home.js" defer></script></div>''', active='mileage')
