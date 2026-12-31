"""Home presentation contracts, with synthetic source values and fixed clocks."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
import re
import tempfile
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from rideworks.dashboard import dashboard
from rideworks.home import fitness_chart, home_page, power_chart
from rideworks.performance_view import peak_trend, performance_view
from rideworks.store import Store
from rideworks.training_state import daily_series
from rideworks.training_state_page import training_home
from rideworks.web import performance_page


def svg(html):
    return ET.fromstring(re.search(r'<svg\b.*?</svg>',html,re.S)[0])


def endpoint(chart):
    return chart.find("g[@class='home-chart-endpoint']")


def fitness(days, today='2026-10-28'):
    return dict(today=today, days=[dict(day=day,fitness=value) for day,value in days])


def point(identity, stamp, watts):
    return dict(activity_id=identity,start_time=stamp,date_key=stamp,date_day=stamp[:10],absolute_time=True,
                average_watts=watts,rounded_watts=int(watts+.5),title='Synthetic effort')


def performance(points, as_of):
    # Use the accepted presentation service, rather than invent rolling events.
    view=performance_view(points,as_of=as_of)
    start=view['range_starts']['1yr']
    seed=next((s for s in reversed(view['rolling']) if s['at']<=start),None)
    steps=([dict(at=start,index=seed['index'])] if seed else [])+[s for s in view['rolling'] if s['at']>start]
    selected=lambda index: points[index] if index is not None else None
    return dict(range_start=start,range_end=view['as_of'],
                current=selected(view['summaries']['current']),latest=selected(view['summaries']['latest']),
                points=points, peak=peak_trend(points,start=datetime.fromisoformat(start),as_of=as_of),
                rolling=[dict(at=s['at'],point=selected(s['index'])) for s in steps])


class FitnessChartTests(TestCase):
    def test_six_calendar_months_exclude_cutoff_and_future_values(self):
        data=fitness([('2026-04-27',999),('2026-04-28',888),('2026-04-29',12.25),
                      ('2026-10-28',36.125),('2026-10-29',777)])
        before=deepcopy(data)
        chart=svg(fitness_chart(data))
        self.assertEqual(data,before)
        self.assertEqual(chart.get('data-range-start'),'2026-04-28')
        self.assertEqual(chart.get('data-range-end'),'2026-10-28')
        self.assertEqual([n.get('data-day') for n in chart.findall("circle[@data-day]")],['2026-04-29','2026-10-28'])
        self.assertLess(float(chart.get('data-y-min')),12.25)
        self.assertGreater(float(chart.get('data-y-max')),36.125)
        self.assertLess(float(chart.get('data-y-max')),40)
        last=endpoint(chart)
        self.assertEqual(last.get('data-value'),'36.125')
        self.assertEqual(last.find('text').text,'36.1')
        self.assertGreater(float(last.find('circle').get('cx')),565)
        self.assertLess(float(last.find('circle').get('cx')),570)

    def test_month_end_leap_year_cutoff(self):
        chart=svg(fitness_chart(fitness([('2024-02-29',888),('2024-03-01',3)],'2024-08-31')))
        self.assertEqual(chart.get('data-range-start'),'2024-02-29')
        self.assertEqual(len(chart.findall('circle[@data-day]')),1)

    def test_increasing_decreasing_flat_zero_and_short_series_have_finite_scale(self):
        for values in ([5,10,20],[20,10,5],[8,8,8],[0,0,0],[2]):
            with self.subTest(values=values):
                data=fitness([((date(2026,10,26)+timedelta(days=i)).isoformat(),v) for i,v in enumerate(values)])
                chart=svg(fitness_chart(data))
                self.assertLess(float(chart.get('data-y-min')),float(chart.get('data-y-max')))
                self.assertEqual(endpoint(chart).get('data-value'),str(values[-1]))
                self.assertNotRegex(ET.tostring(chart).decode(),r'(?i)nan|infinity')
                for node in chart.findall('circle[@data-day]'):
                    self.assertGreaterEqual(float(node.get('cy')),36)
                    self.assertLessEqual(float(node.get('cy')),156)

    def test_missing_days_and_values_break_paths_without_inventing_zero(self):
        chart=svg(fitness_chart(fitness([('2026-10-20',3),('2026-10-21',None),
                                       ('2026-10-22',5),('2026-10-27',4)])))
        self.assertEqual(len(chart.findall("path[@class='home-power-line']")),3)
        self.assertEqual(len(chart.findall('circle[@data-day]')),3)
        self.assertEqual(endpoint(chart).get('data-day'),'2026-10-27')
        self.assertIn('Latest available: 2026-10-27.',fitness_chart(fitness([('2026-10-27',4)])))

    def test_empty_all_missing_and_out_of_range_have_no_chart_or_zero(self):
        for days in ([],[('2026-10-28',None)],[('2026-01-01',42)]):
            html=fitness_chart(fitness(days))
            self.assertNotIn('<svg',html)
            self.assertIn('No usable Fitness history',html)

    def test_existing_daily_model_values_are_plotted_without_recalculation(self):
        rides=[dict(day='2026-01-01',activity_id='synthetic',selected=dict(stress=80,status='calculated'),power={})]
        days=daily_series(rides,'2026-10-28')
        chart=svg(fitness_chart(dict(days=days,today='2026-10-28')))
        nodes=chart.findall('circle[@data-day]')
        expected={d['day']:d['fitness'] for d in days if d['day']>'2026-04-28'}
        self.assertEqual({n.get('data-day'):float(n.get('data-value')) for n in nodes},expected)

    def test_training_card_uses_selected_zone_and_keeps_provenance_and_link(self):
        data=fitness([('2026-10-28',10.125)])
        data['days'][0]['early_history_provisional']=True
        with patch('rideworks.training_state_page.training_state',return_value=data) as service:
            html=training_home(object(),'Asia/Tokyo')
        service.assert_called_once()
        self.assertEqual(service.call_args.args[1],'Asia/Tokyo')
        self.assertIn('href="/training-state"',html)
        self.assertIn('Early history is provisional',html)
        self.assertIn('not measured physiology or readiness',html)
        self.assertNotIn('Fatigue',html)
        self.assertNotIn('Form',html)


class PerformanceChartTests(TestCase):
    def test_peak_chart_preserves_current_and_latest_distinction_and_six_month_range(self):
        points=[point('old','2025-10-01T12:00:00+00:00',222),
                point('best','2026-10-11T00:30:00+00:00',208.4),
                point('latest','2026-10-27T12:00:00+00:00',137.2)]
        data=performance(points,datetime(2026,10,28,18,tzinfo=timezone.utc))
        chart=svg(power_chart(data,ZoneInfo('America/Los_Angeles')))
        self.assertEqual(data['current']['activity_id'],'best')
        self.assertEqual(data['latest']['activity_id'],'latest')
        self.assertEqual(chart.get('data-range-start'),'2026-04-28')
        self.assertEqual(chart.get('data-range-end'),'2026-10-28')
        vertices=chart.findall("a[@class='home-power-vertex']")
        self.assertEqual([v.get('data-watts') for v in vertices],['208'])
        self.assertEqual(vertices[0].get('data-power-value'),'208 W · 10/10/26')
        self.assertIsNone(vertices[0].find('title'))
        self.assertEqual(vertices[0].get('href'),'/activities/best')
        self.assertLess(float(chart.get('data-y-min')),208.4)
        self.assertGreater(float(chart.get('data-y-max')),208.4)
        self.assertIn('href="/activities/best"',power_chart(data,ZoneInfo('UTC')))

    def test_old_and_unknown_timezone_peaks_keep_their_source_dates(self):
        data=performance([point('expired','2026-09-16T18:00:00+00:00',210)],
                         datetime(2026,10,28,18,tzinfo=timezone.utc))
        html=power_chart(data,ZoneInfo('UTC'))
        self.assertIn('Sep 16, 2026',html)
        self.assertNotIn('Current rolling 42-day best',html)
        unknown=point('unknown','2026-10-28T12:00:00',300)|dict(absolute_time=False)
        html=power_chart(performance([unknown],datetime(2026,10,28,18,tzinfo=timezone.utc)),ZoneInfo('UTC'))
        self.assertIn('2026-10-28 · timezone unknown',html)
        self.assertIn('300 W · 10/28/26',html)
        self.assertNotIn('2026-10-28T12:00:00',html)

    def test_missing_months_break_peak_curve(self):
        data=performance([point('a','2026-05-01T12:00:00+00:00',210),
                          point('b','2026-10-27T12:00:00+00:00',180)],
                         datetime(2026,10,28,18,tzinfo=timezone.utc))
        chart=svg(power_chart(data,ZoneInfo('UTC')))
        self.assertEqual(len(chart.findall("path[@class='home-power-line']")),2)
        self.assertEqual(chart.findall("a[@class='home-power-vertex']")[-1].get('data-watts'),'180')

    def test_leap_year_window_and_flat_or_absent_power(self):
        as_of=datetime(2024,2,29,18,tzinfo=timezone.utc)
        data=performance([point('a','2024-02-28T12:00:00+00:00',0)],as_of)
        chart=svg(power_chart(data,ZoneInfo('UTC')))
        self.assertEqual(chart.get('data-range-start'),'2023-08-29')
        self.assertEqual(chart.find("a[@class='home-power-vertex']").get('data-watts'),'0')
        self.assertNotIn('<svg',power_chart(performance([],as_of),ZoneInfo('UTC')))

    def test_home_keeps_performance_chart_and_card_links(self):
        with tempfile.TemporaryDirectory() as root,Store(root) as store:
            data=dashboard(store,'UTC',as_of=datetime(2026,10,28,18,tzinfo=timezone.utc))
            data['performance']=performance([point('a','2026-10-10T12:00:00+00:00',208.4),
                                             point('b','2026-10-27T12:00:00+00:00',137.2)],
                                            datetime(2026,10,28,18,tzinfo=timezone.utc))|dict(recent=None)
            for p in (data['performance']['current'],data['performance']['latest']):
                p.update(date_text=None)
            with patch('rideworks.home.dashboard',return_value=data):
                html=home_page(store,'home_tz=UTC')
        summary=re.search(r'class="panel home-summary"[^>]*>(.*?)</section>',html,re.S)[1]
        self.assertNotIn('208 W',summary)
        self.assertNotIn('137 W',summary)
        self.assertIn('data-power-value="208 W · 10/10/26"',html)
        self.assertIn('href="/activities/a"',html)
        self.assertIn('<h2>20-Minute Power</h2>',html)
        self.assertIn('Peak trend · Last 6 months',html)
        self.assertIn('href="/performance?view=peak&amp;range=1yr&amp;rides=0">View Power History',html)
        self.assertIn('href="/training-state">View Training State',html)
        self.assertLess(html.index('class="panel home-training'),html.index('class="panel home-performance'))

    def test_home_and_history_use_identical_peak_series_at_fixed_as_of(self):
        points = [point('jan','2026-01-02T18:00:00+00:00',300),
                  point('intermediate','2026-01-25T18:00:00+00:00',290),
                  point('feb','2026-02-20T18:00:00+00:00',200)]
        as_of = datetime(2026,3,1,18,tzinfo=timezone.utc)
        history = dict(points=points, policy='test', method='test', pending=0,
                       current=len(points), missing_dates=0)
        view = performance_view(points, as_of=as_of)
        with tempfile.TemporaryDirectory() as root, Store(root) as store:
            with patch('rideworks.dashboard.performance_history', return_value=history), \
                 patch('rideworks.dashboard.select_recent_context', return_value=None):
                home = dashboard(store,'America/Los_Angeles',as_of=as_of)['performance']
            with patch('rideworks.performance.performance_history', return_value=history), \
                 patch('rideworks.performance_view.performance_view', return_value=view), \
                 patch('rideworks.power_curve_page.panel', return_value=''):
                html = performance_page(store)
        payload = json.loads(re.search(r'<script id="performance-view" type="application/json">(.*?)</script>',html,re.S)[1])
        self.assertEqual(home['peak'],payload['peak_ranges']['1yr'])
        self.assertEqual([points[v['index']]['activity_id'] for segment in home['peak']['segments'] for v in segment],
                         ['jan','intermediate','feb'])

    def test_home_cards_share_local_calendar_window_and_month_ticks(self):
        for today, instant, zone in [
                ('2026-12-31', datetime(2027,1,1,2,tzinfo=timezone.utc), ZoneInfo('America/Los_Angeles')),
                ('2024-08-31', datetime(2024,8,31,18,tzinfo=timezone.utc), ZoneInfo('UTC'))]:
            with self.subTest(today=today):
                fit = svg(fitness_chart(fitness([(today, 30)], today), zone))
                effort = point('visible', instant.isoformat(), 200)
                power = svg(power_chart(performance([effort],instant),zone))
                self.assertEqual((fit.get('data-range-start'),fit.get('data-range-end')),
                                 (power.get('data-range-start'),power.get('data-range-end')))
                labels = lambda chart: [(n.text,n.get('x')) for n in chart.findall('text')
                                        if n.get('class','').startswith('home-axis-month')]
                self.assertEqual(labels(fit), labels(power))
                self.assertEqual(len(labels(fit)), 7)
                self.assertEqual(power.get('data-range-end'),today)

    def test_power_clips_existing_line_at_window_without_inventing_a_vertex(self):
        zone = ZoneInfo('UTC')
        as_of = datetime(2026,12,31,18,tzinfo=timezone.utc)
        points = [point('outside','2026-06-20T12:00:00+00:00',300),
                  point('inside','2026-07-20T12:00:00+00:00',200)]
        data = performance(points,as_of)
        self.assertEqual([[points[v['index']]['activity_id'] for v in s]
                          for s in data['peak']['segments']], [['outside','inside']])
        html = power_chart(data,zone)
        chart = svg(html)
        self.assertEqual([v.get('href') for v in chart.findall("a[@class='home-power-vertex']")],
                         ['/activities/inside'])
        self.assertNotIn('/activities/outside',html)
        self.assertEqual(len(chart.findall("path[@class='home-power-line']")),1)
        self.assertGreater(float(chart.find("defs/clipPath/rect").get('x')),80)
        self.assertGreater(float(chart.get('data-y-max')),260)
        self.assertLess(float(chart.get('data-y-max')),300)

    def test_power_boundaries_follow_home_timezone_and_exclude_future_rides(self):
        zone = ZoneInfo('America/Los_Angeles')
        as_of = datetime(2027,1,1,2,tzinfo=timezone.utc)
        points = [point('cutoff','2026-07-01T06:59:00+00:00',300),
                  point('first','2026-07-01T07:00:00+00:00',200),
                  point('today','2027-01-01T01:59:00+00:00',210),
                  point('future','2027-01-01T02:01:00+00:00',500)]
        chart = svg(power_chart(performance(points,as_of),zone))
        self.assertEqual((chart.get('data-range-start'),chart.get('data-range-end')),
                         ('2026-06-30','2026-12-31'))
        self.assertEqual([v.get('href') for v in chart.findall("a[@class='home-power-vertex']")],
                         ['/activities/first','/activities/today'])
        self.assertEqual(len(chart.findall("path[@class='home-power-line']")),2)

    def test_power_with_only_old_peaks_is_empty(self):
        points = [point('old','2026-01-01T12:00:00+00:00',250)]
        html = power_chart(performance(points,datetime(2026,12,31,18,tzinfo=timezone.utc)),ZoneInfo('UTC'))
        self.assertIn('No eligible 20-minute results in this range.',html)
        self.assertNotIn('<svg',html)
