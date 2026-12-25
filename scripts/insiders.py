"""Open-market purchases and sales by company insiders, from SEC Form 4 filings of the last 12 months."""
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json
import logging
import math
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

import fundamentals as sec

LOG = logging.getLogger(__name__)
FOLDER = sec.CACHE/'insiders'
DOCUMENT_URL = 'https://www.sec.gov/Archives/edgar/data/{}/{}/{}'
MAX_BYTES = 2_000_000
DAYS = 365
RECENT_DAYS = 91
SPACING = .25  # seconds between requests; SEC allows more, this app stays under five a second
RETRY = 600    # seconds before failed filings are tried again, and without any request after SEC refuses one
CODES = {'P': 'buy', 'S': 'sell'}

WORKER = ThreadPoolExecutor(max_workers=1)  # one stock at a time, so requests never overlap
LOCK = threading.Lock()
JOBS = {}      # symbol -> (filings done, filings in total)
FAILURES = {}  # symbol -> time of the last incomplete collection
REFUSED = None  # time SEC last refused a request, for all stocks


# ---------- parsing ----------

def text(node, path):
    """Text of a field, which is wrapped in <value> in the transaction tables."""
    found = node.find(path+'/value')
    found = node.find(path) if found is None else found
    return (found.text or '').strip()[:200] if found is not None else ''


def amount(node, path):
    raw = text(node, path)
    if not raw:
        return None
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        raise ValueError('Unexpected number')
    return value


def flag(node, path):
    return {'1': True, 'true': True, '0': False, 'false': False}.get(text(node, path).lower())


def owner(node):
    roles = [label for path, label in (('isDirector', '이사'), ('isOfficer', '임원'), ('isTenPercentOwner', '10% 이상 주주'),
                                       ('isOther', '기타')) if flag(node, 'reportingOwnerRelationship/'+path)]
    title = text(node, 'reportingOwnerRelationship/officerTitle') or text(node, 'reportingOwnerRelationship/otherText')
    return dict(cik=int(text(node, 'reportingOwnerId/rptOwnerCik')), name=text(node, 'reportingOwnerId/rptOwnerName'),
                role=', '.join(roles)+(f' ({title})' if title else ''))


def parse(raw):
    """One Form 4 document. Raises ValueError for anything unexpected."""
    # Decoding first leaves no other encoding in which a declaration could hide from this check.
    document = raw.decode('utf-8')
    if re.search(r'<!\s*(DOCTYPE|ENTITY)', document, re.I):
        raise ValueError('Document type declarations are not accepted')
    try:
        root = ET.fromstring(document)
    except ET.ParseError:
        raise ValueError('Malformed XML') from None
    if root.tag != 'ownershipDocument' or text(root, 'documentType') not in ('4', '4/A'):
        raise ValueError('Not a Form 4')
    owners = [owner(node) for node in root.findall('reportingOwner')]
    if not owners:
        raise ValueError('No reporting owner')
    trades = []
    for node in root.findall('nonDerivativeTable/nonDerivativeTransaction'):
        kind = CODES.get(text(node, 'transactionCoding/transactionCode'))
        if kind:
            trades.append(dict(kind=kind, date=sec.day(text(node, 'transactionDate')[:10]).isoformat(), security=text(node, 'securityTitle'),
                               held=text(node, 'ownershipNature/directOrIndirectOwnership')+' '+text(node, 'ownershipNature/natureOfOwnership'),
                               shares=amount(node, 'transactionAmounts/transactionShares'),
                               price=amount(node, 'transactionAmounts/transactionPricePerShare'),
                               after=amount(node, 'postTransactionAmounts/sharesOwnedFollowingTransaction')))
    return dict(issuer=int(text(root, 'issuer/issuerCik')), period=text(root, 'periodOfReport')[:10], owners=owners,
                original=text(root, 'dateOfOriginalSubmission')[:10], plan=flag(root, 'aff10b5One'), trades=trades)


# ---------- download ----------

def fetch(url, agent):
    time.sleep(SPACING)
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': agent}), timeout=30) as response:
        raw = response.read(MAX_BYTES+1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Document too large')
    return raw


def list_path(symbol):
    return FOLDER/'lists'/(sec.key(symbol)+'.json')


def document_path(filing):
    return FOLDER/(filing['accession']+'.json')


def list_filings(symbol, agent, today):
    """Form 4 filings of the last 12 months, also of the registrant this company replaced. Saved for the day."""
    cik = sec.find_cik(symbol)
    ciks = [value for value in (cik, sec.PREDECESSOR_CIKS.get(sec.key(symbol))) if value] if cik else []
    oldest = (today-dt.timedelta(days=DAYS)).isoformat()
    found = {}
    for number in ciks:
        time.sleep(SPACING)
        # `recent` always covers at least a year.
        recent = json.loads(sec.download(sec.SUBMISSIONS_URL.format(number), agent))['filings']['recent']
        for accession, filed, form, document in zip(recent['accessionNumber'], recent['filingDate'], recent['form'], recent['primaryDocument']):
            if form in ('4', '4/A') and filed >= oldest and re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession):
                found[accession] = dict(accession=accession, filed=sec.day(filed).isoformat(), form=form, cik=number, document=document)
    sec.write_cache(list_path(symbol), dict(saved=today.isoformat(), data=dict(ciks=ciks, filings=list(found.values()))))
    return list(found.values())


def link(filing, page=False):
    """Address of the raw XML, or of the version SEC lays out for reading."""
    match = re.fullmatch(r'(xsl\w+/)?([\w-][\w.-]*\.xml)', filing['document'], re.ASCII)
    if not match:
        raise ValueError('No XML document')
    return DOCUMENT_URL.format(filing['cik'], filing['accession'].replace('-', ''), filing['document'] if page else match[2])


def refusal(exc):
    """Whether SEC, and not another site used to find the company, turned this app away."""
    return isinstance(exc, urllib.error.HTTPError) and exc.code in (403, 429) and '.sec.gov/' in (exc.filename or '')


def blocked():
    return REFUSED is not None and time.monotonic()-REFUSED < RETRY


def collect(symbol, today):
    """Download what is missing. Returns whether everything could be read. Raises when SEC refuses."""
    contact = sec.sec_contact()
    if not contact or blocked():
        return False
    agent = 'StockAnalysis/1.0 '+contact
    saved = sec.read_cache(list_path(symbol), 1)
    filings = list_filings(symbol, agent, today) if saved is None else saved['filings']
    complete = True
    for done, filing in enumerate(filings):
        with LOCK:
            JOBS[symbol] = (done, len(filings))
        path = document_path(filing)
        if sec.read_cache(path, None) is not None:
            continue
        try:
            sec.write_cache(path, dict(saved=today.isoformat(), data=parse(fetch(link(filing), agent))))
        except (OSError, ValueError) as exc:
            if refusal(exc):
                raise
            complete = False
    return complete


def work(symbol):
    global REFUSED
    complete = False
    try:
        complete = collect(symbol, dt.date.today())
    except Exception as exc:
        if refusal(exc):
            REFUSED = time.monotonic()
        # Only the kind of error: the text of some includes the request header with the contact.
        LOG.warning('내부자 거래를 모으지 못했습니다: %s %s', symbol, type(exc).__name__)
    finally:
        with LOCK:
            JOBS.pop(symbol, None)
            FAILURES.pop(symbol, None)
            if not complete:
                FAILURES[symbol] = time.monotonic()


# ---------- result ----------

def same_trades(first, second):
    """Whether two filings with equal numbers report one trade: by the same person, or by a fund and the people behind it.

    Shares held directly belong to one person each, so equal purchases of two directors, as in an offering, are two trades."""
    if {person['cik'] for person in first['owners']} & {person['cik'] for person in second['owners']}:
        return True
    return any(not trade['held'].startswith('D') for filing in (first, second) for trade in filing['trades']) or \
        any('10%' in person['role'] for filing in (first, second) for person in filing['owners'])


def replace_amended(filings):
    """(filings to count, amendments left out of the totals)."""
    counted, seen, unclear = [], {}, []
    for filing in filings:
        if filing['form'] != '4':
            continue
        # How the shares are held is left out: a fund reports as direct what its partners report as indirect.
        lines = sorted((tuple(value for key, value in trade.items() if key != 'held') for trade in filing['trades']), key=repr)
        alike = seen.setdefault((filing['period'], *lines), []) if lines and all(trade['after'] is not None for trade in filing['trades']) else []
        first = next((item for item in alike if same_trades(item, filing)), None)
        if first:
            first['owners'] = list({person['cik']: person for person in first['owners']+filing['owners']}.values())
            continue
        counted.append(dict(filing, amended=None))
        alike.append(counted[-1])
    shape = lambda trades: [(trade['kind'], trade['date'], trade['security'], trade['held']) for trade in trades]
    people = lambda filing: {person['cik'] for person in filing['owners']}
    for change in filings:
        if change['form'] == '4':
            continue
        options = [item for item in counted if item['period'] == change['period'] and people(item) == people(change)]
        if change['original']:
            options = [item for item in options if item['filed'] == change['original']]
        if len(options) == 1 and shape(options[0]['trades']) == shape(change['trades']):
            # The same trades line by line: the amendment restates them.
            options[0].update(trades=change['trades'], plan=change['plan'], url=change['url'], amended=change['filed'])
        elif change['trades'] or any(item['trades'] for item in options):
            unclear.append(change)
    return counted, unclear


def rows(filing):
    """Trades of one filing, with the parts of a day's order that filled at different prices added up."""
    groups = {}
    for trade in filing['trades']:
        groups.setdefault((trade['kind'], trade['date'], trade['security'], trade['held']), []).append(trade)
    result = []
    for (kind, date, security, _), parts in groups.items():
        shares = None if any(part['shares'] is None for part in parts) else sum(part['shares'] for part in parts)
        priced = shares is not None and all(part['price'] is not None for part in parts)
        value = sum(part['shares']*part['price'] for part in parts) if priced else None
        price = parts[0]['price'] if len(parts) == 1 else value/shares if value is not None and shares else None
        result.append(dict(kind=kind, date=date, security=security, shares=shares, price=price, value=value, parts=len(parts),
                           after=parts[-1]['after'], filed=filing['filed'], amended=filing.get('amended'), plan=filing['plan'], url=filing['url'],
                           owners=filing['owners']))
    return result


def total(trades):
    """People and money. Owners who report together count as one."""
    groups = []
    for trade in trades:
        people = {person['cik'] for person in trade['owners']}
        groups = [group for group in groups if not group & people]+[people.union(*(group for group in groups if group & people))]
    values = [trade['value'] for trade in trades if trade['value'] is not None]
    return dict(people=len(groups), value=sum(values) if values else None, unpriced=len(trades)-len(values))


def report(symbol, today=None):
    """What the saved filings say, or None before the first list of the day."""
    today = today or dt.date.today()
    saved = sec.read_cache(list_path(symbol), 1)
    if saved is None:
        return None
    read, missing = [], 0
    for filing in saved['filings']:
        document = sec.read_cache(document_path(filing), None)
        if document is None:
            missing += 1
        elif document['issuer'] in saved['ciks']:  # the list also has what this company reports as a holder of others
            read.append(dict(document, **filing, url=link(filing, page=True)))
    read.sort(key=lambda filing: (filing['filed'], filing['accession']))
    counted, unclear = replace_amended(read)
    newest = lambda trade: (trade['date'], trade['filed'])
    trades = sorted((row for filing in counted for row in rows(filing)), key=newest, reverse=True)
    recent = (today-dt.timedelta(days=RECENT_DAYS)).isoformat()
    return dict(read=len(read), total=len(read)+missing, trades=trades,
                summary={kind: dict(recent=total([t for t in trades if t['kind'] == kind and t['filed'] >= recent]),
                                    year=total([t for t in trades if t['kind'] == kind])) for kind in ('buy', 'sell')},
                amendments=[dict(filed=item['filed'], owners=item['owners'], url=item['url'], trades=rows(item)) for item in reversed(unclear)])


def load(symbol):
    """The report, after asking for missing filings in the background."""
    result = report(symbol)
    with LOCK:
        failed = symbol in FAILURES and time.monotonic()-FAILURES[symbol] < RETRY
        if symbol not in JOBS and not failed and not blocked() and (result is None or result['read'] < result['total']):
            JOBS[symbol] = (0, 0)
            WORKER.submit(work, symbol)
        progress = JOBS.get(symbol)
    if progress:
        return dict(pending=True, done=progress[0], total=progress[1])
    return dict(result or dict(failed=True), pending=False)
