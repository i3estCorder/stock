from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import history
import tracking
from fastapi.testclient import TestClient
from web import stocks
from web.app import app


def stock(symbol, **values):
    return dict(symbol=symbol, name=symbol+' 회사', indices=['SP500'], sector='정보기술', industry='Software', **values)


def snapshot(session, rows, **extra):
    return dict(dict(version=4, updated='', complete=True, requested_session=session, stocks=rows,
                     without_financials=[], failed=[], price_failed=[]), **extra)


class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for setting in (patch.object(history, 'FOLDER', root/'history'), patch.dict(tracking.MATCHES, clear=True),
                        patch.object(stocks, 'CONDITIONS', root/'conditions.json')):
            setting.start(); self.addCleanup(setting.stop)

    def test_parse_matches_screener_rules(self):
        rule = tracking.parse('?per_max=15&roe_min=15&market_cap_min=10&average_volume_min=50&index=SP500&sector=정보기술&bad=1&rsi_min=x')
        self.assertEqual(rule['ranges'], {'per': {'max': 15}, 'roe': {'min': .15}, 'market_cap': {'min': 1e10},
                                          'average_volume': {'min': 500000}})
        self.assertEqual((rule['index'], rule['sector'], rule['industry']), ('SP500', '정보기술', ''))
        # min above max disables the field, like the screener page.
        self.assertEqual(tracking.parse('per_min=20&per_max=10')['ranges'], {})
        self.assertEqual(tracking.parse('index=OTHER')['index'], '')

    def test_failures_and_missing(self):
        rule = tracking.parse('per_max=15&roe_min=10&index=NASDAQ100')
        failed = tracking.failures(stock('A', per=20, roe=None), rule)
        self.assertEqual([(f['key'], f.get('bound'), f['missing']) for f in failed],
                         [('index', None, False), ('per', 'max', False), ('roe', None, True)])
        self.assertEqual(tracking.failures(dict(stock('B', per=10, roe=.2), indices=['NASDAQ100']), rule), [])
        self.assertTrue(tracking.failures(stock('C', per=float('nan')), tracking.parse('per_max=15'))[0]['missing'])

    def test_entries_exits_and_streaks(self):
        query = 'per_max=15'
        days = [
            ('2026-12-08', [stock('KEEP', per=10), stock('OUT', per=12), stock('GONE', per=11), stock('HOLE', per=9)]),
            ('2026-12-09', [stock('KEEP', per=10), stock('OUT', per=12), stock('GONE', per=11), stock('HOLE', per=9), stock('NEW', per=16)]),
            ('2026-12-10', [stock('KEEP', per=11), stock('OUT', per=18), stock('HOLE', per=None), stock('NEW', per=14), stock('FRESH', per=5)]),
        ]
        for session, rows in days:
            history.archive(snapshot(session, rows))
        result = tracking.changes([dict(name='저평가', query=query)])
        self.assertEqual((result['session'], result['previous_session']), ('2026-12-10', '2026-12-09'))
        change = result['conditions'][0]
        self.assertEqual(change['count'], 3)
        self.assertEqual([(e['symbol'], e['first_seen']) for e in change['entered']], [('FRESH', True), ('NEW', False)])
        self.assertEqual(change['entered'][1]['passed'][0]['value'], 16)
        exits = {e['symbol']: e for e in change['exited']}
        self.assertEqual(exits['OUT']['kind'], 'condition'); self.assertEqual(exits['OUT']['failed'][0]['value'], 18)
        self.assertEqual(exits['GONE']['kind'], 'missing'); self.assertEqual(exits['GONE']['reason'], '오늘 수집 결과에 없습니다.')
        self.assertEqual(exits['HOLE']['kind'], 'missing'); self.assertTrue(exits['HOLE']['failed'][0]['missing'])
        self.assertEqual(change['streaks']['KEEP'], dict(days=3, since='2026-12-08', capped=False))
        self.assertEqual(change['streaks']['NEW'], dict(days=1, since='2026-12-10', capped=False))

    def test_failed_collection_marks_the_reason(self):
        history.archive(snapshot('2026-12-09', [stock('A', per=10, rsi=40), stock('B', per=10, rsi=40)]))
        history.archive(snapshot('2026-12-10', [stock('A', per=10, rsi=None), stock('B', per=10, rsi=80)], price_failed=['A', 'B']))
        exits = {e['symbol']: e for e in tracking.changes([dict(name='c', query='per_max=15&rsi_max=70')])['conditions'][0]['exited']}
        self.assertEqual((exits['A']['kind'], exits['A']['reason']), ('missing', '오늘 수집에 실패해 자료가 없습니다.'))
        self.assertEqual((exits['B']['kind'], exits['B']['reason']), ('condition', '오늘 수집에 일부 실패해 이전에 저장된 값으로 판단했습니다.'))

    def test_single_day_and_no_history(self):
        self.assertIn('보관된 거래일 기록이 없습니다', tracking.changes([])['message'])
        history.archive(snapshot('2026-12-10', [stock('A', per=10)]))
        result = tracking.changes([dict(name='c', query='per_max=15')])
        self.assertIsNone(result['previous_session']); self.assertIn('이전 거래일', result['message'])
        change = result['conditions'][0]
        self.assertEqual((change['count'], change['entered'], change['exited']), (1, [], []))

    def test_streak_lookback_cap(self):
        with patch.object(tracking, 'LOOKBACK', 2):
            for session in ('2026-12-08', '2026-12-09', '2026-12-10'):
                history.archive(snapshot(session, [stock('A', per=10)]))
            change = tracking.changes([dict(name='c', query='per_max=15')])['conditions'][0]
        self.assertEqual(change['streaks']['A'], dict(days=2, since='2026-12-09', capped=True))

    def test_parse_follows_the_page_number_and_duplicate_rules(self):
        self.assertEqual(tracking.parse('per_max=10&per_max=20')['ranges'], {'per': {'max': 10}})
        self.assertEqual(tracking.parse('per_max=0x10')['ranges'], {'per': {'max': 16}})
        self.assertEqual(tracking.parse('per_max=1_0&pbr_max=Infinity&psr_max=1e400&roe_min=0x'+'f'*300)['ranges'], {})
        self.assertEqual(tracking.parse('per_max=+.5&pbr_max= 2 ')['ranges'], {'per': {'max': .5}, 'pbr': {'max': 2}})

    def test_unknown_sector_or_industry_is_dropped_like_the_page(self):
        day = snapshot('2026-12-10', [stock('A', per=10), dict(stock('B', per=10), sector='금융', industry='Banks')])
        self.assertEqual(set(tracking.matching(day, tracking.parse('sector=없는섹터&per_max=20'))), {'A', 'B'})
        self.assertEqual(set(tracking.matching(day, tracking.parse('sector=금융&industry=Software'))), {'B'})
        self.assertEqual(set(tracking.matching(day, tracking.parse('sector=금융&industry=Banks'))), {'B'})

    def test_damaged_old_file_only_shortens_streaks(self):
        for session in ('2026-12-08', '2026-12-09', '2026-12-10'):
            history.archive(snapshot(session, [stock('A', per=10)]))
        (history.FOLDER/'2026-12-08.json.gz').write_bytes(b'broken')
        result = tracking.changes([dict(name='c', query='per_max=15')])
        self.assertEqual(result['conditions'][0]['streaks']['A'], dict(days=2, since='2026-12-09', capped=False))
        self.assertIn('2026-12-08', result['warning'])

    def test_cache_reads_each_day_once_and_follows_rewrites(self):
        for session in ('2026-12-09', '2026-12-10', '2026-12-11'):
            history.archive(snapshot(session, [stock('A', per=10)]))
        conditions = [dict(name=str(i), query=f'per_max={15+i}') for i in range(5)]
        with patch.object(tracking.history, 'load', wraps=history.load) as load:
            tracking.changes(conditions)
            self.assertEqual(load.call_count, 3)
            tracking.changes(conditions)
            self.assertEqual(load.call_count, 5)  # only the two newest days are reloaded
        import os, time
        path = history.FOLDER/'2026-12-09.json.gz'
        history.archive(snapshot('2026-12-09', [stock('A', per=99)]))
        os.utime(path, ns=(time.time_ns(), time.time_ns()+10**9))
        self.assertEqual(tracking.changes(conditions)['conditions'][0]['streaks']['A']['days'], 2)
        self.assertEqual(len([key for key in tracking.MATCHES if key[0].isoformat() == '2026-12-09']), 1)

    def test_api(self):
        client = TestClient(app)
        history.archive(snapshot('2026-12-09', [stock('A', per=10)]))
        history.archive(snapshot('2026-12-10', [stock('A', per=20)]))
        client.put('/api/screener/conditions', json=dict(name='저평가', query='per_max=15'))
        response = client.get('/api/screener/conditions/changes')
        self.assertEqual(response.status_code, 200); self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.json()['conditions'][0]['exited'][0]['symbol'], 'A')
        (history.FOLDER/'2026-12-10.json.gz').write_bytes(b'broken')
        tracking.MATCHES.clear()
        self.assertEqual(client.get('/api/screener/conditions/changes').status_code, 500)


if __name__ == '__main__':
    unittest.main()
