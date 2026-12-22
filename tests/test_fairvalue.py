from pathlib import Path
import json
import math
import random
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
        with patch.object(stocks, 'resolve', side_effect=found), patch.object(stocks.screener, 'read', return_value=SNAPSHOT), \
                patch.object(stocks.fundamentals, 'load', return_value=dict(latest_equity=dict(value=500), net_income_ttm=dict(value=45))):
            response = client.get('/api/stocks/a/value')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertAlmostEqual(response.json()['residual']['price'], 500/1e8)
            self.assertIn('다음 수집', response.json()['regression']['note'])
            self.assertEqual(response.json()['sector'], '정보기술')
            self.assertEqual(client.get('/api/stocks/nope/value').status_code, 404)
            self.assertIn('fair_value.js', client.get('/stocks/a').text)

    def test_fair_value_ui(self):
        result = subprocess.run(['node', 'tests/fair_value_ui.js'], cwd=ROOT, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)


class ModelTests(unittest.TestCase):
    def test_residual(self):
        target = row('J', '금융', market_cap=1000, payout_ratio=2)
        summary = dict(latest_equity=dict(value=500), net_income_ttm=dict(value=45))
        model = f.residual_income(target, summary)
        self.assertEqual((model['price'], model['payout']), (50, 1))
        for equity, message in [(-1, '0 이하'), (None, '없어')]:
            bad = dict(summary, latest_equity=dict(value=equity))
            self.assertIn(message, f.residual_income(target, bad)['note'])
        self.assertIn('통화', f.residual_income(target, dict(summary, currency='KRW'))['note'])
        self.assertIsNone(f.residual_income(target, {})['price'])
        summary['quarters'] = [dict(end='2026-09-30', equity=510, parent_equity=480)]
        # 지배주주 순이익이 없으면 전체 자본과 전체 순이익을 짝짓는다.
        model = f.residual_income(target, summary)
        self.assertEqual((model['equity'], model['roe']), (510, 45/510))
        summary['parent_income_ttm'] = dict(value=24)
        model = f.residual_income(target, summary)
        self.assertEqual((model['equity'], model['roe']), (480, .05))

    def test_preferred(self):
        target = row('005935', market_cap=1000, preferred=True, levels={}, psr=None, fcf_yield=None)
        summary = dict(latest_equity=dict(value=500), net_income_ttm=dict(value=45))
        result = f.estimate(dict(stocks=[target, row('005930', levels=dict(equity=1, net_income=1))]), '005935', summary)
        notes = {item['key']: item['note'] for item in result['methods']}
        self.assertEqual([result['residual']['note'], result['regression']['note'], result['dcf']['note'], notes['psr'], notes['fcf_yield']], [f.PREFERRED]*5)

    def test_browser_parity(self):
        models = [f.residual_income(row('A', market_cap=1200, payout_ratio=.27),
                                    dict(latest_equity=dict(value=500), net_income_ttm=dict(value=income)), cost=cost, years=n)
                  for income, cost, n in [(320, .09, 10), (-30, .06, 3), (75, .14, 20)]]
        script = "const f=require('./web/static/fair_value.js'); console.log(JSON.stringify(JSON.parse(process.argv[1]).map(f.residualIncome)))"
        values = json.loads(subprocess.check_output(['node', '-e', script, json.dumps(models)], cwd=ROOT))
        for model, value in zip(models, values):
            self.assertAlmostEqual(value/model['price'], 1, places=7)

    def test_implied_cost(self):
        models = []
        for income, years, cost in [(200, 10, .09), (75, 5, .14), (130, 20, .01), (80, 10, .4)]:
            cap = f.residual_value(500, income/500, .2, years, cost)
            target = row('A', market_cap=cap, payout_ratio=.2)
            summary = dict(latest_equity=dict(value=500), net_income_ttm=dict(value=income))
            model = f.residual_income(target, summary, years=years)
            self.assertAlmostEqual(model['implied_cost'], cost, places=8)
            models.append(model)
        outside = f.residual_income(row('A'), summary)
        self.assertIsNone(outside['implied_cost'])
        self.assertEqual(outside['implied_note'], f.COST_NOTE)
        missing = f.residual_income(target, {})
        self.assertEqual(missing['implied_note'], missing['note'])
        script = "const f=require('./web/static/fair_value.js'); console.log(JSON.stringify(JSON.parse(process.argv[1]).map(f.impliedCost)))"
        values = json.loads(subprocess.check_output(['node', '-e', script, json.dumps(models+[outside])], cwd=ROOT))
        self.assertIsNone(values[-1])
        for model, value in zip(models, values):
            self.assertLess(abs(value/model['implied_cost']-1), 1e-6)

    def sample(self, scale=1):
        rng = random.Random(42)
        rows = []
        for i in range(40):
            equity = (2+rng.random())*scale
            income = (2+rng.random())*scale*(-1)**i
            debt = rng.random()*scale
            x = dict(equity=equity, net_income=income, liabilities=debt)
            sector = 'A' if i < 20 else 'B'
            y = (1 + .7*math.log(equity) + (.3 if income > 0 else .25)*math.log(abs(income))
                 + .4*debt/(equity+debt) + .2*(sector == 'B'))
            rows.append(row(str(i), sector, levels=x, market_cap=math.exp(y)))
        return rows

    def test_scaled_regression(self):
        for scale in (1, 1e12):
            rows = self.sample(scale)
            model = f.fit(rows + [dict(rows[0], symbol='J', sector='금융'), row('B', levels={'equity':1}),
                                  dict(rows[1], symbol='C', market_cap=None)])
            self.assertEqual(model['n'], 40)
            self.assertAlmostEqual(model['r2'], 1)
            self.assertAlmostEqual(model['intercept'], 1)
            for k, b in dict(log_equity=.7, log_income=.3, loss_log_income=-.05, leverage=.4, sector_B=.2).items():
                self.assertAlmostEqual(model['coefficients'][k], b)
            self.assertAlmostEqual(model['results']['1']['gap'], 0)
            self.assertAlmostEqual(f.regression(dict(stocks=rows), rows[0])['price'], 100)

    def test_leave_one_out(self):
        rows = self.sample(1e12)
        for i, item in enumerate(rows):
            item['market_cap'] *= 1 + (i % 4)*.03
        model = f.fit(rows)
        press = 0
        for i, target in enumerate(rows):
            refit = f.fit(rows[:i] + rows[i+1:])
            x = target['levels']
            income = math.log(abs(x['net_income']))
            values = dict(log_equity=math.log(x['equity']), log_income=income,
                          loss_log_income=income if x['net_income'] < 0 else 0,
                          leverage=x['liabilities']/(x['liabilities']+x['equity']), sector_B=int(target['sector']=='B'))
            predicted = refit['intercept'] + sum(values[k]*b for k, b in refit['coefficients'].items())
            result = model['results'][target['symbol']]
            self.assertLess(abs(result['predicted']/math.exp(predicted)-1), 1e-9)
            self.assertAlmostEqual(result['gap'], target['market_cap']/math.exp(predicted)-1)
            press += (math.log(target['market_cap'])-predicted)**2
        mean = sum(math.log(r['market_cap']) for r in rows)/len(rows)
        self.assertAlmostEqual(model['r2'], 1-press/sum((math.log(r['market_cap'])-mean)**2 for r in rows))

    def test_rare_sector(self):
        rows = self.sample()
        rows[0]['sector'] = 'C'
        rows[1]['sector'] = 'D'
        self.assertIn('sector_기타', f.fit(rows)['variables'])
        rows[1]['sector'] = 'A'
        self.assertIn('영향이 너무 커', f.fit(rows)['results']['0']['note'])

    def test_regression_exclusions(self):
        rows = self.sample()
        self.assertIn('다음 수집', f.regression(SNAPSHOT, ROWS[0])['note'])
        self.assertIn('금융', f.regression(SNAPSHOT, row('J', '금융'))['note'])
        self.assertIn('29개', f.fit(rows[:29])['note'])
        for bad in [dict(equity=-1), dict(equity=0), dict(net_income=0), dict(net_income=None)]:
            target = dict(rows[0], levels=rows[0]['levels'] | bad)
            sample = rows[1:]+[target]
            self.assertEqual(f.fit(sample)['n'], 39)
            self.assertIn('로그 회귀', f.regression(dict(stocks=sample), target)['note'])
        for item in rows:
            item['levels']['equity'] = abs(item['levels']['net_income'])
        self.assertIn('특이', f.fit(rows)['note'])

    def test_regression_cache(self):
        rows = self.sample()
        snapshot = dict(stocks=rows, updated='first', industry_code='100')
        with patch.dict(f.REGRESSIONS, clear=True), patch.object(f, 'fit', wraps=f.fit) as fit:
            a = f.regression(snapshot, rows[0])
            self.assertEqual(a['variables'], ['log_equity', 'log_income', 'loss_log_income', 'leverage'])
            f.regression(snapshot, rows[1])
            self.assertEqual(fit.call_count, 1)
            f.regression(dict(snapshot, updated='next'), rows[1])
            self.assertEqual(fit.call_count, 2)


if __name__ == '__main__':
    unittest.main()
