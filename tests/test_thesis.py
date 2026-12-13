from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))

from fastapi.testclient import TestClient
import thesis
from web import stocks
from web.app import app

ROOT = Path(__file__).resolve().parents[1]
BASIS = '2026-09-03'


def sample():
    return dict(position='long', conviction='medium', statement=' 근거\u2014검토\u00b7기록 ',
                pillars=['가']*3, risks=['나']*3, exits=['다'], related=[], catalysts=[], changes=[], triggers=[])


class ThesisTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        self.folder = Path(tmp)
        self.summary = dict(quarters=[dict(end=BASIS)], years=[])
        for obj, changes in [
            (thesis, dict(FOLDER=self.folder, STATES={})),
        ]:
            stack.enter_context(patch.multiple(obj, **changes))
        stack.enter_context(patch.object(stocks, 'find', return_value=dict(symbol='MU')))
        stack.enter_context(patch.object(stocks, 'quotes', return_value={'MU': {'price': 100}}))
        stack.enter_context(patch.object(thesis.fundamentals, 'load', return_value=self.summary))
        stack.enter_context(patch.object(thesis.screener, 'read', return_value={}))
        self.run_cli = stack.enter_context(patch.object(thesis.subprocess, 'run'))
        self.client = TestClient(app)

    def mock_result(self, **payload):
        self.run_cli.return_value = subprocess.CompletedProcess([], 0, json.dumps(payload), '')

    def test_related_companies(self):
        catalog = [dict(symbol=s, name=n, market='NASDAQ') for s, n in
                   [('MU', '마이크론'), ('GOOGL', '알파벳'), ('NVDA', '엔비디아')]]
        self.enterContext(patch.object(thesis.stock_search, 'cached_catalog', return_value=catalog))
        def item(symbol, name, relation='customer'):
            return dict(symbol=symbol, name=name, relation=relation, note='공시 근거')
        def save(symbol, items):
            thesis.save(symbol, dict(sample(), symbol=symbol, written=BASIS, basis=BASIS, source='ai', related=items))
        save('MU', [item('mu', '자기'), item('BAD', '알파벳'), item('googl', '중복'),
                    item('NVDA', '엔비디아'), item('', '비상장')])
        save('GOOGL', [item('MU', '마이크론', 'supplier')])
        (self.folder/'broken.json').write_text('{')
        rows = thesis.status('MU', None)['thesis']['related']
        self.assertEqual([r['symbol'] for r in rows], ['GOOGL', 'NVDA', ''])
        self.assertEqual(thesis.mentions('GOOGL'), [dict(rows[0], symbol='MU', name='마이크론', written=BASIS)])
        with patch.object(stocks, 'named_watchlist', return_value=(catalog[:2], None)):
            links = self.client.get('/api/watchlist/links').json()['links']
        self.assertEqual(len(links), 1)
        self.assertEqual([m['relation'] for m in links[0]['mentions']], ['customer', 'supplier'])
        with self.assertRaises(ValueError):
            thesis.clean(dict(sample(), related=[item('', '이름', 'unknown')]), thesis.SCHEMA)
        path = self.folder/'MU.json'
        old = json.loads(path.read_text())
        del old['related']
        path.write_text(json.dumps(old))
        self.assertEqual(thesis.read_saved(path, 'MU')['related'], [])

    def test_adr_company_links(self):
        catalog = [dict(symbol=s, name=n, market=m) for s, n, m in [
            ('MU', '마이크론', 'NASDAQ'), ('ABC', '반도체(ADR)', 'NYSE'),
            ('123456', '반도체', 'KOSDAQ'), ('XYZ', '다른 반도체(ADR)', 'NYSE')]]
        self.enterContext(patch.object(thesis.stock_search, 'cached_catalog', return_value=catalog))
        related = dict(symbol='123456', name='반도체', relation='supplier', note='공시')
        thesis.save('MU', dict(sample(), symbol='MU', written=BASIS, basis=BASIS, source='ai', related=[related]))
        aliases = thesis.company_aliases(catalog)
        self.assertEqual(aliases, {'ABC': '123456'})
        self.assertEqual(thesis.watched_symbols(['ABC'], aliases), ['ABC', '123456'])
        self.assertEqual(thesis.watched_symbols(['123456'], aliases), ['123456', 'ABC'])
        self.assertEqual(thesis.mentions('ABC')[0]['symbol'], 'MU')
        self.assertEqual(thesis.watch_links(catalog[:2])[0]['other'], '123456')

    def test_related_without_catalog(self):
        with patch.object(thesis.stock_search, 'cached_catalog', return_value=[]):
            items = [dict(name='회사', symbol=s, relation='supplier', note='근거')
                     for s in ['abc', 'ABC', 'MU', '../abc', '123456']]
            self.assertEqual([r['symbol'] for r in thesis.normalize_related('MU', items)], ['ABC', '', '123456'])

    def test_save_stale_and_corrupt(self):
        self.mock_result(structured_output=sample())
        thesis.generate('MU')
        self.assertEqual(self.run_cli.call_args.kwargs['timeout'], 600)
        self.assertIn('"price": 100', self.run_cli.call_args.kwargs['input'])
        saved = thesis.status('MU', '2026-12-03')
        self.assertTrue(saved['stale'])
        self.assertEqual(saved['thesis']['statement'], '근거-검토,기록')
        self.assertEqual([path.name for path in self.folder.iterdir()], ['MU.json'])
        (self.folder/'MU.json').write_text('{')
        result = self.client.get('/api/stocks/MU/thesis')
        self.assertEqual(result.headers['cache-control'], 'no-store')
        self.assertEqual(result.json()['error'], thesis.UNREADABLE)
        self.assertIsNone(result.json()['thesis'])

    def test_korean_prompt_includes_annual_revenue_growth_rank(self):
        self.mock_result(structured_output=sample())
        symbol = '005930'
        rows = [dict(symbol=code, sector='반도체', revenue_growth_1y=growth)
                for code, growth in [(symbol, .5), ('000001', .3), ('000002', .2), ('000003', .1), ('000004', 0)]]
        summary = dict(self.summary, source='네이버 증권', currency='KRW', portal={})
        with patch.object(thesis.naver, 'load', return_value=summary), \
                patch.object(thesis.naver, 'industry_snapshot', return_value=(dict(stocks=rows), False)):
            thesis.generate(symbol, korean=True)
        prompt = json.loads(self.run_cli.call_args.kwargs['input'].split('\n', 1)[1])
        growth = next(group for group in prompt['peers']['groups'] if group['label'] == '성장')
        metrics = {metric['key']: metric for metric in growth['metrics']}
        self.assertEqual(metrics['revenue_growth_1y']['rank'], 1)
        self.assertEqual(metrics['revenue_growth_1y']['total'], 5)
        self.assertNotIn('revenue_growth', metrics)

    def test_blank_catalyst_note_only(self):
        catalyst = dict(when='12월', event='실적 발표', note='  ')
        response = dict(sample(), catalysts=[catalyst])
        self.mock_result(structured_output=response)
        thesis.generate('MU')
        self.assertEqual(thesis.status('MU', BASIS)['thesis']['catalysts'][0]['note'], '')
        invalid = [dict(response, statement=' ')]
        invalid += [dict(response, **{key: [' ']*3}) for key in ('pillars', 'risks', 'exits')]
        invalid += [dict(response, catalysts=[dict(catalyst, **{key: ' '})]) for key in ('when', 'event')]
        for payload in invalid:
            with self.assertRaises(ValueError):
                thesis.clean(payload, thesis.SCHEMA)

    def test_corrupt_file_preserves_worker_state_and_error(self):
        (self.folder/'MU.json').write_text('{')
        for state, error, expected in [('running', None, thesis.UNREADABLE), ('failed', '작성 실패', '작성 실패')]:
            thesis.STATES['MU'] = (state, error)
            result = thesis.status('MU', BASIS)
            self.assertEqual((result['state'], result['error'], result['thesis']), (state, expected, None))

    def test_errors(self):
        for payload in [
            dict(is_error=True, structured_output=sample()), {},
            dict(structured_output=dict(sample(), position='other')),
            dict(structured_output=dict(sample(), pillars=['하나'])),
        ]:
            self.mock_result(**payload)
            with self.assertRaises(ValueError):
                thesis.generate('MU')
        for error, message in [(FileNotFoundError(), '실행 파일'), (subprocess.TimeoutExpired([], 600), '10분')]:
            self.run_cli.side_effect = error
            with self.assertRaisesRegex(ValueError, message):
                thesis.generate('MU')
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_post_origin_and_concurrency(self):
        url = '/api/stocks/MU/thesis'
        self.assertEqual(self.client.post(url, headers={'Origin': 'https://other.example'}).status_code, 403)
        with patch.object(thesis.threading, 'Thread') as thread:
            self.assertEqual(self.client.post(url).status_code, 202)
            same = self.client.post(url)
            self.assertEqual((same.status_code, same.json()['detail']), (409, '이미 작성하고 있습니다.'))
            with patch.object(stocks, 'find', return_value=dict(symbol='AAPL')):
                other = self.client.post('/api/stocks/AAPL/thesis')
            self.assertEqual((other.status_code, other.json()['detail']),
                             (409, '다른 종목(MU)을 작성하고 있습니다. 끝난 뒤 다시 눌러 주세요.'))
            self.assertFalse(thesis.start('AAPL'))
            thread.return_value.start.assert_called_once()
        self.assertEqual(self.client.get(url).json()['state'], 'running')

    def test_number_validation_and_legacy(self):
        for value in (True, False, '10', float('inf'), float('nan'), 10**500):
            with self.assertRaises(ValueError):
                thesis.clean(value, dict(type='number'))
        for value in (0, 10.5):
            self.assertEqual(thesis.clean(value, dict(type='number')), value)
        old = dict(sample(), symbol='MU', written=BASIS, basis=BASIS, source='ai')
        del old['triggers'], old['changes']
        (self.folder/'MU.json').write_text(json.dumps(old), encoding='utf-8')
        restored = thesis.status('MU', BASIS)['thesis']
        self.assertEqual((restored['triggers'], restored['changes']), ([], []))

    def test_archive_collision_retention_and_history_endpoint(self):
        for index in range(23):
            thesis.save('MU', dict(sample(), symbol='MU', written=BASIS, basis=BASIS, source='ai', statement=str(index)))
        paths = thesis.archives('MU')
        self.assertEqual(len(paths), 20)
        self.assertEqual(paths[0].name, BASIS + '-22.json')
        self.assertEqual(paths[-1].name, BASIS + '-3.json')
        paths[0].write_text('{', encoding='utf-8')
        response = self.client.get('/api/stocks/MU/thesis/history')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['statement'] for item in response.json()['history']], [str(i) for i in range(20, 1, -1)])

    def test_catalyst_calendar(self):
        events = [
            ('언젠가', '미정'), ('2026-11 (추정)', '지난달'), ('2026-12-12', '어제'),
            ('2027-01-10', '내년'), ('2026-12 하순 (추정)', '이번 달'), ('2026-12-13', '오늘'),
        ]
        thesis.save('MU', dict(sample(), symbol='MU', written=BASIS, basis=BASIS, source='ai',
                               catalysts=[dict(when=when, event=event, note='') for when, event in events[:5]]))
        listed = [dict(symbol='MU', name='마이크론')]
        rows = thesis.catalysts(listed, thesis.date(2026, 12, 13))
        self.assertEqual([item['event'] for item in rows], ['이번 달', '내년', '미정'])
        self.assertTrue(rows[0]['estimated'])
        self.assertEqual(rows[-1]['when'], '날짜 미정')
        with patch.object(stocks, 'named_watchlist', return_value=(listed, None)), \
                patch.object(thesis, 'catalysts', return_value=rows):
            self.assertEqual(self.client.get('/api/watchlist/catalysts').json(), dict(catalysts=rows))
            self.assertIn('다가오는 일정', self.client.get('/stocks').text)

    def test_unavailable(self):
        with patch.object(thesis.fundamentals, 'load', side_effect=thesis.fundamentals.Unavailable('자료 없음')):
            self.assertEqual(self.client.post('/api/stocks/MU/thesis').status_code, 404)

    def test_ui(self):
        subprocess.run(['node', str(ROOT/'tests/thesis_ui.js')], check=True)
