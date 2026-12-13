from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import fundamentals as m

ROOT = Path(__file__).resolve().parents[1]


def item(start, end, val, accn, filed, form='10-Q'):
    return dict(start=start, end=end, val=val, accn=accn, filed=filed, form=form)


# Fiscal 2025 and 2026 on calendar quarters. Each 10-Q carries the same quarter and nine months of the year before.
REVENUE = [
    item('2025-01-01', '2025-03-31', 100, 'q125', '2025-05-01'),
    item('2025-04-01', '2025-06-30', 110, 'q225', '2025-08-01'),
    item('2025-01-01', '2025-09-30', 330, 'q325', '2025-11-01'), item('2025-07-01', '2025-09-30', 120, 'q325', '2025-11-01'),
    item('2025-01-01', '2025-12-31', 460, 'k25', '2026-02-10', '10-K'),
    item('2026-01-01', '2026-03-31', 120, 'q126', '2026-05-01'), item('2025-01-01', '2025-03-31', 100, 'q126', '2026-05-01'),
    item('2026-04-01', '2026-06-30', 121, 'q226', '2026-08-01'), item('2025-04-01', '2025-06-30', 110, 'q226', '2026-08-01'),
    item('2026-01-01', '2026-09-30', 380, 'q326', '2026-11-01'), item('2026-07-01', '2026-09-30', 139, 'q326', '2026-11-01'),
    item('2025-01-01', '2025-09-30', 330, 'q326', '2026-11-01'), item('2025-07-01', '2025-09-30', 120, 'q326', '2026-11-01'),
    item('2026-01-01', '2026-12-31', 530, 'k26', '2027-02-10', '10-K'), item('2025-01-01', '2025-12-31', 460, 'k26', '2027-02-10', '10-K'),
]


def gaap(**concepts):
    return {name: {'units': {unit: values}} for name, (unit, values) in concepts.items()}


class QuarterTests(unittest.TestCase):
    def test_direct_and_derived_quarters(self):
        result = m.quarterly(REVENUE)
        self.assertEqual({end: value['value'] for end, value in result.items()},
                         {'2025-03-31': 100, '2025-06-30': 110, '2025-09-30': 120, '2025-12-31': 130,
                          '2026-03-31': 120, '2026-06-30': 121, '2026-09-30': 139, '2026-12-31': 150})
        self.assertTrue(result['2026-12-31']['derived']); self.assertFalse(result['2026-09-30']['derived'])
        # Fourth quarter growth: (530-380) against (460-330), each year before from the same pair of filings.
        self.assertAlmostEqual(m.change(result['2026-12-31']), 150/130-1)
        self.assertAlmostEqual(m.change(result['2026-03-31']), .2)
        # The first year has no comparative columns.
        self.assertIsNone(m.change(result['2025-03-31']))
        self.assertIsNone(m.change(result['2025-12-31']))

    def test_restated_year_is_not_mixed_with_old_nine_months(self):
        # The only filing of the year came long after the nine months, on a new basis: no fourth quarter.
        items = [item('2023-01-01', '2023-09-30', 154, 'q323', '2023-11-01'),
                 item('2023-01-01', '2023-12-31', 171, 'k25', '2026-02-12', '10-K')]
        self.assertEqual(m.quarterly(items), {})
        # A quarter restated in a later filing keeps the newest value, while growth comes from a filing with both years.
        items = [item('2025-01-01', '2025-03-31', 50, 'q125', '2025-05-01'), item('2024-01-01', '2024-03-31', 40, 'q125', '2025-05-01'),
                 item('2025-01-01', '2025-03-31', 45, 'q126', '2026-05-01')]
        quarter = m.quarterly(items)['2025-03-31']
        self.assertEqual((quarter['value'], quarter['base'], quarter['prior']), (45, 50, 40))
        self.assertAlmostEqual(m.change(quarter), .25)

    def test_sixteen_week_fourth_quarter(self):
        # 12/12/12/16 week year: nine months are 36 weeks (252 days) and the fourth quarter 112 days.
        items = [item('2025-09-01', '2025-11-23', 67, 'q1', '2026-01-01'), item('2025-11-24', '2026-02-15', 69, 'q2', '2026-03-10'),
                 item('2025-09-01', '2026-05-10', 207, 'q3', '2026-06-01'), item('2024-09-02', '2025-05-11', 190, 'q3', '2026-06-01'),
                 item('2025-09-01', '2026-08-30', 303, 'k', '2026-10-08', '10-K'), item('2024-09-02', '2025-08-31', 275, 'k', '2026-10-08', '10-K')]
        quarter = m.quarterly(items)['2026-08-30']
        self.assertEqual((quarter['value'], quarter['derived']), (96, True))
        self.assertAlmostEqual(m.change(quarter), 96/85-1)

    def test_quarters_rows(self):
        income = [dict(value, val=value['val']/10) for value in REVENUE]
        eps = [dict(value, val=value['val']/100) for value in REVENUE if 80 <= m.length(value) <= 100]
        shares = [dict(value, val=10) for value in REVENUE if 80 <= m.length(value) <= 100]
        # The first quarter disagrees with net income 10 / 10 shares in every filing, so it is dropped.
        eps = [dict(value, val=5.0) if value['end'] == '2025-03-31' else value for value in eps]
        data = gaap(Revenues=('USD', REVENUE), NetIncomeLoss=('USD', income), EarningsPerShareDiluted=('USD/shares', eps),
                    WeightedAverageNumberOfDilutedSharesOutstanding=('shares', shares))
        rows = m.quarters(data, 'USD')
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0]['filed'], '2025-05-01')
        self.assertEqual(rows[3]['filed'], '2026-02-10')
        self.assertEqual([row['end'] for row in rows][-2:], ['2026-09-30', '2026-12-31'])
        last = rows[-1]
        self.assertEqual((last['revenue'], last['net_income'], last['operating_income'], last['eps'], last['derived']), (150, 15, None, None, True))
        self.assertAlmostEqual(last['net_income_growth'], 150/130-1)
        self.assertIsNone(rows[0]['eps'])
        self.assertEqual(rows[1]['eps'], 1.1)
        self.assertIsNone(rows[4]['eps_growth'], 'the year earlier EPS failed the check')
        self.assertAlmostEqual(rows[5]['eps_growth'], 121/110-1)
        self.assertEqual(m.quarters({}, 'USD'), [])

    def test_bank_contract_revenue_and_negative_quarter(self):
        contract = [item('2026-01-01', '2026-03-31', 10, 'a', '2026-05-01')]
        interest = [item('2026-01-01', '2026-03-31', 50, 'a', '2026-05-01')]
        data = gaap(RevenueFromContractWithCustomerExcludingAssessedTax=('USD', contract), InterestAndDividendIncomeOperating=('USD', interest))
        self.assertIsNone(m.quarterly_revenue(data, 'USD')['2026-03-31']['value'])
        broken = [item('2026-01-01', '2026-09-30', 300, 'q', '2026-11-01'), item('2026-01-01', '2026-12-31', 250, 'k', '2027-02-01', '10-K')]
        rows = m.quarters(gaap(Revenues=('USD', broken)), 'USD')
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['revenue'], rows[0]['revenue_growth'], rows[0]['derived']), (None, None, True))

    def test_summary_has_quarters(self):
        income = [dict(value, val=value['val']/10) for value in REVENUE]
        summary = m.summarize(dict(entityName='Example', facts={'us-gaap': gaap(Revenues=('USD', REVENUE), NetIncomeLoss=('USD', income))}))
        self.assertEqual([row['revenue'] for row in summary['quarters']], [100, 110, 120, 130, 120, 121, 139, 150])
        # The four quarters of a year add up to the annual revenue.
        self.assertEqual(sum(row['revenue'] for row in summary['quarters'][-4:]), summary['years'][-1]['revenue'])
        # Values without a filing number (older caches, other tests) give no quarters rather than wrong ones.
        self.assertEqual(m.quarters(gaap(Revenues=('USD', [dict(value, accn=None) for value in REVENUE])), 'USD'), [])

    def test_quarter_ui(self):
        result = subprocess.run(['node', 'tests/quarters_ui.js'], cwd=ROOT, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main()
