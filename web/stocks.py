"""Stock search, detail and watchlist pages."""
import datetime as dt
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

import fundamentals
import screener
import toss_api as toss
import candles
from toss_api import last_session, NEW_YORK
from stock_search import resolve, search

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
        raise HTTPException(404, '미국 시장의 활성 주식이나 ADR에서 찾지 못했습니다.')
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
        return [s for s in json.loads(WATCHLIST.read_text())['symbols'] if isinstance(s, str)]
    except FileNotFoundError:
        return []


def change_watchlist(symbol, add):
    with WATCHLIST_LOCK:
        try:
            symbols = [s for s in read_watchlist() if s != symbol]
        except (OSError, ValueError, KeyError, TypeError):
            # Never overwrite a file that could not be read.
            raise HTTPException(500, 'data/watchlist.json을 읽지 못해 변경하지 않았습니다. 파일을 확인해 주세요.') from None
        if add:
            if len(symbols) >= WATCHLIST_LIMIT:
                raise HTTPException(409, f'관심종목은 {WATCHLIST_LIMIT}개까지 저장할 수 있습니다.')
            symbols.append(symbol)
        WATCHLIST.parent.mkdir(parents=True, exist_ok=True)
        temp = WATCHLIST.with_suffix('.tmp')
        temp.write_text(json.dumps(dict(symbols=symbols)))
        temp.replace(WATCHLIST)
        return symbols


def watched():
    try:
        return read_watchlist()
    except (OSError, ValueError, KeyError, TypeError):
        return []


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
def search_api(q: str = ''):
    if len(q) > 100:
        return JSONResponse(dict(stocks=[]), status_code=400)
    try:
        return JSONResponse(dict(stocks=search(q)), headers=NO_STORE)
    except (OSError, ValueError, KeyError, TypeError):
        return JSONResponse(dict(stocks=[], error='종목 목록을 가져오지 못했습니다. 잠시 후 다시 검색해 주세요.'), status_code=503)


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
    return JSONResponse(dict(data, status=screener.status()), headers=NO_STORE)


@router.get('/api/screener/conditions')
def saved_conditions():
    return JSONResponse(dict(conditions=read_conditions()), headers=NO_STORE)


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


@router.get('/stocks')
def stocks_page(request: Request):
    stocks, error = [], None
    for symbol in watched():
        try:
            stocks.append(resolve(symbol) or dict(symbol=symbol, name=symbol, market=''))
        except (OSError, ValueError, KeyError, TypeError):
            stocks.append(dict(symbol=symbol, name=symbol, market=''))
            error = '종목 이름을 가져오지 못해 티커로 표시합니다.'
    return templates.TemplateResponse(request=request, name='stocks.html', context=dict(stocks=stocks, error=error), headers=NO_STORE)


@router.get('/stocks/{symbol}')
def stock_page(request: Request, symbol: str):
    try:
        stock, error, status = find(symbol), None, 200
    except HTTPException as exc:
        stock, error, status = None, exc.detail, exc.status_code
    return templates.TemplateResponse(request=request, name='stock.html', status_code=status, headers=NO_STORE,
                                      context=dict(stock=stock, error=error, watched=bool(stock) and stock['symbol'] in watched()))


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
    return JSONResponse(dict(symbol=stock['symbol'], name=stock['name'], **result), headers=NO_STORE)


@router.get('/api/stocks/{symbol}/fundamentals')
def fundamentals_api(symbol: str):
    stock = find(symbol)
    try:
        summary = fundamentals.load(stock['symbol'])
    except fundamentals.Unavailable as exc:
        raise HTTPException(404, str(exc)) from None
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, 'SEC 재무 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.') from None
    try:
        quote = quotes([stock['symbol']])[stock['symbol']]
        info = toss.request('/api/v1/stocks?'+urlencode(dict(symbols=stock['symbol'])), token=toss.token())['result'][0]
        value = fundamentals.valuation(summary, quote['price'], float(info['sharesOutstanding'] or 0), quote['currency'],
                                       info['securityType'] == 'STOCK')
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
