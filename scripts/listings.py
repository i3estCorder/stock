"""Recent US IPOs and aggregate share counts missing from SEC companyfacts."""
import datetime as dt
from http.client import HTTPException
import re
import time
import urllib.error

import fundamentals as sec

ROOT = 'https://stockanalysis.com'
MAX_CANDIDATES = 400
MAX_DETAILS = 24


def page(path):
    time.sleep(.3)
    return sec.download(ROOT+path, 'StockAnalysis/1.0').decode()


def ipo_dates(html):
    tables = sec.Tables()
    tables.feed(html)
    dates = {}
    for rows in tables.tables:
        if not rows or rows[0][:2] != ['IPO Date', 'Symbol']:
            continue
        for row in rows[1:]:
            if len(row) < 2:
                continue
            try:
                date = dt.datetime.strptime(row[0], '%b %d, %Y').date()
            except ValueError:
                continue
            dates[sec.key(row[1])] = date.isoformat()
    return dates


def recent(today):
    path = sec.CACHE/'ipo_dates.json'
    dates = sec.read_cache(path, 1)
    if dates is None:
        dates = {}
        try:
            for year in (today.year, today.year-1):
                dates.update(ipo_dates(page(f'/ipos/{year}/')))
            if dates:
                sec.write_cache(path, dict(saved=today.isoformat(), data=dates))
        except (OSError, HTTPException, ValueError):
            dates = sec.read_cache(path, None)
            if dates is None:
                raise
    return {symbol: date for symbol, date in dates.items() if 0 <= (today-sec.day(date)).days <= 365}


def parse_details(html, symbol):
    ticker = re.search(r'ticker:"([^"]+)"', html)
    if not ticker or sec.key(ticker[1]) != sec.key(symbol):
        raise ValueError('종목 코드가 일치하지 않습니다.')
    cik = re.search(r'cik:"(\d+)"', html)
    updated = re.search(r'lastUpdated:(\d{13})', html)
    count = re.search(r'id:"sharesout",[^{}]*?hover:"([\d,]+)"', html)
    result = dict(cik=int(cik[1]) if cik else None, shares=None)
    if count and updated:
        date = dt.datetime.fromtimestamp(int(updated[1])/1000, dt.timezone.utc).date()
        result['shares'] = dict(value=int(count[1].replace(',', '')), end=date.isoformat())
    return result


def details(symbol, today):
    path = sec.CACHE/'listing-details'/(sec.key(symbol)+'.json')
    data = sec.read_cache(path, 1)
    if data is None:
        try:
            data = parse_details(page('/stocks/'+sec.key(symbol).lower()+'/statistics/'), symbol)
        except ValueError:
            return dict(cik=None, shares=None)
        except (OSError, HTTPException) as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 404:
                return dict(cik=None, shares=None)
            stale = sec.read_cache(path, None)
            if stale is None:
                raise
            return stale
        sec.write_cache(path, dict(saved=today.isoformat(), data=data))
    return data
