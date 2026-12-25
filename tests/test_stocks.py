import datetime as dt
import json
import subprocess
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
        self.settings=[patch.object(stocks,'WATCHLIST',self.path),
                       patch.object(stocks,'CONDITIONS',self.path.with_name('screener_conditions.json')),patch.object(stocks,'QUOTES',{}),
                       patch.object(stocks,'resolve',side_effect=lambda s:APPLE if s.upper()=='AAPL' else None),
                       patch.object(stocks,'queue_earnings',return_value=False),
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

    def test_stock_pdf_export(self):
        page = self.client.get('/stocks/AAPL').text
        self.assertIn('<button type="button" class="secondary" id="export-pdf">PDF로 저장</button>', page)
        subprocess.run(['node', 'tests/stock_pdf_ui.js'], cwd=Path(__file__).resolve().parents[1], check=True)

    def test_key_figures(self):
        page = self.client.get('/stocks/AAPL').text
        for name in ('revenue', 'net_income', 'eps'):
            self.assertIn(f'id="fact-{name}"', page)
        subprocess.run(['node', 'tests/key_figures_ui.js'], cwd=Path(__file__).resolve().parents[1], check=True)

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

    def test_watchlist_notes(self):
        self.path.parent.mkdir()
        self.path.write_text('{"symbols":["AAPL"]}')
        url = '/api/watchlist/AAPL/note'
        for price in (120, 180, None):
            memo = '애플' if price else ''
            response = self.client.put(url, json=dict(target=price, memo=' '+memo+' '))
            self.assertEqual(response.json(), dict(target=price, memo=memo))
            notes = json.loads(self.path.read_text())['notes']
            self.assertEqual(notes, {'AAPL': response.json()} if price else {})
        for price, memo in [(0,''), (-1,''), (1e7,''), (True,''), ('1',''), (1,'a'*201), (1,'a\n'), (1,None)]:
            self.assertEqual(self.client.put(url, json=dict(target=price, memo=memo)).status_code, 400)
        self.assertEqual(self.client.put(url, headers={'origin':'https://foreign.invalid'}).status_code, 403)
        self.client.put(url, json=dict(target=None, memo='메모'))
        self.client.delete('/api/watchlist/AAPL')
        self.assertEqual(json.loads(self.path.read_text())['notes'], {})
        self.assertEqual(self.client.put(url, json=dict(target=10, memo='')).status_code, 404)
        self.path.write_text('broken')
        self.assertEqual(self.client.put(url, json=dict(target=10, memo='')).status_code, 500)
        self.assertEqual(self.path.read_text(), 'broken')

    def dashboard_fixture(self, symbols, members):
        self.path.parent.mkdir()
        self.path.write_text(json.dumps(dict(symbols=symbols, notes={'AAPL':dict(target=100,memo='관심')})))
        day = dt.date(2026, 12, 11)
        self.enterContext(patch.object(stocks.screener, 'TECHNICAL_CACHE', self.path.parent/'technical'))
        self.enterContext(patch.object(stocks, 'last_session', return_value=day))
        self.enterContext(patch.object(stocks, 'TECH_PACE', return_value=None))
        self.enterContext(patch.object(stocks, 'TECH_FAILURES', {}))
        self.enterContext(patch.object(stocks.screener, 'read', return_value=dict(stocks=members, requested_session=str(day))))
        self.live = self.enterContext(patch.object(stocks, 'quotes', return_value={
            symbol:dict(price=110, time='2026-12-12T01:00:00Z') for symbol in symbols}))
        candles = [dict(timestamp=str(day-dt.timedelta(days=100-i)), closePrice=i+1,
                        highPrice=i+2, lowPrice=i+1, volume=1) for i in range(101)]
        return self.enterContext(patch.object(stocks.toss, 'fetch', return_value=(candles, 1)))

    def test_dashboard_member(self):
        self.dashboard_fixture(['AAPL'], [dict(symbol='AAPL', per=22, rsi=60, growth=75)])
        stocks.screener.fetch_technicals('AAPL', stocks.last_session(), lambda: None)
        response = self.client.get('/api/watchlist/dashboard')
        self.assertEqual(response.headers['cache-control'], 'no-store')
        item = response.json()['stocks'][0]
        self.assertEqual((item['per'], item['rsi'], item['growth'], item['memo']), (22,60,75,'관심'))
        self.assertEqual(item['spark'], list(range(39,102)))
        self.assertEqual(item['previous_close'], 100)
        self.assertAlmostEqual(item['change'], .1)
        self.assertAlmostEqual(item['target_gap'], .1)
        self.live.side_effect = OSError()
        response = self.client.get('/api/watchlist/dashboard')
        self.assertEqual(response.status_code, 200)
        self.assertIn('quote_error', response.json())
        self.assertIsNone(response.json()['stocks'][0]['price'])

    def test_partial_member_uses_missing_technical_fields_only(self):
        member = dict(symbol='AAPL', per=17, growth=None, rsi=None, high52_gap=0, return_1m=None, technical_date=None)
        self.dashboard_fixture(['AAPL'], [member])
        item = self.client.get('/api/watchlist/dashboard').json()['stocks'][0]
        self.assertEqual((item['per'], item['growth'], item['high52_gap']), (17, None, 0))
        self.assertEqual(item['technical_date'], '2026-12-11')
        self.assertIsNotNone(item['rsi'])
        self.assertIsNotNone(item['return_1m'])
        self.assertIsNone(member['rsi'])

    def test_member_refills_old_or_empty_closes(self):
        fetch = self.dashboard_fixture(['AAPL'], [dict(symbol='AAPL', rsi=42, per=17)])
        path = stocks.screener.technical_path('AAPL')
        path.parent.mkdir()
        for version in (1, 2):
            path.write_text(json.dumps(dict(version=version, session='2026-12-11',
                                            metrics=dict(technical_date='2026-12-11'), closes=[])))
            for _ in range(2):
                item = self.client.get('/api/watchlist/dashboard').json()['stocks'][0]
                self.assertEqual((item['rsi'], item['per'], len(item['spark'])), (42, 17, 63))
                self.assertAlmostEqual(item['change'], .1)
            self.assertEqual(fetch.call_count, version)
            self.assertEqual(json.loads(path.read_text())['version'], 2)

    def test_dashboard_on_demand(self):
        fetch = self.dashboard_fixture(['AAPL','B','C','D','E','F'], [])
        url = '/api/watchlist/dashboard'
        items = self.client.get(url).json()['stocks']
        self.assertEqual(fetch.call_count, 5)
        self.assertTrue(items[-1]['pending'])
        self.assertIsNone(items[0]['per'])
        self.assertIsNotNone(items[0]['rsi'])
        self.assertEqual(len(items[0]['spark']), 63)
        self.assertFalse(self.client.get(url).json()['stocks'][-1]['pending'])
        self.client.get(url)
        self.assertEqual(fetch.call_count, 6)

    def test_dashboard_failed_fetch(self):
        fetch = self.dashboard_fixture(['AAPL'], [])
        fetch.side_effect = OSError()
        for _ in range(2):
            item = self.client.get('/api/watchlist/dashboard').json()['stocks'][0]
            self.assertTrue(item['note'])
            self.assertIsNone(item['rsi'])
        self.assertEqual(fetch.call_count, 1)

    def test_watchlist_ui(self):
        subprocess.run(['node', 'tests/watchlist_ui.js'], cwd=Path(__file__).resolve().parents[1], check=True)

    def test_compare_validation_and_navigation(self):
        url = '/api/compare?symbols='
        self.assertEqual(self.client.get(url).status_code, 400)
        self.assertEqual(self.client.get(url+'A,B,C,D,E,F').status_code, 400)
        unknown = self.client.get(url+'bad')
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(unknown.json()['detail'], 'BAD 종목을 찾지 못했습니다.')
        self.assertIn('href="/compare" aria-current="page"', self.client.get('/compare').text)

    def test_compare_members_and_suggestions(self):
        members = [dict(symbol='AAPL', industry='Tech', per=15, rsi=None, growth=0),
                   dict(symbol='B', name='B', industry='Tech', market_cap=5),
                   dict(symbol='C', name='C', industry='Tech', market_cap=10)]
        self.dashboard_fixture(['AAPL'], members)
        with patch.object(stocks.fundamentals, 'CACHE', self.path.parent/'sec'), \
             patch.object(stocks.fundamentals, 'find_cik', side_effect=AssertionError):
            response = self.client.get('/api/compare?symbols=aapl,AAPL')
        self.assertEqual(response.headers['cache-control'], 'no-store')
        data = response.json()
        self.assertEqual([s['symbol'] for s in data['suggestions']], ['C','B'])
        self.assertEqual(len(data['stocks']), 1)
        item = data['stocks'][0]
        self.assertEqual(item['years'], [])
        self.assertEqual(item['values']['per'], 15)
        self.assertIsNotNone(item['values']['rsi'])
        self.assertEqual(set(item['values']), set(stocks.screener.FIELDS))
        self.assertEqual(item['ranks'], {})
        self.assertEqual(len(item['closes']), 101)

    def test_compare_member_reads_stored_years_without_download(self):
        self.dashboard_fixture(['AAPL'], [dict(symbol='AAPL', per=15)])
        cache = self.path.parent/'sec'
        path = cache/f'facts-v{stocks.fundamentals.VERSION}'/'AAPL.json'
        years = [dict(end=f'{year}-12-31', revenue=year, net_income=10) for year in range(2019, 2025)]
        stocks.fundamentals.write_cache(path, dict(saved='2025-01-01', data=dict(years=years)))
        with patch.object(stocks.fundamentals, 'CACHE', cache), patch.object(stocks.fundamentals, 'find_cik', side_effect=AssertionError):
            stock = self.client.get('/api/compare?symbols=AAPL').json()['stocks'][0]
        self.assertEqual(stock['years'], years[-5:])
        self.assertEqual(stock['currency'], 'USD')

    def test_compare_outside_and_unavailable(self):
        self.dashboard_fixture([], [])
        year = dict(end='2025-12-31', revenue=100, net_income=10)
        summary = dict(years=[year], currency='EUR', scores=[], diluted_shares=10)
        def batch(path, names, token):
            self.assertEqual(names, ['B','AAPL'])
            return {s: dict(lastPrice=20, currency='USD', sharesOutstanding=10, securityType='STOCK') for s in names}
        with patch.object(stocks, 'resolve', side_effect=lambda s: dict(APPLE, symbol=s)), \
             patch.object(stocks.screener, 'batches', side_effect=batch) as batches, \
             patch.object(stocks.fundamentals, 'load', side_effect=[summary, stocks.fundamentals.Unavailable('자료 없음')]):
            data = self.client.get('/api/compare?symbols=b,aapl,B').json()
        self.assertEqual([call.args[0] for call in batches.call_args_list], ['prices','stocks'])
        first, second = data['stocks']
        self.assertEqual((first['symbol'], first['currency'], first['years']), ('B','EUR',[year]))
        self.assertEqual(first['values']['net_margin'], .1)
        self.assertEqual(second['note'], '자료 없음')
        self.assertIsNone(second['values']['per'])
        self.assertIsNotNone(second['values']['rsi'])

    def test_compare_ui(self):
        subprocess.run(['node', 'tests/compare_ui.js'], cwd=Path(__file__).resolve().parents[1], check=True)

    def test_conditions_crud(self):
        url = '/api/screener/conditions'
        self.assertEqual(self.client.get(url).json(), {'conditions': []})
        for name, query in [(' 기술 ', '?per_min=2'), ('배당', 'index=SP500'), ('기술', 'per_max=5')]:
            response = self.client.put(url, json=dict(name=name, query=query))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
        items = [dict(name='기술', query='per_max=5'), dict(name='배당', query='index=SP500')]
        self.assertEqual(response.json()['conditions'], items)
        self.assertEqual(self.client.get(url).json()['conditions'], items)
        self.assertIn('기술', stocks.CONDITIONS.read_text(encoding='utf-8'))
        for name in (' 기술 ', '미등록'):
            self.assertEqual(self.client.delete(url, params=dict(name=name)).json()['conditions'], items[1:])

    def test_conditions_validation(self):
        url = '/api/screener/conditions'
        for name in ('', 'a'*31, 'a\x01b', None):
            self.assertEqual(self.client.put(url, json=dict(name=name, query='per_min=1')).status_code, 400)
        for query in ('unknown=1', 'per_min=no', 'per_min=NaN', 'per_max=inf', 'index=bad', 'sort=per',
                      'per_min=1&group=bad', 'per_min=1&sort=bad', 'per_min=1&order=bad',
                      'sector='+'x'*101, 'x'*2001, 'per_min=1&per_min=2', None):
            with self.subTest(query=query):
                self.assertEqual(self.client.put(url, json=dict(name='조건', query=query)).status_code, 400)
        for content in ('', '{', '[]', '{}'):
            self.assertEqual(self.client.put(url, content=content).status_code, 400)

    def test_conditions_limit_and_origin(self):
        url = '/api/screener/conditions'
        for i in range(30):
            self.assertEqual(self.client.put(url, json=dict(name=str(i), query='per_min=1')).status_code, 200)
        self.assertEqual(self.client.put(url, json=dict(name='30', query='per_min=1')).status_code, 409)
        self.assertEqual(self.client.put(url, json=dict(name='0', query='per_min=2')).status_code, 200)
        for method in ('put', 'delete'):
            self.assertEqual(self.client.request(method, url, headers={'origin':'https://foreign.invalid'}).status_code, 403)

    def test_damaged_conditions(self):
        url = '/api/screener/conditions'
        stocks.CONDITIONS.parent.mkdir()
        for content in ('broken', '{"conditions":{}}'):
            stocks.CONDITIONS.write_text(content)
            self.assertEqual(self.client.get(url).status_code, 500)
            self.assertEqual(self.client.put(url, json=dict(name='조건', query='per_min=1')).status_code, 500)
            self.assertEqual(stocks.CONDITIONS.read_text(), content)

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
        with patch.object(stocks.candles,'chart',return_value=dict(points=[])),patch.object(stocks,'last_session',return_value=dt.date(2026,12,24)) as session:
            self.assertEqual(self.client.get(url).json()['completed'],'2026-12-24')
        session.assert_called_once_with(korean=False)
        page=self.client.get('/stocks/AAPL').text
        self.assertIn('id="overheat"',page)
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
