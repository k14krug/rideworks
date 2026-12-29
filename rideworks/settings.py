"""Narrow local Strava Settings boundary; shared OAuth/sync logic lives in strava."""
from datetime import datetime, timezone
from html import escape
import json
import secrets
import sqlite3
from threading import Lock
import time
from urllib.parse import parse_qs, urlencode

from .config import ConfigurationError, strava_credentials
from .errors import RideWorksError
from .goals import annual_goal, browser_zone, query_zone, set_annual_goal
from .http_access import HTTPAccess
from .live.settings_actions import ACTIONS as LIVE_ACTIONS, LiveError, LiveSettings
from .performance import rebuild_performance
from .store import Store
from .strava import (ApiClient, ApiError, AuthenticationError, OperationBusyError, TokenFile, authorization_url,
                     callback_values, complete_connect, disconnect, sync)
from .strava_api import SyncError
from .strava_check import CheckRenewalError, RecentRideCheck

COUNTS = ('new_activities', 'existing_activities_enriched', 'unchanged_observations',
          'ambiguous_new_associations', 'performance_rebuild_recommended')
STREAM_COUNTS = ('stream_enriched','stream_unavailable','stream_failed','stream_deferred','stream_reused')
SEGMENT_COUNTS = ('segment_pending', 'segment_checked', 'segment_failed')
NOTICES = {
    'connected': 'Strava connected. You can sync now.',
    'disconnected': 'Strava disconnected. Your activity history is retained.',
    'unconfirmed': 'Local Strava connection removed; remote revocation was not confirmed. Check your Strava app settings.',
    'credentials': 'Configure your Strava app credentials in the local .env, then try again.',
    'authorization': 'Authorization needs attention. Reconnect and grant activity:read_all using the original Strava account.',
    'sync_failed': 'Sync could not complete. Check your connection and stored export boundary, then try a later manual sync. Activity history and the successful-sync checkpoint were not advanced.',
    'rate_limited': 'Strava rate limit reached. Sync stopped without retry; try a later manual sync.',
    'busy': 'Another Strava operation is running. Wait for it to finish before trying again.',
}


class Settings:
    def __init__(self, data_dir, *, credentials=strava_credentials, client_factory=ApiClient):
        self.data_dir = data_dir
        self.credentials = credentials
        self.client_factory = client_factory
        self.nonce = secrets.token_urlsafe(32)
        self.pending = None
        self.operation = Lock()
        self.recent_rides = RecentRideCheck(data_dir, client_factory)
        self.home_sync_notice = None
        # Derived aggregate display state only. No credentials, OAuth codes or IDs.
        self.display = TokenFile(data_dir)
        self.display.path = self.display.root / '.strava-settings.json'
        self.notice = None
        self.goal_notice = None
        self.segment_notice = None
        self.segment_history_notice = None
        self.segment_history_target = None
        self.segment_history_preview = None
        self.segment_history_draft = None
        self.port = 8765
        self.access = HTTPAccess()
        self.live = LiveSettings()

    def configured(self):
        try:
            return self.credentials()
        except ConfigurationError:
            return None

    def home_connection(self):
        if not self.configured():
            return False
        try:
            TokenFile(self.data_dir).read()
            return True
        except AuthenticationError:
            return False

    @staticmethod
    def json_response(**values):
        return 200, {'Content-Type': 'application/json'}, json.dumps(values).encode()

    def state(self):
        try:
            value = json.loads(self.display.path.read_text())
            if not isinstance(value, dict):
                return {}
            result = {'attention': value.get('attention') is True}
            result.update({k:value[k] for k in STREAM_COUNTS if type(value.get(k)) is int and value[k]>=0})
            result.update({k:value[k] for k in SEGMENT_COUNTS if type(value.get(k)) is int and value[k]>=0})
            if value.get('segment_stop') in ('authorization', 'rate_limit', 'local_error'):
                result['segment_stop'] = value['segment_stop']
            result['stream_rate_limited']=value.get('stream_rate_limited') is True
            if value.get('performance_update') in ('updated','current','incomplete'):
                result['performance_update']=value['performance_update']
            if type(value.get('performance_eligible')) is int and value['performance_eligible']>=0:
                result['performance_eligible']=value['performance_eligible']
            if type(value.get('successful_at')) is int and value['successful_at'] > 0:
                result['successful_at'] = value['successful_at']
                if all(type(value.get(k)) is int and value[k] >= 0 for k in COUNTS):
                    result.update({k: value[k] for k in COUNTS})
            return result
        except (OSError, ValueError):
            return {}

    def remember(self, value):
        try:
            self.display.save(value)
        except OSError:
            # Derived display state cannot undo an already committed sync/token change.
            self.notice = 'Display details could not be saved; connection and sync checkpoint remain authoritative.'

    def goal_content(self, query):
        zone = query_zone(query)
        if zone is None:
            return '<section class="panel annual-goal" id="annual-goal"><h2>Annual cycling mileage goal</h2><p>Invalid timezone. Supply one valid timezone or omit the parameter to use America/Los_Angeles.</p></section>'
        year = datetime.now(timezone.utc).astimezone(zone).year
        with Store(self.data_dir) as store:
            goal = annual_goal(store, year)
        value = goal['target_miles'] if goal else ''
        hidden = f'<input type="hidden" name="nonce" value="{self.nonce}"><input type="hidden" name="tz" value="{escape(zone.key,quote=True)}">'
        clear = f'<form method="post" data-settings-action action="/settings/annual-goal">{hidden}<input type="hidden" name="clear" value="1"><button type="submit" class="secondary">Clear annual goal</button></form>' if goal else ''
        notice = f'<p role="status">{escape(self.goal_notice)}</p>' if self.goal_notice else ''
        return f'''<section class="panel annual-goal" id="annual-goal"><h2>Annual cycling mileage goal · {year}</h2>
<p>Virtual Ride and outdoor Ride mileage both count. Calendar year: {escape(zone.key)}.</p>
<p id="annual-goal-state">{'Target: '+escape(value)+' mi' if goal else 'No annual target set.'}</p>{notice}
<div class="goal-actions"><form method="post" data-settings-action action="/settings/annual-goal">{hidden}
<label for="target-miles">Annual target (miles)</label><input id="target-miles" name="target_miles" type="number" step="any" min="0" max="100000" required value="{escape(value,quote=True)}">
<button type="submit">Save annual goal</button></form>{clear}</div><p>Enter a positive target up to 100,000 mi. No target is assumed.</p></section>'''

    def content(self, local_time, query=''):
        credentials = self.configured()
        saved = self.state()
        token_file = TokenFile(self.data_dir)
        try:
            token_file.read()
            connected, attention = True, False
        except AuthenticationError:
            connected = False
            attention = token_file.path.exists() or saved.get('attention', False)
        expired = self.pending is not None and time.monotonic() > self.pending[1]
        attention = attention or expired
        status = 'Connected' if connected else 'Authorization needs attention' if attention else 'Not connected'
        with Store(self.data_dir) as store:
            row = store.connection.execute('SELECT successful_at FROM strava_sync_state WHERE singleton=1').fetchone()
        cutoff = row[0] if row else None
        last_time = local_time(datetime.fromtimestamp(cutoff, timezone.utc).isoformat(), compact=True) if cutoff else 'Never'
        outcome = ''
        if cutoff == saved.get('successful_at') and all(k in saved for k in COUNTS):
            from .segments import pending_message
            outcome = (f'<p id="strava-outcome">{saved[COUNTS[0]]:,} new · {saved[COUNTS[1]]:,} enriched · '
                       f'{saved[COUNTS[2]]:,} unchanged</p>')
            if saved[COUNTS[3]]:
                outcome += f'<p>{saved[COUNTS[3]]:,} ambiguous local matches created separate Activities.</p>'
            if saved.get('stream_enriched'):
                noun = 'Activity' if saved['stream_enriched']==1 else 'Activities'
                outcome += f"<p>Graphs added for {saved['stream_enriched']:,} {noun}.</p>"
            if saved.get('stream_failed') or saved.get('stream_unavailable') or saved.get('stream_deferred'):
                outcome += f"<p>Metadata sync succeeded. Graphs: {saved.get('stream_failed',0):,} fetch failures · {saved.get('stream_unavailable',0):,} unavailable · {saved.get('stream_deferred',0):,} deferred. Retry with a later Sync now.</p>"
            if saved.get('stream_rate_limited'):
                outcome += '<p>Stream enrichment stopped at a Strava rate limit without retry.</p>'
            if saved.get('performance_update')=='updated':
                outcome += f"<p id=\"performance-sync-outcome\">Performance updated · {saved.get('performance_eligible',0):,} eligible results.</p>"
            elif saved.get('performance_update')=='current':
                outcome += '<p id="performance-sync-outcome">Performance is current.</p>'
            elif saved.get('performance_update')=='incomplete':
                outcome += '<p id="performance-sync-outcome">Performance update incomplete. Synchronized rides are retained; retry the Performance update.</p>'
            segment_note = pending_message(saved)
            if segment_note:
                outcome += f'<p>{escape(segment_note)}</p>'
            outcome += '<p><a href="/activities?sort=newest">View Activities</a></p>'
        def action(name, label, secondary=False):
            button_class = ' class="secondary"' if secondary else ''
            return (f'<form method="post" data-settings-action action="/settings/strava/{name}">'
                    f'<input type="hidden" name="nonce" value="{self.nonce}">'
                    f'<button type="submit"{button_class}>{label}</button></form>')
        actions = ''
        if credentials:
            actions += action('sync', 'Sync now') if connected else action('connect', 'Reconnect Strava' if attention else 'Connect Strava')
        if connected or token_file.path.exists():
            actions += action('disconnect', 'Disconnect', secondary=True)
        domain = self.access.callback_domain
        setup = '' if credentials else f'<p>Set STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET in the ignored local <code>.env</code>, then reload Settings. Use <code>{escape(domain)}</code> as the Strava Authorization Callback Domain.</p>'
        message = f'Authorization timed out. Reconnect and check that the Strava Authorization Callback Domain is {domain}.' if expired else self.notice
        notice = f'<p role="status" id="strava-notice">{escape(message)}</p>' if message else ''
        return f'''<header><h1>Settings</h1></header><div class="settings-panels"><section class="panel strava-settings" aria-labelledby="strava-heading">
<h2 id="strava-heading">Strava</h2><dl><div><dt>Connection</dt><dd id="strava-connection">{status}</dd></div>
<div><dt>App credentials</dt><dd id="strava-credentials">{'Configured' if credentials else 'Missing'}</dd></div>
<div><dt>Last successful sync</dt><dd id="strava-last-sync">{last_time}</dd></div></dl>
{setup}{notice}{outcome}<div class="strava-actions">{actions}</div>
<p class="strava-manual-note">Sync runs only when you choose Sync now. It does not run continuously.</p></section>{self.goal_content(query)}{self.live.content(self, query)}<section class="panel"><h2>Data store</h2><p>Your activity history, originals and local settings are stored here:</p><p id="active-data-dir"><code>{escape(str(self.data_dir))}</code></p></section></div><script src="/static/live.js" defer></script>'''

    @staticmethod
    def redirect(location='/settings'):
        return 303, {'Location': location}, b''

    def failure(self, error, *, authorization=False):
        if isinstance(error, OperationBusyError):
            name = 'busy'
        elif isinstance(error, ConfigurationError):
            name = 'credentials'
        elif isinstance(error, AuthenticationError):
            name = 'authorization'
            if authorization or not TokenFile(self.data_dir).path.exists():
                self.remember(self.state() | {'attention': True})
        elif isinstance(error, ApiError) and error.status == 429:
            name = 'rate_limited'
        else:
            name = 'sync_failed'
        self.notice = NOTICES[name]  # Never render exception text or request/response bodies.
        if name == 'authorization':
            self.notice += f' If Strava cannot return here, check that its Authorization Callback Domain is {self.access.callback_domain}.'

    def post(self, path, body, origin):
        goal_action = path == '/settings/annual-goal'
        segment_action = path == '/segments/add'
        live_action = path.startswith('/settings/live/')
        history_actions = ('/segments/history/preview', '/segments/history/save', '/segments/history/match')
        history_action = path in history_actions
        try:
            if live_action and len(body) > 128_000:
                return 413, {}, b'Layout import exceeds the allowed size.'
            if history_action and len(body) > 256_000:
                return 413, {}, b'History import exceeds the allowed size.'
            values = parse_qs(body.decode('ascii'), max_num_fields=202 if history_action else 205 if live_action else 3 if goal_action else 2,
                              strict_parsing=True, keep_blank_values=goal_action or history_action or live_action)
            supplied = values.get('nonce', [])
            valid = len(supplied) == 1 and secrets.compare_digest(supplied[0].encode(), self.nonce.encode())
        except (ValueError, UnicodeError):
            valid = False
        if not self.access.allows_origin(origin, self.port) or not valid:
            return 403, {}, b'Invalid Settings action. Reload Settings and try again.'
        sync_action = path == '/settings/strava/sync'
        home_sync = sync_action and values == {'nonce': supplied, 'home': ['1']}
        if path == '/home/strava/check':
            if set(values) != {'nonce'}:
                return 400, {}, b'Invalid Home check.'
            return self.json_response(status=self.recent_rides.check(self.configured(), busy=self.operation.locked))
        if sync_action and not home_sync and set(values) != {'nonce'}:
            return 400, {}, b'Invalid Sync action.'
        if segment_action and (set(values) != {'nonce', 'link'} or len(values['link']) != 1):
            return 400, {}, b'Paste a Strava activity-effort link.'
        live_name = path.removeprefix('/settings/live/') if live_action else None
        if live_action and live_name not in LIVE_ACTIONS:
            return 404, {}, b'Unknown Settings action.'
        if goal_action and (set(values) not in ({'nonce','tz','target_miles'},{'nonce','tz','clear'}) or any(len(v)!=1 for v in values.values())):
            return 400, {}, b'Invalid annual goal form. Reload Settings and try again.'
        if not history_action and not live_action and path not in ('/settings/strava/connect', '/settings/strava/sync', '/settings/strava/disconnect', '/settings/performance/rebuild', '/settings/power-curves/rebuild', '/settings/annual-goal', '/segments/add'):
            return 404, {}, b'Unknown Settings action.'
        if not self.operation.acquire(blocking=False):
            return 409, {}, NOTICES['busy'].encode()
        if not secrets.compare_digest(supplied[0].encode(), self.nonce.encode()):
            self.operation.release()
            return 403, {}, b'Invalid Settings action. Reload Settings and try again.'
        # A second queued submission cannot reuse this action nonce.
        self.nonce = secrets.token_urlsafe(32)
        self.notice = None
        self.goal_notice = None
        connection_action = sync_action or path.endswith(('/connect', '/disconnect'))
        if connection_action:
            self.recent_rides.invalidate()
            self.home_sync_notice = None
        try:
            with Store(self.data_dir) as store:
                if history_action:
                    return self.segment_history_action(store, path, values)
                if segment_action:
                    from .segments import add_selected_effort
                    credentials = self.configured()
                    if not credentials:
                        raise ConfigurationError('Configure Strava in Settings first.')
                    self.recent_rides.wait_for_renewal()
                    add_selected_effort(store, self.client_factory(credentials), values['link'][0])
                    self.segment_notice = 'Strava effort saved.'
                    return self.redirect('/segments')
                if goal_action:
                    try:
                        zone = browser_zone(values['tz'][0])
                        if 'clear' in values and values['clear'][0] != '1':
                            raise ValueError('Invalid clear action.')
                        year = datetime.now(timezone.utc).astimezone(zone).year
                        set_annual_goal(store, year, values.get('target_miles',[None])[0])
                    except ValueError as error:
                        return 400, {}, str(error).encode()
                    self.goal_notice = 'Annual goal saved.' if 'target_miles' in values else 'Annual goal cleared.'
                    return self.redirect('/settings?'+urlencode({'tz':zone.key})+'#annual-goal')
                if live_action:
                    try:
                        outcome = self.live.handle(self, live_name, values)
                    except LiveError as error:
                        self.live.error = str(error)
                        return self.redirect('/settings#rideworks-live')
                    if outcome is not None:
                        return outcome
                    return self.redirect('/settings#rideworks-live')
                if path == '/settings/performance/rebuild':
                    with TokenFile(self.data_dir).lock():
                        result = rebuild_performance(store)
                    self.remember(self.state() | dict(performance_update='updated',performance_eligible=result['eligible']))
                    self.notice = f"Performance updated: {result['evaluated']:,} Activities evaluated · {result['eligible']:,} eligible results."
                    return self.redirect()
                if path == '/settings/power-curves/rebuild':
                    from .power_curve import rebuild_curves
                    result = rebuild_curves(store)
                    self.notice = ('Power Curve update incomplete: source evidence changed during the build. Retry from Performance.'
                                   if result['status']=='incomplete' else
                                   f"Power curves updated: {result['computed']:,} computed · {result['reused']:,} current profiles retained.")
                    return self.redirect('/performance?curve=1')
                credentials = self.configured()
                if path.endswith('/disconnect'):
                    result = disconnect(store, self.client_factory(credentials) if credentials else None)
                    self.pending = None
                    self.remember(self.state() | {'attention': False})
                    self.notice = NOTICES['disconnected' if result['remote_revocation'] in ('revoked', 'not_connected') else 'unconfirmed']
                else:
                    if not credentials:
                        raise ConfigurationError('Missing Strava app configuration')
                    client = self.client_factory(credentials)
                    if path.endswith('/connect'):
                        with TokenFile(self.data_dir).lock():
                            state = secrets.token_urlsafe(32)
                            self.pending = state, time.monotonic() + 180
                            return self.redirect(authorization_url(client.client_id, self.access.callback_url(self.port), state))
                    self.recent_rides.wait_for_renewal()
                    result = sync(store, client, watched_segments=True)
                    self.remember({'attention': result.get('stream_authorization_attention',False), 'successful_at': result['before'],
                                   **{k: result[k] for k in COUNTS},**{k:result.get(k,0) for k in STREAM_COUNTS},
                                   'stream_rate_limited':result.get('stream_rate_limited',False),
                                   'performance_update':result['performance_update'],
                                   **{k:result[k] for k in (*SEGMENT_COUNTS, 'segment_stop') if k in result},
                                   **({'performance_eligible':result['performance_eligible']} if 'performance_eligible' in result else {})})
                    if home_sync:
                        from .segments import pending_message
                        notes = ['Strava sync complete.']
                        if any(result.get(k) for k in ('stream_failed', 'stream_deferred', 'stream_unavailable', 'stream_rate_limited')):
                            notes.append('Some ride graphs are unavailable or still need an update.')
                        if 'incomplete' in (result.get('performance_update'), result.get('power_curve_update')):
                            notes.append('Some power results still need an update.')
                        segment_note = pending_message(result)
                        if segment_note:
                            notes.append(segment_note)
                        self.home_sync_notice = ' '.join(notes)
                        return self.json_response(status='complete')
        except (RideWorksError, OSError, sqlite3.Error) as error:
            if history_action:
                self.segment_history_notice = (str(error) if isinstance(error, (SyncError, ConfigurationError))
                                               else 'History could not be imported. Try again later.')
                if path.endswith('/match'):
                    return self.redirect('/segments?history-status=1')
                return self.redirect('/segments?' + urlencode({'import': self.segment_history_target or ''}) + '#segment-import')
            if segment_action:
                self.segment_notice = (str(error) if isinstance(error, (SyncError, ConfigurationError))
                                       else 'The effort could not be saved. Try again later.')
                return self.redirect('/segments?add=1#add-segment')
            if goal_action:
                return 500, {}, b'Annual goal could not be saved. Your previous target is retained; reload Settings and try again.'
            if path == '/settings/performance/rebuild':
                self.notice = 'Performance update incomplete. Existing results were retained. Check local source availability and retry the Performance update.'
            elif path == '/settings/power-curves/rebuild':
                self.notice = 'Power Curve update incomplete. Existing profiles were retained. Check local source availability and retry the update from Performance.'
            else:
                if isinstance(error, CheckRenewalError):
                    self.notice = error.user_message
                else:
                    self.failure(error)
                if home_sync:
                    message = self.notice
                    if message == NOTICES['sync_failed']:
                        message = 'Sync could not complete. Check Settings and try again.'
                    return self.json_response(status='failed', message=message, nonce=self.nonce,
                                              connected=self.home_connection())
        finally:
            if connection_action:
                self.recent_rides.invalidate()
            self.operation.release()
        return self.redirect()

    def current_history_preview(self):
        preview = self.segment_history_preview
        if preview and preview['expires'] > time.monotonic():
            return preview
        return None

    def current_history_draft(self):
        draft = self.segment_history_draft
        return draft if draft and draft['expires'] > time.monotonic() else {}

    def segment_history_action(self, store, path, values):
        from .segment_import import (PASTE_LIMIT, api_preview, candidates, confirm_later_match, parse_paste,
                                     save_api, save_paste, watched_segment)
        if any(len(items) != 1 for items in values.values()):
            return 400, {}, b'Invalid history form.'
        fields = {key: items[0] for key, items in values.items() if key != 'nonce'}
        if path.endswith('/preview'):
            if set(fields) != {'segment', 'method', 'paste'} or fields['method'] not in ('api', 'paste'):
                return 400, {}, b'Invalid history preview request.'
            self.segment_history_preview = None
            self.segment_notice = None
            self.segment_history_notice = None
            segment_id = fields['segment']
            self.segment_history_target = segment_id
            self.segment_history_draft = {'segment_id': segment_id, 'paste': fields['paste'][:PASTE_LIMIT],
                                          'expires': time.monotonic()+600}
            watched_segment(store, segment_id)
            preview = {'segment_id': segment_id, 'method': fields['method'],
                       'token': secrets.token_urlsafe(24), 'expires': time.monotonic()+600}
            if fields['method'] == 'api':
                credentials = self.configured()
                if not credentials:
                    raise ConfigurationError('Connect Strava in Settings or try Paste My Results.')
                self.recent_rides.wait_for_renewal()
                rows, warnings, requests = api_preview(store, self.client_factory(credentials), segment_id)
                preview.update(rows=rows, warnings=warnings, requests=requests)
            else:
                rows, invalid = parse_paste(fields['paste'])
                overlaps = {i: found for i, row in enumerate(rows)
                            if (found := candidates(store, segment_id, row))}
                preview.update(rows=rows, invalid=invalid, candidates=overlaps)
            self.segment_history_preview = preview
            return self.redirect('/segments?preview=1')
        if path.endswith('/match'):
            if set(fields) != {'paste_id', 'effort'} or not fields['paste_id'].isascii() or not fields['paste_id'].isdecimal() or len(fields['paste_id']) > 18:
                return 400, {}, b'Invalid saved-result match.'
            if not fields['effort'].startswith('api:'):
                return 400, {}, b'Invalid saved-result match.'
            self.segment_history_target = None
            self.segment_history_target = confirm_later_match(store, int(fields['paste_id']), fields['effort'][4:])
            self.segment_history_notice = 'Match confirmed. The effort is shown once.'
            return self.redirect('/segments?' + urlencode({'segment': self.segment_history_target, 'history-status': '1'}))
        preview = self.current_history_preview()
        if not preview or not secrets.compare_digest(fields.pop('preview', '').encode(), preview['token'].encode()):
            return 409, {}, b'Import preview expired or changed. Return to Segments and preview again.'
        rows, segment_id = preview['rows'], preview['segment_id']
        if preview['method'] == 'api':
            if fields:
                return 400, {}, b'Invalid API confirmation.'
            count, enriched = save_api(store, segment_id, rows)
            self.segment_history_notice = f'Saved {count} Strava efforts. {len(rows)-count} already saved.'
        else:
            shown = {i: {match.key for match in found} for i, found in preview['candidates'].items()}
            if set(fields) - {f'r{i}' for i in shown}:
                return 400, {}, b'Invalid paste confirmation.'
            decisions = {i: fields[f'r{i}'] for i in shown if f'r{i}' in fields}
            saved, matched, skipped, repeated, enriched = save_paste(store, segment_id, rows, decisions, shown)
            self.segment_history_notice = ('This paste batch was already reviewed.' if repeated else
                                           f'Saved {saved} pasted results. {matched} matched existing results. '
                                           f'{skipped} possible duplicates skipped. {len(preview["invalid"])} unparsed rows skipped.')
        if enriched:
            self.segment_history_notice += f' Added metrics to {enriched} saved efforts.'
        self.segment_history_preview = None
        if self.segment_history_draft:
            self.segment_history_draft['paste'] = ''
        return self.redirect('/segments?' + urlencode({'import': segment_id}) + '#segment-import')

    def callback(self, query):
        if not self.operation.acquire(blocking=False):
            return 409, {}, NOTICES['busy'].encode()
        pending, self.pending = self.pending, None  # One use, including a declined/malformed response.
        try:
            if pending is None or time.monotonic() > pending[1]:
                raise AuthenticationError('Authorization expired; reconnect')
            code, scopes = callback_values(query, pending[0])
            credentials = self.configured()
            if not credentials:
                raise ConfigurationError('Missing Strava app configuration')
            with Store(self.data_dir) as store, TokenFile(self.data_dir).lock():
                complete_connect(store, self.client_factory(credentials), code, scopes)
            self.remember(self.state() | {'attention': False})
            self.notice = NOTICES['connected']
        except (SyncError, ConfigurationError, OSError) as error:
            self.failure(error, authorization=True)
        finally:
            self.recent_rides.invalidate()
            self.home_sync_notice = None
            self.operation.release()
        return self.redirect()
