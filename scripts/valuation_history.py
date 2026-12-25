"""Weekly PER and PBR of a US stock over ten years, using only what had been filed before each day."""
from bisect import bisect_left, bisect_right
import datetime as dt
import json
import math
from pathlib import Path
import statistics

import fundamentals
from fundamentals import day, records
import toss_api as toss

CACHE = Path(__file__).resolve().parents[1]/'.cache'/'valuation-history'
VERSION = 3  # Bump when the calculation changes so cached results are rebuilt.
RANGES = (3, 5, 10)
MINIMUM_WEEKS = 156
BARS = 2600  # ten years of sessions and a margin
STALE_DAYS = 460  # an annual report plus the time to file the next one
SPLITS = (1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 40, 50, 100)
UNITS = (1, 1e3, 1e6, 1e-3, 1e-6)
INCOME, EQUITY, SHARES = fundamentals.FLOWS['net_income'], fundamentals.BALANCES['equity'], fundamentals.SHARES_TAG


def path(symbol):
    return CACHE/(fundamentals.key(symbol)+'.json')


def read(symbol):
    try:
        saved = json.loads(path(symbol).read_text())
        return saved if saved['version'] == VERSION else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ---------- share counts ----------

def split_ratio(change):
    """The simple split ratio within 2% of a share count change, otherwise None."""
    return next((ratio for size in SPLITS for ratio in (size, 1/size) if abs(change/ratio-1) <= .02), None)


def large(change):
    return change >= 1.5 or change <= 2/3


def share_facts(gaap):
    """Diluted share counts, or basic ones when diluted reporting has stopped, like fundamentals.summarize."""
    diluted, basic = ([item for item in gaap.get(tag, {}).get('units', {}).get('shares', [])
                       if item.get('form') in fundamentals.REPORT_FORMS and item.get('start') and item['val'] > 0]
                      for tag in (SHARES, 'WeightedAverageNumberOfSharesOutstandingBasic'))
    newest = lambda items: max(day(item['end']) for item in items)
    return basic if basic and (not diluted or (newest(basic)-newest(diluted)).days > 400) else diluted


def share_counts(gaap, listed=None):
    """([(filed, shares on today's basis)], filing date before which the count cannot be connected or None, [(border, split ratio)])."""
    filings = {}
    for item in share_facts(gaap):
        filings.setdefault(item['filed'], {})[item['start'], item['end']] = item['val']
    dates = sorted(filings)
    # The count that valuation() would use: the latest period, and the shortest one ending then.
    newest = {filed: max(values, key=lambda period: (period[1], period[0])) for filed, values in filings.items()}
    # Some filings give thousands or millions as if they were shares. Walk back from the newest count to find them.
    reference = None
    for filed in reversed(dates):
        values = filings[filed]
        if reference is None:
            count = values[newest[filed]]
            reference = fundamentals.normalized_shares(count, listed)
            scale = reference/count
            values.update({period: value*scale for period, value in values.items()})
            continue
        for period, value in values.items():
            values[period] = value*next((unit for unit in UNITS if .5 <= value*unit/reference <= 2), 1)
        reference = values[newest[filed]]
    # The same period filed again with another count is a split. Its first filing on the new basis is the border.
    changes, seen, cut = [], {}, None
    for filed in dates:
        for period, value in filings[filed].items():
            if period in seen and large(value/seen[period][1]):
                changes.append((filed, seen[period][0], split_ratio(value/seen[period][1])))
            seen[period] = (filed, value)
    splits = []
    for filed, before, ratio in changes:
        if ratio is None:
            cut = filed
        # Later filings restate more periods for the same split: those had been filed before its border.
        elif not any(ratio == known and before < border for border, known in splits):
            splits.append((filed, ratio))
    result = []
    for filed in dates:
        count = filings[filed][newest[filed]]
        for border, ratio in splits:
            if filed < border:
                count *= ratio
        # A jump nobody restated is a merger or an issue of new shares.
        if result and large(count/result[-1]['value']):
            cut = max(cut or filed, filed)
        # An amendment of an old report does not replace a newer count.
        end = max(newest[filed][1], result[-1]['end'] if result else '')
        result.append(dict(filed=filed, end=end, value=count if end == newest[filed][1] else result[-1]['value']))
    return result, cut, splits


# ---------- what was known on a day ----------

def as_of(gaap, tags, filed):
    """The concepts as they stood when `filed` ended; later restatements must not reach back."""
    return {tag: dict(units=dict(USD=[item for item in gaap.get(tag, {}).get('units', {}).get('USD', []) if item['filed'] <= filed]))
            for tag in tags}


def timeline(gaap, listed=None):
    """One row per filing day with the income, equity and shares known from the following day on, the cut and the splits."""
    counts, cut, splits = share_counts(gaap, listed)
    days = {item['filed'] for tag in INCOME+EQUITY for item in gaap.get(tag, {}).get('units', {}).get('USD', [])
            if item.get('form') in fundamentals.REPORT_FORMS}
    rows, dates = [], [item['filed'] for item in counts]
    for filed in sorted(days | set(dates)):
        known = as_of(gaap, INCOME+EQUITY, filed)
        flows = [records(known, tag) for tag in INCOME]
        ends = [end for items in flows for end in fundamentals.annual(items)]
        income = fundamentals.latest_income(flows, max(ends)) if ends else None
        equity = max((dict(value=item['val'], end=item['end']) for tag in EQUITY for item in records(known, tag) if not item.get('start')),
                     key=lambda item: item['end'], default=None)
        index = bisect_left(dates, filed+'~')
        rows.append(dict(filed=filed, income=income, equity=equity, shares=counts[index-1] if index else None))
    return rows, cut, splits


def in_cents(close, factors):
    """Whether some whole cent price times one of the factors gives this close."""
    return any(abs(round(close/factor, 2)*factor-close) <= 6e-5 for factor in factors)


def split_factors(date, splits):
    """What Toss may have multiplied a price of that day by."""
    later = sorted(split for split in splits if split[0] > date)
    # The split itself came before the first filing on the new basis, so the nearest one may be over already.
    # Toss uses 1/3 for some three for one splits and .3333 for others.
    return {math.prod(form(1/ratio) for _, ratio in rest) for rest in (later, later[1:]) for form in (float, lambda value: round(value, 4))}


def spin_offs(weeks, splits):
    """(first week after the latest spin-off that lowered older prices by 10% or more, smaller ones kept after it), None if absent.

    The smaller ones are dict(date=first week after the newest, lowered=share taken off the oldest price they touch).

    Traded prices are whole cents. Prices that Toss multiplied by a spin-off factor are not, week after week, even with the
    splits undone. A few ordinary closes are half cents, so only a lasting run counts."""
    known, end, kept = 1, len(weeks), None
    while True:
        off = [not in_cents(close, {factor*known for factor in split_factors(date, splits)}) for date, close in weeks[:end]]
        last = next((i for i in range(end-1, 8, -1) if off[i] and sum(off[i-9:i+1]) >= 5), None)
        if last is None:
            return None, kept
        run = [(close, split_factors(date, splits)) for date, close in weeks[max(0, last-19):last+1]]
        def explains(factor):
            misses = 0
            for close, factors in run:
                misses += not in_cents(close, {item*factor for item in factors})
                if misses > 2:
                    return False
            return True
        # A smaller spin-off changes the multiples by less than the 10% allowed elsewhere: keep it and look further back.
        known = next((n/1e6 for n in range(999_999, 900_000, -1) if n/1e6 < known and explains(n/1e6)), None)
        if known is None:
            return weeks[min(last+1, len(weeks)-1)][0], kept
        end = last+1
        kept = dict(date=kept['date'] if kept else weeks[min(end, len(weeks)-1)][0], lowered=1-known)


def price_cut(dei, weeks, rows, border=None):
    """Date up to which prices do not belong to the filed share counts, or None.

    Toss lowers old prices after a spin-off as well, which makes the market cap of that time too small. `border` is the
    first week after one that the decimals of the prices show. The public float on 10-K covers is a second check, because it can never exceed the whole market cap."""
    floats = {item['end']: item['val'] for item in dei.get('EntityPublicFloat', {}).get('units', {}).get('USD', [])}
    dates, filed, cut, wrong = [week[0] for week in weeks], [row['filed'] for row in rows], None, False
    for end in sorted(end for end in floats if dates and end >= max(dates[0], border or '')):
        close, index = weeks[bisect_right(dates, end)-1][1], bisect_right(filed, end)
        # The count known then or the next one: shares may have been issued in between.
        counts = [row['shares']['value'] for row in rows[max(0, index-1):index+1] if row['shares']]
        if not counts:
            continue
        before, wrong = wrong, 1.1 < floats[end]/(close*max(counts)) < 20  # far larger values are unit errors on the cover
        if before and not wrong:
            cut = end
    # Without a later cover that fits, no week is known to be right.
    if wrong:
        return dates[-1]
    border = max(filter(None, (border, cut)), default=None)
    if border is None:
        return None
    # Until the first quarter that ended after the spin-off is filed, the equity still includes the part that left.
    return next((row['filed'] for row in rows if row['equity'] and row['equity']['end'] >= border), dates[-1])


def multiple(close, shares, base, date):
    """(price / base, None), or (None, reason) when it is 'negative' or 'missing' on that date."""
    if not shares or not base or any((day(date)-day(item['end'])).days > STALE_DAYS for item in (shares, base)):
        return None, 'missing'
    return (close*shares['value']/base['value'], None) if base['value'] > 0 else (None, 'negative')


def weekly_points(weeks, rows, cut=None):
    """[date, PER, PBR, why PER is empty, why PBR is empty] for every weekly close after `cut`."""
    dates, points = [row['filed'] for row in rows], []
    for date, close in weeks:
        index = bisect_left(dates, date)  # filed on the same day is not known yet
        if index and not (cut and date <= cut):
            row = rows[index-1]
            per, pbr = multiple(close, row['shares'], row['income'], date), multiple(close, row['shares'], row['equity'], date)
            points.append([date, per[0], pbr[0], per[1], pbr[1]])
    while points and points[0][3] == points[0][4] == 'missing':
        points.pop(0)
    return points


# ---------- statistics ----------

def percentile(values, current):
    return sum(value <= current for value in values)/len(values)


def spread(points, name, current=None):
    """{years: median, low, high, percentile and counts}, or a reason instead of numbers: 'history' (too short) or 'weeks' (too few values)."""
    value, why = dict(per=(1, 3), pbr=(2, 4))[name]
    result = {}
    for years in RANGES:
        start = (day(points[-1][0])-dt.timedelta(days=round(years*365.25))).isoformat() if points else ''
        window = [point for point in points if point[0] > start]
        values = [point[value] for point in window if point[value] is not None]
        item = dict(start=start, weeks=len(values), negative=sum(point[why] == 'negative' for point in window),
                    missing=sum(point[why] == 'missing' for point in window), reason=None)
        # Two weeks of slack: the series starts on the last session of a week.
        if not points or (day(points[0][0])-day(start)).days > 14:
            item['reason'] = 'history'
        elif len(values) < MINIMUM_WEEKS:
            item['reason'] = 'weeks'
        else:
            item.update(median=statistics.median(values), low=min(values), high=max(values),
                        percentile=percentile(values, current) if current is not None else None)
        result[str(years)] = item
    return result


# ---------- collection ----------

def weekly(closes):
    """Last close of every ISO week from {date: close}."""
    return sorted({day(date).isocalendar()[:2]: [date, closes[date]] for date in sorted(closes)}.values())


def weekly_closes(symbol, session, saved, pace):
    """Weekly closes up to `session`. Only new candles are requested unless the saved ones are on another basis."""
    def fetch(bars):
        candles, _ = toss.fetch(symbol, bars, session, toss.token(), allow_partial=True, page_pause=0, before_request=pace)
        if any(candle['currency'] != 'USD' for candle in candles):
            raise ValueError('Unexpected currency in candle history')
        return {toss.session_date(candle).isoformat(): candle['closePrice'] for candle in candles}
    if saved:
        # Reaches back over at least three saved weeks.
        recent = fetch(min(BARS, (session-day(saved[-1][0])).days+20))
        shared = [(close, recent[date]) for date, close in saved if date in recent]
        if shared and all(abs(new/old-1) <= .01 for old, new in shared):
            return weekly(dict(saved) | recent)
    return weekly(fetch(BARS))


def refresh(symbol, session, pace, listed=None):
    """Download, calculate and save. Raises on failure so that the saved result stays."""
    old = read(symbol) or {}
    weeks = weekly_closes(symbol, session, old.get('weeks'), pace)
    start = (session-dt.timedelta(days=round(RANGES[-1]*365.25)+14)).isoformat()
    weeks = [week for week in weeks if week[0] >= start]
    data, _ = fundamentals.download_facts(symbol)
    facts = data.get('facts', {})
    rows, cut, splits = timeline(facts.get('us-gaap', {}), listed)
    border, kept = spin_offs(weeks, splits)
    cut = max(filter(None, (cut, price_cut(facts.get('dei', {}), weeks, rows, border))), default=None)
    points = weekly_points(weeks, rows, cut)
    result = dict(version=VERSION, session=session.isoformat(), date=weeks[-1][0], close=weeks[-1][1], weeks=weeks, points=points,
                  cut=cut if cut and cut >= weeks[0][0] else None,
                  spin_off=kept if kept and not (cut and cut >= kept['date']) else None, latest=rows[-1] if rows else None)
    fundamentals.write_cache(path(symbol), result)
    return result


def basis_agrees(saved, name, price, current):
    """Whether the history and the multiple on the page use the same share count, compared at one price."""
    latest = saved['latest'] or {}
    own, _ = multiple(price, latest.get('shares'), latest.get(dict(per='income', pbr='equity')[name]), saved['date'])
    return own is not None and abs(own/current-1) <= .1
