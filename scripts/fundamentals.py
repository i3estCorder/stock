"""Annual results, valuation and explainable scores from SEC EDGAR XBRL company facts (US-GAAP and IFRS)."""
import datetime as dt
import gzip
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
import toss_api as toss

CACHE = Path(__file__).resolve().parents[1]/'.cache'/'sec'
LOCK = threading.Lock()
FACTS_URL = 'https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json'
SP500_URL = 'https://en.wikipedia.org/wiki/List_of_S%26P_500_companies'
NASDAQ100_URL = 'https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies'
SUBMISSIONS_URL = 'https://data.sec.gov/submissions/CIK{:010d}.json'
WIKIDATA_URL = 'https://query.wikidata.org/sparql?format=json&query='
TICKERS_URL = 'https://www.sec.gov/files/company_tickers.json'
YEARS = 5
# Bump when parsing changes so cached results are rebuilt.
VERSION = 9  # Include the first filing date of each quarter.
# Nasdaq 100 members whose CIK Wikidata does not link to the ISIN. Checked against SEC tickers before use.
KNOWN_CIKS = {'ALAB': 1736297, 'ARM': 1973239, 'ASML': 937966, 'CCEP': 1650107, 'CRWV': 1769628, 'FER': 1468522, 'TRI': 1075124}

# New holding company registered in 2026; annual history stays with the predecessor registrant.
PREDECESSOR_CIKS = {'XOM': 34088}

# Companies use some of these tags for one part of their revenue, so the largest value of a year is the total.
REVENUE = ['Revenues', 'RevenuesNetOfInterestExpense', 'SalesRevenueNet', 'RevenueFromContractWithCustomerExcludingAssessedTax']
REVENUE_WITH_TAX = 'RevenueFromContractWithCustomerIncludingAssessedTax'
CONTRACT_ONLY = ('RevenueFromContractWithCustomerExcludingAssessedTax', REVENUE_WITH_TAX)
# Income that contract revenue leaves out: interest, rent and insurance premiums.
OUTSIDE_CONTRACTS = ['InterestAndDividendIncomeOperating', 'OperatingLeaseLeaseIncome', 'PremiumsEarnedNet']

# First concept with a value for a period wins.
FLOWS = {
    'operating_income': ['OperatingIncomeLoss'],
    'net_income': ['NetIncomeLoss', 'ProfitLoss', 'NetIncomeLossAvailableToCommonStockholdersBasic'],
    'operating_cash': ['NetCashProvidedByUsedInOperatingActivities',
                       'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations'],
    'capex': ['PaymentsToAcquirePropertyPlantAndEquipment', 'PaymentsToAcquireProductiveAssets'],
}
BALANCES = {
    'equity': ['StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'],
    'assets': ['Assets'],
    'liabilities': ['Liabilities'],
    'current_assets': ['AssetsCurrent'],
    'current_liabilities': ['LiabilitiesCurrent'],
}
ANNUAL_FORMS = ('10-K', '10-K/A', '10-KT', '20-F', '20-F/A', '40-F', '40-F/A')
REPORT_FORMS = ANNUAL_FORMS+('10-Q', '10-Q/A', '6-K')
DIVIDEND_PS = ('CommonStockDividendsPerShareDeclared', 'CommonStockDividendsPerShareCashPaid')
DIVIDEND_CASH = ('PaymentsOfDividendsCommonStock', 'PaymentsOfOrdinaryDividends', 'PaymentsOfDividends')
PREFERRED_DIVIDENDS = ('DividendsPreferredStock', 'DividendsPreferredStockCash',
                       'PreferredStockDividendsIncomeStatementImpact', 'PaymentsOfDividendsPreferredStockAndPreferenceStock')
EPS_TAGS = ('EarningsPerShareDiluted', 'EarningsPerShareBasicAndDiluted')
SHARES_TAG = 'WeightedAverageNumberOfDilutedSharesOutstanding'

IFRS_FLOWS = {
    'net_income': ('ProfitLossAttributableToOwnersOfParent', 'ProfitLoss'),
    'operating_income': ('ProfitLossFromOperatingActivities', 'OperatingProfitLossOperating'),
    'operating_cash': ('CashFlowsFromUsedInOperatingActivities',),
    'capex': ('PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities', 'PurchaseOfPropertyPlantAndEquipment'),
}
IFRS_BALANCES = dict(equity=('EquityAttributableToOwnersOfParent', 'Equity'), assets=('Assets',),
                     liabilities=('Liabilities',), current_assets=('CurrentAssets',), current_liabilities=('CurrentLiabilities',))
IFRS_PER_SHARE = (('DividendsPaidOrdinarySharesPerShare',),
                  ('DividendsPaidOrdinaryShares', 'DividendsRecognisedAsDistributionsToOwnersOfParent',
                   'DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities'),
                  ('DilutedEarningsLossPerShare', 'BasicAndDilutedEarningsLossPerShare'), 'AdjustedWeightedAverageShares')
US_PER_SHARE = (DIVIDEND_PS, DIVIDEND_CASH, EPS_TAGS, SHARES_TAG)


class Unavailable(ValueError):
    """Financials cannot be shown for this stock; the message is safe for the page."""

    def __init__(self, message, cover=None):
        super().__init__(message)
        self.cover = cover


def day(value):
    return dt.date.fromisoformat(value)


# ---------- download ----------

def sec_contact():
    return os.environ.get('SEC_CONTACT', '').strip() or toss.read_env(toss.ENV_PATH).get('SEC_CONTACT', '').strip()


def download(url, agent):
    req = urllib.request.Request(url, headers={'User-Agent': agent, 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(req, timeout=30) as response:
        raw = response.read()
    return gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw


def write_cache(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False))
    temp.replace(path)


def read_cache(path, days):
    """Return cached data no older than `days`, otherwise None."""
    try:
        value = json.loads(path.read_text())
        if days is None or (dt.date.today()-day(value['saved'])).days < days:
            return value['data']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


class Tables(HTMLParser):
    def __init__(self):
        super().__init__(); self.tables=[]; self.depth=0; self.rows=[]; self.row=None; self.cell=None
    def handle_starttag(self, tag, attrs):
        if tag=='table':
            self.depth+=1
            if self.depth==1:self.rows=[]
        if self.depth!=1:return
        if tag=='tr':self.row=[]
        if tag in ('th','td'):self.cell=[]
    def handle_data(self,data):
        if self.depth==1 and self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if self.depth==1:
            if tag in ('th','td') and self.cell is not None:
                if self.row is not None:self.row.append(' '.join(''.join(self.cell).split()))
                self.cell=None
            if tag=='tr' and self.row is not None:
                self.rows.append(self.row);self.row=None
            if tag=='table':self.tables.append(self.rows)
        if tag=='table':self.depth-=1


def parse_index_ciks(html):
    parser = Tables()
    parser.feed(html)
    for rows in parser.tables:
        header = [cell.lower() for cell in rows[0]] if rows else []
        if 'symbol' not in header or 'cik' not in header:
            continue
        symbol, cik = header.index('symbol'), header.index('cik')
        return {key(re.sub(r'\[.*?\]', '', row[symbol]).strip()): int(row[cik])
                for row in rows[1:] if len(row) > max(symbol, cik) and row[cik].isdigit()}
    raise ValueError('CIK column not found; source page format may have changed')


def key(symbol):
    return symbol.upper().replace('.', '-')


def ticker_list(name, fetch, minimum=400):
    """Ticker -> CIK mapping, cached for a week."""
    path = CACHE/name
    found = read_cache(path, 7)
    if found is None:
        found = fetch()
        if len(found) < minimum:
            raise ValueError('Unexpected ticker list size')
        write_cache(path, dict(saved=dt.date.today().isoformat(), data=found))
    return found


def sp500():
    return ticker_list('tickers_sp500.json', lambda: parse_index_ciks(download(SP500_URL, 'StockAnalysis/1.0').decode()))


def company_ids():
    """Saved ticker -> CIK mapping regardless of age, without downloading."""
    return read_cache(CACHE/'tickers_sp500.json', None) or {}


def parse_isins(html):
    parser = Tables()
    parser.feed(html)
    for rows in parser.tables:
        header = [cell.lower() for cell in rows[0]] if rows else []
        if 'ticker' not in header or 'isin' not in header:
            continue
        symbol, isin = header.index('ticker'), header.index('isin')
        return {key(re.sub(r'\[.*?\]', '', row[symbol]).strip()): row[isin]
                for row in rows[1:] if len(row) > max(symbol, isin) and row[symbol]}
    raise ValueError('ISIN column not found; source page format may have changed')


def nasdaq100():
    """Ticker -> ISIN for the Nasdaq 100."""
    return ticker_list('tickers_nasdaq100.json', lambda: parse_isins(download(NASDAQ100_URL, 'StockAnalysis/1.0').decode()), 90)


SECTORS = {
    'Information Technology': '정보기술', 'Communication Services': '커뮤니케이션 서비스',
    'Consumer Discretionary': '임의소비재', 'Consumer Staples': '필수소비재', 'Health Care': '헬스케어',
    'Financials': '금융', 'Industrials': '산업재', 'Energy': '에너지', 'Materials': '소재',
    'Utilities': '유틸리티', 'Real Estate': '부동산',
}
ICB_SECTORS = {
    'Technology': 'Information Technology', 'Telecommunications': 'Communication Services',
    'Consumer Discretionary': 'Consumer Discretionary', 'Consumer Staples': 'Consumer Staples',
    'Health Care': 'Health Care', 'Financials': 'Financials', 'Industrials': 'Industrials',
    'Energy': 'Energy', 'Basic Materials': 'Materials', 'Utilities': 'Utilities', 'Real Estate': 'Real Estate',
}


def parse_classifications(html, nasdaq=False):
    parser = Tables()
    parser.feed(html)
    clean = lambda cell: re.sub(r'\[.*?\]', '', cell).strip()
    required = ('ticker', 'icb industry', 'icb subsector') if nasdaq else ('symbol', 'gics sector', 'gics sub-industry')
    for rows in parser.tables:
        header = [clean(cell).lower() for cell in rows[0]] if rows else []
        if not all(name in header for name in required):
            continue
        symbol, sector, industry = [header.index(name) for name in required]
        result = {}
        for row in rows[1:]:
            if len(row) <= max(symbol, sector, industry) or not clean(row[symbol]):
                continue
            name = clean(row[sector])
            if nasdaq:
                name = ICB_SECTORS.get(name)
            result[key(clean(row[symbol]))] = dict(sector=SECTORS.get(name), industry=clean(row[industry]) or None)
        if result:
            return result
    raise ValueError('Sector columns not found')


def classifications():
    """Ticker keys to Korean sectors and English industries; unavailable sources are optional."""
    path = CACHE/'classifications.json'
    cached = read_cache(path, 7)
    if cached is not None:
        return cached
    try:
        sp = parse_classifications(download(SP500_URL, 'StockAnalysis/1.0').decode())
        nasdaq = parse_classifications(download(NASDAQ100_URL, 'StockAnalysis/1.0').decode(), True)
        result = dict(nasdaq, **sp)
        write_cache(path, dict(saved=dt.date.today().isoformat(), data=result))
        return result
    except (OSError, ValueError, KeyError, TypeError):
        # Without sectors every saved sector condition would match the whole market.
        return read_cache(path, None) or {}


def wikidata_ciks(isin):
    if not re.fullmatch(r'[A-Z0-9]{12}', isin):
        return []
    query = f'SELECT ?cik WHERE {{ ?company wdt:P946 "{isin}"; wdt:P5531 ?cik. }}'
    result = json.loads(download(WIKIDATA_URL+urllib.parse.quote(query), 'StockAnalysis/1.0'))
    return [int(item['cik']['value']) for item in result['results']['bindings']]


def nasdaq_cik(symbol):
    """CIK of a Nasdaq 100 member, accepted only when SEC lists the same ticker for it."""
    isin = nasdaq100().get(key(symbol))
    if isin is None:
        return None
    path = CACHE/'nasdaq_ciks.json'
    found = read_cache(path, 90) or {}
    if key(symbol) not in found:
        options = [KNOWN_CIKS[key(symbol)]] if key(symbol) in KNOWN_CIKS else wikidata_ciks(isin)
        for cik in options:
            tickers = json.loads(download(SUBMISSIONS_URL.format(cik), 'StockAnalysis/1.0'))['tickers']
            if key(symbol) in map(key, tickers):
                write_cache(path, dict(saved=dt.date.today().isoformat(), data={**found, key(symbol): cik}))
                return cik
    return found.get(key(symbol))


def find_cik(symbol):
    """SEC's full list needs a declared contact; without one the S&P 500 and Nasdaq 100 are supported."""
    cik = sp500().get(key(symbol))
    if cik is not None:
        return cik
    contact = sec_contact()
    if not contact:
        return nasdaq_cik(symbol)
    def fetch():
        listed = json.loads(download(TICKERS_URL, 'StockAnalysis/1.0 '+contact))
        return {key(item['ticker']): int(item['cik_str']) for item in listed.values()}
    return ticker_list('tickers_all.json', fetch).get(key(symbol))


def merge_predecessor(successor, predecessor):
    for taxonomy, concepts in predecessor['facts'].items():
        target = successor['facts'].setdefault(taxonomy, {})
        for concept, fact in concepts.items():
            units = target.setdefault(concept, {'units': {}})['units']
            for unit, older in fact['units'].items():
                items = units.setdefault(unit, [])
                # records() replaces on equal filing dates. Keep successor values for ties.
                existing = {(i.get('start'), i['end'], i['filed']) for i in items}
                items.extend(i for i in older if (i.get('start'), i['end'], i['filed']) not in existing)
    return successor


def download_facts(symbol, listing_cik=None):
    """(company facts, CIK), with the filings of a predecessor registrant merged in."""
    cik = listing_cik or find_cik(symbol)
    if cik is None:
        if sec_contact():
            raise Unavailable('SEC 목록에서 이 종목을 찾지 못했습니다. 가격 차트만 볼 수 있습니다.')
        raise Unavailable('현재 재무 정보는 S&P 500과 나스닥 100 종목만 지원합니다. 다른 미국 종목까지 보려면 .env에 SEC_CONTACT를 설정하세요.')
    agent = 'StockAnalysis/1.0' if listing_cik else ' '.join(['StockAnalysis/1.0', sec_contact()]).strip()
    data = json.loads(download(FACTS_URL.format(cik), agent))
    predecessor = PREDECESSOR_CIKS.get(key(symbol))
    if predecessor and predecessor != cik:
        merge_predecessor(data, json.loads(download(FACTS_URL.format(predecessor), agent)))
    return data, cik


def load(symbol, days=1, *, cache_only=False, listing_cik=None):
    """In cache-only mode return the last stored summary regardless of age, without downloading."""
    with LOCK:
        path = CACHE/f'facts-v{VERSION}'/(key(symbol)+'.json')
        cached = read_cache(path, None if cache_only else days)
        if cached is not None or cache_only:
            return cached
        try:
            data, cik = download_facts(symbol, listing_cik)
            if listing_cik and int(data['cik']) != listing_cik:
                raise ValueError('공시 법인 번호가 일치하지 않습니다.')
            try:
                result = summarize(data)
            except Unavailable as exc:
                exc.cover = cover_shares(data.get('facts', {}))
                raise
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise Unavailable('SEC에 등록된 재무 데이터가 없습니다.') from None
            raise
        result['source_url'] = f'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010d}&type=10-K'
        write_cache(path, dict(saved=dt.date.today().isoformat(), data=result))
        return result


# ---------- parsing ----------

def records(gaap, concept, unit='USD'):
    """Latest filed value for each (start, end); restatements replace earlier filings."""
    latest = {}
    for item in gaap.get(concept, {}).get('units', {}).get(unit, []):
        if item.get('form') not in REPORT_FORMS:
            continue
        period = (item.get('start'), item['end'])
        if period not in latest or item['filed'] >= latest[period]['filed']:
            latest[period] = item
    return list(latest.values())


def length(item):
    return (day(item['end'])-day(item['start'])).days+1


def annual(items):
    return {item['end']: item for item in items if item.get('start') and 350 <= length(item) <= 380}


def near(first, second, tolerance=7):
    return abs((first-second).days) <= tolerance


def trailing(items):
    """Last fiscal year + current year to date - same part of the previous year."""
    years = annual(items)
    if not years:
        return None
    last = years[max(years)]
    end = day(last['end'])
    current = [i for i in items if i.get('start') and near(day(i['start']), end+dt.timedelta(days=1))
               and day(i['end']) > end and length(i) < 350]
    if not current:
        return dict(value=last['val'], end=last['end'])
    current = max(current, key=lambda i: i['end'])
    previous = next((i for i in items if i.get('start') and near(day(i['start']), day(last['start']))
                     and abs(length(i)-length(current)) <= 10), None)
    if previous is None:
        return None
    return dict(value=last['val']+current['val']-previous['val'], end=current['end'])


def revenue_by_year(gaap, currency='USD'):
    """Total revenue per fiscal year end, with a flag when the year before was reported on another basis."""
    sources = {concept: records(gaap, concept, currency) for concept in REVENUE+[REVENUE_WITH_TAX]}
    others = [annual(records(gaap, concept, currency)) for concept in OUTSIDE_CONTRACTS]
    yearly = {concept: annual(items) for concept, items in sources.items()}
    result, restated = {}, {}
    for end in sorted({end for values in yearly.values() for end in values}):
        options = [concept for concept in REVENUE if end in yearly[concept]] or [REVENUE_WITH_TAX]
        concept = max(options, key=lambda name: yearly[name][end]['val'])
        item = yearly[concept][end]
        # Contract revenue of a bank, landlord or insurer is only part of the total.
        partial = concept in CONTRACT_ONLY and any(end in values and values[end]['val'] > .2*item['val'] for values in others)
        filings = sorted((i for i in gaap[concept]['units'][currency] if i.get('start') == item['start'] and i['end'] == end
                          and i.get('form') in REPORT_FORMS), key=lambda i: i['filed'])
        first = filings[0]['val']
        parts = [i for i in sources[concept] if i.get('start') == item['start'] and i['end'] < end]
        # A year cannot be smaller than its own first months: skip such tagging errors and use the filing before.
        # Parts filed before a restated year still describe the former scope, so they prove nothing.
        value = next((i['val'] for i in reversed(filings) if not any(
            part['val'] > 1.02*i['val'] and (part['filed'] >= i['filed'] or i['val'] == first) for part in parts)), None)
        restated[end] = value is not None and first > 0 and abs(value/first-1) > .1
        result[end] = dict(value=None if partial else value, comparable=True)
    ends = sorted(result)
    for before, end in zip(ends, ends[1:]):
        # A spin-off rewrites recent years only, leaving older ones on the former scope.
        result[end]['comparable'] = not (restated[end] and not restated[before])
    return result


def reporting_currency(gaap, income_tags):
    candidates = [(end, unit != 'USD', unit) for concept in income_tags
                  for unit in gaap.get(concept, {}).get('units', {}) if re.fullmatch('[A-Z]{3}', unit)
                  if (end := max(annual(records(gaap, concept, unit)), default=None))]
    return max(candidates)[2] if candidates else None


def ifrs_revenue(gaap, currency):
    result = {}
    for concept in ('Revenue', 'RevenueFromContractsWithCustomers'):
        for end, item in annual(records(gaap, concept, currency)).items():
            if end not in result or item['val'] > result[end]['value']:
                result[end] = dict(value=item['val'])
    return result


def finite(value):
    return value if isinstance(value, (int, float)) and math.isfinite(value) else None


def normalized_shares(diluted, listed):
    """Share-unit correction shared by valuation and per-share verification."""
    if not diluted or diluted <= 0 or not listed or listed <= 0:
        return diluted
    return next((diluted*unit for unit in (1, 1_000, 1_000_000)
                 if .8 <= listed/(diluted*unit) <= 1.25), diluted)


def accepted_shares(diluted, listed):
    count = normalized_shares(diluted, listed)
    if listed is not None and (not count or not .25 <= listed/count <= 1.25):
        return None
    return count


def latest_income(sources, end):
    choices = [(annual(items)[end]['val'], value) for items in sources
               if end in annual(items) and (value := trailing(items)) and value['end'] >= end]
    if not choices:
        return None
    base = choices[0][0]
    return max((value for annual_value, value in choices if abs(annual_value-base) <= .05*abs(base)),
               key=lambda value: value['end'])


def agrees(value, reference):
    return (finite(value) is not None and finite(reference) is not None and reference != 0
            and .7 <= value/reference <= 1.4)


def share_jump(values):
    return any(a is not None and b is not None and (a <= 0 or b <= 0 or not .7 <= b/a <= 1.4)
               for a, b in zip(values, values[1:]))


def per_share_growth(years, name, span, latest=None):
    if len(years) <= span:
        return None
    window = years[-span-1:]
    if share_jump([year.get('diluted_shares') for year in window]+([latest] if latest is not None else [])):
        return None
    first, last = window[0].get(name), window[-1].get(name)
    if first is None or last is None or first <= 0 or last <= 0:
        return None
    return finite((last/first)**(1/span)-1)


def per_share(summary, listed_shares=None):
    """Verify reported EPS and dividends against cash and income on the same share basis."""
    data = summary.get('per_share_data', {})
    dividend_ps, dividend_cash, eps_tags, shares_tag = IFRS_PER_SHARE if summary.get('taxonomy') == 'ifrs-full' else US_PER_SHARE
    latest = finite(summary.get('diluted_shares'))
    normalized = accepted_shares(latest, listed_shares)
    scale = normalized/latest if latest and normalized else 1
    shares = data.get(shares_tag, [])
    annual_shares = {end: finite(item['val']*scale) for end, item in annual(shares).items()}
    latest = finite(normalized)
    def period(tag, end=None):
        items = data.get(tag, [])
        if end is None:
            result = trailing(items)
        else:
            item = annual(items).get(end)
            result = dict(value=item['val'], end=end) if item else None
        return result if result and finite(result['value']) is not None else None
    def recent(item, end):
        return item and 0 <= (day(end)-day(item['end'])).days <= 200
    def preferred(end):
        values = [abs(item['val']) for tag in PREFERRED_DIVIDENDS
                  if (item := annual(data.get(tag, [])).get(end)) and finite(item['val']) is not None]
        return max(values, default=0)

    def quarter(tag, item):
        end = day(item['end'])
        quarters = [q for q in data.get(tag, []) if q.get('start') and 60 <= length(q) <= 110
                    and end-dt.timedelta(days=365) < day(q['end']) <= end and finite(q['val']) is not None]
        latest_quarter = max(quarters, key=lambda q: (q['end'], q['filed'])) if quarters else None
        return latest_quarter['val'] if latest_quarter else None
    def dividend(end, count, jump, fiscal_end, source=None, yearly=False):
        if summary.get('diluted_shares') is None:
            return None, None
        target = end if yearly else None
        candidates = [(tag, item) for tag in dividend_ps if (item := period(tag, target))
                      and recent(item, end) and item['value'] > 0]
        if yearly and source in dividend_ps and any(tag == source for tag, _ in candidates):
            candidates = [(tag, item) for tag, item in candidates if tag == source]
        cash_options = list(dividend_cash)
        if source in cash_options:
            cash_options.remove(source); cash_options.insert(0, source)
        cash = max(((tag, item) for tag in cash_options if (item := period(tag, target)) and recent(item, end)),
                   key=lambda pair: pair[1]['end'], default=None)
        cash_ps = ratio(abs(cash[1]['value']), count) if cash else None
        if cash_ps is not None:
            amount = preferred(fiscal_end) if cash[0] in dividend_cash[1:] else 0
            total = period(cash[0], fiscal_end)
            total_value = abs(total['value']) if total else 0
            large = amount > .05*total_value
            adjusted = (abs(cash[1]['value'])-amount)/count
            matching = [(tag, item) for tag, item in candidates
                        if agrees(item['value'], cash_ps) or agrees(item['value'], adjusted)]
            if yearly and source == cash[0]:
                matching = []
            if matching:
                tag, item = min(matching, key=lambda pair: (pair[0] != source if source in dividend_ps else False,
                                                           -day(pair[1]['end']).toordinal(), abs(pair[1]['value']/cash_ps-1)))
                return item['value'], tag
            if large and not candidates and total and not jump:
                annual_ref = ratio(total_value-amount, annual_shares.get(fiscal_end))
                for tag in dividend_ps:
                    item = period(tag, fiscal_end)
                    if item and item['value'] > 0 and agrees(item['value'], annual_ref):
                        return item['value'], tag
            # A plausible full-year amount conflicts with the cash reference.
            if any((q := quarter(tag, item)) and 3*q <= item['value'] <= 20*cash_ps
                   and not agrees(item['value'], cash_ps) for tag, item in candidates):
                return None, None
            if jump or cash_ps <= 0 or large:
                return None, None
            return finite(cash_ps), cash[0]
        if jump:
            return None, None
        candidates = [(tag, item) for tag, item in candidates if not (q := quarter(tag, item)) or item['value'] >= 1.5*q]
        if candidates:
            tag, item = min(candidates, key=lambda pair: (pair[0] != source if source in dividend_ps else False,
                                                         -day(pair[1]['end']).toordinal()))
            return item['value'], tag
        return None, None
    def eps(end, count, income, yearly=False):
        reference = ratio(income, count)
        if reference is None or reference == 0:
            return None
        candidates = [item for tag in eps_tags if (item := period(tag, end if yearly else None))
                      and recent(item, end) and (yearly or abs((day(item['end'])-day(income_end)).days) <= 100)
                      and agrees(item['value'], reference)]
        return max(candidates, key=lambda item: item['end'])['value'] if candidates else None
    years = []
    previous = None
    for year in summary['years']:
        count = annual_shares.get(year['end']) if normalized else None
        years.append(dict(end=year['end'], diluted_shares=count,
                          eps=eps(year['end'], count, year.get('net_income'), True), dps=None))
    income = summary.get('net_income_ttm')
    fiscal_end = summary['years'][-1]['end']
    income_end = income['end'] if income else fiscal_end
    end = max([income_end]+[item['end'] for tag in eps_tags+dividend_ps+dividend_cash if (item := period(tag))])
    counts = [value for date, value in sorted(annual_shares.items()) if date <= end][-2:]+[latest]
    dps, source = dividend(end, latest, share_jump(counts), fiscal_end)
    for original, year in zip(summary['years'], years):
        year['dps'], _ = dividend(year['end'], year['diluted_shares'],
                                  share_jump([previous, year['diluted_shares']]), year['end'], source, True)
        if year['dps'] is not None and year['dps'] < .01:
            year['dps'] = None
        previous = year['diluted_shares']
    value = eps(end, latest, income['value']) if income else None
    if dps is not None and dps < .01:
        dps = None
    payout = ratio(dps, value)
    if payout is not None:
        candidate = period(source)
        dps_end = candidate['end'] if candidate and candidate['value'] == dps and recent(candidate, end) else fiscal_end
        if source in dividend_cash:
            dps_end = candidate['end']
        eps_end = max(item['end'] for tag in eps_tags if (item := period(tag)) and item['value'] == value
                       and recent(item, end) and abs((day(item['end'])-day(income_end)).days) <= 100)
        if abs((day(dps_end)-day(eps_end)).days) > 200:
            payout = None
    return dict(dps=dps, eps=value, dps_source=source, years=years,
                payout_ratio=finite(payout), dividend_growth=per_share_growth(years, 'dps', 3, latest),
                dividend_growth_1y=per_share_growth(years, 'dps', 1, latest), eps_growth=per_share_growth(years, 'eps', 3, latest),
                eps_growth_1y=per_share_growth(years, 'eps', 1, latest))


def latest_shares(items):
    return max((item for item in items if item.get('start')),
               key=lambda item: (item['end'], -length(item)), default=None)


COVER_AGE = 200  # days a cover page share count stays usable


def cover_shares(facts):
    """Use the latest cover from any form, including quarterly reports and prospectuses."""
    items = [item for item in facts.get('dei', {}).get('EntityCommonStockSharesOutstanding', {}).get('units', {}).get('shares', [])
             if finite(item.get('val')) and item['val'] > 0 and item.get('filed') and item.get('end')]
    if not items:
        return None
    filed = max(item['filed'] for item in items)
    latest = [item for item in items if item['filed'] == filed]
    end = max(item['end'] for item in latest)
    # Assume 1:1 economic rights for Class A/B. Do not add prior comparative dates.
    counts = [item['val'] for item in latest if item['end'] == end]
    return dict(value=sum(counts), end=end)


# ---------- quarters ----------

QUARTERS = 8
# First nine months: 36 weeks (252 days) for 12/12/12/16 week retailers such as COST, up to about 290 days.
NINE = (245, 290)
PAIR_DAYS = 200  # a year and its first nine months must come from filings this close to share one basis


def filings(gaap, concept, unit='USD'):
    """Every filed value with a start date, including the comparative columns of later filings."""
    return [item for item in gaap.get(concept, {}).get('units', {}).get(unit, [])
            if item.get('form') in REPORT_FORMS and item.get('start') and item.get('accn')]


def year_before(items, accn, end, low, high):
    """Value for the period ending about a year before `end` within the same filing, so both share one basis."""
    target = day(end)-dt.timedelta(days=365)
    return next((item['val'] for item in items if item['accn'] == accn and low <= length(item) <= high
                 and near(day(item['end']), target, 10)), None)


def quarterly(items):
    """{end: dict(value, prior, derived)} for three month periods.

    prior is the year earlier value from the same filing. A missing fourth quarter is the year minus its first nine
    months, using a pair of filings close enough in time to be on the same basis."""
    ordered = sorted(items, key=lambda item: item['filed'])
    latest = {(item['start'], item['end']): item for item in ordered}
    result = {}
    for (start, end), item in latest.items():
        if 80 <= length(item) <= 100:
            # Growth comes from the newest filing that carries the quarter and the year before side by side.
            pair = next(((other['val'], prior) for other in reversed(ordered) if (other['start'], other['end']) == (start, end)
                         and (prior := year_before(items, other['accn'], end, 80, 100)) is not None), (None, None))
            result[end] = dict(value=item['val'], base=pair[0], prior=pair[1], derived=False)
    for (start, end), year in latest.items():
        if not 350 <= length(year) <= 380 or any(near(day(other), day(end), 3) for other in result):
            continue
        years = [item for item in items if (item['start'], item['end']) == (start, end)]
        nines = [item for item in items if near(day(item['start']), day(start), 3) and NINE[0] <= length(item) <= NINE[1] and item['end'] < end]
        pairs = [(whole, nine) for whole in years for nine in nines
                 if 0 <= (day(whole['filed'])-day(nine['filed'])).days <= PAIR_DAYS]
        if not pairs:
            continue
        def prior_of(pair):
            whole, nine = pair
            prior_year = year_before(items, whole['accn'], end, 350, 380)
            prior_nine = year_before(items, nine['accn'], nine['end'], *NINE)
            return prior_year-prior_nine if None not in (prior_year, prior_nine) else None
        pairs.sort(key=lambda pair: (pair[0]['filed'], pair[1]['filed']), reverse=True)
        whole, nine = pairs[0]
        # The newest pair gives the value; growth uses the newest pair that also carries the year before.
        compared = next(((pair, prior) for pair in pairs if (prior := prior_of(pair)) is not None), None)
        base, prior = (compared[0][0]['val']-compared[0][1]['val'], compared[1]) if compared else (None, None)
        result[end] = dict(value=whole['val']-nine['val'], base=base, prior=prior, derived=True)
    return result


def first_quarterly(gaap, concepts, currency):
    """First concept with a value for each quarter, like the yearly flows."""
    merged = {}
    for concept in concepts:
        for end, value in quarterly(filings(gaap, concept, currency)).items():
            merged.setdefault(end, value)
    return merged


def quarterly_revenue(gaap, currency):
    """Largest revenue tag per quarter, skipping contract revenue that is only part of a bank or insurer total."""
    sources = {concept: quarterly(filings(gaap, concept, currency)) for concept in REVENUE}
    fallback = quarterly(filings(gaap, REVENUE_WITH_TAX, currency))
    others = [quarterly(filings(gaap, concept, currency)) for concept in OUTSIDE_CONTRACTS]
    result = {}
    for end in sorted({end for values in sources.values() for end in values} | set(fallback)):
        options = [(sources[concept][end], concept) for concept in REVENUE if end in sources[concept]]
        value, concept = max(options, key=lambda option: option[0]['value']) if options else (fallback[end], REVENUE_WITH_TAX)
        if concept in CONTRACT_ONLY and any(end in values and values[end]['value'] > .2*value['value'] for values in others):
            value = dict(value, value=None, base=None, prior=None)
        result[end] = value
    return result


def quarterly_eps(gaap, currency, income):
    """Reported three month diluted EPS, kept only when it agrees with net income / diluted shares of the quarter."""
    shares = {item['end']: item['val'] for item in records(gaap, SHARES_TAG, 'shares')
              if item.get('start') and 80 <= length(item) <= 100 and item['val']}
    result, rejected = {}, set()
    for tag in EPS_TAGS:
        for end, item in quarterly(filings(gaap, tag, currency+'/shares')).items():
            if item['derived'] or end in result:
                continue
            net, count = income.get(end, {}).get('value'), shares.get(end)
            if net is not None and count and abs(net/count-item['value']) > max(.02, .1*abs(item['value'])):
                rejected.add(end)
                continue
            result[end] = item
    for end, item in result.items():
        # No growth against a year earlier quarter whose EPS failed the same check.
        if any(abs((day(end)-day(other)).days-365) <= 10 for other in rejected):
            result[end] = dict(item, prior=None)
    return result


def change(item):
    return item['base']/item['prior']-1 if item and None not in (item['value'], item['base'], item['prior']) and item['prior'] > 0 else None


def quarters(gaap, currency):
    """Last QUARTERS quarters of revenue, operating income, net income and diluted EPS with growth on a year earlier."""
    figures = dict(revenue=quarterly_revenue(gaap, currency),
                   operating_income=first_quarterly(gaap, FLOWS['operating_income'], currency),
                   net_income=first_quarterly(gaap, FLOWS['net_income'], currency))
    figures['eps'] = quarterly_eps(gaap, currency, figures['net_income'])
    dates = {}
    for concept in set(REVENUE) | set(FLOWS['net_income']) | {REVENUE_WITH_TAX}:
        for fact in filings(gaap, concept, currency):
            if fact['form'] in ('10-Q', '10-K'):
                end = fact['end']
                dates[end] = min(dates.get(end, fact['filed']), fact['filed'])
    ends = sorted(set(figures['revenue']) | set(figures['net_income']))[-QUARTERS:]
    rows = []
    for end in ends:
        row = dict(end=end, filed=dates.get(end), derived=any(figures[name].get(end, {}).get('derived') for name in figures))
        for name, values in figures.items():
            item = values.get(end)
            row[name], row[name+'_growth'] = (item['value'] if item else None), change(item)
        # A derived quarter below zero means the pair of filings still disagreed.
        if row['derived'] and row['revenue'] is not None and row['revenue'] < 0:
            row.update(revenue=None, revenue_growth=None)
        rows.append(row)
    return rows


def summarize(data):
    facts = data.get('facts', {})
    for taxonomy, flow_tags, balance_tags, share_tags in (
            ('us-gaap', FLOWS, BALANCES, US_PER_SHARE), ('ifrs-full', IFRS_FLOWS, IFRS_BALANCES, IFRS_PER_SHARE)):
        gaap = facts.get(taxonomy, {})
        currency = reporting_currency(gaap, flow_tags['net_income'])
        if currency:
            break
    else:
        if any(records(facts.get(t, {}), tag, unit) for t, mapping in [('us-gaap', FLOWS), ('ifrs-full', IFRS_FLOWS)]
               for tag in mapping['net_income'] for unit in facts.get(t, {}).get(tag, {}).get('units', {})):
            raise Unavailable('현재 SEC 등록 법인의 연간 보고서가 아직 없습니다. 신규 상장이나 지주회사 전환 직후에 나타날 수 있습니다.')
        raise Unavailable('SEC 연간 재무제표가 없어 재무 정보를 표시하지 않습니다. 해외 기업의 ADR이면 나타날 수 있습니다.')
    revenue = ifrs_revenue(gaap, currency) if taxonomy == 'ifrs-full' else revenue_by_year(gaap, currency)
    flows = {name: [records(gaap, concept, currency) for concept in concepts] for name, concepts in flow_tags.items()}
    ends = sorted({end for items in flows['net_income'] for end in annual(items)})[-YEARS:]
    balances = {name: [{i['end']: i['val'] for i in records(gaap, concept, currency) if not i.get('start')}
                       for concept in concepts] for name, concepts in balance_tags.items()}
    years = []
    for end in ends:
        row = dict(end=end, revenue=revenue.get(end, {}).get('value'), revenue_comparable=revenue.get(end, {}).get('comparable', True))
        for name, sources in flows.items():
            row[name] = next((annual(items)[end]['val'] for items in sources if end in annual(items)), None)
        for name, sources in balances.items():
            row[name] = next((values[end] for values in sources if end in values), None)
        if row['liabilities'] is None and None not in (row['assets'], row['equity']):
            row['liabilities'] = row['assets']-row['equity']
        row['free_cash'] = row['operating_cash']-row['capex'] if None not in (row['operating_cash'], row['capex']) else None
        years.append(row)
    ttm = latest_income(flows['net_income'], ends[-1])
    equity = max((dict(value=value, end=end) for values in balances['equity'] for end, value in values.items()),
                 key=lambda item: item['end'], default=None)
    dividend_ps, dividend_cash, eps_tags, shares_tag = share_tags
    diluted = records(gaap, shares_tag, 'shares')
    latest = latest_shares(diluted)
    # Only the summary may use basic shares when diluted reporting has stopped.
    if taxonomy == 'us-gaap' and latest and (day(ends[-1])-day(latest['end'])).days > 400:
        basic = latest_shares(records(gaap, 'WeightedAverageNumberOfSharesOutstandingBasic', 'shares'))
        if basic and basic['end'] > latest['end']:
            latest = basic
    shares = latest['val'] if latest else None
    tags = {tag: records(gaap, tag, currency+'/shares') for tag in dividend_ps+eps_tags}
    tags.update({tag: records(gaap, tag, currency) for tag in dividend_cash+PREFERRED_DIVIDENDS})
    tags[shares_tag] = diluted
    result = dict(company=data.get('entityName', ''), currency=currency, taxonomy=taxonomy, years=years, net_income_ttm=ttm, latest_equity=equity,
                  diluted_shares=shares, cover_shares=cover_shares(facts), scores=score(years), per_share_data=tags,
                  quarters=quarters(gaap, currency) if taxonomy == 'us-gaap' else [])
    verified = per_share(result)
    for year, extra in zip(years, verified.pop('years')):
        year.update({name: extra[name] for name in ('eps', 'dps', 'diluted_shares')})
    result.update(verified)
    return result


# ---------- scores ----------

def scale(value, low, high):
    """Linear 0..100 between two reference values; `low` may be the larger one."""
    return round(max(0, min(1, (value-low)/(high-low)))*100)


def ratio(top, bottom):
    return top/bottom if top is not None and bottom is not None and bottom > 0 else None


def growth_rate(years, name, span):
    if len(years) <= span:
        return None
    if name == 'revenue' and not all(year.get('revenue_comparable', True) for year in years[-span:]):
        return None
    first, last = years[-1-span][name], years[-1][name]
    if first is None or last is None or first <= 0 or last <= 0:
        return None
    return (last/first)**(1/span)-1


def score(years, *, reported_ratios=False):
    last = years[-1]
    percent = lambda value: f'{value*100:.1f}%'
    times = lambda value: f'{value:.2f}배'
    debt = ratio(last['liabilities'], last['equity'])
    if reported_ratios and debt is None:
        debt = last.get('debt_ratio')
    roe = ratio(last['net_income'], last['equity'])
    if reported_ratios and roe is None:
        roe = last.get('roe')
    impaired = last['equity'] is not None and last['equity'] <= 0
    cash = [y['free_cash'] for y in years if y['free_cash'] is not None]
    financial = last['current_assets'] is None or last['current_liabilities'] is None
    stability = [] if financial and not reported_ratios else [
        ('부채비율 (부채 / 자본)', debt, 3, .5, times, '3배 이상 0점, 0.5배 이하 100점'),
        ('유동비율', ratio(last['current_assets'], last['current_liabilities']), .5, 2, times, '0.5배 이하 0점, 2배 이상 100점'),
        (f'잉여현금흐름 흑자 비율 ({len(cash)}년)', sum(v > 0 for v in cash)/len(cash) if len(cash) >= 3 else None, 0, 1, percent, '흑자를 낸 해의 비율'),
    ]
    groups = [
        ('growth', '성장성', [
            ('매출 3년 연평균 성장률', growth_rate(years, 'revenue', 3), -.05, .20, percent, '-5% 이하 0점, 20% 이상 100점'),
            ('매출 전년 대비', growth_rate(years, 'revenue', 1), -.05, .20, percent, '-5% 이하 0점, 20% 이상 100점'),
            ('순이익 3년 연평균 성장률', growth_rate(years, 'net_income', 3), -.10, .25, percent, '-10% 이하 0점, 25% 이상 100점'),
        ]),
        ('profitability', '수익성', [
            ('영업이익률', ratio(last['operating_income'], last['revenue']), 0, .30, percent, '0% 이하 0점, 30% 이상 100점'),
            ('순이익률', ratio(last['net_income'], last['revenue']), 0, .20, percent, '0% 이하 0점, 20% 이상 100점'),
            ('자기자본이익률 (ROE)', roe, 0, .25, percent, '0% 이하 0점, 25% 이상 100점'),
        ]),
        ('stability', '재무 안정성', stability),
    ]
    if reported_ratios and len(years) < 4:
        groups[0][2].append(('순이익 전년 대비', growth_rate(years, 'net_income', 1), -.10, .25, percent,
                             '-10% 이하 0점, 25% 이상 100점'))
    result = []
    for name, label, rules in groups:
        items: list[dict] = [dict(label=title, value=form(value), score=scale(value, low, high), rule=rule)
                 for title, value, low, high, form, rule in rules if value is not None]
        if name == 'stability' and impaired and not financial:
            items.insert(0, dict(label='부채비율 (부채 / 자본)', value='자본 마이너스', score=0, rule='자본이 0 이하이면 0점'))
        missing = [rule[0] for rule in rules if rule[1] is None and not (impaired and rule[0].startswith('부채비율'))]
        note = None
        if len(items) < 2:
            note = ('유동자산 또는 유동부채를 공시하지 않아 계산하지 않습니다. 은행, 보험 등 금융사에 흔합니다.'
                    if name == 'stability' and financial and not reported_ratios else '계산할 수 있는 항목이 2개 미만입니다.')
        elif missing:
            note = '제외한 항목: '+', '.join(missing)
        result.append(dict(name=name, label=label, items=items, note=note,
                           score=round(sum(i['score'] for i in items)/len(items)) if len(items) >= 2 else None))
    return result


# ---------- valuation ----------

def recent_shares(cover, today=None):
    try:
        age = ((today or dt.date.today())-day(cover['end'])).days
        count = finite(cover['value'])
    except (TypeError, KeyError, ValueError):
        return None
    return count if 0 <= age <= COVER_AGE and count and count > 0 else None


def confirmed_listing(summary, listed_shares, today=None):
    count = recent_shares(summary.get('cover_shares'), today)
    return bool(count and listed_shares and .95 <= listed_shares/count <= 1.05)


def valuation(summary, price, listed_shares, currency='USD', ordinary=True, today=None):
    """Market cap, PER and PBR. Returns a reason instead of numbers when share counts disagree.

    multiples is False when only the market cap can be trusted, so PSR and FCF yield must stay empty too."""
    empty = dict(market_cap=None, per=None, pbr=None, note=None, multiples=True)
    if currency != 'USD' or not ordinary:
        return dict(empty, note='ADR은 주식 교환 비율이 달라 시가총액과 배수를 계산하지 않습니다.')
    if not summary.get('years') and 'net_income_ttm' not in summary:
        count = recent_shares(summary.get('cover_shares'), today)
        if price and price > 0 and count:
            return dict(empty, market_cap=price*count, multiples=False,
                        note='연간 실적이 없어 최근 발행 주식 수로 시가총액만 계산했습니다.')
        return dict(empty, multiples=False, note='최근 발행 주식 수를 확인하지 못했습니다.')
    if not price or not listed_shares:
        return dict(empty, note='주식 수 정보가 부족해 배수를 계산하지 않습니다.')
    diluted = summary['diluted_shares']
    # A few filers report share counts in thousands or millions without scaling them.
    accepted = accepted_shares(diluted, listed_shares) if diluted else None
    share_ratio = listed_shares/accepted if accepted else None
    note = None
    if share_ratio is not None and .8 <= share_ratio <= 1.25:
        shares = listed_shares
    elif share_ratio is not None and .25 <= share_ratio < .8:
        shares = accepted
        note = '여러 종류의 주식을 발행한 것으로 보여, SEC 공시의 전체 희석 주식 수로 계산했습니다.'
    elif confirmed_listing(summary, listed_shares, today):
        # Only reached where the SEC count alone gave no value before.
        shares = listed_shares
        if diluted:
            # Earnings cover a period with a very different share count (a merger or a split), so only the cap holds.
            return dict(empty, market_cap=price*shares, multiples=False,
                        note='최근 공시 표지의 발행 주식 수로 시가총액을 계산했습니다. 실적 기간의 주식 수와 차이가 커서(합병, 분할 등) 배수는 계산하지 않습니다.')
        note = 'SEC 희석 주식 수가 없어, 최근 공시 표지의 발행 주식 수와 일치하는 토스 상장 주식 수로 계산했습니다.'
    elif not diluted:
        return dict(empty, note='주식 수 정보가 부족해 배수를 계산하지 않습니다.')
    elif accepted is None:
        return dict(empty, note='토스와 SEC의 주식 수 차이가 커서 배수를 계산하지 않습니다.')
    else:
        return dict(empty, note='토스와 SEC의 주식 수 차이가 커서 배수를 계산하지 않습니다. 최근 주식 분할이나 복수 주식이 원인일 수 있습니다.')
    cap = price*shares
    reporting = summary.get('currency', 'USD')
    if reporting != 'USD':
        currency_note = f'재무제표 통화({reporting})가 주가 통화와 달라 PER과 PBR을 계산하지 않습니다.'
        return dict(empty, market_cap=cap, note=f'{note} {currency_note}' if note else currency_note)
    income, equity = summary['net_income_ttm'], summary['latest_equity']
    return dict(market_cap=cap, per=cap/income['value'] if income and income['value'] > 0 else None,
                pbr=cap/equity['value'] if equity and equity['value'] > 0 else None, note=note, multiples=True)
