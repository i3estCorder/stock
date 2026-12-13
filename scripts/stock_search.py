"""Search active US and Korean stocks by symbol or company name."""
import datetime as dt
import json
from pathlib import Path
import threading
import re
import time
import toss_api as toss

CACHE = Path(__file__).resolve().parents[1]/'.cache'/'stock_search.json'
LOCK = threading.Lock()
KOREAN_MARKETS = {'KOSPI', 'KOSDAQ'}
MARKETS = ('NASDAQ', 'NYSE', 'AMEX', 'KOSPI', 'KOSDAQ')
MARKET_LABELS = {'KOSPI': '코스피', 'KOSDAQ': '코스닥'}


def is_korean(stock):
    return stock.get('market') in KOREAN_MARKETS


def catalog():
    today=dt.datetime.now(toss.KST).date().isoformat()
    with LOCK:
        try:
            data=json.loads(CACHE.read_text())
            if data['date']==today and tuple(data.get('markets', [])) == MARKETS:return data['stocks']
        except (OSError,ValueError,KeyError,TypeError):pass
        access=toss.token();stocks={}
        for market in MARKETS:
            page=toss.request('/api/v1/stocks/all?'+toss.urllib.parse.urlencode(dict(market=market,status='ACTIVE')),token=access)['result']
            for item in page:
                types = ('STOCK',) if market in KOREAN_MARKETS else ('STOCK', 'DEPOSITARY_RECEIPT')
                symbol = item['symbol'].upper()
                if item.get('securityType') in types and re.fullmatch(r'[A-Z0-9.\-]{1,30}', symbol):
                    stock = dict(symbol=symbol, name=item['name'], market=market)
                    if market in KOREAN_MARKETS:
                        stock.update(market_label=MARKET_LABELS[market], common=item.get('isCommonShare'))
                    stocks[symbol] = stock
            time.sleep(1.05)
        CACHE.parent.mkdir(parents=True,exist_ok=True)
        temp=CACHE.with_suffix('.tmp');temp.write_text(json.dumps(dict(date=today,markets=MARKETS,stocks=list(stocks.values())),ensure_ascii=False));temp.replace(CACHE)
        return list(stocks.values())


def cached_catalog():
    try:
        return json.loads(CACHE.read_text())['stocks']
    except (OSError, ValueError, KeyError, TypeError):
        return []


def normalized(text):
    return ''.join(text.casefold().split())


def search(query, limit=12, *, us_only=False):
    return ranked(query, catalog(), limit, us_only=us_only) if normalized(query) else []


def ranked(query, stocks, limit=12, *, us_only=False, exact=False):
    query = normalized(query)
    if not query:
        return []
    matched = []
    for stock in stocks:
        if us_only and is_korean(stock):
            continue
        symbol, name = normalized(stock['symbol']), normalized(stock['name'])
        if query == symbol or query == name:
            group = 0
        elif exact:
            continue
        elif name.startswith(query):
            group = 1
        elif query in symbol or query in name:
            group = 2
        else:
            continue
        matched.append((group, stock))
    domestic_caps, us_caps = {}, {}
    if any(is_korean(stock) for _, stock in matched):
        import naver
        domestic_caps = (naver.fundamentals.read_cache(naver.CACHE / 'market_caps.json', None) or {}) if exact else naver.market_caps()
    if any(not is_korean(stock) for _, stock in matched):
        from screener import read
        us_caps = {row['symbol']: row.get('market_cap') for row in (read() or {}).get('stocks', [])}

    def rank(item):
        group, stock = item
        symbol = stock['symbol']
        caps = domestic_caps if is_korean(stock) else us_caps
        cap = caps.get(symbol)
        cap = cap if type(cap) in (int, float) and 0 < cap < float('inf') else 0
        return group, stock.get('common') is False, -cap, symbol

    return [stock for _, stock in sorted(matched, key=rank)[:limit]]


def resolve(symbol):
    return next((s for s in catalog() if s['symbol'].upper()==symbol.upper()),None)
