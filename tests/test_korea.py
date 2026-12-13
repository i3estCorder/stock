import datetime as dt
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import candles
import checkup
import dart
import fundamentals
import naver
import stock_search
import toss_api as toss
from fastapi.testclient import TestClient
from web import stocks
from web.app import app


class KoreaTests(unittest.TestCase):
    def test_catalog_and_search(self):
        def request(path, **kwargs):
            if 'market=KOSPI&' in path:
                return {'result': [dict(symbol='005930', name='삼성전자', securityType='STOCK', isCommonShare=True),
                                   dict(symbol='005935', name='삼성전자우', securityType='STOCK', isCommonShare=False),
                                   dict(symbol='ETF', name='삼성 ETF', securityType='ETF')]}
            if 'market=KOSDAQ&' in path:
                return {'result': [dict(symbol='0001A0', name='예시', securityType='STOCK')]}
            return {'result': []}
        with tempfile.TemporaryDirectory() as temp, patch.object(stock_search, 'CACHE', Path(temp)/'stocks.json'), \
                patch.object(toss, 'token', return_value='test'), patch.object(toss, 'request', side_effect=request) as fetch, \
                patch.object(stock_search.time, 'sleep'), patch.object(naver, 'market_caps', return_value={}):
            result = stock_search.search('삼성')
            self.assertEqual([stock['symbol'] for stock in result], ['005930', '005935'])
            self.assertEqual(result[0]['market_label'], '코스피')
            self.assertTrue(stock_search.is_korean(stock_search.resolve('0001a0')))
            self.assertEqual(stock_search.search('005930')[0]['name'], '삼성전자')
            self.assertEqual(stock_search.search('삼성', us_only=True), [])
            self.assertEqual(fetch.call_count, 5)

    def test_korea_completion_and_last_available_candle(self):
        def session(day, hour, minute=0):
            return toss.last_session(dt.datetime(2026, 12, day, hour, minute, tzinfo=toss.KST), korean=True)
        self.assertEqual(session(11, 15, 59), dt.date(2026, 12, 10))
        self.assertEqual(session(11, 16), dt.date(2026, 12, 11))
        self.assertEqual(session(13, 18), dt.date(2026, 12, 11))
        self.assertEqual(dart.end(2026, 1, 3), dt.date(2025, 6, 30))
        rows = [dict(timestamp=f'2026-12-{day:02}T15:00:00Z', currency='KRW', openPrice=10,
                     highPrice=12, lowPrice=9, closePrice=11, volume=10) for day in (8, 9, 10)]
        with patch.object(candles, 'load', return_value=(rows, False)), \
                patch.object(toss, 'last_session', return_value=dt.date(2026, 12, 10)):
            result = candles.chart('005930', '1d', False)
        self.assertEqual(result['session'], '2026-12-10')
        self.assertEqual([point['time'] for point in result['points']], ['2026-12-09', '2026-12-10'])

    def test_dart_fixture_and_cache(self):
        fixture = json.loads((ROOT/'tests/fixtures/dart_samsung.json').read_text())
        archive = io.BytesIO()
        with ZipFile(archive, 'w') as zipped:
            zipped.writestr('CORPCODE.xml', '<result><list><corp_code>00126380</corp_code>'
                            '<corp_name>삼성전자</corp_name><stock_code>005930</stock_code></list></result>')
        scopes = []
        def download(endpoint, key, **params):
            self.assertEqual(key, 'fixture-key')
            if endpoint == 'corpCode.xml':
                return archive.getvalue()
            if endpoint == 'company.json':
                return json.dumps(dict(status='000', acc_mt='12'))
            if endpoint == 'stockTotqySttus.json':
                return json.dumps(fixture['shares'])
            scopes.append(params['fs_div'])
            return json.dumps({'status': '013'} if params['fs_div'] == 'CFS' else fixture[params['reprt_code']])
        aggregate = dart.aggregate
        def collect(key, code, company, _today):
            return aggregate(key, code, company, dt.date(2026, 12, 13))
        with tempfile.TemporaryDirectory() as temp, patch.object(dart, 'CACHE', Path(temp)), \
                patch.object(dart, 'aggregate', side_effect=collect), \
                patch.dict(dart.os.environ, {'DART_API_KEY': 'fixture-key'}), \
                patch.object(dart, 'download', side_effect=download) as fetch:
            data = dart.load('005930')
            calls = fetch.call_count
            self.assertEqual(dart.load('005930'), data)
            self.assertEqual(fetch.call_count, calls)
            self.assertEqual(dart.load('005930', cache_only=True), data)
            path = Path(temp)/'00126380.json'
            original = json.loads(path.read_text())
            original['saved'] = '2000-01-01'
            path.write_text(json.dumps(original))
            with patch.object(dart, 'aggregate', side_effect=ValueError('DART 실패')):
                self.assertEqual(dart.load('005930'), data)
            self.assertEqual(json.loads(path.read_text())['saved'], '2000-01-01')
        self.assertEqual(scopes[::2], ['CFS'] * (len(scopes)//2))
        self.assertEqual(scopes[1::2], ['OFS'] * (len(scopes)//2))
        self.assertEqual((data['currency'], len(data['years']), data['years'][-1]['free_cash']), ('KRW', 5, 51))
        self.assertEqual([item['revenue'] for item in data['quarters'][-7:-3]], [75, 80, 95, 100])
        self.assertEqual(data['shares'], 1000)
        self.assertEqual(data['net_income_ttm']['value'], 50)
        self.assertEqual(dart.valuation(data, 10)['per'], 200)

    def test_march_fiscal_year_report_and_share_requests(self):
        fixture = json.loads((ROOT/'tests/fixtures/dart_march.json').read_text())
        company_code = '00126380'
        def download(endpoint, key, **params):
            if endpoint == 'company.json':
                return json.dumps(fixture['company'])
            if endpoint == 'stockTotqySttus.json':
                self.assertEqual((params['bsns_year'], params['reprt_code']), (2026, '11012'))
                return json.dumps(dict(status='013'))
            report = params['reprt_code']
            if params['bsns_year'] == fixture['business_year'] and report in fixture:
                return json.dumps(fixture[report])
            return json.dumps(dict(status='013'))
        with patch.object(dart, 'download', side_effect=download):
            result = dart.aggregate('fixture-key', company_code, '3월 결산 회사', dt.date.fromisoformat(fixture['today']))
        self.assertEqual([(row['end'], row['revenue']) for row in result['quarters']],
                         [('2025-06-30', 100), ('2025-09-30', 120)])

    def test_watchlist_target_validation_uses_market_currency(self):
        client = TestClient(app)
        for market, unit in [('KOSPI', '원'), ('NASDAQ', '달러')]:
            with patch.object(stocks, 'resolve', return_value=dict(market=market)):
                response = client.put('/api/watchlist/005930/note', json=dict(target=0, memo=''))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()['detail'], f'목표가는 0보다 크고 1천만 {unit} 미만이어야 합니다.')

    def test_no_key_keeps_detail_available(self):
        stock = dict(symbol='005930', name='삼성전자', market='KOSPI', market_label='코스피')
        with patch.dict(dart.os.environ, {'DART_API_KEY': ''}), patch.object(toss, 'read_env', return_value={}), \
                patch.object(stocks, 'resolve', return_value=stock), patch.object(stocks, 'watched', return_value=[]), \
                patch.object(dart, 'download') as fetch, \
                patch.object(naver, 'portal', return_value={'integration': {'per': 5.64}}), \
                patch.object(stocks.thesis, 'start_with_conflict', return_value=None):
            with self.assertRaisesRegex(fundamentals.Unavailable, 'DART_API_KEY'):
                dart.load('005930')
            client = TestClient(app)
            response = client.get('/stocks/005930')
            self.assertEqual(response.status_code, 200)
            self.assertIn('id="quarters-description"', response.text)
            self.assertNotIn('최근 8개 분기입니다.', response.text)
            self.assertNotIn('같은 섹터의 스크리너 종목 안에서', response.text)
            self.assertIn('원화 참고 가격', response.text)
            self.assertIn('네이버 증권(비공식)', response.text.split('<footer>')[1].split('</footer>')[0])
            self.assertEqual(client.get('/api/stocks/005930/fundamentals').json()['valuation']['per'], 5.64)
            self.assertEqual(client.post('/api/stocks/005930/thesis').status_code, 202)
            self.assertEqual(client.get('/api/compare?symbols=005930').status_code, 400)
            fetch.assert_not_called()

    def test_krw_checkup_and_format(self):
        data = dict(currency='KRW', quarters=[dict(end='2026-06-30', revenue=1e12),
                                               dict(end='2026-09-30', revenue=2e12)],
                    years=[dict(free_cash=1.25e11)])
        report = checkup.checks(data, None)
        self.assertIn('2.0조원', report['items'][0]['value'])
        self.assertIn('1,250억원', report['items'][-1]['value'])
        trigger = dict(metric='revenue', value=25000, op='below', text='매출 감소')
        self.assertEqual(checkup.triggers(data, [trigger], None, None)[0]['status'], 'bad')
        subprocess.run(['node', 'tests/korea_ui.js'], cwd=ROOT, check=True)
