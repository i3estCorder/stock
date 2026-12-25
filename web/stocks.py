"""Stock search, detail and watchlist pages."""
from concurrent.futures import ThreadPoolExecutor, wait
import datetime as dt
from http.client import HTTPException as HTTPClientError
import json
import math
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

import fundamentals
import screener
import toss_api as toss
import tracking
import market
import peers
import fairvalue
import checkup
import thesis
import moves
import insiders
import valuation_history
import candles
import naver
from toss_api import last_session, NEW_YORK
from stock_search import cached_catalog, is_korean, resolve, search

ROOT = Path(__file__).resolve().parents[1]
WATCHLIST = ROOT/'data'/'watchlist.json'
WATCHLIST_LIMIT = 50
WATCHLIST_LOCK = threading.Lock()
CONDITIONS = ROOT/'data'/'screener_conditions.json'
CONDITIONS_LIMIT = 30
CONDITION_NAME_LIMIT = 30
CONDITION_QUERY_LIMIT = 2000
CONDITIONS_LOCK = threading.Lock()
QUOTE_SECONDS = 15
NO_STORE = {'Cache-Control': 'no-store'}

CACHE_LOCK = threading.Lock()
QUOTES = {}
router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent/'templates')


def same_origin(request):
    origin = request.headers.get('origin')
    if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
        raise HTTPException(403, '이 화면에서 다시 시도해 주세요.', headers=NO_STORE)


def find(symbol):
    if not re.fullmatch(r'[A-Za-z0-9.\-]{1,30}', symbol):
        raise HTTPException(404, '종목을 찾지 못했습니다.')
    try:
        stock = resolve(symbol)
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, '종목 목록을 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.') from None
    if stock is None:
        raise HTTPException(404, '활성 주식이나 ADR에서 찾지 못했습니다.')
    return stock


# ---------- market data ----------

def quotes(symbols):
    now = time.monotonic()
    with CACHE_LOCK:
        missing = [s for s in symbols if s not in QUOTES or now-QUOTES[s][0] > QUOTE_SECONDS]
        if missing:
            result = toss.request('/api/v1/prices?'+urlencode(dict(symbols=','.join(missing))), token=toss.token())['result']
            for item in result:
                QUOTES[item['symbol']] = (now, dict(price=float(item['lastPrice']), time=item['timestamp'], currency=item['currency']))
        return {s: QUOTES[s][1] for s in symbols if s in QUOTES}


# ---------- watchlist ----------

def read_watchlist():
    try:
        data = json.loads(WATCHLIST.read_text())
        symbols, notes = data['symbols'], data.get('notes', {})
        if not isinstance(symbols, list) or not isinstance(notes, dict):
            raise ValueError
        if any(not isinstance(s, str) or not re.fullmatch(r'[A-Z0-9.\-]{1,30}', s) for s in symbols):
            raise ValueError
        for note in notes.values():
            if not isinstance(note, dict) or not isinstance(note.get('memo', ''), str):
                raise ValueError
            target = note.get('target')
            if target is not None and (type(target) not in (int, float) or not 0 < target < 1e7):
                raise ValueError
        return symbols, notes
    except FileNotFoundError:
        return [], {}
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(500, 'data/watchlist.json을 읽지 못해 변경하지 않았습니다. 파일을 확인해 주세요.') from None


def change_watchlist(symbol, add=None, note=None):
    with WATCHLIST_LOCK:
        symbols, notes = read_watchlist()
        if note is not None:
            if symbol not in symbols:
                raise HTTPException(404, '관심종목에 없는 종목입니다.')
            if note['target'] is None and not note['memo']:
                notes.pop(symbol, None)
            else:
                notes[symbol] = note
        else:
            symbols = [s for s in symbols if s != symbol]
            if add:
                if len(symbols) >= WATCHLIST_LIMIT:
                    raise HTTPException(409, f'관심종목은 {WATCHLIST_LIMIT}개까지 저장할 수 있습니다.')
                symbols.append(symbol)
            else:
                notes.pop(symbol, None)
        WATCHLIST.parent.mkdir(parents=True, exist_ok=True)
        temp = WATCHLIST.with_suffix('.tmp')
        temp.write_text(json.dumps(dict(symbols=symbols, notes=notes), ensure_ascii=False, allow_nan=False))
        temp.replace(WATCHLIST)
        return symbols


def watched():
    try:
        return read_watchlist()[0]
    except HTTPException:
        return []


DASHBOARD_IO = ThreadPoolExecutor(max_workers=4)
TECH_WORKER = ThreadPoolExecutor(max_workers=1)
TECH_LOCK = threading.Lock()
TECH_PACE = screener.pacer()
TECH_FAILURES = {}
TECH_JOBS = {}


def dashboard_cache(symbol, session):
    metrics = screener.cached_technicals(symbol, session, exact=True)
    if metrics and screener.cached_closes(symbol):
        return metrics
    return None


def fetch_missing(symbol, session):
    try:
        if dashboard_cache(symbol, session) is None:
            data = screener.fetch_technicals(symbol, session, TECH_PACE)
            if not data.get('technical_date') or not screener.cached_closes(symbol):
                raise ValueError('일봉 자료가 없습니다.')
    except (OSError, ValueError, KeyError, TypeError):
        with TECH_LOCK:
            TECH_FAILURES[symbol] = session


def dashboard_metrics(symbols, session, deadline):
    sessions = session if isinstance(session, dict) else dict.fromkeys(symbols, session)
    jobs, metrics = {}, {}
    for symbol in symbols:
        session = sessions[symbol]
        with TECH_LOCK:
            metrics[symbol] = dashboard_cache(symbol, session)
            if metrics[symbol] is not None or TECH_FAILURES.get(symbol) == session or len(jobs) >= 5:
                continue
            key = (symbol, session)
            if key not in TECH_JOBS:
                TECH_JOBS[key] = TECH_WORKER.submit(fetch_missing, symbol, session)
            jobs[symbol] = TECH_JOBS[key]
    wait(jobs.values(), timeout=max(0, deadline-time.monotonic()))
    with TECH_LOCK:
        for symbol in jobs:
            metrics[symbol] = dashboard_cache(symbol, sessions[symbol])
        pending = {s for s in symbols if metrics[s] is None and TECH_FAILURES.get(s) != sessions[s]}
        for key in list(TECH_JOBS):
            if TECH_JOBS[key].done():
                del TECH_JOBS[key]
    return metrics, pending


def previous_close(closes, stamp, korean=False):
    if not stamp:
        return None
    try:
        date = toss.timestamp(stamp).astimezone(toss.KST if korean else NEW_YORK).date().isoformat()
    except (ValueError, AttributeError, TypeError):
        return None
    return next((price for end, price in reversed(closes) if end < date), None)


def dashboard_names(symbols):
    names = {}
    for symbol in symbols:
        try:
            names[symbol] = resolve(symbol) or {}
        except (OSError, ValueError, KeyError, TypeError):
            break
    return names


def domestic_financials(stock):
    if not stock:
        return {}
    try:
        summary = naver.summarize(naver.portal(stock['symbol'], annual_only=True))
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    value = naver.valuation(summary)
    value['growth'] = next((item['score'] for item in summary['scores'] if item['name'] == 'growth'), None)
    return value


@router.get('/api/watchlist/dashboard')
def dashboard():
    deadline = time.monotonic()+19
    symbols, notes = read_watchlist()
    snapshot = screener.read() or {}
    members = {item['symbol']: item for item in snapshot.get('stocks', [])}
    result = dict(updated=snapshot.get('updated'), session=snapshot.get('requested_session'), stocks=[])
    if not symbols:
        return JSONResponse(result, headers=NO_STORE)
    names_job = DASHBOARD_IO.submit(dashboard_names, symbols)
    quote_job = DASHBOARD_IO.submit(quotes, symbols)
    wait([names_job, quote_job], timeout=max(0, deadline-time.monotonic()))
    names = names_job.result() if names_job.done() else {}
    try:
        live = quote_job.result() if quote_job.done() else {}
    except (OSError, ValueError, KeyError, TypeError):
        live = {}
    domestic = {symbol for symbol in symbols if is_korean(names.get(symbol, {})) or live.get(symbol, {}).get('currency') == 'KRW'}
    us_session = last_session()
    kr_session = toss.last_session(korean=True) if domestic else None
    sessions = {symbol: kr_session if symbol in domestic else us_session for symbol in symbols}
    metrics, pending = dashboard_metrics(symbols, sessions, deadline)
    if len(live) < len(symbols):
        result['quote_error'] = '현재가를 가져오지 못했습니다.'
    for symbol in symbols:
        stock = names.get(symbol, {})
        quote = live.get(symbol, {})
        price, stamp = screener.finite(quote.get('price')), quote.get('time')
        closes = screener.cached_closes(symbol) if metrics.get(symbol) else []
        previous = previous_close(closes, stamp, symbol in domestic)
        saved = notes.get(symbol, {})
        target = saved.get('target')
        data = dict(members.get(symbol, {}))
        technical = metrics.get(symbol) or {}
        for key in ('rsi', 'high52_gap', 'return_1m', 'technical_date'):
            if data.get(key) is None:
                data[key] = technical.get(key)
        reason = data.get('financials_note')
        if symbol in domestic:
            korean_value = domestic_financials(stock)
            data.update(per=korean_value.get('per'), market_cap=korean_value.get('market_cap'))
            data['growth'] = korean_value.get('growth')
        if symbol in pending:
            reason = '일봉 수집 대기 중입니다.'
        elif not closes:
            reason = reason or '일봉 자료가 없습니다.'
        fields = {key: data.get(key) for key in ('per', 'rsi', 'high52_gap', 'return_1m', 'growth',
                                                  'market_cap', 'sector', 'technical_date')}
        result['stocks'].append(dict(symbol=symbol, name=stock.get('name', symbol), market=stock.get('market', ''),
            price=price, currency='KRW' if symbol in domestic else quote.get('currency', 'USD'), quote_time=stamp, previous_close=previous, spark=[v for _, v in closes[-63:]],
            change=price/previous-1 if price is not None and previous else None,
            target=target, memo=saved.get('memo', ''), target_gap=price/target-1 if price is not None and target else None,
            in_screener=symbol in members, note=reason, pending=symbol in pending, **fields))
    return JSONResponse(result, headers=NO_STORE)


@router.put('/api/watchlist/{symbol}/note')
async def save_note(request: Request, symbol: str):
    same_origin(request)
    try:
        body = await request.json()
        target, memo = body['target'], body['memo']
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, '목표가와 메모를 확인해 주세요.') from None
    if target is not None and (type(target) not in (int, float) or not 0 < target < 1e7):
        try:
            stock = await run_in_threadpool(resolve, symbol.upper())
        except (OSError, ValueError, KeyError, TypeError):
            stock = None
        unit = '원' if is_korean(stock or {}) else '달러'
        raise HTTPException(400, f'목표가는 0보다 크고 1천만 {unit} 미만이어야 합니다.')
    if not isinstance(memo, str) or len(memo.strip()) > 200 or any(unicodedata.category(c).startswith('C') for c in memo):
        raise HTTPException(400, '메모는 줄바꿈 없이 200자 이내로 입력해 주세요.')
    note = dict(target=target, memo=memo.strip())
    change_watchlist(symbol.upper(), note=note)
    return note


# ---------- saved screener conditions ----------

def read_conditions():
    try:
        items = json.loads(CONDITIONS.read_text(encoding='utf-8'))['conditions']
        if not isinstance(items, list):
            raise ValueError
        return [dict(name=item['name'], query=item['query']) for item in items
                if isinstance(item, dict) and all(isinstance(item.get(k), str) for k in ('name', 'query'))]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(500, 'data/screener_conditions.json을 읽지 못해 변경하지 않았습니다. 파일을 확인해 주세요.', headers=NO_STORE) from None


def change_conditions(update):
    with CONDITIONS_LOCK:
        items = update(read_conditions())
        CONDITIONS.parent.mkdir(parents=True, exist_ok=True)
        temp = CONDITIONS.with_suffix('.tmp')
        temp.write_text(json.dumps(dict(conditions=items), ensure_ascii=False), encoding='utf-8')
        temp.replace(CONDITIONS)
        return items


def condition_name(raw):
    name = raw.strip() if isinstance(raw, str) else ''
    if not 1 <= len(name) <= CONDITION_NAME_LIMIT or any(unicodedata.category(c).startswith('C') for c in name):
        raise HTTPException(400, '조건 이름은 1자에서 30자 사이로 입력해 주세요.', headers=NO_STORE)
    return name


def condition_query(raw):
    error = HTTPException(400, '저장할 수 없는 조건입니다.', headers=NO_STORE)
    if not isinstance(raw, str):
        raise error
    query = raw.removeprefix('?')
    if len(query) > CONDITION_QUERY_LIMIT:
        raise error
    options = dict(index=('SP500', 'NASDAQ100'), group={g['key'] for g in screener.GROUPS},
                   sort=screener.FIELDS, order=('asc', 'desc'))
    seen = set()
    for key, value in parse_qsl(query, keep_blank_values=True, strict_parsing=False):
        if key in seen:
            raise error
        seen.add(key)
        if key.endswith(('_min', '_max')) and key[:-4] in screener.FIELDS:
            try:
                if not math.isfinite(float(value)):
                    raise error
            except ValueError:
                raise error from None
        elif key in ('sector', 'industry'):
            if len(value) > 100:
                raise error
        elif key not in options or value not in options[key]:
            raise error
    if not seen.difference(('group', 'sort', 'order')):
        raise HTTPException(400, '저장할 조건이 없습니다. 조건을 먼저 입력해 주세요.', headers=NO_STORE)
    return query


# ---------- routes ----------

@router.get('/')
def home():
    return RedirectResponse('/stocks', status_code=303)


@router.get('/api/stocks/search')
def search_api(q: str = '', us_only: bool = False):
    if len(q) > 100:
        return JSONResponse(dict(stocks=[]), status_code=400)
    try:
        return JSONResponse(dict(stocks=search(q, us_only=True) if us_only else search(q)), headers=NO_STORE)
    except (OSError, ValueError, KeyError, TypeError):
        return JSONResponse(dict(stocks=[], error='종목 목록을 가져오지 못했습니다. 잠시 후 다시 검색해 주세요.'), status_code=503)


@router.get('/market')
def market_page(request: Request):
    return templates.TemplateResponse(request=request, name='market.html', headers=NO_STORE)


@router.get('/api/market')
def market_api(index: str = ''):
    if index and index not in market.INDICES:
        raise HTTPException(400, '지수는 SP500 또는 NASDAQ100만 고를 수 있습니다.', headers=NO_STORE)
    return JSONResponse(market.overview(screener.read(), index, fundamentals.company_ids()), headers=NO_STORE)


@router.get('/compare')
def compare_page(request: Request):
    return templates.TemplateResponse(request=request, name='compare.html', headers=NO_STORE,
                                      context=dict(watchlist=[s['symbol'] for s in named_watchlist()[0] if not is_korean(s)][:5]))


def compare_stock(stock, member, metrics, pending, prices, infos):
    symbol = stock['symbol']
    data = dict(member or {})
    note = data.get('financials_note')
    years, currency = [], None
    try:
        summary = (fundamentals.load(symbol, cache_only=True) if member is not None
                   else fundamentals.load(symbol))
        if summary:
            currency = summary.get('currency', 'USD')
            years = [{key: year.get(key) for key in ('end', 'revenue', 'net_income')} for year in summary['years'][-5:]]
            if member is None:
                data = screener.row(stock, [], summary, prices[symbol], infos[symbol], sector=None)
                note = '스크리너 대상이 아니어서 재무 지표를 따로 계산했습니다.'
        elif not note:
            note = '저장된 연간 실적이 없습니다.'
    except fundamentals.Unavailable as exc:
        note = str(exc)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        note = '재무 지표를 가져오지 못했습니다.'
    values = {key: data.get(key) for key in screener.FIELDS}
    if member is None:
        values['price'] = screener.finite(prices.get(symbol, {}).get('lastPrice'))
    for key in screener.TECHNICAL_FIELDS:
        if values[key] is None:
            values[key] = metrics.get(key)
    closes = screener.cached_closes(symbol)
    if pending or not closes:
        reason = '일봉 수집 대기 중입니다.' if pending else '일봉 자료가 없습니다.'
        note = ' '.join(filter(None, (note, reason)))
    return dict(symbol=symbol, name=stock['name'], market=stock['market'], sector=data.get('sector'),
                industry=data.get('industry'), indices=data.get('indices', []), in_screener=member is not None,
                values=values, closes=closes, years=years, currency=currency, note=note, pending=pending)


@router.get('/api/compare')
def compare_api(symbols: str = ''):
    names = list(dict.fromkeys(s.strip().upper() for s in symbols.split(',') if s.strip()))
    if not names or len(names) > 5:
        raise HTTPException(400, '비교는 5개 종목까지 할 수 있습니다.' if names else '비교할 종목을 선택해 주세요.', headers=NO_STORE)
    selected = {}
    for symbol in names:
        try:
            stock = find(symbol)
        except HTTPException as exc:
            if exc.status_code == 404:
                raise HTTPException(404, f'{symbol} 종목을 찾지 못했습니다.', headers=NO_STORE) from None
            raise
        if is_korean(stock):
            raise HTTPException(400, '종목 비교는 미국 종목만 지원합니다.', headers=NO_STORE)
        selected[stock['symbol']] = stock
    snapshot = screener.read() or {}
    members = {item['symbol']: item for item in snapshot.get('stocks', [])}
    industry = members.get(next(iter(selected)), {}).get('industry')
    similar = [item for symbol, item in members.items() if industry and symbol not in selected and item.get('industry') == industry]
    similar.sort(key=lambda item: item.get('market_cap') or 0, reverse=True)
    result = dict(session=snapshot.get('requested_session'), updated=snapshot.get('updated'),
                  fields=screener.FIELDS, groups=screener.GROUPS,
                  suggestions=[dict(symbol=item['symbol'], name=item['name']) for item in similar[:4]])
    metrics, pending = dashboard_metrics(list(selected), last_session(), time.monotonic()+19)
    outside = [symbol for symbol in selected if symbol not in members]
    prices, infos = {}, {}
    if outside:
        try:
            access = toss.token()
            prices = screener.batches('prices', outside, access)
            infos = screener.batches('stocks', outside, access)
        except (OSError, ValueError, KeyError, TypeError):
            result['quote_error'] = '시세 또는 주식 수를 가져오지 못했습니다.'
    standing = peers.ranks(snapshot, list(selected))
    result['stocks'] = [dict(compare_stock(stock, members.get(symbol), metrics.get(symbol) or {},
                                           symbol in pending, prices, infos), ranks=standing.get(symbol, {}))
                        for symbol, stock in selected.items()]
    return JSONResponse(result, headers=NO_STORE)


@router.get('/screener')
def screener_page(request: Request):
    return templates.TemplateResponse(request=request, name='screener.html', headers=NO_STORE,
                                      context=dict(groups=screener.GROUPS, fields=screener.FIELDS))


@router.get('/api/screener')
def screener_api():
    snapshot = screener.read()
    screener.refresh_if_old(snapshot)
    data = snapshot or dict(updated=None, complete=False, requested_session=None, stocks=[],
                            without_financials=[], failed=[], price_failed=[])
    rows = [{k: v for k, v in row.items() if k != 'levels'} for row in data['stocks']]
    return JSONResponse(dict(data, stocks=rows, status=screener.status()), headers=NO_STORE)


@router.get('/api/screener/conditions')
def saved_conditions():
    return JSONResponse(dict(conditions=read_conditions()), headers=NO_STORE)


@router.get('/api/screener/conditions/changes')
def condition_changes():
    try:
        result = tracking.changes(read_conditions())
    except (OSError, ValueError) as exc:
        raise HTTPException(500, f'편입과 이탈을 계산하지 못했습니다: {exc}', headers=NO_STORE) from None
    return JSONResponse(result, headers=NO_STORE)


@router.put('/api/screener/conditions')
async def save_condition(request: Request):
    same_origin(request)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(400, '조건 이름과 내용을 확인해 주세요.', headers=NO_STORE) from None
    name, query = condition_name(body.get('name')), condition_query(body.get('query'))

    def update(items):
        for item in items:
            if item['name'] == name:
                item['query'] = query
                return items
        if len(items) >= CONDITIONS_LIMIT:
            raise HTTPException(409, '조건은 30개까지 저장할 수 있습니다.', headers=NO_STORE)
        return [*items, dict(name=name, query=query)]

    return JSONResponse(dict(conditions=change_conditions(update)), headers=NO_STORE)


@router.delete('/api/screener/conditions')
def delete_condition(request: Request, name: str = ''):
    same_origin(request)
    name = condition_name(name)
    items = change_conditions(lambda items: [item for item in items if item['name'] != name])
    return JSONResponse(dict(conditions=items), headers=NO_STORE)


@router.get('/api/screener/status')
def screener_status():
    return JSONResponse(screener.status(), headers=NO_STORE)


@router.post('/api/screener/refresh')
def screener_refresh(request: Request):
    same_origin(request)
    screener.refresh()
    return JSONResponse(screener.status(), headers=NO_STORE)


def named_watchlist():
    stocks, error = [], None
    for symbol in watched():
        try:
            stocks.append(resolve(symbol) or dict(symbol=symbol, name=symbol, market=''))
        except (OSError, ValueError, KeyError, TypeError):
            stocks.append(dict(symbol=symbol, name=symbol, market=''))
            error = '종목 이름을 가져오지 못해 티커로 표시합니다.'
    return stocks, error


@router.get('/api/watchlist/names')
def watchlist_names():
    stocks, _ = named_watchlist()
    return JSONResponse(dict(stocks=[dict(symbol=s['symbol'], name=s['name'],
                                         market_label=s.get('market_label', s.get('market', '')))
                                     for s in stocks]), headers=NO_STORE)


@router.get('/api/watchlist/links')
def watchlist_links():
    stocks, _ = named_watchlist()
    return JSONResponse(dict(links=thesis.watch_links(stocks)), headers=NO_STORE)


# A separate worker: the watchlist prices wait for TECH_WORKER.
EARNINGS_WORKER = ThreadPoolExecutor(max_workers=1)
EARNINGS_FETCH = threading.Lock()
EARNINGS_LOCK = threading.Lock()
EARNINGS_JOBS = set()
EARNINGS_FAILURES = {}
EARNINGS_RETRY = 3600  # seconds before a failed stock is tried again


def earnings_due(symbol):
    failed = EARNINGS_FAILURES.get(symbol)
    return (failed is None or time.monotonic()-failed >= EARNINGS_RETRY) and not screener.listings.earnings_checked(symbol)


def fetch_earnings(symbol):
    with EARNINGS_FETCH:
        if not earnings_due(symbol):
            return
        try:
            screener.listings.details(symbol, dt.date.today(), earnings=True)
        except (OSError, HTTPClientError, ValueError):
            pass
        finally:
            # `details` hides missing pages and falls back to old copies, so only a new copy counts.
            if screener.listings.earnings_checked(symbol):
                EARNINGS_FAILURES.pop(symbol, None)
            else:
                EARNINGS_FAILURES[symbol] = time.monotonic()


def collect_earnings(symbol):
    try:
        fetch_earnings(symbol)
    finally:
        with EARNINGS_LOCK:
            EARNINGS_JOBS.discard(symbol)
    time.sleep(1)


def queue_earnings(symbols):
    """Whether any of these stocks is waiting for its earnings date."""
    with EARNINGS_LOCK:
        for symbol in symbols:
            if symbol not in EARNINGS_JOBS and earnings_due(symbol):
                EARNINGS_JOBS.add(symbol)
                EARNINGS_WORKER.submit(collect_earnings, symbol)
        return not EARNINGS_JOBS.isdisjoint(symbols)


def us_symbols(stocks):
    # Korean codes start with a digit, also when the stock list is unavailable and the market is unknown.
    return [s['symbol'] for s in stocks if not is_korean(s) and not s['symbol'][0].isdigit()]


def upcoming_events(stocks):
    today = dt.datetime.now(NEW_YORK).date()
    symbols = us_symbols(stocks)
    earnings = {symbol: screener.listings.upcoming_earnings(symbol, today) for symbol in symbols}
    reported = {symbol: screener.listings.past_reports(symbol, today) for symbol in symbols}
    return thesis.catalysts(stocks, earnings=earnings, reported=reported), earnings


def watchlist_events(stocks):
    # Ask for the queue first, so a date saved in between is not missed.
    pending = queue_earnings(us_symbols(stocks))
    return dict(catalysts=upcoming_events(stocks)[0], pending=pending)


@router.get('/api/watchlist/catalysts')
def watchlist_catalysts():
    stocks, _ = named_watchlist()
    return JSONResponse(watchlist_events(stocks), headers=NO_STORE)


@router.get('/api/stocks/{symbol}/events')
def events_api(symbol: str):
    stock = find(symbol)
    code = stock['symbol']
    listed = bool(us_symbols([stock]))
    if listed:
        fetch_earnings(code)
    events, earnings = upcoming_events([stock])
    return JSONResponse(dict(events=events, earnings=earnings.get(code),
                             failed=listed and not screener.listings.earnings_checked(code)), headers=NO_STORE)


@router.get('/stocks')
def stocks_page(request: Request):
    stocks, error = named_watchlist()
    return templates.TemplateResponse(request=request, name='stocks.html', headers=NO_STORE,
                                      context=dict(stocks=stocks, error=error, **watchlist_events(stocks),
                                                   compare_symbols=[s['symbol'] for s in stocks if not is_korean(s)][:5],
                                                   domestic=any(is_korean(s) for s in stocks)))


@router.get('/stocks/{symbol}')
def stock_page(request: Request, symbol: str):
    try:
        stock, error, status = find(symbol), None, 200
    except HTTPException as exc:
        stock, error, status = None, exc.detail, exc.status_code
    return templates.TemplateResponse(request=request, name='stock.html', status_code=status, headers=NO_STORE,
                                      context=dict(stock=stock, korean=is_korean(stock or {}), error=error, watched=bool(stock) and stock['symbol'] in watched()))


@router.get('/api/quotes')
def quotes_api(symbols: str = ''):
    names = list(dict.fromkeys(s for s in symbols.upper().split(',') if s))
    if not 1 <= len(names) <= WATCHLIST_LIMIT or any(not re.fullmatch(r'[A-Z0-9.\-]{1,30}', s) for s in names):
        raise HTTPException(400, '종목을 확인해 주세요.')
    try:
        return JSONResponse(dict(quotes=quotes(names)), headers=NO_STORE)
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, '현재가를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.') from None


@router.get('/api/stocks/{symbol}/candles')
def candles_api(symbol: str, interval: str = '1d', extend: str = '0', adjusted: str = '1'):
    if interval not in candles.INTERVALS or extend not in ('0','1') or adjusted not in ('0','1'):
        raise HTTPException(400, '차트 주기를 확인해 주세요.')
    stock = find(symbol)
    try:
        result = candles.chart(stock['symbol'], interval, extend == '1', adjusted == '1')
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, '가격 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.') from None
    # The last bar can still be changing; this is the last day past the app's own cutoff.
    completed = last_session(korean=is_korean(stock)).isoformat()
    return JSONResponse(dict(symbol=stock['symbol'], name=stock['name'], completed=completed, **result), headers=NO_STORE)


def domestic_snapshot(symbol):
    summary = thesis_summary(symbol, True)
    return naver.industry_snapshot(symbol, summary)


@router.get('/api/stocks/{symbol}/sector')
def sector_api(symbol: str):
    stock = find(symbol)
    symbol = stock['symbol']
    if is_korean(stock):
        snapshot, pending = domestic_snapshot(symbol)
        result = peers.standing(snapshot, symbol, peers.KOREA_GROUPS)
        if snapshot is None:
            result['message'] = '업종 자료를 모으는 중입니다.' if pending else '업종 자료를 가져오지 못했습니다.'
        fields = {key: screener.FIELDS[key] for _, keys in peers.KOREA_GROUPS for key in keys}
        return JSONResponse(dict(result, fields=fields, pending=pending, currency='KRW'), headers=NO_STORE)
    result = peers.standing(screener.read(), symbol)
    return JSONResponse(dict(result, fields={key: screener.FIELDS[key] for key in peers.KEYS}), headers=NO_STORE)


@router.get('/api/stocks/{symbol}/value')
def value_api(symbol: str):
    stock = find(symbol)
    symbol = stock['symbol']
    if is_korean(stock):
        summary = thesis_summary(symbol, True)
        snapshot, pending = naver.industry_snapshot(symbol, summary)
        result = fairvalue.estimate(snapshot, symbol, summary, 'KRW')
        if snapshot is None:
            result['message'] = '업종 자료를 모으는 중입니다.' if pending else '업종 자료를 가져오지 못했습니다.'
        return JSONResponse(dict(result, pending=pending, currency='KRW'), headers=NO_STORE)
    snapshot = screener.read()
    summary = None
    if any(row['symbol'] == symbol for row in (snapshot or {}).get('stocks', [])):
        try:
            summary = fundamentals.load(symbol)
        except (OSError, ValueError, KeyError, TypeError):
            summary = fundamentals.load(symbol, cache_only=True)
    result = fairvalue.estimate(snapshot, symbol, summary)
    if stock.get('name', '').endswith('(ADR)') and symbol in thesis.company_aliases(cached_catalog()):
        result['residual'] = fairvalue.residual_missing('재무 통화와 주가 통화가 달라 계산하지 않습니다.')
    return JSONResponse(result, headers=NO_STORE)


def thesis_stock(symbol, catalog=None):
    try:
        stock = find(symbol)
    except HTTPException as exc:
        raise HTTPException(exc.status_code, exc.detail, headers=NO_STORE) from None

    if not stock.get('name', '').endswith('(ADR)'):
        return stock
    catalog = cached_catalog() if catalog is None else catalog
    local = thesis.company_aliases(catalog).get(stock['symbol'])
    return next((item for item in catalog if item['symbol'] == local), stock)


def stock_summary(symbol, korean=False):
    return naver.load(symbol) if korean else fundamentals.load(symbol)


def thesis_summary(symbol, korean=False):
    try:
        return stock_summary(symbol, korean)
    except fundamentals.Unavailable as exc:
        raise HTTPException(404, str(exc), headers=NO_STORE) from exc
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, ('국내' if korean else 'SEC') + ' 재무 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.', headers=NO_STORE) from None


@router.get('/api/stocks/{symbol}/checkup')
def checkup_api(symbol: str):
    stock = thesis_stock(symbol)
    saved = thesis.status(stock['symbol'], None)['thesis']
    report = checkup_report(stock, saved, trigger_prices({stock['symbol']: saved}))
    return JSONResponse(report, headers=NO_STORE)


def trigger_prices(saved_by_symbol):
    symbols = [code for code, saved in saved_by_symbol.items() if saved and
               any(item['metric'] in ('price', 'per') for item in saved['triggers'])]
    try:
        return quotes(symbols) if symbols else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def checkup_report(stock, saved, prices):
    symbol = stock['symbol']
    korean = is_korean(stock)
    summary = thesis_summary(symbol, korean)
    try:
        if korean:
            snapshot, _ = naver.industry_snapshot(symbol, summary)
            value = thesis.estimate(snapshot, symbol)
        else:
            value = thesis.estimate(screener.read(), symbol)
    except (OSError, ValueError, KeyError, TypeError):
        value = None
    report = checkup.checks(summary, value)
    triggers = saved['triggers'] if saved else []
    price = prices.get(symbol, {}).get('price')
    per = next((item['own'] for item in (value or {}).get('methods', []) if item['key'] == 'per'), None)
    if korean:
        per = naver.valuation(summary)['per']
    report['triggers'] = checkup.triggers(summary, triggers, price, per if per and per > 0 else None)
    return report


@router.get('/api/watchlist/theses')
def watchlist_theses():
    catalog = cached_catalog()
    rows, pending, saved_by_symbol = [], [], {}
    for stock in named_watchlist()[0]:
        symbol = stock['symbol']
        row = dict(symbol=symbol, name=stock['name'], basis_symbol=symbol, has_thesis=False,
                   written=None, position=None, conviction=None, basis=None, latest=None, stale=False,
                   trigger_bad=[], trigger_count=0, check_bad=[], level='error', error=None)
        try:
            basis = thesis_stock(symbol, catalog)
            code = basis['symbol']
            if code in saved_by_symbol:
                continue
            row['basis_symbol'] = code
            state = thesis.status(code, None)
            saved = saved_by_symbol[code] = state['thesis']
            if saved:
                row.update({key: saved[key] for key in ('written', 'position', 'conviction', 'basis')})
                row.update(has_thesis=True, trigger_count=len(saved['triggers']))
            if state['error']:
                row['error'] = state['error']
            else:
                pending.append((row, basis, saved))
        except HTTPException as exc:
            row['error'] = exc.detail
        rows.append(row)

    prices = trigger_prices(saved_by_symbol)
    for row, stock, saved in pending:
        try:
            report = checkup_report(stock, saved, prices)
            latest = report['basis']
            row.update(latest=latest, stale=bool(row['basis'] and latest and latest > row['basis']),
                       trigger_bad=[dict(label=t['label'], value=t['value']) for t in report['triggers']
                                    if t['status'] == 'bad'],
                       check_bad=[dict(label=i['label'], value=i['value']) for i in report['items']
                                  if i['status'] == 'bad' and i['key'] != 'per_vs_sector'])
            if row['trigger_bad'] or row['check_bad']:
                row['level'] = 'alert'
            elif row['stale']:
                row['level'] = 'stale'
            else:
                row['level'] = 'ok' if saved else 'none'
        except HTTPException as exc:
            if not saved and isinstance(exc.__cause__, fundamentals.Unavailable):
                row.update(level='none', financials_unavailable=True)
            else:
                row['error'] = exc.detail
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
            row['error'] = '투자 논리를 점검하지 못했습니다.'
    levels = ('alert', 'stale', 'ok', 'none', 'error')
    rows.sort(key=lambda row: levels.index(row['level']))
    return JSONResponse(dict(theses=rows), headers=NO_STORE)


def thesis_basis(summary):
    return max((quarter['end'] for quarter in summary.get('quarters', [])), default=None)


@router.get('/api/stocks/{symbol}/thesis')
def thesis_api(symbol: str):
    catalog = cached_catalog()
    stock = thesis_stock(symbol, catalog)
    symbol = stock['symbol']
    try:
        latest = thesis_basis(thesis_summary(symbol, is_korean(stock)))
    except (HTTPException, ValueError, KeyError, TypeError):
        latest = None
    return JSONResponse(dict(thesis.status(symbol, latest), basis_symbol=symbol, basis_name=stock.get('name', symbol),
                             mentioned_by=thesis.mentions(symbol, catalog),
                             watched=thesis.watched_symbols(watched(), thesis.company_aliases(catalog))), headers=NO_STORE)


@router.get('/api/stocks/{symbol}/thesis/history')
def thesis_history_api(symbol: str):
    return JSONResponse(dict(history=thesis.history(thesis_stock(symbol)['symbol'])), headers=NO_STORE)


@router.post('/api/stocks/{symbol}/thesis')
def write_thesis_api(symbol: str, request: Request):
    same_origin(request)
    stock = thesis_stock(symbol)
    symbol = stock['symbol']
    korean = is_korean(stock)
    latest = thesis_basis(thesis_summary(symbol, korean))
    active = thesis.start_with_conflict(symbol, korean=True) if korean else thesis.start_with_conflict(symbol)
    if active is not None:
        message = ('이미 작성하고 있습니다.' if active == symbol else
                   f'급변일 이유({active})를 찾고 있습니다. 끝난 뒤 다시 눌러 주세요.' if ' ' in active else
                   f'다른 종목({active})을 작성하고 있습니다. 끝난 뒤 다시 눌러 주세요.')
        raise HTTPException(409, message, headers=NO_STORE)
    return JSONResponse(dict(thesis.status(symbol, latest), basis_symbol=symbol, basis_name=stock.get('name', symbol)), status_code=202, headers=NO_STORE)


def stock_moves(symbol):
    stock = find(symbol)
    try:
        return stock, *moves.load(stock['symbol'], is_korean(stock))
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, '가격 자료를 가져오지 못해 급변일을 계산하지 못했습니다.', headers=NO_STORE) from None


@router.get('/api/stocks/{symbol}/moves')
def moves_api(symbol: str):
    stock, found, session = stock_moves(symbol)
    return JSONResponse(dict(moves.report(stock['symbol'], found), session=session), headers=NO_STORE)


@router.post('/api/stocks/{symbol}/moves/{day}')
def explain_move_api(symbol: str, day: str, request: Request):
    same_origin(request)
    stock, found, session = stock_moves(symbol)
    move = next((item for item in found if item['date'] == day), None)
    if move is None:
        raise HTTPException(400, '이 날짜는 급변일이 아닙니다.', headers=NO_STORE)
    active = moves.start(stock, day, move['change'])
    if active is not None:
        message = ('이미 찾고 있습니다.' if active == moves.job(stock['symbol'], day) else
                   f'다른 급변일 이유({active})를 찾고 있습니다. 끝난 뒤 다시 눌러 주세요.' if ' ' in active else
                   f'투자 논리({active})를 작성하고 있습니다. 끝난 뒤 다시 눌러 주세요.')
        raise HTTPException(409, message, headers=NO_STORE)
    return JSONResponse(dict(moves.report(stock['symbol'], found), session=session), status_code=202, headers=NO_STORE)


@router.get('/api/stocks/{symbol}/insiders')
def insiders_api(symbol: str):
    stock = find(symbol)
    if is_korean(stock):
        raise HTTPException(404, '미국 종목만 지원합니다.', headers=NO_STORE)
    return JSONResponse(insiders.load(stock['symbol']), headers=NO_STORE)


def listed_info(symbol):
    return toss.request('/api/v1/stocks?'+urlencode(dict(symbols=symbol)), token=toss.token())['result'][0]


def us_valuation(symbol, summary):
    """(market cap and multiples, price) at the current quote."""
    quote, info = quotes([symbol])[symbol], listed_info(symbol)
    args = (quote['price'], float(info['sharesOutstanding'] or 0), quote['currency'], info['securityType'] == 'STOCK')
    value = fundamentals.valuation(summary, *args)
    try:
        value = screener.listings.complete(value, symbol, summary, *args)
    except screener.FETCH_ERRORS:
        pass
    return value, quote['price']


HISTORY_LOCK = threading.Lock()
HISTORY_JOBS = set()
HISTORY_FAILURES = {}
HISTORY_RETRY = 600  # seconds before a failed collection is tried again


def collect_history(symbol, session):
    failed = True
    try:
        TECH_PACE()
        valuation_history.refresh(symbol, session, TECH_PACE, float(listed_info(symbol)['sharesOutstanding'] or 0))
        failed = False
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        pass
    finally:
        with HISTORY_LOCK:
            HISTORY_JOBS.discard(symbol)
            HISTORY_FAILURES.pop(symbol, None)
            if failed:
                HISTORY_FAILURES[symbol] = time.monotonic()


def start_history(symbol, session):
    """Whether a collection for this stock is waiting or running. It shares the one candle worker, so requests never overlap."""
    with HISTORY_LOCK:
        if symbol in HISTORY_JOBS:
            return True
        if symbol in HISTORY_FAILURES and time.monotonic()-HISTORY_FAILURES[symbol] < HISTORY_RETRY:
            return False
        HISTORY_JOBS.add(symbol)
    TECH_WORKER.submit(collect_history, symbol, session)
    return True


def history_metrics(symbol, summary, saved):
    try:
        value, price = us_valuation(symbol, summary)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        value = price = None
    points, result = saved['points'], {}
    for name, column in (('per', 1), ('pbr', 2)):
        message, current = None, None
        if value is None:
            current = points[-1][column] if points else None  # the page has no multiple now either
        elif value['market_cap'] is None or value.get('multiples') is False:
            message = value['note'] or '현재 배수를 계산할 수 없어 표시하지 않습니다.'
        else:
            current = value[name]
            if current is not None and not valuation_history.basis_agrees(saved, name, price, current):
                message = '주식 수 기준이 달라 표시하지 않습니다.'
        result[name] = dict(message=message, current=current, last=value is None,
                            ranges=None if message else valuation_history.spread(points, name, current))
    return result


@router.get('/api/stocks/{symbol}/valuation-history')
def valuation_history_api(symbol: str):
    stock = find(symbol)
    symbol = stock['symbol']
    def answer(message=None, pending=False, **extra):
        return JSONResponse(dict(message=message, pending=pending, **extra), headers=NO_STORE)
    if is_korean(stock):
        return answer('국내 종목은 아직 과거 배수를 계산하지 않습니다.')
    if stock.get('name', '').endswith('(ADR)'):
        return answer('ADR은 주식 교환 비율이 달라 과거 배수를 계산하지 않습니다.')
    try:
        summary = fundamentals.load(symbol)
    except fundamentals.Unavailable as exc:
        return answer(str(exc))
    except (OSError, ValueError, KeyError, TypeError):
        summary = fundamentals.load(symbol, cache_only=True)
        if summary is None:
            return answer('SEC 재무 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.')
    if summary.get('currency') != 'USD':
        return answer(f"재무제표 통화({summary.get('currency')})가 주가 통화와 달라 과거 배수를 계산하지 않습니다.")
    if summary.get('taxonomy') != 'us-gaap':
        return answer('미국 회계기준(US GAAP)으로 공시하지 않아 과거 배수를 계산하지 않습니다.')
    session, saved = last_session(), valuation_history.read(symbol)
    fresh = saved is not None and saved['session'] == session.isoformat()
    pending = not fresh and start_history(symbol, session)
    if saved is None:
        return answer('과거 주가와 공시를 모으는 중입니다. 처음에는 30초쯤 걸립니다.' if pending else
                      '과거 배수 자료를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.', pending)
    return answer(None, pending, stale=not fresh and not pending, date=saved['date'], cut=saved['cut'], spin_off=saved['spin_off'], points=saved['points'],
                  metrics=history_metrics(symbol, summary, saved))


@router.get('/api/stocks/{symbol}/fundamentals')
def fundamentals_api(symbol: str):
    stock = find(symbol)
    try:
        summary = stock_summary(stock['symbol'], is_korean(stock))
    except fundamentals.Unavailable as exc:
        raise HTTPException(404, str(exc)) from None
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, ('국내' if is_korean(stock) else 'SEC') + ' 재무 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.') from None
    if is_korean(stock):
        value = naver.valuation(summary)
    else:
        try:
            value, _ = us_valuation(stock['symbol'], summary)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            value = dict(market_cap=None, per=None, pbr=None, note='현재가나 주식 수를 가져오지 못해 배수를 계산하지 않았습니다.')
    public = {key: item for key, item in summary.items() if key != 'per_share_data'}
    return JSONResponse(dict(public, valuation=value), headers=NO_STORE)


@router.put('/api/watchlist/{symbol}')
def add_watchlist(request: Request, symbol: str):
    same_origin(request)
    return dict(symbols=change_watchlist(find(symbol)['symbol'], True))


@router.delete('/api/watchlist/{symbol}')
def remove_watchlist(request: Request, symbol: str):
    same_origin(request)
    return dict(symbols=change_watchlist(symbol.upper(), False))
