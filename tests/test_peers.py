from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import peers
from fastapi.testclient import TestClient
from web import stocks
from web.app import app

ROOT = Path(__file__).resolve().parents[1]


def row(symbol, sector='정보기술', **values):
    return dict(symbol=symbol, name=symbol, sector=sector, **values)


ROWS = [row('A', per=10, roe=.30, debt_ratio=0, return_1y=.5),
        row('B', per=20, roe=.20, debt_ratio=1.5, return_1y=.1),
        row('C', per=20, roe=.10, debt_ratio=-2, return_1y=float('nan')),
        row('D', per=-5, roe=.40, debt_ratio=.5, return_1y=-.2),
        row('E', per=40, roe=None, debt_ratio=.8, return_1y=0),
        row('F', per=30, roe=.05, debt_ratio=.2, return_1y=.3),
        row('X', sector='에너지', per=1, roe=.9),
        row('N', sector=None, per=10)]
SNAPSHOT = dict(requested_session='2026-12-11', stocks=ROWS)


def metrics(result):
    return {item['key']: item for group in result['groups'] for item in group['metrics']}


class PeerTests(unittest.TestCase):
    def test_rank_rules(self):
        result = peers.standing(SNAPSHOT, 'B')
        self.assertEqual((result['sector'], result['count'], result['session'], result['message']), ('정보기술', 6, '2026-12-11', None))
        self.assertEqual([group['label'] for group in result['groups']], ['가치', '수익성', '성장', '안정성', '배당', '주가'])
        items = metrics(result)
        self.assertEqual(list(items), list(peers.KEYS))
        # PER: lower first, the loss maker D is left out, ties share the better rank.
        self.assertEqual({k: items['per'][k] for k in ('rank', 'total', 'top', 'median')}, dict(rank=2, total=5, top=40, median=20))
        self.assertEqual(metrics(peers.standing(SNAPSHOT, 'C'))['per']['rank'], 2)
        self.assertEqual(metrics(peers.standing(SNAPSHOT, 'A'))['per']['rank'], 1)
        # ROE: higher first, None skipped.
        self.assertEqual((items['roe']['rank'], items['roe']['total'], items['roe']['median']), (3, 5, .20))
        # Debt ratio: zero debt is the best, negative equity is left out.
        self.assertEqual(metrics(peers.standing(SNAPSHOT, 'A'))['debt_ratio']['rank'], 1)
        self.assertEqual(items['debt_ratio']['rank'], 5)
        negative = metrics(peers.standing(SNAPSHOT, 'C'))
        self.assertEqual((negative['debt_ratio']['rank'], negative['debt_ratio']['note']), (None, peers.POSITIVE['debt_ratio']))
        self.assertIsNone(negative['return_1y']['value'])
        self.assertEqual(negative['return_1y']['note'], '값이 없어 순위를 매기지 않았습니다.')
        self.assertEqual(metrics(peers.standing(SNAPSHOT, 'E'))['roe']['note'], '값이 없어 순위를 매기지 않았습니다.')
        self.assertEqual(items['dividend_yield']['note'], peers.MISSING['dividend_yield'])
        self.assertEqual(peers.metric('per', dict(per=None), ROWS)['note'], '적자이거나 값이 없어 순위에서 제외했습니다.')
        loss = metrics(peers.standing(SNAPSHOT, 'D'))['per']
        self.assertEqual((loss['rank'], loss['value'], loss['note']), (None, -5, '적자라 순위에서 제외했습니다.'))
        self.assertEqual(metrics(peers.standing(SNAPSHOT, 'D'))['roe']['top'], 20)
        # Fewer than five values: no rank and no median.
        few = items['psr']
        self.assertEqual((few['rank'], few['median'], few['total']), (None, None, 0))
        lonely = metrics(peers.standing(SNAPSHOT, 'X'))['per']
        self.assertEqual((lonely['rank'], lonely['total']), (None, 1))
        self.assertIn('5개보다 적어', lonely['note'])

    def test_messages_and_compare_ranks(self):
        self.assertIn('스크리너 대상', peers.standing(SNAPSHOT, 'ZZZ')['message'])
        self.assertIn('섹터 정보가 없어', peers.standing(SNAPSHOT, 'N')['message'])
        self.assertIn('스크리너 대상', peers.standing(None, 'A')['message'])
        ranks = peers.ranks(SNAPSHOT, ['B', 'ZZZ', 'N', 'X'])
        self.assertEqual(set(ranks), {'B', 'X'})
        self.assertEqual(ranks['B']['per'], dict(rank=2, total=5))
        self.assertNotIn('psr', ranks['B'])
        self.assertEqual(ranks['X'], {})
        self.assertEqual(peers.median([3, 1, 2]), 2)
        self.assertEqual(peers.median([4, 1, 2, 3]), 2.5)
        self.assertIsNone(peers.median([]))

    def test_api(self):
        client = TestClient(app)
        found = lambda symbol: dict(symbol=symbol.upper(), name=symbol, market='NASDAQ') if symbol.upper() in ('B', 'ZZZ') else None
        with patch.object(stocks, 'resolve', side_effect=found), patch.object(stocks.screener, 'read', return_value=SNAPSHOT):
            response = client.get('/api/stocks/b/sector')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            data = response.json()
            self.assertEqual((data['symbol'], data['sector']), ('B', '정보기술'))
            self.assertEqual(set(data['fields']), set(peers.KEYS))
            self.assertEqual(data['fields']['per']['label'], 'PER')
            self.assertIn('스크리너 대상', client.get('/api/stocks/zzz/sector').json()['message'])
            self.assertEqual(client.get('/api/stocks/nope/sector').status_code, 404)
            page = client.get('/stocks/b')
            self.assertIn('sector_rank.js', page.text)
            self.assertIn('fields.js', page.text)

    def test_sector_rank_ui(self):
        result = subprocess.run(['node', 'tests/sector_rank_ui.js'], cwd=ROOT, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main()
