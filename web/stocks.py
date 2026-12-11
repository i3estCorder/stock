"""Stock search, detail and watchlist pages."""
import datetime as dt
import json
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

import fundamentals
import screener
import toss_api as toss
from indicators import chart_values
from toss_api import last_session, NEW_YORK
from stock_search import resolve, search

ROOT = Path(__file__).resolve().parents[1]
WATCHLIST = ROOT/'data'/'watchlist.json'
WATCHLIST_LIMIT = 50
WATCHLIST_LOCK = threading.Lock()
VISIBLE_BARS = 252
WARMUP_BARS = 100
QUOTE_SECONDS = 15
NO_STORE = {'Cache-Control': 'no-store'}

CACHE_LOCK = threading.Lock()
QUOTES = {}
CHARTS = {}
router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent/'templates')


def same_origin(request):
    origin = request.headers.get('origin')
    if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
        raise HTTPException(403, '이 화면에서 다시 시도해 주세요.')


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


def daily(symbol):
    """Completed daily candles, kept in memory until the next session closes."""
    end = last_session()
    with CACHE_LOCK:
        if symbol not in CHARTS or CHARTS[symbol][0] != end:
            candles, _ = toss.fetch(symbol, VISIBLE_BARS+WARMUP_BARS, end, toss.token(), allow_partial=True, page_pause=.3)
            while len(CHARTS) >= 100:
                CHARTS.pop(next(iter(CHARTS)))
            CHARTS[symbol] = (end, candles)
        return CHARTS[symbol][1]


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


@router.get('/api/stocks/{symbol}/chart')
def chart_api(symbol: str):
    stock = find(symbol)
    try:
        candles = daily(stock['symbol'])
        count = min(VISIBLE_BARS, len(candles))
        points = chart_values(candles, count)
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, '가격 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.') from None
    return JSONResponse(dict(symbol=stock['symbol'], name=stock['name'], interval='1d', points=points), headers=NO_STORE)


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
