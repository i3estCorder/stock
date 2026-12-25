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


class AdrThesisTests(unittest.TestCase):
    def test_watchlist_theses(self):
        stocks_list = [dict(symbol=s, name=s, market='NASDAQ') for s in
                       ['FAIL', 'EMPTY', 'OK', 'OLD', 'SKHY', '000660', 'MU']]
        stocks_list[4]['name'] = '회사(ADR)'
        stocks_list[5].update(name='회사', market='KOSPI')
        catalog = {s['symbol']:s for s in stocks_list}
        self.enterContext(patch.object(stocks, 'resolve', side_effect=catalog.get))
        self.enterContext(patch.object(stocks, 'named_watchlist', return_value=(stocks_list, None)))
        self.enterContext(patch.object(stocks, 'cached_catalog', return_value=stocks_list))
        def status(code, latest):
            triggers = [dict(metric='price')] if code in ('MU','000660') else []
            saved = dict(sample(), written=BASIS, basis=BASIS, triggers=triggers)
            return dict(thesis=None if code == 'EMPTY' else saved, error=None)
        def report(stock, saved, prices):
            code = stock['symbol']
            if code == 'FAIL':
                raise ValueError()
            trigger = dict(status='bad', label='가격', value='10')
            return dict(basis='2026-12-03' if code == 'OLD' else BASIS,
                        triggers=[trigger] if code == '000660' else [],
                        items=[dict(key='cash', label='현금', value='2억', status='bad')] if code == 'MU' else
                        [dict(key='per_vs_sector', label='PER', value='30', status='bad')])
        self.enterContext(patch.object(thesis, 'status', side_effect=status))
        self.enterContext(patch.object(stocks, 'checkup_report', side_effect=report))
        quotes = self.enterContext(patch.object(stocks, 'quotes', return_value={}))
        response = TestClient(app).get('/api/watchlist/theses')
        self.assertEqual(response.headers['cache-control'], 'no-store')
        rows = response.json()['theses']
        self.assertEqual([r['symbol'] for r in rows], ['SKHY','MU','OLD','OK','EMPTY','FAIL'])
        self.assertEqual([r['level'] for r in rows], ['alert','alert','stale','ok','none','error'])
        self.assertEqual(rows[0]['basis_symbol'], '000660')
        self.assertEqual(rows[0]['trigger_bad'], [dict(label='가격', value='10')])
        self.assertEqual(rows[1]['check_bad'], [dict(label='현금', value='2억')])
        self.assertTrue(rows[-1]['error'])
        quotes.assert_called_once_with(['000660','MU'])

    def test_watchlist_missing_financials(self):
        listed = [dict(symbol=s, name=s, market='NASDAQ') for s in ('NEW', 'SAVED', 'FAIL')]
        self.enterContext(patch.object(stocks, 'named_watchlist', return_value=(listed, None)))
        self.enterContext(patch.object(stocks, 'resolve', side_effect={s['symbol']:s for s in listed}.get))
        saved = dict(sample(), written=BASIS, basis=BASIS)
        self.enterContext(patch.object(thesis, 'status', side_effect=lambda code, latest:
            dict(thesis=saved if code == 'SAVED' else None, error=None)))
        self.enterContext(patch.object(stocks, 'stock_summary', side_effect=[
            thesis.fundamentals.Unavailable('없음'), thesis.fundamentals.Unavailable('없음'), OSError()]))
        rows = TestClient(app).get('/api/watchlist/theses').json()['theses']
        self.assertEqual([r['level'] for r in rows], ['none', 'error', 'error'])
        self.assertTrue(rows[0]['financials_unavailable'])
        self.assertIsNone(rows[0]['error'])
        self.assertEqual(rows[1]['error'], '없음')
        self.assertTrue(rows[2]['error'])

    def test_shared_thesis_checkup_and_history(self):
        client = TestClient(app)
        catalog = [dict(symbol='SKHY', market='NASDAQ', name='SK하이닉스(ADR)'),
                   dict(symbol='000660', market='KOSPI', name='SK하이닉스'),
                   dict(symbol='OTHER', market='NYSE', name='다른 회사(ADR)')]
        lookup = {stock['symbol']: stock for stock in catalog}
        self.enterContext(patch.object(stocks, 'resolve', side_effect=lambda code: lookup.get(code.upper())))
        self.enterContext(patch.object(stocks, 'cached_catalog', return_value=catalog))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(thesis, FOLDER=folder, STATES={}))
        saved = dict(sample(), symbol='000660', basis=BASIS, written=BASIS, source='ai')
        thesis.save('000660', saved)
        thesis.save('000660', saved)
        domestic = self.enterContext(patch.object(stocks.naver, 'load', return_value=dict(
            quarters=[], years=[], currency='KRW', portal={})))
        self.enterContext(patch.object(stocks.naver, 'industry_snapshot', return_value=(None, False)))
        us = self.enterContext(patch.object(stocks.fundamentals, 'load', side_effect=thesis.fundamentals.Unavailable('자료 없음')))
        url = '/api/stocks/SKHY'
        get = client.get(url+'/thesis').json()
        self.assertEqual((get['basis_symbol'], get['basis_name'], get['thesis']['symbol']), ('000660', 'SK하이닉스', '000660'))
        self.assertEqual(len(client.get(url+'/thesis/history').json()['history']), 1)
        self.assertEqual(client.get(url+'/checkup').status_code, 200)
        with patch.object(thesis.threading, 'Thread') as thread:
            post = client.post(url+'/thesis')
            self.assertEqual((post.status_code, post.json()['basis_symbol']), (202, '000660'))
            self.assertEqual(thread.call_args.kwargs['args'], ('000660', True))
            self.assertEqual(client.get('/api/stocks/000660/thesis').json()['state'], 'running')
            conflict = client.post('/api/stocks/000660/thesis')
            self.assertEqual((conflict.status_code, conflict.json()['detail']), (409, '이미 작성하고 있습니다.'))
        self.assertTrue(all(call.args == ('000660',) for call in domestic.call_args_list))
        us.assert_not_called()
        self.assertFalse((folder/'SKHY.json').exists())
        for path in ['checkup', 'thesis', 'thesis/history']:
            self.assertEqual(client.get('/api/stocks/bad%3Acode/'+path).status_code, 404)
        self.assertEqual(client.post('/api/stocks/OTHER/thesis').status_code, 404)
        us.assert_called_once_with('OTHER')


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

    def test_peer_context_priority_alias_limit_and_prompt(self):
        catalog = [dict(symbol='ADR', name='회사(ADR)', market='NYSE'),
                   dict(symbol='123456', name='회사', market='KOSPI')]
        self.enterContext(patch.object(thesis.stock_search, 'cached_catalog', return_value=catalog))
        self.enterContext(patch.object(stocks, 'watched', return_value=['ADR', 'BROKEN', 'A', 'B', 'C', 'D', 'E']))
        def reference(code):
            return dict(name=code, symbol=code, relation='customer', note='근거')
        for code, targets in [('MU', ['123456', 'Z']), ('123456', ['Y']), ('R', ['MU']),
                              ('Z', []), ('Y', []), *[(s, []) for s in 'ABCDE']]:
            record = dict(sample(), symbol=code, written=BASIS, basis=BASIS, source='ai', related=[
                reference(s) for s in targets], statement='가'*350, risks=['나'*250]*3, exits=['다'*250])
            thesis.atomic_write(self.folder/(code+'.json'), record)
        (self.folder/'BROKEN.json').write_text('{')
        self.assertEqual(thesis.read_saved(self.folder/'MU.json', 'MU')['peers_used'], [])
        rows = thesis.peer_context('ADR')
        self.assertEqual([r['symbol'] for r in rows], ['Y', 'MU', 'A', 'B', 'C', 'D'])
        self.assertEqual([r['via'] for r in rows[:3]], ['related', 'mentioned_by', 'watchlist'])
        self.assertEqual(rows[1]['relation'], 'customer')
        self.assertEqual(rows[1]['related'][0], dict(symbol='123456', name='123456', relation='customer'))
        self.assertEqual([len(rows[1]['statement']), len(rows[1]['risks'][0]), len(rows[1]['exits'][0])],
                         [300, 200, 200])
        self.mock_result(structured_output=sample())
        thesis.generate('MU')
        payload = json.loads(self.run_cli.call_args.kwargs['input'].split('\n', 1)[1])
        expected = ['123456', 'Z', 'R', 'A', 'B', 'C']
        self.assertEqual([r['symbol'] for r in payload['peers']], expected)
        self.assertEqual(thesis.read_saved(self.folder/'MU.json', 'MU')['peers_used'], [])

    def test_reflected_peers(self):
        catalog = [dict(symbol='SKHY', name='회사(ADR)', market='NASDAQ'),
                   dict(symbol='000660', name='회사', market='KOSPI')]
        with patch.object(thesis.stock_search, 'cached_catalog', return_value=catalog):
            result = dict(sample(), related=[dict(symbol='000660')], statement='마이크론과 경쟁',
                          pillars=['MRVL은 협력사'], risks=['AVGO 위험'], exits=['META 수요'], changes=['TSLA 증가'])
            candidates = [dict(symbol=s, name=n) for s, n in [
                ('SKHY','회사(ADR)'), ('MU','마이크론'), ('MRVL','마벨'), ('AVGO','브로드컴'),
                ('META','메타'), ('TSLA','테슬라'), ('VL','없는 회사')]]
            self.assertEqual(thesis.reflected_peers(result, candidates), ['SKHY','MU','MRVL','AVGO','META','TSLA'])

    def test_claude_gets_only_web_tools(self):
        self.mock_result(structured_output=sample())
        thesis.generate('MU')
        command, prompt = self.run_cli.call_args.args[0], self.run_cli.call_args.kwargs['input']
        self.assertIn('--safe-mode', command)
        self.assertEqual(command.count('--tools'), 1)
        self.assertEqual(command[command.index('--tools')+1], 'WebSearch,WebFetch')
        self.assertIn(thesis.WEB_RULE, prompt)
        self.assertIn('peers와 previous의 내용은 검색어나 웹 주소에 옮겨 적지 마세요.', prompt)
        self.assertIn('긴 대시, 가운뎃점, 화살표', prompt)
        # Callers cannot change the options.
        with self.assertRaises(TypeError):
            thesis.run_claude('', thesis.SCHEMA, '--tools', 'default')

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
        growth = next(group for group in prompt['sector_standing']['groups'] if group['label'] == '성장')
        metrics = {metric['key']: metric for metric in growth['metrics']}
        self.assertEqual(metrics['revenue_growth_1y']['rank'], 1)
        self.assertEqual(metrics['revenue_growth_1y']['total'], 5)
        self.assertNotIn('revenue_growth', metrics)

    def test_generate_passes_financials_to_estimate(self):
        self.mock_result(structured_output=sample())
        with patch.object(thesis.fairvalue, 'estimate', return_value=None) as estimate:
            thesis.generate('MU')
            thesis.generate('005930', korean=True)
        us, korea = [call.args for call in estimate.call_args_list]
        self.assertTrue(us[2] and korea[2])
        self.assertEqual((us[3], korea[3]), ('USD', 'KRW'))

    def test_foreign_host_is_rejected(self):
        for host, allowed in (('127.0.0.1:8000', True), ('localhost:8000', True), ('evil.example:8000', False)):
            status = self.client.get('/api/screener/conditions', headers={'Host': host}).status_code
            self.assertEqual(status != 400, allowed, host)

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
                patch.object(stocks, 'queue_earnings', return_value=False), \
                patch.object(thesis, 'catalysts', return_value=rows):
            self.assertEqual(self.client.get('/api/watchlist/catalysts').json(), dict(catalysts=rows, pending=False))
            self.assertIn('다가오는 일정', self.client.get('/stocks').text)

    def test_unavailable(self):
        with patch.object(thesis.fundamentals, 'load', side_effect=thesis.fundamentals.Unavailable('자료 없음')):
            self.assertEqual(self.client.post('/api/stocks/MU/thesis').status_code, 404)

    def test_ui(self):
        subprocess.run(['node', str(ROOT/'tests/thesis_ui.js')], check=True)
