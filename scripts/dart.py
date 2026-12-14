"""Read Korean company financials from OpenDART."""
import calendar
import datetime as dt
import io
import json
import os
from pathlib import Path
import threading
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

import fundamentals
import toss_api

CACHE = Path(__file__).resolve().parents[1] / '.cache' / 'dart'
BASE = 'https://opendart.fss.or.kr/api/'
LOCK = threading.Lock()
NO_KEY = 'DART_API_KEY를 .env에 추가하면 재무 정보가 표시됩니다.'
REPORTS = {1: '11013', 2: '11012', 3: '11014', 4: '11011'}
ACCOUNTS = {
    'revenue': (('ifrs-full_Revenue', 'ifrs-full_RevenueFromContractsWithCustomers'), ('매출액', '수익(매출액)', '영업수익')),
    'operating_income': (('dart_OperatingIncomeLoss',), ('영업이익', '영업이익(손실)')),
    'net_income': (('ifrs-full_ProfitLoss',), ('당기순이익', '당기순이익(손실)', '분기순이익', '반기순이익')),
    'operating_cash': (('ifrs-full_CashFlowsFromUsedInOperatingActivities',), ('영업활동현금흐름',)),
    'capex': (('ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities',
               'ifrs-full_PurchaseOfPropertyPlantAndEquipment'), ('유형자산의 취득', '유형자산 취득')),
    'assets': (('ifrs-full_Assets',), ('자산총계',)),
    'liabilities': (('ifrs-full_Liabilities',), ('부채총계',)),
    'parent_equity': (('ifrs-full_EquityAttributableToOwnersOfParent',), ('지배기업의 소유주에게 귀속되는 자본', '지배주주지분')),
    'equity': (('ifrs-full_Equity',), ('자본총계',)),
    'current_assets': (('ifrs-full_CurrentAssets',), ('유동자산',)),
    'current_liabilities': (('ifrs-full_CurrentLiabilities',), ('유동부채',)),
    'eps': (('ifrs-full_DilutedEarningsLossPerShare',), ('희석주당이익', '희석주당순이익')),
}
FLOWS = ('revenue', 'operating_income', 'net_income')
BALANCES = ('assets', 'liabilities', 'equity', 'parent_equity', 'current_assets', 'current_liabilities')


def download(endpoint, key, **params):
    try:
        with urlopen(BASE + endpoint + '?' + urlencode(dict(crtfc_key=key, **params)), timeout=15) as response:
            return response.read()
    except OSError:
        raise ValueError('DART 서버에서 자료를 가져오지 못했습니다.') from None


def items(endpoint, key, empty=('013',), **params):
    data = json.loads(download(endpoint + '.json', key, **params))
    status = data.get('status')
    if status in empty:
        return []
    if status != '000':
        raise ValueError('DART 자료 조회에 실패했습니다.')
    return data['list']


def corp_codes(key, *, cache_only=False):
    path = CACHE / 'corp_codes.json'
    cached = fundamentals.read_cache(path, None if cache_only else 1)
    if cached is not None or cache_only:
        return cached or {}
    try:
        with ZipFile(io.BytesIO(download('corpCode.xml', key))) as archive:
            entry = next(name for name in archive.namelist() if name.lower().endswith('.xml'))
            root = ElementTree.fromstring(archive.read(entry))
        codes = {}
        for item in root.iter('list'):
            symbol = (item.findtext('stock_code') or '').strip()
            code = (item.findtext('corp_code') or '').strip()
            if symbol and len(code) == 8 and code.isascii() and code.isdigit():
                codes[symbol] = [code, item.findtext('corp_name')]
        fundamentals.write_cache(path, dict(saved=dt.date.today().isoformat(), data=codes))
        return codes
    except (OSError, ValueError, BadZipFile, ElementTree.ParseError, StopIteration):
        stale = fundamentals.read_cache(path, None)
        if stale is not None:
            return stale
        raise ValueError('DART 회사 목록을 가져오지 못했습니다.') from None


def number(raw):
    try:
        return int(raw.strip().replace(',', ''))
    except (AttributeError, ValueError):
        return None


def account(rows, name, field='thstrm_amount'):
    ids, names = ACCOUNTS[name]
    names = {name.replace(' ', '') for name in names}
    for id_ in ids:
        for row in rows:
            if row.get('account_id') == id_ and (value := number(row.get(field))) is not None:
                return value
    for row in rows:
        if row.get('account_nm', '').replace(' ', '') in names and (value := number(row.get(field))) is not None:
            return value
    return None


def financials(key, code, year, quarter):
    params = dict(corp_code=code, bsns_year=year, reprt_code=REPORTS[quarter])
    for scope in ('CFS', 'OFS'):
        rows = items('fnlttSinglAcntAll', key, fs_div=scope, **params)
        if rows:
            if any(row.get('currency') not in (None, '', 'KRW') for row in rows):
                return [], None
            return rows, scope
    return [], None


def closing_month(key, code):
    company = json.loads(download('company.json', key, corp_code=code))
    month = number(company.get('acc_mt'))
    if company.get('status') != '000' or month is None or not 1 <= month <= 12:
        raise ValueError('DART 결산월을 확인하지 못했습니다.')
    return month


def end(year, quarter, closing):
    period = year * 12 + closing - 1 - (4-quarter) * 3
    year, zero_month = divmod(period, 12)
    month = zero_month + 1
    return dt.date(year, month, calendar.monthrange(year, month)[1])


def annual(date, rows):
    cash, capex = account(rows, 'operating_cash'), account(rows, 'capex')
    return dict(end=date.isoformat(), **{name: account(rows, name) for name in FLOWS + BALANCES},
                free_cash=cash - abs(capex) if cash is not None and capex is not None else None)


def quarterly(date, quarter, rows, previous, scope):
    received = next((r.get('rcept_dt') or str(r.get('rcept_no', ''))[:8] for r in rows
                     if r.get('rcept_dt') or r.get('rcept_no')), '')
    try:
        filed = dt.date.fromisoformat(received).isoformat()
    except (TypeError, ValueError):
        filed = None
    result = dict(end=date.isoformat(), filed=filed, basis=scope, derived=quarter == 4,
                  equity=account(rows, 'equity'), parent_equity=account(rows, 'parent_equity'))
    for name in FLOWS + ('eps',):
        value = account(rows, name)
        if quarter == 4:
            ytd = account(previous, name, 'thstrm_add_amount')
            value = value - ytd if value is not None and ytd is not None and name != 'eps' else None
        result[name] = value
        comparable = account(rows, name, 'frmtrm_q_amount') if quarter < 4 else None
        if comparable and comparable > 0 and value is not None:
            result[name + '_growth'] = value / comparable - 1
    return result


def aggregate(key, code, company, today):
    closing = closing_month(key, code)
    last_annual = today.year if end(today.year, 4, closing) < today else today.year - 1
    annual_reports = {}
    years = []
    for year in range(last_annual, last_annual - 6, -1):
        date = end(year, 4, closing)
        rows, scope = financials(key, code, date.year, 4)
        annual_reports[year] = rows, scope
        if rows:
            years.append(annual(date, rows))
            if len(years) == 5:
                break
    years.reverse()
    quarters = []
    report_periods = {}
    for year in range(last_annual - 2, today.year + 2):
        period = {}
        for quarter in (1, 2, 3):
            date = end(year, quarter, closing)
            if date >= today:
                continue
            # DART keys interim filings by the fiscal year's closing year.
            rows, scope = financials(key, code, year, quarter)
            if rows:
                period[quarter] = rows, scope
                quarters.append(quarterly(date, quarter, rows, [], scope))
                report_periods[date.isoformat()] = (year, quarter)
        date = end(year, 4, closing)
        rows, scope = annual_reports.get(year, ([], None))
        prior, prior_scope = period.get(3, ([], None))
        if rows and prior and scope == prior_scope:
            quarters.append(quarterly(date, 4, rows, prior, scope))
            report_periods[date.isoformat()] = (year, 4)
    if not years and not quarters:
        raise fundamentals.Unavailable('DART에서 재무제표를 찾지 못했습니다.')
    latest = max((years[-1:] + quarters[-1:]), key=lambda row: row['end'])
    equities = [row for row in years + quarters if row['equity'] is not None]
    equity = max(equities, key=lambda row: row['end']) if equities else None
    latest_end = dt.date.fromisoformat(latest['end'])
    equity_date = dict(value=equity['equity'], end=equity['end']) if equity else None
    recent = quarters[-4:]
    ttm = None
    if len(recent) == 4 and len({row['basis'] for row in recent}) == 1 and all(row['net_income'] is not None for row in recent):
        ends = [dt.date.fromisoformat(row['end']) for row in recent]
        if all(70 <= (b-a).days <= 110 for a, b in zip(ends, ends[1:])):
            ttm = dict(value=sum(row['net_income'] for row in recent), end=recent[-1]['end'])
    fiscal_year, quarter = report_periods.get(latest['end'], (latest_end.year, 4))
    share_rows = items('stockTotqySttus', key, corp_code=code, bsns_year=fiscal_year, reprt_code=REPORTS[quarter])
    shares = next((count for row in share_rows if row.get('se', '').strip() in ('보통주', '보통주식')
                   and (count := number(row.get('distb_stock_co'))) and count > 0), None)
    return dict(company=company, currency='KRW', taxonomy='DART', years=years, quarters=quarters[-8:],
                net_income_ttm=ttm, latest_equity=equity_date, shares=shares,
                scores=fundamentals.score(years) if years else [], source_url='https://dart.fss.or.kr/')


def load(symbol, *, cache_only=False):
    key = os.environ.get('DART_API_KEY') or toss_api.read_env(toss_api.ENV_PATH).get('DART_API_KEY')
    if not key:
        raise fundamentals.Unavailable(NO_KEY)
    with LOCK:
        match = corp_codes(key, cache_only=cache_only).get(symbol)
        if not match:
            raise fundamentals.Unavailable('DART에서 이 종목의 회사 번호를 찾지 못했습니다.')
        code, company = match
        path = CACHE / f'{code}.json'
        cached = fundamentals.read_cache(path, None if cache_only else 7)
        if cached is not None or cache_only:
            return cached
        today = dt.datetime.now(toss_api.KST).date()
        try:
            result = aggregate(key, code, company, today)
            fundamentals.write_cache(path, dict(saved=today.isoformat(), data=result))
            return result
        except (OSError, ValueError, KeyError, TypeError):
            cached = fundamentals.read_cache(path, None)
            if cached is not None:
                return cached
            raise


def valuation(summary, price):
    shares = summary.get('shares')
    cap = price * shares if price and shares else None
    income = (summary.get('net_income_ttm') or {}).get('value')
    equity = (summary.get('latest_equity') or {}).get('value')
    return dict(market_cap=cap, per=cap / income if cap and income and income > 0 else None,
                pbr=cap / equity if cap and equity and equity > 0 else None, multiples=True, note=None)
