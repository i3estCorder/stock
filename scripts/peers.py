"""Where a stock stands among the other stocks of its sector in the screener snapshot."""
import math

# (group label, field keys). Lower is better for the keys in LOWER; the rest rank higher first.
GROUPS = (('가치', ('per', 'pbr', 'psr', 'fcf_yield')),
          ('수익성', ('operating_margin', 'net_margin', 'roe', 'roa')),
          ('성장', ('revenue_growth', 'eps_growth')),
          ('안정성', ('debt_ratio', 'current_ratio')),
          ('배당', ('dividend_yield',)),
          ('주가', ('return_1y',)))
KOREA_GROUPS = tuple((label, ('revenue_growth_1y', 'eps_growth') if label == '성장' else keys)
                     for label, keys in GROUPS)
KEYS = tuple(key for _, keys in GROUPS for key in keys)
LOWER = {'per', 'pbr', 'psr', 'debt_ratio'}
# Valuation multiples and the debt ratio mean nothing when negative (losses or negative equity),
# so those stocks are left out of the ranking, like the best value on the compare page.
POSITIVE = {'per': '적자라 순위에서 제외했습니다.', 'pbr': '자본이 마이너스라 순위에서 제외했습니다.',
            'psr': '매출이 없어 순위에서 제외했습니다.', 'debt_ratio': '자본이 마이너스라 순위에서 제외했습니다.'}
# The snapshot already stores a loss making PER or a negative equity PBR and debt ratio as empty.
MISSING = {'per': '적자이거나 값이 없어 순위에서 제외했습니다.', 'pbr': '자본이 마이너스이거나 값이 없어 순위에서 제외했습니다.',
           'debt_ratio': '자본이 마이너스이거나 값이 없어 순위에서 제외했습니다.',
           'dividend_yield': '배당이 없거나 확인되지 않아 순위에서 제외했습니다.'}
MINIMUM = 5  # fewer ranked stocks than this gives no rank


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def usable(key, value):
    if not finite(value) or key not in POSITIVE:
        return finite(value)
    return value >= 0 if key == 'debt_ratio' else value > 0  # no debt at all is the best debt ratio


def median(values):
    ordered = sorted(values)
    middle = len(ordered)//2
    return None if not ordered else ordered[middle] if len(ordered) % 2 else (ordered[middle-1]+ordered[middle])/2


def place(key, value, values):
    """Competition rank (1 is best, ties share the better rank) and the top share in percent."""
    better = sum(other < value if key in LOWER else other > value for other in values)
    rank = better+1
    return rank, max(1, math.ceil(rank/len(values)*100))


def members(snapshot, sector):
    return [row for row in (snapshot or {}).get('stocks', []) if sector and row.get('sector') == sector]


def metric(key, row, rows):
    value = row.get(key)
    values = [item[key] for item in rows if usable(key, item.get(key))]
    result = dict(key=key, value=value if finite(value) else None, total=len(values),
                  median=median(values) if len(values) >= MINIMUM else None, rank=None, top=None, note=None)
    if not finite(value):
        result['note'] = MISSING.get(key, '값이 없어 순위를 매기지 않았습니다.')
    elif not usable(key, value):
        result['note'] = POSITIVE[key]
    elif len(values) < MINIMUM:
        result['note'] = f'값이 있는 종목이 {MINIMUM}개보다 적어 순위를 매기지 않았습니다.'
    else:
        result['rank'], result['top'] = place(key, value, values)
    return result


def standing(snapshot, symbol, groups=GROUPS):
    """Sector rank of every field in KEYS for one stock, or a message when it cannot be ranked."""
    snapshot = snapshot or {}
    row = next((item for item in snapshot.get('stocks', []) if item.get('symbol') == symbol), None)
    base = dict(symbol=symbol, session=snapshot.get('requested_session'), sector=None, count=0, groups=[])
    if row is None:
        return dict(base, message='스크리너 대상 종목이 아니어서 섹터 순위를 계산하지 않습니다.')
    if not row.get('sector'):
        return dict(base, message='섹터 정보가 없어 섹터 순위를 계산하지 않습니다.')
    rows = members(snapshot, row['sector'])
    return dict(base, sector=row['sector'], count=len(rows), message=None,
                groups=[dict(label=label, metrics=[metric(key, row, rows) for key in keys]) for label, keys in groups])


def ranks(snapshot, symbols):
    """{symbol: {key: {rank, total}}} for the compare page; stocks outside the snapshot get nothing."""
    snapshot = snapshot or {}
    rows = {item.get('symbol'): item for item in snapshot.get('stocks', [])}
    sectors, result = {}, {}
    for symbol in symbols:
        row = rows.get(symbol)
        if not row or not row.get('sector'):
            continue
        group = sectors.setdefault(row['sector'], members(snapshot, row['sector']))
        result[symbol] = {key: dict(rank=item['rank'], total=item['total'])
                          for key in KEYS if (item := metric(key, row, group))['rank'] is not None}
    return result
