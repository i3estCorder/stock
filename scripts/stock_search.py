"""Search active US stocks and ADRs by symbol or Toss's Korean company name."""
import datetime as dt
import json
from pathlib import Path
import threading
import time
import toss_api as toss

CACHE = Path(__file__).resolve().parents[1]/'.cache'/'stock_search.json'
LOCK = threading.Lock()


def catalog():
    today=dt.datetime.now(toss.KST).date().isoformat()
    with LOCK:
        try:
            data=json.loads(CACHE.read_text())
            if data['date']==today and len(data['stocks'])>1000:return data['stocks']
        except (OSError,ValueError,KeyError,TypeError):pass
        access=toss.token();stocks={}
        for market in ('NASDAQ','NYSE','AMEX'):
            page=toss.request('/api/v1/stocks/all?'+toss.urllib.parse.urlencode(dict(market=market,status='ACTIVE')),token=access)['result']
            for item in page:
                if item.get('securityType') in ('STOCK','DEPOSITARY_RECEIPT'):
                    stocks[item['symbol']]=dict(symbol=item['symbol'],name=item['name'],market=market)
            time.sleep(1.05)
        CACHE.parent.mkdir(parents=True,exist_ok=True)
        temp=CACHE.with_suffix('.tmp');temp.write_text(json.dumps(dict(date=today,stocks=list(stocks.values())),ensure_ascii=False));temp.replace(CACHE)
        return list(stocks.values())


def search(query,limit=12):
    query=''.join(query.casefold().split())
    if not query:return []
    result=[s for s in catalog() if query in s['symbol'].casefold() or query in ''.join(s['name'].casefold().split())]
    return sorted(result,key=lambda s:(s['symbol'].casefold()!=query,not s['symbol'].casefold().startswith(query),s['symbol']))[:limit]


def resolve(symbol):
    return next((s for s in catalog() if s['symbol'].upper()==symbol.upper()),None)
