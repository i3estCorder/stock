import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import fairvalue
import naver
import peers


FIXTURE = json.loads((ROOT/'tests/fixtures/naver_samsung.json').read_text())


def normalized():
    return {'integration': naver.portal_integration(FIXTURE['integration']),
            'finance/annual': naver.portal_finance(FIXTURE['annual']),
            'finance/quarter': naver.portal_finance(FIXTURE['quarter'])}


class NaverTests(unittest.TestCase):
    def test_numbers(self):
        for text, expected in [
            ('1,049조 4,070억', 1049407000000000), ('5.64배', 5.64), ('3.16%', .0316),
            ('31,809원', 31809), ('-1.5조', -1500000000000), ('-', None), ('N/A', None), ([], None),
        ]:
            self.assertAlmostEqual(naver.numeric(text), expected) if expected is not None else self.assertIsNone(naver.numeric(text))

    def test_periods_consensus_and_dart_priority(self):
        data = normalized()
        result = naver.summarize(data)
        self.assertEqual(result['source'], '네이버 증권')
        self.assertEqual((len(result['quarters']), len(result['years'])), (5, 3))
        self.assertEqual(result['quarters'][-1]['revenue'], 1952532e8)
        self.assertEqual(result['years'][-1]['revenue'], 3336059e8)
        self.assertEqual(result['consensus']['quarters'][0]['end'], '2026-12-31')
        self.assertTrue(result['consensus']['years'][0]['estimated'])
        self.assertIsNotNone(result['quarters'][-1]['revenue_growth'])
        self.assertIsNone(result['quarters'][-2].get('revenue_growth'))
        self.assertIsNotNone(result['scores'][0]['score'])
        combined = naver.summarize(data, dict(
            years=[dict(end='2025-12-31', revenue=1e12, free_cash=4e10, operating_income=None)],
            quarters=[dict(end='2026-09-30', net_income=2e11)]))
        self.assertEqual(combined['source'], 'DART')
        self.assertEqual(combined['years'][-1]['revenue'], 1e12)
        self.assertEqual(combined['years'][-1]['operating_income'], 436011e8)
        self.assertEqual(combined['quarters'][-1]['net_income'], 2e11)

    def test_missing_and_malformed_values(self):
        raw = dict(FIXTURE['integration'], totalInfos=[None, {'code': 'per', 'value': {}}, {'code':'pbr', 'value':'1.93배'}])
        self.assertIsNone(naver.portal_integration(raw)['per'])
        self.assertEqual(naver.portal_integration(raw)['pbr'], 1.93)
        finance = dict(FIXTURE['annual']['financeInfo'])
        finance['rowList'] = [None, {'title': '매출액', 'columns': 'invalid'},
                              {'title': 'EPS', 'columns': {'202512': {'value': '105'}}}]
        actual, consensus = naver.portal_finance({'financeInfo': finance})
        self.assertEqual(len(actual), 1)
        self.assertEqual(actual[0]['eps'], 105)
        self.assertIsNone(actual[0]['revenue'])
        self.assertEqual(consensus, [])

    def test_industry_balance_fallback(self):
        def levels(cap=200, pbr=2, **year):
            summary = dict(portal=dict(market_cap=cap, pbr=pbr), years=[dict(end='2025-12-31', **year)])
            return naver.industry_row(dict(itemCode='005930'), '반도체', {}, own=summary)['levels']

        with patch.object(naver, 'industry_return', return_value=None):
            self.assertEqual(levels(debt_ratio=.4), dict(equity=100, liabilities=40))
            self.assertEqual(levels(equity=80, debt_ratio=.4), dict(equity=80, liabilities=32))
            self.assertEqual(levels(liabilities=12, debt_ratio=.4), dict(equity=100, liabilities=12))
            self.assertEqual(levels(debt_ratio=0), dict(equity=100, liabilities=0))
            self.assertEqual(levels(), dict(equity=100))
            for invalid in (None, 0, -1):
                self.assertEqual(levels(cap=invalid, debt_ratio=.4), {})
                self.assertEqual(levels(pbr=invalid, debt_ratio=.4), {})

    def test_dart_industry_snapshot_aligns_cap_and_multiples_to_cached_price(self):
        summary = dict(
            source='DART',
            portal=dict(industry='278', market_cap=1000, per=10, pbr=2, dividend_yield=.04),
            years=[dict(end='2025-12-31', revenue=100, net_income=20, equity=500)],
        )
        snapshot = dict(stocks=[dict(symbol='005930', price=100, market_cap=500, sector='반도체')])
        with patch.object(naver, 'industry', return_value=(snapshot, False)), \
                patch.object(naver, 'industry_return', return_value=None):
            result, _ = naver.industry_snapshot('005930', summary)
        row = result['stocks'][0]
        self.assertEqual(row['price'], 100)
        self.assertEqual(row['market_cap'], 500)
        self.assertEqual(row['market_cap'] / row['price'], 5)
        self.assertEqual(row['per'], 5)
        self.assertEqual(row['pbr'], 1)
        self.assertEqual(row['dividend_yield'], .08)
        self.assertEqual(summary['portal'], dict(industry='278', market_cap=1000, per=10, pbr=2, dividend_yield=.04))

    def test_preferred_rows_drop_company_totals(self):
        row = dict(price=100, market_cap=500, sector='반도체', per=5, pbr=1, psr=2, fcf_yield=.1, levels=dict(net_income=20))
        snapshot = dict(stocks=[dict(row, symbol=symbol) for symbol in ('005930', '005935', '00088K')])
        for source in ('네이버 증권', 'DART'):
            summary = dict(source=source, portal=dict(industry='278', market_cap=500, per=5, pbr=1), years=[dict(end='2025-12-31', revenue=100, net_income=20)])
            with patch.object(naver, 'industry', return_value=(snapshot, False)), patch.object(naver, 'industry_return', return_value=None):
                common, *preferred = naver.industry_snapshot('005935', summary)[0]['stocks']
            self.assertEqual((common['psr'], common['levels']), (2, dict(net_income=20)))
            for item in preferred:
                self.assertEqual((item['psr'], item['fcf_yield'], item['levels'], item['per'], item['preferred']), (None, None, {}, 5, True))

    def test_parent_income_ttm(self):
        rows = [dict(end=end, net_income=10, parent_income=6) for end in ('2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30')]
        self.assertEqual(naver.summarize({'finance/quarter': (rows, [])})['parent_income_ttm'], dict(value=24, end='2026-09-30'))
        rows[0]['parent_income'] = None
        summary = naver.summarize({'finance/quarter': (rows, [])})
        self.assertEqual((summary['parent_income_ttm'], summary['net_income_ttm']['value']), (None, 40))

    def test_dart_industry_snapshot_keeps_existing_values_without_portal_cap(self):
        summary = dict(source='DART', portal=dict(industry='278', market_cap=None, per=10, pbr=2), years=[])
        snapshot = dict(stocks=[dict(symbol='005930', price=100, market_cap=500, sector='반도체')])
        with patch.object(naver, 'industry', return_value=(snapshot, False)), \
                patch.object(naver, 'industry_return', return_value=None):
            result, _ = naver.industry_snapshot('005930', summary)
        row = result['stocks'][0]
        self.assertEqual((row['market_cap'], row['per'], row['pbr']), (500, 10, 2))

    def test_collect_industry_aligns_portal_values_to_list_cap(self):
        source = dict(
            integration=dict(market_cap=1000, per=10, pbr=2, dividend_yield=.04, industry='278'),
            **{'finance/annual': ([dict(end='2025-12-31', revenue=100, net_income=20)], [])},
        )
        stocks = [
            dict(itemCode='005930', closePrice=100, marketValueRaw=500),
            dict(itemCode='000660', closePrice=100, marketValue='0.000005'),
        ]
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(naver, 'CACHE', Path(tmp)), \
                patch.object(naver, 'industry_list', return_value=('반도체', stocks)), \
                patch.object(naver, 'portal', return_value=source), \
                patch.object(naver, 'industry_return', return_value=None):
            naver.collect_industry('278')
            saved = json.loads((Path(tmp) / 'industry' / '278.json').read_text())['data']
        self.assertEqual(len(saved['stocks']), 2)
        for row in saved['stocks']:
            self.assertAlmostEqual(row['market_cap'], 500)
            self.assertEqual(row['price'], 100)
            self.assertAlmostEqual(row['market_cap'] / row['price'], 5)
            self.assertAlmostEqual(row['per'], 5)
            self.assertAlmostEqual(row['pbr'], 1)
            self.assertAlmostEqual(row['dividend_yield'], .08)
        self.assertEqual(source['integration'], dict(market_cap=1000, per=10, pbr=2, dividend_yield=.04, industry='278'))

    def test_rank_excludes_losses_and_requires_five(self):
        data = normalized()
        rows = []
        for index, per in enumerate((5, 6, 7, 8, 9, -3)):
            bundle = dict(data, integration=dict(data['integration'], per=per))
            rows.append(naver.industry_row(dict(itemCode=f'{index:06d}', closePrice='100,000'), '반도체', bundle))
        self.assertIn('revenue', rows[0]['levels'])
        before = peers.metric('per', rows[0], rows[:4] + rows[-1:])
        self.assertEqual(before['total'], 4)
        self.assertIsNone(before['rank'])
        after = peers.metric('per', rows[0], rows)
        self.assertEqual((after['total'], after['rank'], after['median']), (5, 1, 7))
        estimate = fairvalue.estimate(dict(stocks=rows), rows[0]['symbol'])
        self.assertEqual(estimate['methods'][0]['price'], 140000)
        self.assertIsNone(estimate['dcf']['growth'])

    def test_network_failure_keeps_previous_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(naver, 'CACHE', Path(tmp)), \
                patch.object(naver, 'request', side_effect=[FIXTURE['integration'], FIXTURE['annual'], FIXTURE['quarter']]):
            expected = naver.portal('005930')
            cache = Path(tmp)/'005930.json'
            data = json.loads(cache.read_text())
            data['saved'] = '2000-01-01'
            cache.write_text(json.dumps(data))
            with patch.object(naver, 'request', side_effect=OSError):
                self.assertEqual(json.loads(json.dumps(expected)), naver.portal('005930'))
            self.assertEqual(json.loads(cache.read_text()), data)
