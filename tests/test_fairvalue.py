from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fairvalue as f
from fastapi.testclient import TestClient
from web import stocks
from web.app import app

ROOT = Path(__file__).resolve().parents[1]


def row(symbol, sector='정보기술', **values):
    return dict(dict(symbol=symbol, name=symbol, sector=sector, price=100, market_cap=1e10), **values)


ROWS = [row('A', per=10, pbr=2, psr=1, fcf_yield=.05), row('B', per=20, pbr=4, psr=2, fcf_yield=.04),
        row('C', per=30, pbr=6, psr=3, fcf_yield=.03), row('D', per=40, pbr=8, psr=4, fcf_yield=.02),
        row('E', per=50, pbr=10, psr=5, fcf_yield=.01), row('L', per=None, pbr=3, psr=2, fcf_yield=-.01),
        row('J', sector='금융', per=10, fcf_yield=.05), row('Z', price=None)]
SNAPSHOT = dict(requested_session='2026-12-11', stocks=ROWS)


class FairValueTests(unittest.TestCase):
    def test_browser_calculation(self):
        for growth, discount, terminal in [(-.2, .06, 0), (.03, .09, .025), (.4, .14, .04)]:
            with patch.multiple(f, DISCOUNT=discount, TERMINAL=terminal):
                cap = f.present_value(100, growth)
                script = f"""const v=require('./web/static/fair_value.js');
                console.log(v.presentValue(100,{growth},{discount},{terminal},10),
                  v.impliedGrowth(100,{cap},{discount},{terminal},10));"""
                value, rate = map(float, subprocess.check_output(['node','-e',script], cwd=ROOT).split())
                self.assertAlmostEqual(value / cap, 1, places=7)
                self.assertAlmostEqual(rate, f.implied_growth(100, cap), places=7)

    def test_sector_multiples(self):
        result = f.estimate(SNAPSHOT, 'A')
        prices = {item['key']: item['price'] for item in result['methods']}
        # Sector medians over usable values, L included: PER 30 (L has none), PBR 5, PSR 2.5, FCF yield 3% (positive only).
        self.assertAlmostEqual(prices['per'], 100*30/10)
        self.assertAlmostEqual(prices['pbr'], 100*5/2)
        self.assertAlmostEqual(prices['psr'], 100*2.5/1)
        self.assertAlmostEqual(prices['fcf_yield'], 100*.05/.03)
        self.assertAlmostEqual(result['low'], 100*.05/.03)
        self.assertEqual(result['high'], 300)
        self.assertAlmostEqual(result['middle'], 250)
        self.assertIsNone(result['message'])

    def test_outlier_and_financial(self):
        rows = ROWS+[row('Q', pbr=40, per=25, psr=2, fcf_yield=.02)]
        result = {item['key']: item for item in f.estimate(dict(stocks=rows), 'Q')['methods']}
        self.assertFalse(result['pbr']['summary']); self.assertIsNotNone(result['pbr']['price'])
        self.assertIn('5배', result['pbr']['note'])
        estimate = f.estimate(dict(stocks=rows), 'Q')
        self.assertNotIn(result['pbr']['price'], (estimate['low'], estimate['high']))
        bank = [row(f'B{i}', sector='금융', per=10+i, pbr=1+i, psr=2+i, fcf_yield=.05) for i in range(6)]
        methods = {item['key']: item for item in f.estimate(dict(stocks=bank), 'B0')['methods']}
        self.assertIn('금융사', methods['psr']['note']); self.assertIn('금융사', methods['fcf_yield']['note'])
        self.assertIsNotNone(methods['per']['price'])
        # A positive yield in a sector whose median would be negative: not enough positive peers.
        utility = [row(f'U{i}', sector='유틸리티', fcf_yield=-.03) for i in range(6)]+[row('UP', sector='유틸리티', fcf_yield=.05)]
        note = {item['key']: item for item in f.estimate(dict(stocks=utility), 'UP')['methods']}['fcf_yield']['note']
        self.assertIn('5개보다 적어', note)

    def test_missing_and_messages(self):
        loss = {item['key']: item for item in f.estimate(SNAPSHOT, 'L')['methods']}
        self.assertIsNone(loss['per']['price']); self.assertIn('적자', loss['per']['note'])
        self.assertIsNone(loss['fcf_yield']['price']); self.assertIn('0 이하', loss['fcf_yield']['note'])
        self.assertEqual(f.estimate(SNAPSHOT, 'L')['dcf']['note'], '최근 회계연도 잉여현금흐름이 0 이하라 계산하지 않습니다.')
        few = {item['key']: item for item in f.estimate(SNAPSHOT, 'J')['methods']}
        self.assertIn('적어', few['per']['note'])
        self.assertIn('적정 주가 참고를', f.estimate(SNAPSHOT, 'NONE')['message'])
        self.assertIn('금융사', f.estimate(SNAPSHOT, 'J')['dcf']['note'])
        self.assertEqual(f.estimate(SNAPSHOT, 'Z')['message'], '현재가가 없어 계산하지 않습니다.')
        self.assertIn('스크리너 대상', f.estimate(SNAPSHOT, 'NONE')['message'])

    def test_reverse_dcf(self):
        # Zero growth: 10 discounted years plus a terminal value.
        expected = sum(1/1.09**t for t in range(1, 11))+1.025/(.09-.025)/1.09**10
        self.assertAlmostEqual(f.present_value(1, 0), expected)
        growth = f.implied_growth(1, f.present_value(1, .12))
        self.assertAlmostEqual(growth, .12, places=6)
        self.assertIsNone(f.implied_growth(1, 1e9))
        result = f.reverse_dcf(row('X', market_cap=f.present_value(5e8, .07), fcf_yield=5e8/f.present_value(5e8, .07)))
        self.assertAlmostEqual(result['growth'], .07, places=6)
        self.assertIn('100%보다 높은', f.reverse_dcf(row('Y', market_cap=1e15, fcf_yield=1e-9))['note'])
        self.assertIn('-50%보다 낮은', f.reverse_dcf(row('Y', market_cap=1, fcf_yield=2))['note'])
        self.assertIn('없어', f.reverse_dcf(row('Y', fcf_yield=None))['note'])
        self.assertEqual(f.estimate(SNAPSHOT, 'A')['dcf']['discount'], .09)

    def test_api(self):
        client = TestClient(app)
        found = lambda symbol: dict(symbol=symbol.upper(), name=symbol, market='NASDAQ') if symbol.upper() == 'A' else None
        with patch.object(stocks, 'resolve', side_effect=found), patch.object(stocks.screener, 'read', return_value=SNAPSHOT):
            response = client.get('/api/stocks/a/value')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertEqual(response.json()['sector'], '정보기술')
            self.assertEqual(client.get('/api/stocks/nope/value').status_code, 404)
            self.assertIn('fair_value.js', client.get('/stocks/a').text)

    def test_fair_value_ui(self):
        result = subprocess.run(['node', 'tests/fair_value_ui.js'], cwd=ROOT, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main()
