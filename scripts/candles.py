"""Grouped chart history, with independently locked minute and daily stores."""
import datetime as dt
import threading
import time
from collections import OrderedDict
from urllib.parse import urlencode

import toss_api as toss

INTERVALS = {'1','3','5','10','15','30','60','1d','1w','1M','1y'}
STORE = OrderedDict()
LOCK = threading.Lock()


class Entry:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = {}
        self.cursor = None
        self.pages = 0
        self.pending = None
        self.updated = float('-inf')


def page(symbol, base, cursor, access, adjusted=True):
    params = dict(symbol=symbol, interval=base, count=200, adjusted='true' if adjusted else 'false')
    if cursor:
        params['before'] = cursor
    data = toss.request('/api/v1/candles?'+urlencode(params), token=access)['result']
    rows = [toss.validate(row) for row in data['candles']]
    return {toss.timestamp(row['timestamp']): row for row in rows}, data.get('nextBefore') if rows else None


def load(symbol, base, extend, adjusted=True):
    key = (symbol, base) if adjusted else (symbol, base, 'raw')
    with LOCK:
        entry = STORE.setdefault(key, Entry())
        STORE.move_to_end(key)
        if len(STORE) > 12:
            STORE.popitem(last=False)
    limit = 100 if base == '1m' else 60
    with entry.lock:
        access = None
        calls = 0
        def fetch(cursor):
            nonlocal calls, access
            if access is None:
                access = toss.token()
            if calls:
                time.sleep(.15)
            calls += 1
            rows, following = page(symbol, base, cursor, access) if adjusted else page(symbol, base, cursor, access, False)
            if cursor and following and toss.timestamp(following) >= toss.timestamp(cursor):
                following = None
            return rows, following

        def older(count):
            for _ in range(count):
                if entry.pages >= limit or (entry.pages and not entry.cursor):
                    break
                try:
                    rows, cursor = fetch(entry.cursor)
                except (ValueError, OSError, KeyError, TypeError):
                    if calls <= 1 or not entry.rows:
                        raise
                    break
                entry.rows.update(rows)
                entry.cursor = cursor
                entry.pages += 1

        if not entry.pages:
            older(5)
            entry.updated = time.monotonic()
        elif extend:
            older(10)
        elif time.monotonic()-entry.updated >= (3 if base == '1m' else 15):
            cursor, fresh = entry.pending or (None, {})
            protected = set(sorted(entry.rows)[:-2])
            for _ in range(limit):
                try:
                    batch, cursor = fetch(cursor)
                except (ValueError, OSError, KeyError, TypeError):
                    if fresh:
                        entry.pending = (cursor, fresh)
                    raise
                entry.pending = None
                fresh.update(batch)
                if any(entry.rows[t] != batch[t] for t in protected.intersection(batch)):
                    old = entry.rows, entry.cursor, entry.pages
                    entry.rows, entry.cursor, entry.pages = {}, None, 0
                    try:
                        older(5)
                    except (ValueError, OSError, KeyError, TypeError):
                        entry.rows, entry.cursor, entry.pages = old
                        raise
                    break
                if batch.keys() & entry.rows.keys():
                    entry.rows.update(fresh)
                    break
                if not cursor:
                    entry.rows, entry.cursor, entry.pages = fresh, None, calls
                    break
            else:
                entry.rows, entry.cursor, entry.pages = fresh, cursor, limit
            entry.updated = time.monotonic()
        ordered = sorted(entry.rows)
        if len(ordered) > limit*200:
            for stamp in ordered[:-limit*200]:
                del entry.rows[stamp]
            ordered = ordered[-limit*200:]
            entry.cursor = None
        return [entry.rows[t] for t in ordered], bool(entry.cursor and entry.pages < limit)


def group(rows, interval):
    points = []
    previous = None
    for row in rows:
        stamp = toss.timestamp(row['timestamp'])
        date = toss.session_date(row)
        if interval.isdigit():
            seconds = int(interval)*60
            # The source labels the end of each minute. Shift KST into the chart's UTC clock.
            key = -(-int(stamp.timestamp())//seconds)*seconds
            label = key+9*3600
        else:
            key = {'1d':date, '1w':date.isocalendar()[:2], '1M':(date.year,date.month), '1y':date.year}[interval]
            label = date.isoformat()
        if key != previous:
            points.append(dict(time=label, open=row['openPrice'], high=row['highPrice'], low=row['lowPrice'],
                               close=row['closePrice'], volume=row['volume']))
        else:
            point = points[-1]
            point.update(high=max(point['high'],row['highPrice']), low=min(point['low'],row['lowPrice']),
                         close=row['closePrice'], volume=point['volume']+row['volume'])
        previous = key
    return points


def chart(symbol, interval, extend, adjusted=True):
    base = '1m' if interval.isdigit() else '1d'
    rows, more = load(symbol, base, extend, adjusted)
    if not rows:
        raise ValueError('Empty history')
    if base == '1d' and rows[-1]['currency'] == 'KRW':
        end = toss.last_session(korean=True)
        rows = [row for row in rows if toss.session_date(row) <= end]
        if not rows:
            raise ValueError('완료된 일봉이 없습니다.')
    points = group(rows, interval)
    daily = rows[-252:] if base == '1d' else []
    return dict(interval=interval, currency=rows[-1]['currency'], more=more, points=points,
                last_stamp=rows[-1]['timestamp'], session=toss.session_date(rows[-1]).isoformat() if base == '1d' and rows[-1]['currency'] == 'KRW' else None, daily_range=[min(r['lowPrice'] for r in daily),
                max(r['highPrice'] for r in daily)] if daily else None)
