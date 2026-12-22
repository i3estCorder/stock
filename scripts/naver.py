"""Domestic financial statements and industry peers from Naver Securities."""
import calendar
import datetime as dt
import json
import math
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import dart
import fairvalue
import fundamentals

CACHE = Path(__file__).resolve().parents[1] / '.cache' / 'naver'
BASE = 'https://m.stock.naver.com/api/'
AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36'
PACE = threading.Lock()
NEXT = 0
LOCK = threading.Lock()
SYMBOL_LOCKS = {}
JOBS = set()
FAILED = {}
AMOUNTS = {'매출액': 'revenue', '영업이익': 'operating_income', '당기순이익': 'net_income',
           '지배주주순이익': 'parent_income', '지배주주지분': 'parent_equity', '자본총계': 'equity', '부채총계': 'liabilities',
           '자산총계': 'assets', '유동자산': 'current_assets', '유동부채': 'current_liabilities'}
PERCENTAGES = {'영업이익률': 'operating_margin', '순이익률': 'net_margin', 'ROE': 'roe', '부채비율': 'debt_ratio',
               '당좌비율': 'quick_ratio', '유보율': 'reserve_ratio'}
OTHER = {'EPS': 'eps', 'BPS': 'bps', 'PER': 'per', 'PBR': 'pbr', '주당배당금': 'dps',
         '시가배당률': 'dividend_yield', '배당수익률': 'dividend_yield'}
REQUIRED = ('revenue', 'operating_income', 'net_income', 'equity', 'liabilities', 'assets',
            'current_assets', 'current_liabilities', 'free_cash')


def obj(value):
    return value if isinstance(value, dict) else {}


def array(value):
    return value if isinstance(value, list) else []


def market_cap_from_stock(stock):
    cap = numeric(obj(stock).get('marketValueRaw'))
    if cap is None and (cap_in_eok := numeric(obj(stock).get('marketValue'))) is not None:
        cap = cap_in_eok * 1e8
    return cap


def align_market_cap(summary, market_cap):
    market_cap = numeric(market_cap)
    portal = obj(summary.get('portal'))
    portal_cap = numeric(portal.get('market_cap'))
    if market_cap is None or market_cap <= 0 or portal_cap is None or portal_cap <= 0:
        return summary
    scale = market_cap / portal_cap
    adjusted = dict(summary)
    portal_copy = dict(portal)
    portal_copy['market_cap'] = market_cap
    for key in ('per', 'pbr'):
        if portal_copy.get(key) is not None:
            portal_copy[key] *= scale
    if portal_copy.get('dividend_yield') is not None:
        portal_copy['dividend_yield'] /= scale
    adjusted['portal'] = portal_copy
    return adjusted


def numeric(raw):
    if type(raw) in (int, float):
        try:
            return raw if math.isfinite(raw) else None
        except OverflowError:
            return None
    if not isinstance(raw, str):
        return None
    raw = re.sub(r'[\s,]', '', raw)
    money = re.fullmatch(r'([+-]?)(?:(\d+(?:\.\d+)?)조)?(?:(\d+(?:\.\d+)?)억)?원?', raw)
    if money and (money[2] or money[3]):
        value = float(money[2] or 0) * 1e12 + float(money[3] or 0) * 1e8
        return numeric(-value if money[1] == '-' else value)
    plain = re.fullmatch(r'([+-]?\d+(?:\.\d+)?)(배|%|원)?', raw)
    if plain:
        value = float(plain[1])
        return numeric(value / 100 if plain[2] == '%' else value)
    return None


def request(path):
    global NEXT
    with PACE:
        time.sleep(max(0, NEXT - time.monotonic()))
        NEXT = time.monotonic() + .2
    with urlopen(Request(BASE + path, headers={'User-Agent': AGENT, 'Accept': 'application/json'}), timeout=8) as response:
        return json.load(response)


def portal_finance(payload):
    info = obj(obj(payload).get('financeInfo'))
    records = {}
    for entry in array(info.get('trTitleList')):
        entry = obj(entry)
        key = entry.get('key')
        consensus = entry.get('isConsensus')
        if not isinstance(key, str) or not re.fullmatch(r'\d{6}', key) or consensus not in ('Y', 'N'):
            continue
        year, month = int(key[:4]), int(key[4:])
        if not 1 <= year <= 9999 or not 1 <= month <= 12:
            continue
        date = dt.date(year, month, calendar.monthrange(year, month)[1]).isoformat()
        records[key] = dict.fromkeys(REQUIRED) | dict(end=date, estimated=consensus == 'Y')
    for entry in array(info.get('rowList')):
        entry = obj(entry)
        name = re.sub(r'\s*\(.*?\)\s*', '', str(entry.get('title', ''))).strip()
        field = AMOUNTS.get(name) or PERCENTAGES.get(name) or OTHER.get(name)
        if not field:
            continue
        for key, cell in obj(entry.get('columns')).items():
            raw = obj(cell).get('value')
            value = numeric(raw)
            if key in records and value is not None:
                if name in AMOUNTS:
                    value *= 1e8
                elif (name in PERCENTAGES or field == 'dividend_yield') and not str(raw).strip().endswith('%'):
                    value /= 100
                records[key][field] = numeric(value)
    results = [record for _, record in sorted(records.items()) if any(record.get(key) is not None for key in REQUIRED + tuple(OTHER.values()))]
    return ([row for row in results if not row['estimated']], [row for row in results if row['estimated']])


def portal_integration(payload):
    data = obj(payload)
    values = {}
    for item in array(data.get('totalInfos')):
        item = obj(item)
        if isinstance(item.get('code'), str):
            values[item['code']] = numeric(item.get('value'))
    fields = dict(market_cap='marketValue', per='per', pbr='pbr', eps='eps', bps='bps',
                  dividend_yield='dividendYieldRatio', high52='highPriceOf52Weeks', low52='lowPriceOf52Weeks',
                  consensus_per='cnsPer', consensus_eps='cnsEps')
    industry = str(data.get('industryCode', ''))
    return dict(company=data.get('stockName') if isinstance(data.get('stockName'), str) else None,
                industry=industry if re.fullmatch(r'[0-9]{1,10}', industry) else None,
                **{name: values.get(code) for name, code in fields.items()})


def portal(symbol, annual_only=False, cache_only=False):
    if not re.fullmatch(r'[A-Z0-9]{6}', symbol):
        return {}
    path = CACHE / f'{symbol}.json'
    if cache_only:
        cached = fundamentals.read_cache(path, None) or {}
        return {key: entry['value'] for key, entry in cached.items()}
    today = dt.date.today().isoformat()
    parsers = {'integration': portal_integration, 'finance/annual': portal_finance, 'finance/quarter': portal_finance}
    if annual_only:
        del parsers['finance/quarter']
    with LOCK:
        symbol_lock = SYMBOL_LOCKS.setdefault(symbol, threading.Lock())
    with symbol_lock:
        fresh = fundamentals.read_cache(path, 1) or {}
        stale = fundamentals.read_cache(path, None) or {}
        changed = False
        for key, parser in parsers.items():
            if fresh.get(key, {}).get('saved') == today:
                continue
            try:
                raw = request(f'stock/{symbol}/{key}')
                if not isinstance(raw, dict) or (key == 'integration' and not raw.get('itemCode')) or (
                        key != 'integration' and not isinstance(raw.get('financeInfo'), dict)):
                    continue
                stale[key] = dict(saved=today, value=parser(raw))
                changed = True
            except (OSError, ValueError, TypeError):
                continue
        if changed:
            fundamentals.write_cache(path, dict(saved=today, data=stale))
        return {key: entry['value'] for key, entry in stale.items()}


def merge_periods(naver_rows, dart_rows):
    rows = {row['end']: dict(row, source='네이버 증권') for row in naver_rows}
    for report in dart_rows:
        end = report['end']
        rows[end] = rows.get(end, {}) | {k: v for k, v in report.items() if v is not None} | dict(source='DART')
    return sorted(rows.values(), key=lambda row: row['end'])


def ratio(a, b):
    return a / b if a is not None and b is not None and b > 0 else None


def summarize(data, dart_data=None):
    dart_data = dart_data or {}
    integration = data.get('integration', {})
    years, yearly_consensus = data.get('finance/annual', ([], []))
    quarters, quarterly_consensus = data.get('finance/quarter', ([], []))
    years = merge_periods(years, dart_data.get('years', []))
    quarters = merge_periods(quarters, dart_data.get('quarters', []))
    previous = {row['end'][:7]: row for row in quarters}
    for row in quarters:
        row.setdefault("filed", None)
        end = row['end']
        earlier = previous.get(f'{int(end[:4])-1:04d}{end[4:7]}', {})
        for key in ('revenue', 'operating_income', 'net_income', 'eps'):
            growth = ratio(row.get(key), earlier.get(key))
            if row.get(key + '_growth') is None and earlier.get('source') == row['source'] and growth is not None:
                row[key + '_growth'] = growth - 1
    for row in years:
        for key in REQUIRED:
            row.setdefault(key, None)
    quarter_ends = {row['end'] for row in quarters}
    year_ends = {row['end'] for row in years}
    recent = quarters[-4:]
    ends = [dt.date.fromisoformat(r['end']) for r in recent]
    whole_year = len(recent) == 4 and len({r['source'] for r in recent}) == 1 and all(
        70 <= (b-a).days <= 110 for a, b in zip(ends, ends[1:]))

    def trailing(key):
        if whole_year and all(r.get(key) is not None for r in recent):
            return dict(value=sum(r[key] for r in recent), end=recent[-1]['end'])
    source = 'DART' if dart_data else '네이버 증권'
    return dict(company=dart_data.get('company') or integration.get('company') or '', currency='KRW', source=source,
                source_url=dart_data.get('source_url') or 'https://m.stock.naver.com/',
                years=years, quarters=quarters, scores=fundamentals.score(years, reported_ratios=True) if years else [],
                net_income_ttm=trailing('net_income'), parent_income_ttm=trailing('parent_income'), latest_equity=dart_data.get('latest_equity'), shares=dart_data.get('shares'),
                portal=integration, consensus=dict(years=[row for row in yearly_consensus if row['end'] not in year_ends],
                  quarters=[row for row in quarterly_consensus if row['end'] not in quarter_ends],
                  per=integration.get('consensus_per'), eps=integration.get('consensus_eps')))


def load(symbol):
    data = portal(symbol)
    try:
        original = dart.load(symbol)
    except (OSError, ValueError, KeyError, TypeError):
        original = None
    if not data and not original:
        raise fundamentals.Unavailable('국내 재무 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.')
    summary = summarize(data, original)
    if not original:
        summary['source_url'] = 'https://m.stock.naver.com/domestic/stock/' + symbol
    return summary


def valuation(summary):
    portal_data = summary.get('portal', {})
    result = {key: portal_data.get(key) for key in ('market_cap', 'per', 'pbr')}
    return dict(result, multiples=True, note=None)


def industry_list(code):
    rows, name = [], None
    for page in range(1, 31):
        data = request('stocks/industry/' + code + '?' + urlencode(dict(page=page, pageSize=100)))
        batch = array(obj(data).get('stocks'))
        if not batch:
            break
        rows.extend(batch)
        group = obj(obj(data).get('groupInfo'))
        name = name or group.get('name') or group.get('groupName')
        total = numeric(obj(data).get('totalCount'))
        if (total is not None and len(rows) >= total) or len(batch) < 100:
            break
    return name or f'업종 {code}', rows


def industry_return(symbol):
    import screener
    import toss_api
    cached = screener.cached_technicals(symbol, toss_api.last_session(korean=True))
    return cached.get('return_1y') if cached else None


def industry_row(stock, sector, source, own=None):
    symbol = stock['itemCode']
    summary = own or summarize(source)
    portal_data = summary['portal']
    years = summary['years']
    year = years[-1] if years else {}
    revenue = year.get('revenue')
    cap = portal_data.get('market_cap')
    if cap is None:
        cap = market_cap_from_stock(stock)
    levels = fairvalue.levels(year)
    pbr, debt = portal_data.get('pbr'), year.get('debt_ratio')
    if 'equity' not in levels and (cap or 0) > 0 and (pbr or 0) > 0:
        levels['equity'] = cap / pbr
    if 'liabilities' not in levels and 'equity' in levels and debt is not None:
        levels['liabilities'] = levels['equity'] * debt
    return dict(symbol=symbol, sector=sector, levels=levels, price=numeric(stock.get('closePrice')), market_cap=cap,
                per=portal_data.get('per'), pbr=portal_data.get('pbr'), psr=ratio(cap, revenue),
                operating_margin=year.get('operating_margin') if year.get('operating_margin') is not None else ratio(year.get('operating_income'), revenue),
                net_margin=year.get('net_margin') if year.get('net_margin') is not None else ratio(year.get('net_income'), revenue),
                roe=year.get('roe') if year.get('roe') is not None else ratio(year.get('net_income'), year.get('equity')),
                debt_ratio=year.get('debt_ratio') if year.get('debt_ratio') is not None else ratio(year.get('liabilities'), year.get('equity')),
                dividend_yield=portal_data.get('dividend_yield'), revenue_growth_1y=fundamentals.growth_rate(years, 'revenue', 1),
                fcf_yield=ratio(year.get('free_cash'), cap),
                return_1y=industry_return(symbol))


def collect_industry(code):
    path = CACHE / 'industry' / f'{code}.json'
    try:
        name, stocks = industry_list(code)
        rows = []
        for item in stocks:
            stock = obj(item)
            symbol = stock.get('itemCode')
            if isinstance(symbol, str) and re.fullmatch(r'[A-Z0-9]{6}', symbol):
                summary = summarize(portal(symbol, annual_only=True))
                rows.append(industry_row(stock, name, {}, own=align_market_cap(summary, market_cap_from_stock(stock))))
        if not rows or not any(any(row.get(key) is not None for key in ('per', 'pbr', 'psr')) for row in rows):
            raise ValueError('업종 재무 자료가 없습니다.')
        session = max((str(obj(item).get('localTradedAt') or '')[:10] for item in stocks), default='')
        data = dict(stocks=rows, updated=dt.datetime.now().isoformat(), industry_code=code, requested_session=session or None)
        fundamentals.write_cache(path, dict(saved=dt.date.today().isoformat(), data=data))
    except (OSError, ValueError, KeyError, TypeError):
        with LOCK:
            FAILED[code] = time.monotonic() + 300
    finally:
        with LOCK:
            JOBS.discard(code)


def industry(code):
    if not isinstance(code, str) or not re.fullmatch(r'[0-9]{1,10}', code):
        return None, False
    path = CACHE / 'industry' / f'{code}.json'
    fresh = fundamentals.read_cache(path, 1)
    if fresh is not None:
        return fresh, False
    with LOCK:
        if code not in JOBS and FAILED.get(code, 0) <= time.monotonic():
            JOBS.add(code)
            threading.Thread(target=collect_industry, args=(code,), daemon=True).start()
        pending = code in JOBS
    return fundamentals.read_cache(path, None), pending


def without_company_totals(row):
    """우선주의 시가총액은 우선주만의 값이라, 회사 전체 금액과 나눈 비율과 회귀용 금액을 뺀다. 보통주 코드는 0으로 끝난다."""
    if row['symbol'].endswith('0'):
        return row
    return dict(row, preferred=True, psr=None, fcf_yield=None, levels={})


def industry_snapshot(symbol, summary):
    snapshot, pending = industry(summary['portal'].get('industry'))
    if snapshot:
        snapshot = dict(snapshot, stocks=[without_company_totals(row) for row in snapshot['stocks']])
        if summary['source'] == 'DART':
            rows = []
            for row in snapshot['stocks']:
                if row['symbol'] != symbol:
                    rows.append(row)
                    continue
                cached_cap = row.get('market_cap')
                own = align_market_cap(summary, cached_cap)
                rows.append(without_company_totals(industry_row(
                    dict(itemCode=symbol, closePrice=row['price'], marketValueRaw=cached_cap), row['sector'], {}, own=own)))
            snapshot = dict(snapshot, stocks=rows, regression_rows=snapshot['stocks'])
        if any(row['symbol'] == symbol for row in snapshot['stocks']):
            return snapshot, pending
    return None, pending


def collect_market_caps():
    path = CACHE / 'market_caps.json'
    caps = {}
    for market in ('KOSPI', 'KOSDAQ'):
        seen = set()
        for page in range(1, 61):
            payload = obj(request(f'stocks/marketValue/{market}?' + urlencode(dict(page=page, pageSize=100))))
            rows = array(payload.get('stocks'))
            total = numeric(payload.get('totalCount'))
            if not rows or total is None:
                raise ValueError('시가총액 순위 자료가 비어 있습니다.')
            for row in rows:
                stock = obj(row)
                symbol = stock.get('itemCode')
                if not isinstance(symbol, str) or not re.fullmatch(r'[A-Z0-9]{6}', symbol):
                    continue
                seen.add(symbol)
                cap = numeric(stock.get('marketValueRaw'))
                if cap is None and (eok := numeric(stock.get('marketValue'))) is not None:
                    cap = eok * 1e8
                if cap is not None and cap > 0:
                    caps[symbol] = cap
            if page * 100 >= total:
                if not seen:
                    raise ValueError('시가총액 순위 종목을 확인하지 못했습니다.')
                break
        else:
            raise ValueError('시가총액 순위 자료가 너무 많습니다.')
    fundamentals.write_cache(path, dict(saved=dt.date.today().isoformat(), data=caps))
    return caps


def refresh_market_caps():
    try:
        collect_market_caps()
    except (OSError, ValueError, KeyError, TypeError):
        pass
    finally:
        with LOCK:
            JOBS.discard('market_caps')


def market_caps():
    path = CACHE / 'market_caps.json'
    fresh = fundamentals.read_cache(path, 1)
    if fresh is not None:
        return fresh
    with LOCK:
        if 'market_caps' not in JOBS and FAILED.get('market_caps') != dt.date.today():
            FAILED['market_caps'] = dt.date.today()  # One attempt per day, including failed refreshes.
            JOBS.add('market_caps')
            threading.Thread(target=refresh_market_caps, daemon=True).start()
    return fundamentals.read_cache(path, None) or {}
