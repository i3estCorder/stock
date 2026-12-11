import datetime as dt
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from web import app as module, stocks

APPLE=dict(symbol='AAPL',name='애플',market='NASDAQ')


class StockTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'data'/'watchlist.json'
        self.settings=[patch.object(stocks,'WATCHLIST',self.path),patch.object(stocks,'QUOTES',{}),
                       patch.object(stocks,'resolve',side_effect=lambda s:APPLE if s.upper()=='AAPL' else None),
                       patch.object(stocks.toss,'token',return_value='test')]
        for setting in self.settings:setting.start()
        self.client=TestClient(module.app)

    def tearDown(self):
        for setting in reversed(self.settings):setting.stop()
        self.tmp.cleanup()

    def test_home_and_search(self):
        self.assertEqual(self.client.get('/',follow_redirects=False).headers['location'],'/stocks')
        with patch.object(stocks,'search',return_value=[APPLE]):
            self.assertEqual(self.client.get('/api/stocks/search?q=애플').json()['stocks'],[APPLE])
        with patch.object(stocks,'search',side_effect=ValueError('down')):
            self.assertEqual(self.client.get('/api/stocks/search?q=애플').status_code,503)

    def test_pages_and_unknown_symbol(self):
        self.assertIn('저장한 종목이 없습니다',self.client.get('/stocks').text)
        self.assertIn('data-symbol="AAPL"',self.client.get('/stocks/aapl').text)
        self.assertEqual(self.client.get('/stocks/UNKNOWN').status_code,404)

    def test_watchlist_add_remove_duplicate_and_origin(self):
        for _ in range(2):self.assertEqual(self.client.put('/api/watchlist/AAPL').json(),{'symbols':['AAPL']})
        self.assertIn('애플',self.client.get('/stocks').text)
        self.assertIn('data-watched="true"',self.client.get('/stocks/AAPL').text)
        self.assertEqual(self.client.delete('/api/watchlist/AAPL',headers={'origin':'https://unrelated.invalid'}).status_code,403)
        self.assertEqual(self.client.put('/api/watchlist/UNKNOWN').status_code,404)
        self.assertEqual(self.client.delete('/api/watchlist/AAPL').json(),{'symbols':[]})

    def test_damaged_watchlist_is_not_overwritten(self):
        self.path.parent.mkdir();self.path.write_text('broken')
        self.assertEqual(self.client.put('/api/watchlist/AAPL').status_code,500)
        self.assertEqual(self.path.read_text(),'broken')
        self.assertEqual(self.client.get('/stocks').status_code,200)

    def test_quotes_are_cached_and_validated(self):
        reply={'result':[dict(symbol='AAPL',lastPrice='10.5',timestamp='2026-12-11T10:00:00+09:00',currency='USD')]}
        with patch.object(stocks.toss,'request',return_value=reply) as request:
            for _ in range(2):self.assertEqual(self.client.get('/api/quotes?symbols=AAPL').json()['quotes']['AAPL']['price'],10.5)
            self.assertEqual(request.call_count,1)
        self.assertEqual(self.client.get('/api/quotes?symbols=').status_code,400)

    def test_candles_endpoint(self):
        url='/api/stocks/AAPL/candles'
        self.assertEqual(self.client.get(url+'?interval=other').status_code,400)
        with patch.object(stocks.candles,'chart',side_effect=ValueError('private')):
            r=self.client.get(url)
        self.assertEqual(r.status_code,503);self.assertNotIn('private',r.text)
        page=self.client.get('/stocks/AAPL').text
        self.assertIn('lightweight-charts.standalone.production.js',page)
        for text in ('전체 화면','상단 지표','하단 지표','chart_registry.js','chart_settings.js','settings-options','초기화'):self.assertIn(text,page)

    def test_unfinished_new_york_session_is_excluded(self):
        at=lambda *v:dt.datetime(*v,tzinfo=stocks.NEW_YORK)
        self.assertEqual(stocks.last_session(at(2026,12,11,10,0)),dt.date(2026,12,10))
        self.assertEqual(stocks.last_session(at(2026,12,11,17,0)),dt.date(2026,12,11))
        self.assertEqual(stocks.last_session(at(2026,12,14,9,0)),dt.date(2026,12,11))

    def test_fundamentals_survive_missing_quote_and_explain_unavailable(self):
        summary=dict(years=[],scores=[],per_share_data={"raw":123})
        with patch.object(stocks.fundamentals,'load',return_value=summary),patch.object(stocks.toss,'request',side_effect=ValueError('down')):
            data=self.client.get('/api/stocks/AAPL/fundamentals').json()
        self.assertNotIn('per_share_data',data)
        self.assertIn('현재가',data['valuation']['note'])
        with patch.object(stocks.fundamentals,'load',side_effect=stocks.fundamentals.Unavailable('미지원')):
            response=self.client.get('/api/stocks/AAPL/fundamentals')
        self.assertEqual((response.status_code,response.json()['detail']),(404,'미지원'))


if __name__=='__main__':unittest.main()
