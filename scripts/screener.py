"""S&P 500 and Nasdaq 100 screening table, collected in the background and kept as one snapshot file."""
import contextlib
import datetime as dt
from http.client import HTTPException
import fcntl
import json
import math
import threading
import time
import urllib.error
from urllib.parse import urlencode
import fairvalue
import fundamentals
import history
import listings
import stock_search
import toss_api as toss
from indicators import technical_values, TECHNICAL_FIELDS

VERSION = 4
TECHNICAL_VERSION = 2
SNAPSHOT = fundamentals.CACHE.parent/'screener-v4.json'
TECHNICAL_CACHE = fundamentals.CACHE.parent/'technicals'
FIELDS = {key: dict(key=key, label=label, unit=unit, hint=hint) for key, label, unit, hint in (
    ('price', '주가', 'usd', '수집한 현재가'),
    ('market_cap', '시가총액', 'usd_billion', '주가와 전체 주식 수'),
    ('per', 'PER', 'times', '최근 네 분기 순이익 기준'),
    ('dividend_yield', '배당수익률', 'percent', '최근 12개월 주당 배당금 / 주가'),
    ('dps', '주당 배당금(12개월)', 'usd', '특별배당을 포함한 최근 12개월 공시 배당'),
    ('payout_ratio', '배당성향', 'percent', '주당 배당금 / EPS'),
    ('dividend_growth', '배당 성장률(3년)', 'percent', '주식 수 급변이 없는 회계연도 배당의 연평균 성장률'),
    ('dividend_growth_1y', '배당 전년 대비', 'percent', '최근 회계연도 배당의 전년 대비'),
    ('eps', 'EPS(12개월)', 'usd', '최근 12개월 검증된 주당 순이익'),
    ('eps_growth', 'EPS 성장률(3년)', 'percent', '주식 수 급변이 없는 회계연도 EPS의 연평균 성장률'),
    ('eps_growth_1y', 'EPS 전년 대비', 'percent', '최근 회계연도 EPS의 전년 대비'),
    ('pbr', 'PBR', 'times', '최근 자기자본 기준'),
    ('psr', 'PSR', 'times', '최근 회계연도 매출 기준'),
    ('fcf_yield', '잉여현금흐름 수익률', 'percent', '최근 회계연도 잉여현금흐름 / 시가총액'),
    ('revenue_growth', '매출 성장률(3년)', 'percent', '3년 연평균 성장률'),
    ('revenue_growth_1y', '매출 전년 대비', 'percent', '최근 회계연도 전년 대비'),
    ('net_income_growth', '순이익 성장률(3년)', 'percent', '3년 연평균 성장률'),
    ('operating_margin', '영업이익률', 'percent', '영업이익 / 매출'),
    ('net_margin', '순이익률', 'percent', '순이익 / 매출'),
    ('roe', 'ROE', 'percent', '순이익 / 자본'), ('roa', 'ROA', 'percent', '순이익 / 자산'),
    ('debt_ratio', '부채비율', 'times', '부채 / 자본'), ('current_ratio', '유동비율', 'times', '유동자산 / 유동부채'),
    ('growth', '성장성 점수', 'points', '고정 기준의 요약 점수'),
    ('profitability', '수익성 점수', 'points', '고정 기준의 요약 점수'),
    ('stability', '재무 안정성 점수', 'points', '고정 기준의 요약 점수'),
    ('rsi', 'RSI(14)', 'rsi', 'Wilder 방식의 14일 RSI'),
    ('sma20_gap', '20일선 대비', 'percent', '종가 / 20일 평균 - 1'),
    ('sma50_gap', '50일선 대비', 'percent', '종가 / 50일 평균 - 1'),
    ('sma200_gap', '200일선 대비', 'percent', '종가 / 200일 평균 - 1'),
    ('high52_gap', '52주 고점 대비', 'percent', '종가 / 252일 최고가 - 1'),
    ('low52_gap', '52주 저점 대비', 'percent', '종가 / 252일 최저가 - 1'),
    ('return_1w', '1주 수익률', 'percent', '5거래일 전 종가 대비'),
    ('return_1m', '1개월 수익률', 'percent', '21거래일 전 종가 대비'),
    ('return_3m', '3개월 수익률', 'percent', '63거래일 전 종가 대비'),
    ('return_6m', '6개월 수익률', 'percent', '126거래일 전 종가 대비'),
    ('return_1y', '1년 수익률', 'percent', '252거래일 전 종가 대비'),
    ('volatility', '변동성', 'percent', '20일 로그 수익률 표본 표준편차의 연율화'),
    ('average_volume', '평균 거래량(20일)', 'volume', '최근 20거래일 평균'),
    ('relative_volume', '상대 거래량', 'times', '최근 거래량 / 직전 20거래일 평균'),
)}
GROUPS = [dict(key=key, label=label, fields=names.split()) for key, label, names in (
    ('basic', '기본', 'price market_cap per dividend_yield revenue_growth operating_margin return_1m growth profitability stability'),
    ('value', '가치', 'market_cap per pbr psr fcf_yield'),
    ('profitability', '수익성', 'operating_margin net_margin roe roa profitability'),
    ('growth', '성장', 'revenue_growth revenue_growth_1y net_income_growth growth eps eps_growth eps_growth_1y'),
    ('dividend', '배당', 'dividend_yield dps payout_ratio dividend_growth dividend_growth_1y'),
    ('stability', '안정성', 'debt_ratio current_ratio stability'),
    ('technical', '기술적 지표', ' '.join(TECHNICAL_FIELDS)),
)]
RETRY_AFTER = dt.timedelta(minutes=10)
FACTS_DAYS = 7
BATCH = 200
SEC_PAUSE = .15
FAILURE_LIMIT = 10
FETCH_ERRORS = (OSError, HTTPException, ValueError, KeyError, TypeError)
LOCK = threading.Lock()
STATE = dict(running=False, done=0, total=0, error=None, history_error=None, finished=None, stage=None, updated=None)
SNAPSHOT_STAMP = None
PROGRESS_WRITTEN = 0


def now():
    return dt.datetime.now(dt.timezone.utc)


def read():
    global SNAPSHOT_STAMP
    try:
        value = json.loads(SNAPSHOT.read_text())
        dt.datetime.fromisoformat(value['updated'])
        if value['version'] != VERSION or not isinstance(value['stocks'], list):
            return None
        with LOCK:
            STATE['updated'] = value['updated']
            SNAPSHOT_STAMP = (SNAPSHOT, SNAPSHOT.stat().st_mtime_ns)
        return value
    except (OSError, ValueError, KeyError, TypeError):
        return None


def status():
    # Only read a snapshot once after process startup or an external replacement.
    try:
        stamp = (SNAPSHOT, SNAPSHOT.stat().st_mtime_ns)
    except OSError:
        stamp = None
    if stamp is not None and stamp != SNAPSHOT_STAMP:
        read()
    with LOCK:
        result = {name: STATE[name] for name in ('running', 'done', 'total', 'error', 'history_error', 'stage', 'updated')}
        finished = STATE['finished']
    if not result['running']:
        if collecting_elsewhere():
            result.update(dict(running=True, done=0, total=0, stage='financials', error=None), **read_progress())
        elif result['error'] and finished and result['updated'] and dt.datetime.fromisoformat(result['updated']) > finished:
            result['error'] = None
    return result


def lock_file():
    """Locked for a whole collection. The system releases it when a process dies, so never delete the file."""
    return SNAPSHOT.with_name('screener.lock')


def acquire():
    """The open lock file, or None when another process is collecting."""
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_file(), 'a')
    # Status checks hold a shared lock for a moment, which must not stop a real start.
    for attempt in range(5):
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:
            time.sleep(.05)
    handle.close()
    return None


def collecting_elsewhere():
    try:
        with open(lock_file()) as handle:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def read_progress():
    try:
        value = json.loads(SNAPSHOT.with_name('screener-progress.json').read_text())
        return dict(done=int(value['done']), total=int(value['total']), stage=str(value['stage']))
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def write_progress(force=False):
    """Let other processes show how far this one is, at most once a second."""
    global PROGRESS_WRITTEN
    if not force and time.monotonic()-PROGRESS_WRITTEN < 1:
        return
    PROGRESS_WRITTEN = time.monotonic()
    with LOCK:
        value = {name: STATE[name] for name in ('done', 'total', 'stage')}
    try:
        fundamentals.write_cache(SNAPSHOT.with_name('screener-progress.json'), value)
    except OSError:
        pass


def batches(path, symbols, access):
    found = {}
    for start in range(0, len(symbols), BATCH):
        query = urlencode(dict(symbols=','.join(symbols[start:start+BATCH])))
        for item in toss.request(f'/api/v1/{path}?{query}', token=access)['result']:
            found[item['symbol']] = item
        time.sleep(.3)
    return found


def row(stock, indices, summary, quote, info, sector=None):
    """One table line; None means the figure is missing or cannot be calculated."""
    price, shares = finite(quote.get('lastPrice')), finite(info.get('sharesOutstanding'))
    summary = dict(summary)
    summary['diluted_shares'] = finite(summary.get('diluted_shares'))
    for name in ('net_income_ttm', 'latest_equity'):
        item = summary.get(name)
        summary[name] = dict(item, value=finite(item.get('value'))) if item and finite(item.get('value')) is not None else None
    years = [dict(year, **{name: finite(year.get(name)) for name in ('revenue', 'net_income')}) for year in summary['years']]
    value = fundamentals.valuation(summary, price, shares,
                                   quote['currency'], info['securityType'] == 'STOCK')
    try:
        value = listings.complete(value, stock['symbol'], summary, price, shares, quote['currency'], info['securityType'] == 'STOCK')
    except FETCH_ERRORS:
        pass  # The cap stays empty, as before the extra source.
    last = summary['years'][-1]
    scores = {item['name']: item['score'] for item in summary['scores']}
    ratio = lambda top, bottom: fundamentals.ratio(finite(top), finite(bottom))
    result = dict(symbol=stock['symbol'], name=stock['name'], indices=indices, price=price,
                levels=fairvalue.levels(last) if summary.get('currency', 'USD') == 'USD' else {},
                market_cap=value['market_cap'], per=value['per'], pbr=value['pbr'],
                psr=ratio(value['market_cap'], last.get('revenue')) if value['multiples'] else None,
                fcf_yield=ratio(last.get('free_cash'), value['market_cap']) if value['multiples'] else None,
                revenue_growth=fundamentals.growth_rate(years, 'revenue', 3),
                revenue_growth_1y=fundamentals.growth_rate(years, 'revenue', 1),
                net_income_growth=fundamentals.growth_rate(years, 'net_income', 3),
                operating_margin=ratio(last.get('operating_income'), last.get('revenue')),
                net_margin=ratio(last.get('net_income'), last.get('revenue')),
                roe=ratio(last.get('net_income'), last.get('equity')),
                roa=ratio(last.get('net_income'), last.get('assets')),
                debt_ratio=ratio(last.get('liabilities'), last.get('equity')),
                current_ratio=ratio(last.get('current_assets'), last.get('current_liabilities')),
                growth=scores.get('growth'), profitability=scores.get('profitability'), stability=scores.get('stability'))
    if value['market_cap'] is not None and not value['multiples']:
        result['cap_only'] = True
    if sector in (None, '금융') and any(last.get(name) is None for name in ('current_assets', 'current_liabilities')):
        result['fcf_yield'] = None
    verified = fundamentals.per_share(summary, shares) if 'per_share_data' in summary else {}
    result.update({name: verified.get(name) for name in ('dps', 'eps', 'payout_ratio', 'dividend_growth',
                                                       'dividend_growth_1y', 'eps_growth', 'eps_growth_1y')})
    result['dividend_yield'] = ratio(result['dps'], price) if quote['currency'] == 'USD' and info['securityType'] == 'STOCK' else None
    if summary.get('currency', 'USD') != 'USD':
        for name in ('psr', 'fcf_yield', 'dividend_yield', 'dps', 'eps'):
            result[name] = None
    if result['dividend_yield'] is not None and result['dividend_yield'] > .25:
        for name in ('dividend_yield', 'dps', 'payout_ratio', 'dividend_growth', 'dividend_growth_1y'):
            result[name] = None
    return {name: finite(value) if name in FIELDS else value for name, value in result.items()}


def bare_row(stock, indices, quote, note):
    return dict.fromkeys(FIELDS) | dict(symbol=stock['symbol'], name=stock['name'], indices=indices,
                                        price=finite(quote.get('lastPrice')), financials_note=note)


def finite(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (ValueError, TypeError, OverflowError):
        return None


def cover_cap(quote, info, cover):
    return fundamentals.valuation(dict(cover_shares=cover), finite(quote.get('lastPrice')),
                                   finite(info.get('sharesOutstanding')), quote.get('currency'),
                                   info.get('securityType') == 'STOCK')['market_cap']


def stored_summary(symbol):
    """The last saved financials regardless of age, for when a new download fails."""
    try:
        return fundamentals.load(symbol, FACTS_DAYS, cache_only=True)
    except FETCH_ERRORS:
        return None


def new_listings(listed, members, rows, access, quotes, member_infos, failed):
    """Large recent listings outside the indices; symbols that could not be checked are added to `failed`."""
    today = dt.date.today()
    dates = listings.recent(today)
    # Some recent issuers omit the DEI taxonomy entirely, even on 10-Q filings.
    missing = [item for item in rows if item.get('financials_note') and item['market_cap'] is None
               and fundamentals.key(item['symbol']) in dates and item['price']]
    for item in missing[:listings.MAX_DETAILS]:
        symbol = item['symbol']
        try:
            details = listings.details(symbol, today)
        except FETCH_ERRORS:
            failed.append(symbol)
            continue
        item['market_cap'] = cover_cap(quotes.get(symbol, {}), member_infos.get(symbol, {}), details['shares'])
    threshold = min((item['market_cap'] for item in rows if item.get('market_cap') and item['market_cap'] > 0), default=None)
    if not threshold:
        return []
    keys = sorted((dates.keys() & listed.keys()) - members.keys(), key=lambda k: (dates[k], k), reverse=True)
    stocks = {listed[k]['symbol']: listed[k] for k in keys[:listings.MAX_CANDIDATES]}
    if not stocks:
        return []
    prices = batches('prices', list(stocks), access)
    infos = batches('stocks', list(stocks), access)
    estimates, unknown = {}, []
    for symbol in stocks:
        quote, info = prices.get(symbol, {}), infos.get(symbol, {})
        price = finite(quote.get('lastPrice'))
        if not price or price <= 0 or quote.get('currency') != 'USD':
            continue
        count = finite(info.get('sharesOutstanding'))
        if count and count > 0:
            estimates[symbol] = price*count
        else:
            unknown.append(symbol)
    # Reserve slots for new tickers with no listed share count yet, newest first.
    limit = max(0, listings.MAX_DETAILS-len(missing))
    ranked = sorted(estimates, key=estimates.get, reverse=True)
    candidates = unknown[:4] + ranked + unknown[4:]
    additions = []
    for symbol in candidates[:limit]:
        stock, quote, info = stocks[symbol], prices[symbol], infos.get(symbol, {})
        # One unreachable candidate must not discard the others.
        try:
            details = listings.details(symbol, today)
        except FETCH_ERRORS:
            failed.append(symbol)
            continue
        count = fundamentals.recent_shares(details['shares'], today)
        price = finite(quote['lastPrice'])
        if info.get('securityType') == 'DEPOSITARY_RECEIPT':
            # Only use a receipt count corroborated by the listed quantity.
            if not fundamentals.confirmed_listing(dict(cover_shares=details['shares']), finite(info.get('sharesOutstanding')), today):
                continue
        elif info.get('securityType') != 'STOCK':
            continue
        if count and price*count < threshold and estimates.get(symbol, 0) < threshold:
            continue
        load_failed = False
        try:
            if not details['cik']:
                raise fundamentals.Unavailable('SEC 등록 번호를 확인하지 못했습니다.')
            time.sleep(SEC_PAUSE)
            summary = fundamentals.load(symbol, FACTS_DAYS, listing_cik=details['cik'])
            item = row(stock, [], summary, quote, info, sector=None)
        except fundamentals.Unavailable as exc:
            item = bare_row(stock, [], quote, str(exc))
            item['market_cap'] = cover_cap(quote, info, exc.cover)
        except FETCH_ERRORS:
            load_failed = True
            item = bare_row(stock, [], quote, '재무 자료를 가져오지 못했습니다.')
            # The calculation itself may be what failed, so it can fail again here.
            with contextlib.suppress(*FETCH_ERRORS):
                if summary := stored_summary(symbol):
                    item = row(stock, [], summary, quote, info, sector=None)
        if item['market_cap'] is None and count:
            item['market_cap'] = price*count
        if item['market_cap'] is None or item['market_cap'] < threshold:
            continue
        if load_failed:
            failed.append(symbol)
        item.update(sector=None, industry=None)
        additions.append(item)
    return additions


def collect(progress):
    with LOCK:
        STATE.update(stage='financials', history_error=None)
    listed = {fundamentals.key(item['symbol']): item for item in stock_search.catalog() if not stock_search.is_korean(item)}
    members = {}
    for index, symbols in (('SP500', fundamentals.sp500()), ('NASDAQ100', fundamentals.nasdaq100())):
        for symbol in symbols:
            members.setdefault(symbol, []).append(index)
    stocks = [listed[symbol] for symbol in members if symbol in listed]
    sectors = fundamentals.classifications()
    progress(0, len(stocks))
    summaries, without_financials, failed, streak = {}, {}, [], 0
    for index, stock in enumerate(stocks, 1):
        started = time.monotonic()
        try:
            summaries[stock['symbol']] = fundamentals.load(stock['symbol'], FACTS_DAYS)
            streak = 0
        except fundamentals.Unavailable as exc:
            without_financials[stock['symbol']] = exc
            streak = 0
        except FETCH_ERRORS as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (403, 429):
                raise ValueError('SEC가 요청을 제한했습니다. 10분 뒤 다시 시도해 주세요.') from None
            failed.append(stock['symbol'])
            if summary := stored_summary(stock['symbol']):
                summaries[stock['symbol']] = summary
            streak += 1
            if streak >= FAILURE_LIMIT:
                raise ValueError('SEC 재무 데이터를 계속 가져오지 못했습니다. 네트워크를 확인해 주세요.') from None
        # Cached files return at once; only real downloads need spacing.
        if time.monotonic()-started > .05:
            time.sleep(SEC_PAUSE)
        progress(index, len(stocks))
    access = toss.token()
    symbols = [stock['symbol'] for stock in stocks]
    quotes, infos = batches('prices', symbols, access), batches('stocks', symbols, access)
    rows = []
    for stock in stocks:
        symbol = stock['symbol']
        if symbol not in summaries and symbol not in without_financials:
            continue
        try:
            sector = sectors.get(fundamentals.key(symbol), {}).get('sector')
            indices = members[fundamentals.key(symbol)]
            if symbol in without_financials:
                exc = without_financials[symbol]
                quote = quotes.get(symbol, {})
                item = bare_row(stock, indices, quote, str(exc))
                item['market_cap'] = cover_cap(quote, infos.get(symbol, {}), exc.cover)
            else:
                item = row(stock, indices, summaries[symbol], quotes[symbol], infos[symbol], sector)
            item.update(sectors.get(fundamentals.key(symbol), dict(sector=None, industry=None)))
            rows.append(item)
        except (ValueError, KeyError, TypeError):
            if symbol not in failed:
                failed.append(symbol)
    if not rows:
        raise ValueError('수집한 종목이 없습니다. 잠시 후 다시 시도해 주세요.')
    listings_failed = False
    try:
        additions = new_listings(listed, members, rows, access, quotes, infos, failed)
        rows.extend(additions)
        without_financials.update({item['symbol']: item['financials_note'] for item in additions if item.get('financials_note')})
    except FETCH_ERRORS:
        # Optional IPO data must never prevent publication of the index snapshot.
        listings_failed = True
    return dict(version=VERSION, updated=now().isoformat(), complete=False, stocks=rows,
                without_financials=list(without_financials), failed=failed, price_failed=[],
                listings_failed=listings_failed)


def technical_path(symbol):
    return TECHNICAL_CACHE/(fundamentals.key(symbol)+'.json')


def cached_technicals(symbol, session, exact=False):
    try:
        cached = json.loads(technical_path(symbol).read_text())
        data = cached['metrics']
        date = dt.date.fromisoformat(data['technical_date'])
        age = (session-date).days
        if cached['version'] != TECHNICAL_VERSION or age < 0 or (not exact and age > 7):
            return None
        if exact and cached['session'] != session.isoformat():
            return None
        return {name: finite(data.get(name)) for name in TECHNICAL_FIELDS} | dict(technical_date=date.isoformat())
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cached_closes(symbol):
    try:
        data = json.loads(technical_path(symbol).read_text())
        if data['version'] == TECHNICAL_VERSION:
            return [[dt.date.fromisoformat(date).isoformat(), price] for date, value in data['closes']
                    if (price := finite(value)) and price > 0]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return []


def fetch_technicals(symbol, session, pace):
    candles, _ = toss.fetch(symbol, 253, session, toss.token(), allow_partial=True,
                            page_pause=0, before_request=pace)
    metrics = technical_values(candles)
    if candles and candles[-1].get('currency') == 'KRW':
        metrics['technical_date'] = toss.session_date(candles[-1]).isoformat()
    closes = [[toss.session_date(item).isoformat() if item.get('currency') == 'KRW' else item['timestamp'][:10], price] for item in candles
              if (price := finite(item.get('closePrice'))) and price > 0]
    fundamentals.write_cache(technical_path(symbol), dict(version=TECHNICAL_VERSION,
                              session=session.isoformat(), metrics=metrics, closes=closes))
    return metrics


def pacer():
    previous = None

    def pace():
        nonlocal previous
        if previous is not None:
            time.sleep(max(0, 1.05-(time.monotonic()-previous)))
        previous = time.monotonic()
    return pace


def save(result):
    global SNAPSHOT_STAMP
    result['updated'] = now().isoformat()
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    temp = SNAPSHOT.with_suffix('.tmp')
    temp.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False))
    temp.replace(SNAPSHOT)
    with LOCK:
        STATE['updated'] = result['updated']
        SNAPSHOT_STAMP = (SNAPSHOT, SNAPSHOT.stat().st_mtime_ns)


def prices(result, session):
    with LOCK:
        STATE['stage'] = 'prices'
    rows = result['stocks']
    progress(0, len(rows))
    pace, streak = pacer(), 0
    for index, item in enumerate(rows, 1):
        symbol = item['symbol']
        metrics = cached_technicals(symbol, session, exact=True)
        if metrics is None:
            try:
                metrics = fetch_technicals(symbol, session, pace)
                streak = 0
            except (OSError, ValueError, KeyError, TypeError) as exc:
                result['price_failed'].append(symbol)
                code = exc.status if isinstance(exc, toss.TossHTTPError) else getattr(exc, 'code', None)
                if code in (401, 403):
                    raise ValueError('토스 API 인증 또는 접근 권한 오류로 기술 지표 수집을 중단했습니다.') from None
                streak += 1
                if streak >= FAILURE_LIMIT:
                    raise ValueError('일봉을 10개 종목 연속 가져오지 못해 기술 지표 수집을 중단했습니다.') from None
                metrics = cached_technicals(symbol, session)
        else:
            streak = 0
        item.update(metrics or dict.fromkeys((*TECHNICAL_FIELDS, 'technical_date')))
        progress(index, len(rows))
    result['complete'] = True
    save(result)
    try:
        history.archive(result)
    except OSError as exc:
        with LOCK:
            STATE['history_error'] = f'일자별 보관에 실패했습니다: {exc}'


def progress(done, total):
    with LOCK:
        STATE.update(done=done, total=total)
    write_progress(force=done in (0, total))


def work():
    error = None
    try:
        result = collect(progress)
        session = toss.last_session()
        result['requested_session'] = session.isoformat()
        for item in result['stocks']:
            item.update(cached_technicals(item['symbol'], session, exact=True) or cached_technicals(item['symbol'], session)
                        or dict.fromkeys((*TECHNICAL_FIELDS, 'technical_date')))
        save(result)
        prices(result, session)
    except toss.TossHTTPError:
        error = '토스 API에서 시세를 가져오지 못했습니다. .env 설정과 허용 IP를 확인해 주세요.'
    except ValueError as exc:
        # Only messages written for the page are in Korean; hide library errors.
        error = str(exc) if any('가' <= char <= '힣' for char in str(exc)) else '데이터를 갱신하지 못했습니다. 잠시 후 다시 시도해 주세요.'
    except Exception:
        error = '데이터를 갱신하지 못했습니다. 잠시 후 다시 시도해 주세요.'
    finally:
        with LOCK:
            STATE.update(running=False, error=error, finished=now(), stage=None)


def claim():
    """Reserve the one collection allowed on this machine; None when one is already running."""
    with LOCK:
        if STATE['running']:
            return None
        STATE.update(running=True, done=0, total=0, error=None, stage='financials')
    handle = None
    try:
        handle = acquire()
        return handle
    finally:
        if handle is None:
            with LOCK:
                STATE.update(running=False, stage=None)


def collect_and_release(handle):
    with handle:
        write_progress(force=True)
        work()


def refresh():
    """Start one background refresh; False when one is already running here or in another process."""
    handle = claim()
    if handle is None:
        return False
    try:
        threading.Thread(target=collect_and_release, args=(handle,), name='screener', daemon=True).start()
    except BaseException:
        handle.close()
        with LOCK:
            STATE.update(running=False, stage=None)
        raise
    return True


def run():
    """Collect in this thread; None when already running, otherwise an error message or ''."""
    handle = claim()
    if handle is None:
        return None
    collect_and_release(handle)
    return STATE['error'] or ''


def due(snapshot, at=None):
    """Whether a session that closed at least an hour ago is missing from the snapshot."""
    if not snapshot or not snapshot.get('complete'):
        return True
    # last_session() moves on at 16:30 New York time, half an hour after the close.
    session = toss.last_session((at or now())-dt.timedelta(minutes=30))
    return (snapshot.get('requested_session') or '') < session.isoformat()


def refresh_if_old(snapshot):
    """Refresh when a newer session is available, but do not hammer the APIs after a failure."""
    if not due(snapshot):
        return
    with LOCK:
        failed_recently = STATE['error'] and STATE['finished'] and now()-STATE['finished'] < RETRY_AFTER
    if not failed_recently:
        refresh()
