"""Toss Open API client: OAuth token cache, requests and validated daily candles."""
import fcntl
import gzip
import hashlib
import datetime as dt
import json
import math
import os
from pathlib import Path
import shlex
import time
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

BASE = 'https://openapi.tossinvest.com'
KST = ZoneInfo('Asia/Seoul')
NEW_YORK = ZoneInfo('America/New_York')


def us_holidays(year):
    """Regular NYSE full-day closures.

    shortcut: unscheduled closures (national days of mourning, storms) are not known, add their dates here if one matters."""
    def nth(month, weekday, count):
        first = dt.date(year, month, 1)
        return first+dt.timedelta(days=(weekday-first.weekday()) % 7+7*(count-1))
    def observed(date):
        return date+dt.timedelta(days={5: -1, 6: 1}.get(date.weekday(), 0))
    # Easter Sunday, anonymous Gregorian algorithm.
    a, b, c = year % 19, year//100, year % 100
    h = (19*a+b-b//4-(b-(b+8)//25+1)//3+15) % 30
    k = (32+2*(b % 4)+2*(c//4)-h-c % 4) % 7
    m = (a+11*h+22*k)//451
    month, day = divmod(h+k-7*m+114, 31)
    days = {nth(1, 0, 3), nth(2, 0, 3), dt.date(year, month, day+1)-dt.timedelta(days=2),
            nth(6, 0, 1)-dt.timedelta(days=7), observed(dt.date(year, 6, 19)), observed(dt.date(year, 7, 4)),
            nth(9, 0, 1), nth(11, 3, 4), observed(dt.date(year, 12, 25))}
    new_year = dt.date(year, 1, 1)
    # A Saturday New Year's Day is not moved to the last trading day of the old year.
    if new_year.weekday() != 5:
        days.add(observed(new_year))
    return days


def last_session(now=None, *, korean=False):
    """Last trading day past the market's daily candle cutoff; Korean holidays are not excluded."""
    zone = KST if korean else NEW_YORK
    cutoff = dt.time(16) if korean else dt.time(16, 30)
    now = (now or dt.datetime.now(zone)).astimezone(zone)
    date = now.date() if now.time() >= cutoff else now.date()-dt.timedelta(days=1)
    while date.weekday() > 4 or (not korean and date in us_holidays(date.year)):
        date -= dt.timedelta(days=1)
    return date


class TossHTTPError(ValueError):
    """API rejection with its status code, so callers never parse numbers out of messages."""
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def response_json(response):
    raw = response.read()
    if response.headers.get('Content-Encoding', '').lower() == 'gzip' or raw.startswith(b'\x1f\x8b'):
        raw = gzip.decompress(raw)
    return json.loads(raw)


def request(path, token=None, form=None, before_request=None):
    data = urllib.parse.urlencode(form).encode() if form else None
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if form:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    req = urllib.request.Request(BASE + path, data=data, headers=headers)
    for attempt in range(3):
        try:
            if before_request is not None:
                before_request()
            with urllib.request.build_opener(NoRedirect).open(req, timeout=25) as response:
                return response_json(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                if form is not None:
                    try:
                        error = response_json(exc).get('error')
                    except (ValueError, OSError, AttributeError):
                        error = None
                    detail = ' (invalid_client)' if error == 'invalid_client' else ''
                    raise TossHTTPError(401, f'Toss OAuth HTTP 401{detail}: .env client_id/client_secret were rejected or client is inactive') from None
                raise TossHTTPError(401, 'Toss HTTP 401: check .env credentials/token; if a cached token was revoked, remove .cache/toss_auth/token.json and run again') from None
            if form is None and exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise TossHTTPError(exc.code, f'Toss HTTP {exc.code}; check authentication, allowed IP and API limits') from None
        except urllib.error.URLError:
            raise ValueError('Cannot connect to Toss API') from None


ENV_PATH = Path(__file__).resolve().parents[1] / '.env'


def read_env(path):
    values = {}
    if not path.exists():
        return values
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if line.startswith('export '):
            line = line[7:].lstrip()
        key, separator, raw = line.partition('=')
        if not separator or not key.strip() or line.startswith('#'):
            continue
        try:
            parts = shlex.split(raw, comments=True, posix=True)
        except ValueError:
            raise ValueError(f'Invalid quoting in .env line {number}') from None
        values[key.strip()] = ' '.join(parts).strip()
    return values


def token(env_path=None, cache_path=None):
    """Use .env credentials and a locked, private token cache; no Keychain access."""
    path = Path(env_path) if env_path is not None else ENV_PATH
    values = read_env(path)
    def setting(*names):
        for source in (os.environ, values):
            for name in names:
                if source.get(name, '').strip():
                    return source[name].strip()
        return ''
    direct = setting('TOSS_ACCESS_TOKEN', 'ACCESS_TOKEN', 'access_token')
    if direct:
        if direct.lower().startswith('bearer '):
            direct = direct[7:].strip()
        if any(c.isspace() for c in direct):
            raise ValueError('Access token must not contain whitespace')
        return direct
    client_id = setting('TOSS_CLIENT_ID', 'CLIENT_ID', 'client_id')
    client_secret = setting('TOSS_CLIENT_SECRET', 'CLIENT_SECRET', 'client_secret')
    if not client_id or not client_secret:
        raise ValueError('Set client_id and client_secret (or CLIENT_ID / CLIENT_SECRET) in project .env. Keychain is disabled.')
    cache = Path(cache_path) if cache_path is not None else path.parent / '.cache' / 'toss_auth' / 'token.json'
    cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    cache.parent.chmod(0o700)
    fingerprint = hashlib.sha256((client_id + '\0' + client_secret).encode()).hexdigest()
    lock = cache.with_suffix('.lock')
    fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, 'w') as handle:
        os.fchmod(handle.fileno(), 0o600)
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            stored = json.loads(cache.read_text())
            if (stored.get('fingerprint') == fingerprint
                    and float(stored['expires_at']) > time.time() + 30
                    and isinstance(stored.get('access_token'), str) and stored['access_token']):
                cache.chmod(0o600)
                print('Using cached Toss token.', flush=True)
                return stored['access_token']
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        print('Issuing Toss token from .env credentials; previous client token may be invalidated.', flush=True)
        issued_at = time.time()
        response = request('/oauth2/token', form=dict(grant_type='client_credentials',
                                                     client_id=client_id, client_secret=client_secret))
        access = response.get('access_token')
        expires_in = float(response.get('expires_in', 0))
        if (not isinstance(access, str) or not access or any(c.isspace() for c in access)
                or response.get('token_type', '').lower() != 'bearer'
                or not math.isfinite(expires_in) or expires_in <= 0):
            raise ValueError('Invalid OAuth token response')
        content = dict(access_token=access, expires_at=issued_at + expires_in, fingerprint=fingerprint)
        temp_fd, name = tempfile.mkstemp(dir=cache.parent, prefix='.token-')
        try:
            with os.fdopen(temp_fd, 'w') as stream:
                json.dump(content, stream)
            os.replace(name, cache)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        return access


def timestamp(value):
    parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Candle timestamp must contain a timezone')
    return parsed


def validate(raw):
    stamp = timestamp(raw['timestamp'])
    values = {name: float(raw[name]) for name in ('openPrice', 'highPrice', 'lowPrice', 'closePrice', 'volume')}
    if not all(math.isfinite(v) for v in values.values()):
        raise ValueError('Non-finite candle value')
    if min(values[k] for k in ('openPrice', 'highPrice', 'lowPrice', 'closePrice')) <= 0 or values['volume'] < 0:
        raise ValueError('Invalid price or volume')
    if not (values['lowPrice'] <= min(values['openPrice'], values['closePrice']) <=
            max(values['openPrice'], values['closePrice']) <= values['highPrice']):
        raise ValueError('Invalid OHLC range')
    return dict(timestamp=stamp.isoformat(), **values, currency=raw['currency'])


def session_date(candle):
    stamp = timestamp(candle['timestamp'])
    return (stamp.astimezone(KST) if candle.get('currency') == 'KRW' else stamp).date()


def fetch(symbol, bars, end, access, allow_partial=False, page_pause=1.05, before_request=None):
    """Last `bars` adjusted daily candles dated on or before `end`, oldest first."""
    # Noon UTC on the following day accommodates both US and Korean daily labels.
    before = dt.datetime.combine(end + dt.timedelta(days=1), dt.time(12), dt.timezone.utc).isoformat()
    seen = {}
    ordered = []
    for page in range(250):
        query = urllib.parse.urlencode(dict(symbol=symbol, interval='1d', count=200, before=before, adjusted='true'))
        options = dict(token=access)
        if before_request is not None:
            options['before_request'] = before_request
        payload = request('/api/v1/candles?' + query, **options)['result']
        batch = payload['candles']
        for raw in batch:
            candle = validate(raw)
            key = timestamp(candle['timestamp']).astimezone(dt.timezone.utc)
            if key in seen and seen[key] != candle:
                raise ValueError('Conflicting candle values across pages')
            seen[key] = candle
        ordered = [v for _, v in sorted(seen.items()) if session_date(v) <= end]
        if len({v['currency'] for v in ordered}) > 1:
            raise ValueError('Mixed currencies in candle history')
        if len(ordered) >= bars:
            return ordered[-bars:], page + 1
        cursor = payload.get('nextBefore')
        if not cursor or not batch:
            break
        if timestamp(cursor) >= timestamp(before):
            raise ValueError('Pagination cursor did not move backwards')
        before = cursor
        time.sleep(page_pause)
    else:
        raise ValueError('Pagination page limit exceeded; result is not complete')
    if allow_partial and len(ordered) >= 2:
        return ordered, page + 1
    raise ValueError(f'Insufficient history: requested {bars} daily candles, available {len(ordered)}')
