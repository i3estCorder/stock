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
