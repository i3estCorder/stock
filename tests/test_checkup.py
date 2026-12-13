from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))

import checkup
from fastapi.testclient import TestClient
from web import stocks
from web.app import app


def summary(last=120, profit=24, cash=2e9):
    return dict(currency='EUR', quarters=[
        dict(end='2026-03-31', revenue=90, operating_income=18),
        dict(end='2026-06-30', revenue=100, operating_income=20),
        dict(end='2026-09-30', revenue=last, operating_income=profit),
    ], years=[dict(free_cash=-1e9), dict(free_cash=cash)])


class CheckupTests(unittest.TestCase):
    def test_boundaries(self):
        for last, profit, own, cash, expected in [
            (120, 22.8, 9, 2e9, ['good']*5),
            (105, 15.75, 15, -2e9, ['good', 'watch', 'watch', 'watch', 'bad']),
            (90, 9, 16, None, ['bad', 'bad', 'bad', 'bad', 'none']),
        ]:
            result = checkup.checks(summary(last, profit, cash), dict(methods=[dict(key='per', own=own, median=10)]))
            self.assertEqual([item['status'] for item in result['items']], expected)
        self.assertEqual(checkup.checks(summary(), None)['items'][-1]['value'], 'EUR 2.0B, 2년 중 1년 흑자')

    def test_zero_free_cash_is_not_profitable(self):
        result = checkup.checks(summary(cash=0), None)['items'][-1]
        self.assertEqual((result['status'], result['value']), ('bad', 'EUR 0.0B, 2년 중 0년 흑자'))

    def test_gap_and_missing_per(self):
        data = summary()
        data['quarters'][-1]['end'] = '2026-11-30'
        data['net_income_ttm'] = dict(value=-1)
        result = checkup.checks(data, None)
        self.assertEqual([item['status'] for item in result['items']], ['none']*4 + ['good'])
        self.assertIn('순손실', result['items'][3]['detail'])

    def test_trigger_values_and_missing_quarters(self):
        data = summary(last=120e9, profit=24e9)
        data['currency'] = 'USD'
        data['quarters'][-2]['revenue'] = 100e9
        data['quarters'][-1]['revenue_growth'] = .3
        checks = [dict(metric=key, op=op, value=value, text=key) for key, op, value in (
            ('revenue', 'below', 121), ('revenue_qoq', 'below', 19), ('revenue_yoy', 'above', 29),
            ('operating_margin', 'below', 20), ('price', 'above', 50), ('per', 'above', 9),
        )]
        result = checkup.triggers(data, checks, 50, 10)
        self.assertEqual([row['status'] for row in result], ['bad', 'good', 'bad', 'good', 'good', 'bad'])
        self.assertEqual(result[0]['value'], '현재 120.0B, 기준 121.0B')
        data['quarters'][-1]['end'] = '2026-11-30'
        data['quarters'][-1]['revenue_growth'] = None
        result = checkup.triggers(data, checks, None, None)
        self.assertEqual([row['status'] for row in result], ['bad', 'none', 'none', 'good', 'none', 'none'])

    def test_trigger_display_formats(self):
        checks = [dict(metric=key, op='above', value=limit, text=key) for key, limit in (
            ('revenue', 50), ('operating_margin', 60), ('price', 100), ('per', 12),
        )]
        data = dict(currency='USD', quarters=[dict(end='2026-09-03', revenue=54.229e9,
                                                operating_income=54.229e9 * .806782)])
        result = checkup.triggers(data, checks, 1023.4, 12.34)
        self.assertEqual([item['value'] for item in result], [
            '현재 54.2B, 기준 50.0B', '현재 80.7%, 기준 60.0%',
            '현재 $1,023.40, 기준 $100.00', '현재 12.3배, 기준 12.0배',
        ])
        data['currency'] = 'KRW'
        data['quarters'][0]['revenue'] = 1.25e12
        result = checkup.triggers(data, checks, 179500, 12.34)
        self.assertEqual(result[0]['value'], '현재 1.2조원, 기준 50억원')
        self.assertEqual(result[2]['value'], '현재 179,500원, 기준 100원')

    def test_valuation_failure_does_not_hide_checks(self):
        with patch.object(stocks, 'find', return_value=dict(symbol='MU')), \
                patch.object(stocks.fundamentals, 'load', return_value=summary()), \
                patch.object(stocks.screener, 'read', return_value={}), \
                patch.object(stocks.fairvalue, 'estimate', side_effect=ValueError):
            result = TestClient(app).get('/api/stocks/MU/checkup')
        self.assertEqual(result.status_code, 200)
        self.assertEqual([item['status'] for item in result.json()['items']], ['good']*3 + ['none', 'good'])
