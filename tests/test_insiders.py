import datetime as dt
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from fastapi.testclient import TestClient
import insiders as m
from web import stocks
from web.app import app

CIK, TODAY = 1234, dt.date(2026, 12, 25)
CONTACT = 'someone@example.com'


def line(code='P', shares='100', price='10', date='2026-12-01', after='500', held='D'):
    value = lambda name, item: f'<{name}>{f"<value>{item}</value>" if item is not None else "<footnoteId id=\"F1\"/>"}</{name}>'
    return ('<nonDerivativeTransaction>'+value('securityTitle', 'Common Stock')+value('transactionDate', date) +
            f'<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding><transactionAmounts>' +
            value('transactionShares', shares)+value('transactionPricePerShare', price)+'</transactionAmounts><postTransactionAmounts>' +
            value('sharesOwnedFollowingTransaction', after)+'</postTransactionAmounts><ownershipNature>' +
            value('directOrIndirectOwnership', held)+'</ownershipNature></nonDerivativeTransaction>')


def form(*lines, owners=(1,), form='4', issuer=CIK, plan='', period='2026-12-01', original='', head='', holder=0):
    people = ''.join(f'<reportingOwner><reportingOwnerId><rptOwnerCik>{n:010d}</rptOwnerCik><rptOwnerName>Person {n}</rptOwnerName></reportingOwnerId>'
                     '<reportingOwnerRelationship><isDirector>1</isDirector><isOfficer>true</isOfficer><officerTitle>CEO</officerTitle>'
                     f'<isTenPercentOwner>{holder}</isTenPercentOwner>'
                     '</reportingOwnerRelationship></reportingOwner>' for n in owners)
    return (f'<?xml version="1.0"?>{head}<ownershipDocument><documentType>{form}</documentType><periodOfReport>{period}</periodOfReport>'
            f'<dateOfOriginalSubmission>{original}</dateOfOriginalSubmission><issuer><issuerCik>{issuer:010d}</issuerCik></issuer>{people}{plan}'
            f'<nonDerivativeTable>{"".join(lines)}</nonDerivativeTable><derivativeTable><derivativeTransaction><transactionCoding>'
            '<transactionCode>P</transactionCode></transactionCoding></derivativeTransaction></derivativeTable></ownershipDocument>').encode()


class ParseTests(unittest.TestCase):
    def test_only_purchases_and_sales(self):
        found = m.parse(form(*(line(code) for code in 'PSAMFG')))
        self.assertEqual([trade['kind'] for trade in found['trades']], ['buy', 'sell'])
        self.assertEqual(found['owners'], [dict(cik=1, name='Person 1', role='이사, 임원 (CEO)')])
        self.assertEqual((found['trades'][0]['shares'], found['trades'][0]['price'], found['trades'][0]['after']), (100, 10, 500))

    def test_plan_has_three_states(self):
        for text, expected in [('<aff10b5One>1</aff10b5One>', True), ('<aff10b5One>false</aff10b5One>', False), ('', None), ('<aff10b5One/>', None)]:
            self.assertIs(m.parse(form(line(), plan=text))['plan'], expected)

    def test_rejected_documents(self):
        for raw in (form(line(), head='<!DOCTYPE x [<!ENTITY a "b">]>'), form(line(), head='<!doctype x>'),
                    form(line(), head='<!DOCTYPE x [<!ENTITY a "b">]>').decode().encode('utf-16'),
                    b'<html/>', b'<ownershipDocument>', form(line(price='nan')), form(line(shares='-1')), form(line(date='soon')),
                    form(line(), owners=()), form(line(), form='3')):
            with self.assertRaises(ValueError):
                m.parse(raw)

    def test_size_limit(self):
        with patch.object(m, 'SPACING', 0), patch.object(m, 'MAX_BYTES', 5), \
                patch.object(m.urllib.request, 'urlopen', return_value=io.BytesIO(b'123456')), self.assertRaises(ValueError):
            m.fetch('https://www.sec.gov/x', 'agent')


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(m, FOLDER=self.folder, SPACING=0, JOBS={}, FAILURES={}, REFUSED=None))
        self.enterContext(patch.object(m.sec, 'sec_contact', return_value=CONTACT))
        self.enterContext(patch.object(m.sec, 'find_cik', side_effect=lambda symbol: self.cik))
        self.listing = self.enterContext(patch.object(m.sec, 'download', side_effect=self.submissions))
        self.fetch = self.enterContext(patch.object(m, 'fetch', side_effect=self.document))
        self.cik, self.files = CIK, []

    def submissions(self, url, agent):
        rows = [(f'0000000001-26-{n:06d}', filed, kind, f'xslF345X06/form{n}.xml') for n, (filed, kind, _) in enumerate(self.files)]
        return json.dumps(dict(filings=dict(recent=dict(zip(('accessionNumber', 'filingDate', 'form', 'primaryDocument'),
                                                            map(list, zip(*rows)) if rows else ([], [], [], [])))))).encode()

    def document(self, url, agent):
        body = self.files[int(url.rsplit('/form', 1)[1][:-4])][2]
        if isinstance(body, Exception):
            raise body
        return body

    def run_all(self, *files):
        for path in self.folder.rglob('*.json'):
            path.unlink()
        self.files = [(filed, 'form' in options and options['form'] or '4', form(*lines, **options)) if isinstance(lines, tuple) else (filed, '4', lines)
                      for filed, lines, options in files]
        self.complete = m.collect('ABC', TODAY)
        # The saved list counts as today's.
        with patch.object(m.sec, 'read_cache', side_effect=lambda path, days: read(path, None)):
            return m.report('ABC', TODAY)

    def test_filings_are_read_once_from_the_raw_document(self):
        result = self.run_all(('2026-12-02', (line(),), {}), ('2025-12-01', (line(),), {}), ('2026-05-02', (line('S'),), {}))
        self.assertEqual((self.complete, result['read'], result['total']), (True, 2, 2))
        url, agent = self.fetch.call_args_list[0].args
        self.assertEqual(url, 'https://www.sec.gov/Archives/edgar/data/1234/000000000126000000/form0.xml')
        self.assertIn(CONTACT, agent)
        self.assertIn('/xslF345X06/form0.xml', result['trades'][0]['url'])
        self.assertEqual(result['summary']['sell'], dict(recent=dict(people=0, value=None, unpriced=0), year=dict(people=1, value=1000, unpriced=0)))
        self.assertEqual(result['summary']['buy']['recent'], dict(people=1, value=1000, unpriced=0))
        m.collect('ABC', TODAY)
        self.assertEqual(self.fetch.call_count, 2)
        for path in self.folder.rglob('*.json'):
            self.assertNotIn(CONTACT, path.read_text())

    def test_joint_owners_count_once(self):
        result = self.run_all(('2026-12-02', (line(),), dict(owners=(1, 2, 3))), ('2026-12-03', (line(after='600'),), dict(owners=(3,))),
                              ('2026-12-04', (line(after='700'),), dict(owners=(4,))))
        self.assertEqual(result['summary']['buy']['year'], dict(people=2, value=3000, unpriced=0))

    def test_same_numbers_in_two_filings(self):
        fund, partner = dict(owners=(1,), holder=1), dict(owners=(2,))
        for first, second, people in [
                (((line(),), dict(owners=(1,))), ((line(),), dict(owners=(2,))), 2),            # two directors, each buying the same amount
                (((line(),), dict(owners=(1,))), ((line(held='I'),), partner), 1),              # a fund and its partner
                (((line(),), fund), ((line(),), partner), 1),                                   # a group of holders in several forms
                (((line(),), dict(owners=(1,))), ((line(),), dict(owners=(1,))), 1),            # filed twice
                (((line(),), dict(owners=(1,))), ((line(after='600'),), dict(owners=(1,))), 1)]:  # two purchases of one person
            result = self.run_all(('2026-12-02', *first), ('2026-12-02', *second))
            trades = 2 if people == 2 or '600' in second[0][0] else 1
            self.assertEqual(result['summary']['buy']['year'], dict(people=people, value=1000*trades, unpriced=0))
            self.assertEqual(len(result['trades']), trades)

    def test_split_fills_and_missing_price(self):
        result = self.run_all(('2026-12-02', (line(price='10'), line(shares='300', price='12', after='800')), {}),
                              ('2026-12-03', (line(price=None, after='900'),), {}))
        without, filled = sorted(result['trades'], key=lambda trade: trade['parts'])
        self.assertEqual((filled['parts'], filled['shares'], filled['price'], filled['value'], filled['after']), (2, 400, 11.5, 4600, 800))
        self.assertEqual((without['price'], without['value']), (None, None))
        self.assertEqual(result['summary']['buy']['year'], dict(people=1, value=4600, unpriced=1))

    def test_clear_amendment_replaces_the_original(self):
        result = self.run_all(('2026-12-02', (line(price='10'),), {}), ('2026-12-10', (line(price='11'),), dict(form='4/A', original='2026-12-02')))
        self.assertEqual([(t['value'], t['filed'], t['amended']) for t in result['trades']], [(1100, '2026-12-02', '2026-12-10')])
        self.assertEqual(result['amendments'], [])

    def test_unclear_amendments_stay_out_of_the_totals(self):
        for amended, options in [((line(), line('S')), {}), ((), {}), ((line(),), dict(owners=(2,))), ((line(),), dict(period='2026-11-01'))]:
            result = self.run_all(('2026-12-02', (line(price='10'),), {}), ('2026-12-10', amended, dict(options, form='4/A')))
            unclear = bool(amended) or not options
            self.assertEqual(result['summary']['buy']['year']['value'], 1000)
            self.assertEqual(len(result['amendments']), int(unclear))
        # The named original could not be read; the other filing of that period is not the one amended.
        result = self.run_all(('2026-12-02', (line(price='60'),), {}), ('2026-12-03', b'<bad', {}),
                              ('2026-12-10', (line(price='11'),), dict(form='4/A', original='2026-12-03')))
        self.assertEqual((result['summary']['buy']['year']['value'], len(result['amendments'])), (6000, 1))
        # Two originals of the same day: only the date of the first submission tells them apart.
        originals = [('2026-12-02', (line(price='10'),), {}), ('2026-12-03', (line(price='20', after='600'),), {})]
        result = self.run_all(*originals, ('2026-12-10', (line(price='21', after='600'),), dict(form='4/A', original='2026-12-03')))
        self.assertEqual(result['summary']['buy']['year']['value'], 3100)

    def test_other_issuer_none_and_failures(self):
        result = self.run_all(('2026-12-02', (line(),), dict(issuer=999)))
        self.assertEqual((result['read'], result['total'], result['trades']), (0, 0, []))
        result = self.run_all(('2026-12-02', (line('A'),), {}))
        self.assertEqual((result['read'], result['total'], result['trades']), (1, 1, []))
        result = self.run_all(('2026-12-02', (line(),), {}), ('2026-12-03', urllib.error.URLError('offline'), {}), ('2026-12-04', b'<bad', {}))
        self.assertEqual((self.complete, result['read'], result['total']), (False, 1, 3))

    def test_refusal_stops_every_stock(self):
        def refuse(url, code=403):
            exc = urllib.error.HTTPError(url, code, 'Forbidden', {}, None)
            self.addCleanup(exc.close)
            return exc
        worker = self.enterContext(patch.object(m, 'WORKER'))
        self.files = [('2026-12-02', '4', refuse('https://www.sec.gov/x', 429)), ('2026-12-03', '4', form(line()))]
        for listing in (self.submissions, refuse('https://data.sec.gov/x')):
            with self.assertLogs(m.LOG, 'WARNING'):
                self.listing.side_effect = listing
                self.listing.reset_mock()
                self.fetch.reset_mock()
                for symbol in ('ABC', 'DEF', 'GHI'):
                    m.load(symbol)
                for symbol in ('ABC', 'DEF', 'GHI'):
                    m.work(symbol)
            self.assertEqual((self.listing.call_count, self.fetch.call_count), (1, 1 if listing == self.submissions else 0))
            worker.reset_mock()
            self.assertFalse(m.load('JKL')['pending'])
            worker.submit.assert_not_called()
            # Ten minutes later requests go out again.
            m.REFUSED -= m.RETRY
            self.assertTrue(m.load('JKL')['pending'])
            m.JOBS.clear()
            m.FAILURES.clear()
            for path in self.folder.rglob('*.json'):
                path.unlink()
        # Another site used to find the company says nothing about SEC.
        self.assertFalse(m.refusal(refuse('https://en.wikipedia.org/x', 429)))

    def test_without_registration(self):
        self.cik = None
        result = self.run_all()
        self.assertEqual((self.complete, result['total']), (True, 0))

    def test_predecessor_registrant(self):
        with patch.object(m.sec, 'PREDECESSOR_CIKS', {'ABC': 77}):
            self.run_all(('2026-12-02', (line(),), {}))
        self.assertEqual([call.args[0][-15:-5] for call in self.listing.call_args_list], ['0000001234', '0000000077'])

    def test_background_job_and_api(self):
        client = TestClient(app)
        stock = dict(symbol='ABC', name='가나다', market='NASDAQ')
        self.enterContext(patch.object(stocks, 'find', return_value=stock))
        worker = self.enterContext(patch.object(m, 'WORKER'))
        url = '/api/stocks/ABC/insiders'
        self.assertEqual(client.get(url).json(), dict(pending=True, done=0, total=0))
        client.get(url)
        worker.submit.assert_called_once()
        # An error whose text holds the contact must not reach the log or the page.
        self.listing.side_effect = ValueError('Invalid header value '+CONTACT)
        with self.assertLogs(m.LOG, 'WARNING') as logs:
            m.work('ABC')
        self.assertNotIn(CONTACT, ''.join(logs.output))
        self.assertEqual(client.get(url).json(), dict(failed=True, pending=False))
        worker.submit.assert_called_once()
        m.FAILURES.clear()
        self.listing.side_effect = self.submissions
        m.work('ABC')
        self.assertEqual(client.get(url).json()['total'], 0)
        with patch.object(stocks, 'find', return_value=dict(symbol='123456', name='회사', market='KOSPI')):
            self.assertEqual(client.get(url).status_code, 404)

    def test_ui(self):
        subprocess.run(['node', 'tests/insiders_ui.js'], cwd=ROOT, check=True)


read = m.sec.read_cache

if __name__ == '__main__':
    unittest.main()
