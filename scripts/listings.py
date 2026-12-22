"""Recent US IPOs and whole-company share counts missing from SEC companyfacts."""
import datetime as dt
from http.client import HTTPException
import re
import time
import urllib.error

import fundamentals as sec

ROOT = 'https://stockanalysis.com'
MAX_CANDIDATES = 400
MAX_DETAILS = 24
# One source counts a single share class here; this one covers the whole company.
# BRK.B: Toss lists class B only. IBKR: Stock Analysis lists class A only, about a quarter of the business.
WHOLE_COMPANY = {'BRK-B': 'statistics', 'IBKR': 'listed'}
# Ordinary shares per receipt, so the receipt count can be checked against the SEC count.
RECEIPTS = {'ARM': 1, 'ASML': 1, 'PDD': 4}
CAP_NOTE = ('SEC 주식 수로 확인할 수 없어, 토스와 Stock Analysis의 발행 주식 수로 시가총액만 계산했습니다. '
            '실적 기간의 주식 수와 다를 수 있어 배수는 계산하지 않습니다.')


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


def company_shares(symbol, listed, diluted, ordinary, today):
    """Whole-company share count confirmed by two sources, for stocks the SEC count cannot settle."""
    name = sec.key(symbol)
    if not listed or listed <= 0:
        return None
    if not ordinary:
        ratio = RECEIPTS.get(name)
        if not ratio or not diluted or not .9 <= diluted/ratio/listed <= 1.1:
            return None
    count = sec.recent_shares(details(symbol, today)['shares'], today)
    if not count:
        return None
    if name in WHOLE_COMPANY:
        # The whole company cannot be smaller than one of its classes.
        whole, part = (count, listed) if WHOLE_COMPANY[name] == 'statistics' else (listed, count)
        return whole if whole >= part else None
    return listed if .95 <= listed/count <= 1.05 else None


def complete(value, symbol, summary, price, listed, currency, ordinary, today=None):
    """Fill only the market cap of a valuation that has none."""
    if value['market_cap'] is not None or currency != 'USD' or not price or price <= 0:
        return value
    shares = company_shares(symbol, listed, summary.get('diluted_shares'), ordinary, today or dt.date.today())
    return dict(value, market_cap=price*shares, per=None, pbr=None, multiples=False, note=CAP_NOTE) if shares else value
