import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from fastapi.testclient import TestClient
import listings
import thesis
from web import stocks
from web.app import app

PAGES = json.loads((ROOT/'tests/fixtures/stockanalysis_earnings.json').read_text(encoding='utf-8'))
MU = dict(symbol='MU', name='마이크론', market='NASDAQ')
SKHY = dict(symbol='SKHY', name='SK하이닉스(ADR)', market='NASDAQ')
HYNIX = dict(symbol='000660', name='SK하이닉스', market='KOSPI')


class ParseTests(unittest.TestCase):
    def test_real_wording(self):
        read = {symbol: listings.parse_details(page, symbol)['earnings'] for symbol, page in PAGES.items()}
        self.assertEqual(read, dict(
            AAPL=dict(date='2027-01-28', confirmed=False, time='after market close'),
            JPM=dict(date='2027-01-14', confirmed=True, time='before market open'),
            TSM=dict(date='2027-01-14', confirmed=False, time=None),
            MU=None))
        self.assertEqual(listings.parse_details(PAGES['MU'], 'MU')['reported'], '2026-12-17')
        self.assertIsNone(listings.parse_details(PAGES['AAPL'], 'AAPL')['reported'])

    def test_unknown_wording_keeps_shares(self):
        page = PAGES['AAPL']
        for text in (page.replace('next estimated', 'next expected'), page.replace('after market close', 'during lunch'),
                     page.replace('January 28', 'January 32'), page.replace('January', 'Januar')):
            details = listings.parse_details(text, 'AAPL')
            self.assertIsNone(details['earnings'])
            self.assertEqual(details['shares']['value'], 14532182000)


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(listings.sec, 'CACHE', self.folder))
        self.enterContext(patch.object(stocks, 'EARNINGS_FAILURES', {}))
        self.enterContext(patch.object(stocks, 'EARNINGS_JOBS', set()))
        self.enterContext(patch.object(stocks.time, 'sleep'))
        self.submit = self.enterContext(patch.object(stocks.EARNINGS_WORKER, 'submit'))
        self.page = self.enterContext(patch.object(listings, 'page', side_effect=lambda path: PAGES[path.split('/')[2].upper()]))
        self.enterContext(patch.object(thesis.stock_search, 'cached_catalog', return_value=[]))
        self.enterContext(patch.object(thesis, 'FOLDER', self.folder/'thesis'))
        self.today = dt.date.today()

    def save(self, symbol, data, days=0):
        listings.sec.write_cache(listings.details_path(symbol), dict(saved=str(self.today-dt.timedelta(days=days)), data=data))

    def test_old_cache(self):
        old = dict(cik=1, shares=dict(value=5, end='2026-12-24'))
        self.save('AAPL', old)
        self.assertIsNone(listings.upcoming_earnings('AAPL', dt.date(2026, 12, 25)))
        self.assertEqual(listings.details('AAPL', self.today), old)
        self.page.assert_not_called()
        stocks.fetch_earnings('AAPL')
        self.assertEqual(listings.upcoming_earnings('AAPL', dt.date(2026, 12, 25)), dict(
            date='2027-01-28', estimated=True, when='2027-01-28 (예상) 뉴욕 장 마감 후',
            source=f'Stock Analysis, {self.today} 확인'))
        # No next date is an answer too, so it is not asked again the same day.
        for _ in range(2):
            stocks.fetch_earnings('MU')
        self.assertEqual(self.page.call_count, 2)

    def test_passed_date_uses_new_york(self):
        self.save('TSM', dict(cik=1, shares=None, earnings=dict(
            date='2027-01-14', confirmed=True, time=None, checked='2027-01-10')), days=3)
        self.assertEqual(listings.upcoming_earnings('TSM', dt.date(2027, 1, 14))['when'], '2027-01-14 뉴욕 기준')
        self.assertIsNone(listings.upcoming_earnings('TSM', dt.date(2027, 1, 15)))
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return dt.datetime(2027, 1, 14, 22, tzinfo=dt.timezone.utc).astimezone(tz)  # already January 15 in Seoul
        with patch.object(stocks.dt, 'datetime', Clock):
            events, _ = stocks.upcoming_events([dict(symbol='TSM', name='TSMC', market='NYSE')])
        self.assertEqual([e['when'] for e in events], ['2027-01-14 뉴욕 기준'])

    def test_last_report_is_kept(self):
        def load(symbol, page, today):
            self.page.side_effect = lambda path: page
            for path in (self.folder/'listing-details').glob('*.json'):
                path.write_text(json.dumps(dict(json.loads(path.read_text()), saved='2026-01-01')))
            return listings.details(symbol, today, earnings=True)['reported']
        june = PAGES['MU'].replace('last earnings date was Thursday, December 17, 2026', 'next estimated earnings date is Thursday, June 10, 2027')
        self.assertEqual(load('MU', PAGES['MU'], dt.date(2026, 12, 18)), '2026-12-17')
        for _ in range(2):  # the page now shows only the next date
            self.assertEqual(load('MU', june, dt.date(2027, 1, 20)), '2026-12-17')
        self.assertEqual(listings.past_reports('MU', dt.date(2027, 6, 10)), ['2026-12-17'])
        self.assertEqual(listings.past_reports('MU', dt.date(2027, 6, 11)), ['2026-12-17', '2027-06-10'])
        # The last date was never on a page we read, but the expected date passed.
        self.assertEqual(load('MU', june.replace('June 10', 'September 16'), dt.date(2027, 6, 20)), '2027-06-10')

    def test_failure_waits_an_hour(self):
        saved = dict(cik=1, shares=None, earnings=dict(date='2099-01-14', confirmed=False, time=None, checked='2026-12-01'))
        self.save('AAPL', saved, days=2)
        missing = urllib.error.HTTPError('', 404, '', {}, None)
        self.addCleanup(missing.close)
        with patch.object(stocks.time, 'monotonic', return_value=10) as clock:
            for error, symbol in ((OSError('offline'), 'AAPL'), (missing, 'GONE')):
                self.page.side_effect = error
                self.page.reset_mock()
                stocks.fetch_earnings(symbol)
                stocks.fetch_earnings(symbol)
                self.assertEqual(self.page.call_count, 1)
                self.assertFalse(stocks.queue_earnings([symbol]))
            self.page.side_effect = EOFError
            self.page.reset_mock()
            for _ in range(2):
                try:
                    stocks.collect_earnings('CUT')
                except EOFError:
                    pass
            self.assertEqual(self.page.call_count, 1)
            clock.return_value = 10+3600
            self.assertTrue(stocks.queue_earnings(['AAPL']))
        self.assertTrue(listings.upcoming_earnings('AAPL', self.today))

    def test_watchlist_never_downloads(self):
        watch = [dict(symbol='AAPL', name='애플', market='NASDAQ'), HYNIX, dict(symbol='005930', name='005930', market='')]
        self.enterContext(patch.object(stocks, 'named_watchlist', return_value=(watch, None)))
        client = TestClient(app)
        for _ in range(2):
            self.assertEqual(client.get('/api/watchlist/catalysts').json(), dict(catalysts=[], pending=True))
        self.assertIn('data-pending="true"', client.get('/stocks').text)
        self.page.assert_not_called()
        self.submit.assert_called_once_with(stocks.collect_earnings, 'AAPL')
        stocks.collect_earnings('AAPL')
        with patch.object(listings, 'upcoming_earnings', return_value=dict(
                date='2027-01-28', estimated=True, when='2027-01-28 (예상) 뉴욕 장 마감 후', source='출처')):
            body = client.get('/api/watchlist/catalysts').json()
            page = client.get('/stocks').text
        self.assertFalse(body['pending'])
        self.assertEqual([(e['symbol'], e['event'], e['ai']) for e in body['catalysts']], [('AAPL', '실적 발표', False)])
        self.assertIn('2027-01-28 (예상) 뉴욕 장 마감 후', page)
        self.assertIn('data-event-symbol="AAPL"', page)

    def test_stock_without_thesis(self):
        apple = dict(symbol='AAPL', name='애플', market='NASDAQ')
        with patch.object(stocks, 'find', return_value=apple), \
                patch.object(listings, 'upcoming_earnings', return_value=dict(date='2027-01-28', estimated=True, when='날짜', source='출처')):
            body = TestClient(app).get('/api/stocks/AAPL/events').json()
        self.assertEqual((len(body['events']), body['earnings']['source'], body['failed']), (1, '출처', False))
        self.page.side_effect = OSError('offline')
        with patch.object(stocks, 'find', return_value=MU):
            self.assertEqual(TestClient(app).get('/api/stocks/MU/events').json(), dict(events=[], earnings=None, failed=True))
        self.page.reset_mock()
        with patch.object(stocks, 'find', return_value=HYNIX):
            self.assertEqual(TestClient(app).get('/api/stocks/000660/events').json(), dict(events=[], earnings=None, failed=False))
        self.page.assert_not_called()


class MergeTests(unittest.TestCase):
    def rows(self, events, date='2027-01-28', watch=(MU,), related=(), today=dt.date(2026, 12, 25), symbol='MU', reported=()):
        saved = dict(catalysts=[dict(when=when, event=event, note=note) for when, event, note in events],
                     related=[dict(name=name) for name in related])
        report = dict(date=date, estimated=True, when=str(date)+' (예상) 뉴욕 기준', source='출처')
        with patch.object(thesis, 'status', return_value=dict(thesis=saved)), \
                patch.object(thesis.stock_search, 'cached_catalog', return_value=[SKHY, HYNIX]):
            return thesis.catalysts(list(watch), today, {symbol: report} if symbol and date else {}, {symbol: list(reported)})

    def test_merged(self):
        for when in ('2027-01-18', '2027-02-07 (추정)', '2027-01', '2027-01 하순 (추정)', '2027년 1월 말 (추정)', '2027년 1월 20일'):
            rows = self.rows([(when, '1분기 실적 발표', '메모')])
            self.assertEqual([(r['when'], r['event'], r['note'], r['source']) for r in rows],
                             [('2027-01-28 (예상) 뉴욕 기준', '1분기 실적 발표', '메모', '출처')], when)
        # The AI date has passed, but the report has not happened yet.
        rows = self.rows([('2027-01-20', '실적 발표', '메모')], today=dt.date(2027, 1, 22))
        self.assertEqual([r['note'] for r in rows], ['메모'])

    def test_not_merged(self):
        for when, event in (('2027-01-17', '실적 발표'), ('2027-02-08', '실적 발표'), ('2027-02', '실적 발표'), ('2027년 상반기', '실적 발표'),
                            ('2027년 (추정)', '실적 발표'), ('2027-01-28', '신제품 발표'), ('2027-01-28', '엔비디아 4분기 실적 발표')):
            rows = self.rows([(when, event, '메모')], related=('엔비디아 (NVIDIA)', ''))
            self.assertEqual({(r['event'], r['source']) for r in rows}, {('실적 발표', '출처'), (event, '')}, when)

    def test_nearest_first(self):
        rows = self.rows([('2027년 1월 초 (추정)', '투자 계획', ''), ('2026-12-31까지', '매입', ''), ('2027년 2월', '행사', ''),
                          ('언젠가', '미정', ''), ('2027년 2월 3일 (추정)', '공시', '')], date='2027-02-10')
        self.assertEqual([(r['event'], r['day']) for r in rows], [
            ('매입', '2026-12-31'), ('투자 계획', None), ('공시', '2027-02-03'), ('실적 발표', '2027-02-10'), ('행사', None), ('미정', None)])

    def test_order_within_month(self):
        whens = ['2027-01-10', '2027년 1월 초 (추정)', '2027-01-20', '2027-01 중순(추정)', '2027-01-28 (예상) 뉴욕 기준', '2027-01-31',
                 '2027년 1월 하순 (추정)', '2027-01 말', '2027년 1월 중', '2027-02-01', '날짜 미정']
        events = [(when, '행사', '') for when in whens if '예상' not in when]
        self.assertEqual([r['when'] for r in self.rows(events[::-1][:1]+events[:-1])], whens)

    def test_part_of_month_passes(self):
        early, middle, late, month = '2027년 1월 초 (추정)', '2027-01 중순', '2027년 1월 말 (추정)', '2027-01'
        for whens, today, left in (
                ((early, late), (1, 10), [early, late]), ((early, late), (1, 11), [late]),
                ((middle, month), (1, 20), [middle, month]), ((middle, month), (1, 21), [month]),
                ((late, '2027-01 하순', month), (1, 31), [late, '2027-01 하순', month]),
                ((late, '2027-01 하순', month, '언젠가'), (2, 1), ['날짜 미정'])):
            rows = self.rows([(when, '잠정실적 발표', '') for when in whens], date=None, today=dt.date(2027, *today))
            self.assertEqual([r['when'] for r in rows], left, today)

    def test_already_reported(self):
        month, late, plan = ('2027-03 초(추정)', '1분기 실적 발표', ''), ('2027-03-12 (추정)', '1분기 실적 발표', ''), ('2027-03', '행사', '')
        other = ('2027-03', '엔비디아 실적 발표', '')
        for following in (None, '2027-06-10'):
            rows = self.rows([month, late, plan, other, ('2027-04', '2분기 실적 발표', '')], date=following, related=('엔비디아',),
                             today=dt.date(2027, 3, 8), reported=['2027-03-04'])
            self.assertEqual([r['event'] for r in rows if not r['source']], ['행사', '엔비디아 실적 발표', '2분기 실적 발표'])
        rows = self.rows([month], date=None, today=dt.date(2027, 3, 8), reported=['2026-12-10'])
        self.assertEqual(len(rows), 1)

    def test_receipt_and_ordinary_share(self):
        rows = self.rows([], watch=(HYNIX, SKHY), symbol='SKHY')
        self.assertEqual([(r['symbol'], r['symbols']) for r in rows], [('SKHY', ['SKHY'])])
        rows = self.rows([('2027-01', '실적 발표', '메모')], watch=(HYNIX, SKHY), symbol='SKHY')
        self.assertEqual([(r['symbol'], r['symbols']) for r in rows], [('000660', ['000660', 'SKHY'])])
        rows = self.rows([('2027년 1월 (추정)', '실적 발표', '메모')], watch=(HYNIX,), symbol=None)
        self.assertEqual([(r['when'], r['source']) for r in rows], [('2027년 1월 (추정)', '')])


if __name__ == '__main__':
    unittest.main()
