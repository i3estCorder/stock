"""Sector strength and heat map data computed from the screener snapshot."""
import math

PERIODS = {'1w': ('return_1w', '1주'), '1m': ('return_1m', '1개월'), '3m': ('return_3m', '3개월'),
           '6m': ('return_6m', '6개월'), '1y': ('return_1y', '1년')}
INDICES = ('SP500', 'NASDAQ100')
NEAR = .03  # within 3% of the 52 week high or low
ROW_KEYS = ('symbol', 'name', 'sector', 'industry', 'indices', 'market_cap', 'sma200_gap', 'high52_gap', 'low52_gap',
            *(key for key, _ in PERIODS.values()))


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clean(value):
    """Numbers that JSON cannot carry (NaN, infinity) become None."""
    return None if isinstance(value, float) and not math.isfinite(value) else value


def ratio(part, whole):
    return part/whole if whole else None


def summarize(rows):
    """Figures for one group of stocks; every share is taken over stocks that have the value."""
    caps = [row for row in rows if finite(row.get('market_cap')) and row['market_cap'] > 0 and not row.get('duplicate')]
    returns, rising = {}, {}
    for period, (key, _) in PERIODS.items():
        weighted = [row for row in caps if finite(row.get(key))]
        total = sum(row['market_cap'] for row in weighted)
        returns[period] = sum(row['market_cap']*row[key] for row in weighted)/total if total else None
        valued = [row[key] for row in rows if finite(row.get(key))]
        rising[period] = ratio(sum(value > 0 for value in valued), len(valued))
    trend = [row['sma200_gap'] for row in rows if finite(row.get('sma200_gap'))]
    highs = [row['high52_gap'] for row in rows if finite(row.get('high52_gap'))]
    lows = [row['low52_gap'] for row in rows if finite(row.get('low52_gap'))]
    return dict(count=len(rows), market_cap=sum(row['market_cap'] for row in caps) or None, returns=returns, rising=rising,
                above_sma200=ratio(sum(gap > 0 for gap in trend), len(trend)),
                near_high=sum(gap >= -NEAR for gap in highs), near_low=sum(gap <= NEAR for gap in lows))


def mark_duplicates(rows, companies):
    """Each share class carries the cap of the whole company, so only the largest one counts in totals."""
    seen = set()
    for row in sorted(rows, key=lambda row: -(row['market_cap'] if finite(row['market_cap']) else 0)):
        company = companies.get((row['symbol'] or '').replace('.', '-'))
        row['duplicate'] = company is not None and company in seen
        seen.add(company)


def overview(snapshot, index='', companies=None):
    """Market and sector summaries plus slim rows for the heat map; `companies` maps tickers to company ids."""
    rows = [{key: clean(row.get(key)) for key in ROW_KEYS} for row in (snapshot or {}).get('stocks', [])
            if not index or index in (row.get('indices') or [])]
    mark_duplicates(rows, companies or {})
    sectors = {}
    for row in rows:
        sectors.setdefault(row.get('sector') or '기타', []).append(row)
    return dict(updated=(snapshot or {}).get('updated'), session=(snapshot or {}).get('requested_session'),
                complete=bool((snapshot or {}).get('complete')), index=index,
                periods=[dict(key=period, label=label) for period, (_, label) in PERIODS.items()],
                market=summarize(rows),
                sectors=sorted((dict(sector=name, **summarize(items)) for name, items in sectors.items()),
                               key=lambda item: -float(item['market_cap'] or 0)),
                stocks=rows, without_cap=sum(1 for row in rows if not (finite(row.get('market_cap')) and row['market_cap'] > 0)))
