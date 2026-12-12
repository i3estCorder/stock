"""New entries and exits of saved screener conditions between archived trading days."""
import math
import re
import threading
from urllib.parse import parse_qsl

import history
import screener

FACTORS = dict(usd_billion=1e9, percent=.01, volume=10000)
INDICES = ('SP500', 'NASDAQ100')
LOOKBACK = 60
LOCK = threading.Lock()
# (session, file mtime) -> {condition query: set of matching symbols}; pruned to the lookback window.
MATCHES = {}
DECIMAL = re.compile(r'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')
PREFIXED = re.compile(r'0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+')


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def js_number(text):
    """Number(text) of the screener page for finite values; None where the page ignores the input."""
    text = text.strip()
    if DECIMAL.fullmatch(text):
        value = float(text)
    elif PREFIXED.fullmatch(text):
        try:
            value = float(int(text, 0))
        except OverflowError:
            return None
    else:
        return None
    return value if math.isfinite(value) else None


def parse(query):
    """Same rules as parse() in screener.js: first value of a key wins, unknown keys are ignored,
    min above max disables a field."""
    raw = {}
    for key, value in parse_qsl(query.removeprefix('?'), keep_blank_values=True):
        raw.setdefault(key, value)
    ranges = {}
    for key, field in screener.FIELDS.items():
        bounds = {}
        for bound in ('min', 'max'):
            number = js_number(raw.get(f'{key}_{bound}', ''))
            if number is not None:
                bounds[bound] = number*FACTORS.get(field['unit'], 1)
        if 'min' in bounds and 'max' in bounds and bounds['min'] > bounds['max']:
            continue
        if bounds:
            ranges[key] = bounds
    index = raw.get('index') if raw.get('index') in INDICES else ''
    return dict(ranges=ranges, index=index, sector=raw.get('sector', ''), industry=raw.get('industry', ''))


def effective(rule, snapshot):
    """The page drops a sector or industry the snapshot does not list (updateSelects)."""
    rows = snapshot.get('stocks', [])
    sector = rule['sector'] if rule['sector'] in {row.get('sector') for row in rows if row.get('sector')} else ''
    industries = {row.get('industry') for row in rows if sector and row.get('sector') == sector and row.get('industry')}
    return dict(rule, sector=sector, industry=rule['industry'] if rule['industry'] in industries else '')


def passes(row, rule):
    if rule['index'] and rule['index'] not in (row.get('indices') or []):
        return False
    if (rule['sector'] and row.get('sector') != rule['sector']) or (rule['industry'] and row.get('industry') != rule['industry']):
        return False
    for key, bounds in rule['ranges'].items():
        value = row.get(key)
        if not finite(value) or value < bounds.get('min', -math.inf) or value > bounds.get('max', math.inf):
            return False
    return True


def failures(row, rule):
    """Rules the row does not meet; each item says whether the value was missing."""
    result = []
    if rule['index'] and rule['index'] not in (row.get('indices') or []):
        result.append(dict(key='index', limit=rule['index'], value=None, missing=False))
    for name in ('sector', 'industry'):
        if rule[name] and row.get(name) != rule[name]:
            result.append(dict(key=name, limit=rule[name], value=row.get(name), missing=row.get(name) is None))
    for key, bounds in rule['ranges'].items():
        value = row.get(key)
        if not finite(value):
            result.append(dict(key=key, bound=None, limit=None, value=None, missing=True))
            continue
        for bound, limit in bounds.items():
            if (bound == 'min' and value < limit) or (bound == 'max' and value > limit):
                result.append(dict(key=key, bound=bound, limit=limit, value=value, missing=False))
    return result


def matching(snapshot, rule):
    rule = effective(rule, snapshot)
    return {row['symbol']: row for row in snapshot.get('stocks', []) if passes(row, rule)}


def day_matches(session, queries, rules, loaded=None):
    """Matching symbols of every query on one archived day. Each file is read at most once per
    process and day; None when the file is damaged or gone."""
    path = history.FOLDER/(session.isoformat()+history.SUFFIX)
    try:
        key = (session, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return None
    with LOCK:
        cached = dict(MATCHES.get(key, {}))
    todo = [query for query in queries if query not in cached]
    if todo:
        try:
            snapshot = loaded if loaded is not None else history.load(session)
        except ValueError:
            return None
        if snapshot is None:
            return None
        for query in todo:
            cached[query] = set(matching(snapshot, rules[query]))
        with LOCK:
            for stale in [item for item in MATCHES if item[0] == session and item != key]:
                del MATCHES[stale]
            MATCHES.setdefault(key, {}).update({query: cached[query] for query in todo})
    return {query: cached[query] for query in queries}


def compare(rule, current, previous):
    now = matching(current, rule)
    before = matching(previous, rule) if previous else {}
    today_rule = effective(rule, current)
    old_rule = effective(rule, previous) if previous else rule
    rows = {row['symbol']: row for row in current.get('stocks', [])}
    old_rows = {row['symbol']: row for row in previous.get('stocks', [])} if previous else {}
    lost_data = set(current.get('failed', [])) | set(current.get('price_failed', []))
    entered, exited = [], []
    if previous:
        for symbol in sorted(set(now)-set(before)):
            row, old = now[symbol], old_rows.get(symbol)
            entered.append(dict(symbol=symbol, name=row.get('name', symbol), first_seen=old is None,
                                passed=failures(old, old_rule) if old else []))
        for symbol in sorted(set(before)-set(now)):
            row = rows.get(symbol)
            if row is None:
                exited.append(dict(symbol=symbol, name=before[symbol].get('name', symbol), kind='missing',
                                   reason='오늘 수집 결과에 없습니다.', failed=[]))
                continue
            failed = failures(row, today_rule)
            missing = bool(failed) and all(item['missing'] for item in failed)
            if missing:
                reason = '오늘 수집에 실패해 자료가 없습니다.' if symbol in lost_data else '자료가 없어 판단할 수 없습니다.'
            else:
                reason = '오늘 수집에 일부 실패해 이전에 저장된 값으로 판단했습니다.' if symbol in lost_data else None
            exited.append(dict(symbol=symbol, name=row.get('name', symbol), kind='missing' if missing else 'condition',
                               reason=reason, failed=failed if missing else [item for item in failed if not item['missing']]))
    return now, dict(count=len(now), entered=entered, exited=exited)


def streaks(symbols, sets, window, capped):
    """Consecutive archived days, newest first in `sets`, on which each symbol matched."""
    result = {}
    for symbol in symbols:
        days = 0
        for found in sets:
            if found is None or symbol not in found:
                break
            days += 1
        result[symbol] = dict(days=days, since=window[-days].isoformat() if days else None,
                              capped=capped and days == len(sets))
    return result


def changes(conditions):
    """Changes of every saved condition between the last two archived trading days."""
    dates = history.sessions()
    if not dates:
        return dict(session=None, previous_session=None, conditions=[],
                    message='보관된 거래일 기록이 없습니다. 자동 수집이 끝나면 쌓입니다.')
    current = history.load(dates[-1])
    previous = history.load(dates[-2]) if len(dates) > 1 else None
    queries = list(dict.fromkeys(item['query'] for item in conditions))
    rules = {query: parse(query) for query in queries}
    window = dates[-LOOKBACK:]
    # Newest first; the two days already loaded are reused instead of being read again.
    loaded = [current, previous]+[None]*len(window)
    per_day = [day_matches(session, queries, rules, snapshot) for session, snapshot in zip(reversed(window), loaded)]
    with LOCK:
        inside = set(window)
        for key in list(MATCHES):
            if key[0] not in inside:
                del MATCHES[key]
            else:
                MATCHES[key] = {query: found for query, found in MATCHES[key].items() if query in rules}
    capped = len(dates) > LOOKBACK
    result = dict(session=dates[-1].isoformat(), previous_session=dates[-2].isoformat() if previous else None, conditions=[])
    for item in conditions:
        query = item['query']
        now, change = compare(rules[query], current, previous)
        sets = [day[query] if day else None for day in per_day]
        change['streaks'] = streaks(now, sets, window, capped)
        result['conditions'].append(dict(name=item['name'], query=query, **change))
    damaged = [session.isoformat() for session, day in zip(reversed(window), per_day) if day is None]
    if damaged:
        result['warning'] = f'읽지 못한 보관 파일이 있어 연속 충족 기간을 그 전까지만 셉니다: {", ".join(damaged)}'
    if not previous:
        result['message'] = '비교할 이전 거래일 기록이 아직 없습니다. 다음 거래일 수집 후 편입과 이탈이 표시됩니다.'
    return result
