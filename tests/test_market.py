from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import market
from fastapi.testclient import TestClient
from web import stocks
from web.app import app

ROOT = Path(__file__).resolve().parents[1]


def stock(symbol, sector, cap, r1m, indices=('SP500',), **values):
    return dict(symbol=symbol, name=symbol+' 회사', sector=sector, industry='X', indices=list(indices), market_cap=cap,
                return_1m=r1m, per=10, **values)


ROWS = [
    stock('A', '정보기술', 300, .10, sma200_gap=.2, high52_gap=-.01, low52_gap=.5, return_1w=.02),
    stock('B', '정보기술', 100, -.10, ('SP500', 'NASDAQ100'), sma200_gap=-.1, high52_gap=-.3, low52_gap=.03),
    stock('C', '에너지', 200, .05, sma200_gap=float('nan'), high52_gap=-.03, low52_gap=.2),
    stock('D', '', None, -.20, ('NASDAQ100',), sma200_gap=.1),
    stock('E', '에너지', 0, None),
]
SNAPSHOT = dict(updated='2026-12-12T00:00:00', requested_session='2026-12-11', complete=True, stocks=ROWS)


class MarketTests(unittest.TestCase):
    def test_summary_math(self):
        total = market.summarize(ROWS)
        self.assertEqual(total['count'], 5)
        self.assertEqual(total['market_cap'], 600)
        # Cap weighted over A, B, C only (D has no cap, E has a zero cap and no return).
        self.assertAlmostEqual(total['returns']['1m'], (300*.1 - 100*.1 + 200*.05)/600)
        self.assertAlmostEqual(total['returns']['1w'], .02)
        self.assertIsNone(total['returns']['1y'])
        # Rising share counts every stock with a return, cap or not: A, C up out of A, B, C, D.
        self.assertEqual(total['rising']['1m'], .5)
        self.assertIsNone(total['rising']['1y'])
        # NaN gaps are skipped: A, D above out of A, B, D.
        self.assertAlmostEqual(total['above_sma200'], 2/3)
        self.assertEqual((total['near_high'], total['near_low']), (2, 1))
        empty = market.summarize([])
        self.assertEqual((empty['count'], empty['market_cap'], empty['above_sma200'], empty['returns']['1m']), (0, None, None, None))

    def test_overview_groups_and_filters(self):
        data = market.overview(SNAPSHOT)
        self.assertEqual((data['session'], data['complete'], data['index'], data['without_cap']), ('2026-12-11', True, '', 2))
        self.assertEqual([item['sector'] for item in data['sectors']], ['정보기술', '에너지', '기타'])
        self.assertEqual([item['key'] for item in data['periods']], ['1w', '1m', '3m', '6m', '1y'])
        self.assertNotIn('per', data['stocks'][0])
        self.assertEqual(set(data['stocks'][0]), set(market.ROW_KEYS)|{'duplicate'})
        nasdaq = market.overview(SNAPSHOT, 'NASDAQ100')
        self.assertEqual([row['symbol'] for row in nasdaq['stocks']], ['B', 'D'])
        self.assertEqual(nasdaq['market']['returns']['1m'], -.10)
        blank = market.overview(None)
        self.assertEqual((blank['stocks'], blank['sectors'], blank['market']['count'], blank['complete']), ([], [], 0, False))

    def test_share_classes_count_once(self):
        rows = [stock('A.B', 'X', 90, .5), stock('A', 'X', 100, .1), stock('C', 'X', 100, .3)]
        data = market.overview(dict(SNAPSHOT, stocks=rows), companies={'A': 1, 'A-B': 1})
        self.assertEqual([row['duplicate'] for row in data['stocks']], [True, False, False])
        self.assertEqual((data['market']['count'], data['market']['market_cap'], data['without_cap']), (3, 200, 0))
        self.assertAlmostEqual(data['sectors'][0]['returns']['1m'], .2)

    def test_api(self):
        client = TestClient(app)
        with patch.object(stocks.screener, 'read', return_value=SNAPSHOT):
            response = client.get('/api/market?index=SP500')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertEqual([row['symbol'] for row in response.json()['stocks']], ['A', 'B', 'C', 'E'])
            self.assertEqual(client.get('/api/market?index=DOW').status_code, 400)
        page = client.get('/market')
        self.assertEqual(page.status_code, 200)
        self.assertIn('market.js', page.text)
        self.assertIn('aria-current="page">시장', page.text)

    def test_market_ui(self):
        result = subprocess.run(['node', 'tests/market_ui.js'], cwd=ROOT, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main()
