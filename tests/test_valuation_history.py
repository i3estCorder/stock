import datetime as dt
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from web import app as module, stocks
import valuation_history as history

ROOT = Path(__file__).resolve().parents[1]
DAY = dt.timedelta(days=1)


def fact(start, end, val, filed, form='10-K'):
    return dict(start=start, end=end, val=val, filed=filed, form=form, accn=filed)


def year(number, val, filed, form='10-K'):
    return fact(f'{number}-01-01', f'{number}-12-31', val, filed, form)


def gaap(shares, income=(), equity=()):
    return dict(WeightedAverageNumberOfDilutedSharesOutstanding=dict(units=dict(shares=list(shares))),
                NetIncomeLoss=dict(units=dict(USD=list(income))),
                StockholdersEquity=dict(units=dict(USD=[{k: v for k, v in item.items() if k != 'start'} for item in equity])))


def weeks(start, count, close=100.):
    first = dt.date.fromisoformat(start)
    return [[(first+i*7*DAY).isoformat(), close] for i in range(count)]


# A 4 for 1 split between the filings of February 2020 and February 2021.
SPLIT = [year(2018, 100, '2019-02-01'), year(2018, 100, '2020-02-01'), year(2019, 110, '2020-02-01'),
         year(2018, 400, '2021-02-01'), year(2019, 440, '2021-02-01'), year(2020, 480, '2021-02-01')]


class ShareCountTests(unittest.TestCase):
    def counts(self, items, listed=None):
        result, cut, _ = history.share_counts(gaap(items), listed)
        return [(item['filed'], item['value']) for item in result], cut

    def test_split_connects_both_sides_once(self):
        self.assertEqual(self.counts(SPLIT), ([('2019-02-01', 400), ('2020-02-01', 440), ('2021-02-01', 480)], None))
        # An amendment after the border is on the new basis already, and a later restatement of the same split adds nothing.
        later = SPLIT+[year(2019, 440, '2021-03-01', '10-K/A'), fact('2020-01-01', '2020-03-31', 111, '2020-05-01', '10-Q'),
                       fact('2020-01-01', '2020-03-31', 444, '2021-05-01', '10-Q'), fact('2021-01-01', '2021-03-31', 484, '2021-05-01', '10-Q')]
        values, cut = self.counts(later)
        self.assertEqual([value for _, value in values], [400, 440, 444, 480, 480, 484])
        self.assertIsNone(cut)

    def test_two_splits_and_a_reverse_split(self):
        items = [year(2018, 100, '2019-02-01'), year(2018, 200, '2020-02-01'), year(2019, 200, '2020-02-01'),
                 year(2019, 400, '2021-02-01'), year(2020, 400, '2021-02-01')]
        self.assertEqual(self.counts(items), ([('2019-02-01', 400), ('2020-02-01', 400), ('2021-02-01', 400)], None))
        items = [year(2019, 800, '2020-02-01'), year(2019, 100, '2021-02-01'), year(2020, 101, '2021-02-01')]
        self.assertEqual(self.counts(items), ([('2020-02-01', 100), ('2021-02-01', 101)], None))

    def test_merger_cuts_the_history_before_it(self):
        values, cut = self.counts([year(2018, 100, '2019-02-01'), year(2018, 100, '2020-02-01'), year(2019, 170, '2020-02-01'),
                                   year(2019, 170, '2021-02-01'), year(2020, 172, '2021-02-01')])
        self.assertEqual(cut, '2020-02-01')
        self.assertEqual(values[-1], ('2021-02-01', 172))
        # A restatement that is no simple split ratio cannot be connected either.
        self.assertEqual(self.counts([year(2018, 100, '2019-02-01'), year(2018, 173, '2020-02-01'), year(2019, 173, '2020-02-01')])[1], '2020-02-01')

    def test_counts_given_in_thousands_or_millions(self):
        items = [year(2017, 4_300_000_000, '2018-02-01'), year(2017, 4300, '2019-02-01'), year(2018, 4290, '2019-02-01'),
                 year(2018, 4_290_000_000, '2020-02-01'), year(2019, 4_280_000_000, '2020-02-01')]
        self.assertEqual(self.counts(items), ([('2018-02-01', 4.3e9), ('2019-02-01', 4.29e9), ('2020-02-01', 4.28e9)], None))
        self.assertEqual(self.counts([year(2019, 4280, '2020-02-01')], 4.2e9)[0], [('2020-02-01', 4.28e9)])


    def test_basic_counts_after_diluted_reporting_stopped(self):
        facts = gaap([year(2013, 100, '2014-02-01')])
        facts['WeightedAverageNumberOfSharesOutstandingBasic'] = dict(units=dict(shares=[year(2013, 99, '2014-02-01'), year(2014, 98, '2015-02-01')]))
        self.assertEqual(history.share_counts(facts)[0][-1]['value'], 100)
        facts['WeightedAverageNumberOfSharesOutstandingBasic']['units']['shares'].append(year(2015, 97, '2016-02-01'))
        self.assertEqual([item['value'] for item in history.share_counts(facts)[0]], [99, 98, 97])


class PointTests(unittest.TestCase):
    def points(self, facts, series):
        rows, cut, _ = history.timeline(facts)
        return history.weekly_points(series, rows, cut)

    def test_split_does_not_break_the_multiple(self):
        income = [year(2018, 1000, '2019-02-01'), year(2019, 1100, '2020-02-01'), year(2020, 1200, '2021-02-01')]
        points = self.points(gaap(SPLIT, income), weeks('2019-02-08', 130, 10.))
        self.assertEqual({round(point[1], 9) for point in points}, {4.0})

    def test_only_filings_before_the_day_count(self):
        income = [year(2018, 10, '2019-02-01'), year(2019, 20, '2020-02-07'), year(2019, 40, '2020-06-01', '10-K/A')]
        equity = [year(2018, 100, '2019-02-01'), year(2019, 200, '2020-02-07')]
        facts = gaap([year(2018, 1, '2019-02-01'), year(2019, 1, '2020-02-07')], income, equity)
        found = {point[0]: point[1:3] for point in self.points(facts, [[day, 100.] for day in
                 ('2019-02-01', '2019-02-08', '2020-01-03', '2020-02-07', '2020-02-14', '2020-05-29', '2020-06-01', '2020-06-05')])}
        # The year ended in December, but nobody knew the result until the day after the filing.
        self.assertEqual(found, {'2019-02-08': [10, 1], '2020-01-03': [10, 1], '2020-02-07': [10, 1], '2020-02-14': [5, .5],
                                 '2020-05-29': [5, .5], '2020-06-01': [5, .5], '2020-06-05': [2.5, .5]})

    def test_losses_and_old_reports_stay_empty(self):
        facts = gaap([year(2018, 1, '2019-02-01'), year(2019, 1, '2020-02-01')], [year(2018, 10, '2019-02-01'), year(2019, -5, '2020-02-01')],
                     [year(2018, 100, '2019-02-01'), year(2019, 0, '2020-02-01')])
        points = self.points(facts, [['2020-01-03', 100.], ['2020-02-07', 100.], ['2021-12-31', 100.]])
        self.assertEqual(points, [['2020-01-03', 10, 1, None, None], ['2020-02-07', None, None, 'negative', 'negative'],
                                  ['2021-12-31', None, None, 'missing', 'missing']])

    def test_merger_drops_earlier_weeks(self):
        shares = [year(2018, 100, '2019-02-01'), year(2019, 170, '2020-02-01')]
        points = self.points(gaap(shares, [year(2018, 10, '2019-02-01'), year(2019, 20, '2020-02-01')]), weeks('2019-02-08', 60))
        self.assertGreater(points[0][0], '2020-02-01')


class PriceBasisTests(unittest.TestCase):
    def cut(self, floats):
        rows, _, _ = history.timeline(gaap(*[[year(n, 10, f'{n+1}-02-01') for n in range(2016, 2021)]]*3))
        dei = dict(EntityPublicFloat=dict(units=dict(USD=[dict(end=end, val=value) for end, value in floats.items()])))
        return history.price_cut(dei, weeks('2017-01-06', 230), rows)  # market cap 1000 throughout

    def test_spin_off_adjusted_prices_are_dropped(self):
        self.assertEqual(self.cut({'2017-06-30': 1600, '2018-06-30': 1500, '2019-06-30': 990, '2020-06-30': 980}), '2020-02-01')
        self.assertEqual(self.cut({'2017-06-30': 990, '2018-06-30': 1500}), weeks('2017-01-06', 230)[-1][0])

    def prices(self, factor, spin=150, count=230, digits=6, after=1.):
        # Any prices in whole cents will do.
        cents = [(5000+37*i*i % 4999)/100 for i in range(count)]
        return [[date, round(price*(factor if i < spin else 1)*after, digits)] for i, ((date, _), price) in enumerate(zip(weeks('2017-01-06', count), cents))]

    def border(self, series, splits):
        return history.spin_offs(series, splits)[0]

    def test_spin_off_of_a_company_with_a_low_float(self):
        series = self.prices(.7556)
        self.assertEqual(self.border(series, []), series[150][0])
        # The float of 80% never exceeds the lowered market cap by 10%, yet the weeks before the spin-off go. So do those
        # after it until a report on a later quarter is filed: the spin-off is in November 2019, the year 2019 is filed in February.
        rows, _, _ = history.timeline(gaap(*[[year(n, 10, f'{n+1}-02-01') for n in range(2016, 2021)]]*3))
        dei = dict(EntityPublicFloat=dict(units=dict(USD=[dict(end='2018-06-29', val=400)])))
        self.assertEqual(history.price_cut(dei, series, rows, series[150][0]), '2020-02-01')
        self.assertEqual(history.price_cut(dei, series, rows[:3], series[150][0]), series[-1][0])

    def test_small_spin_off_is_kept_but_not_a_larger_one_before_it(self):
        cut, kept = history.spin_offs(self.prices(.957, digits=4), [])
        self.assertIsNone(cut)
        self.assertEqual(kept['date'], self.prices(1)[150][0])
        self.assertAlmostEqual(kept['lowered'], .043, places=5)
        self.assertEqual(history.spin_offs(self.prices(1), []), (None, None))
        series = [[date, round(close*.8, 6) if i < 60 else close] for i, (date, close) in enumerate(self.prices(.957, digits=4))]
        self.assertEqual(self.border(series, []), series[60][0])

    def test_splits_and_half_cents_are_no_spin_off(self):
        self.assertIsNone(self.border([[date, close+.005*(i % 40 == 0)] for i, (date, close) in enumerate(self.prices(1))], []))
        # Applied as 1/4 or as .3333; the first filing on the new basis comes ten weeks later.
        border = self.prices(1)[160][0]
        self.assertIsNone(self.border(self.prices(1/4, digits=4), [(border, 4)]))
        self.assertIsNone(self.border(self.prices(.3333), [(border, 3)]))
        self.assertIsNone(self.border(self.prices(8), [(border, 1/8)]))
        both = self.prices(.7/4)
        self.assertEqual(self.border(both, [(border, 4)]), both[150][0])

    def test_normal_float_insiders_and_unit_errors_keep_everything(self):
        self.assertIsNone(self.cut({'2016-06-30': 1600, '2017-06-30': 990, '2018-06-30': 400, '2019-06-30': 990_000}))
        self.assertIsNone(self.cut({}))


class SpreadTests(unittest.TestCase):
    def test_percentile_counts_values_up_to_the_current_one(self):
        self.assertEqual(history.percentile([1, 2, 2, 4], 2), .75)
        self.assertEqual(history.percentile([1, 2, 2, 4], .5), 0)

    def series(self, count, negative=0):
        return [[date, None if i < negative else float(i), 1., 'negative' if i < negative else None, None]
                for i, (date, _) in enumerate(weeks('2016-01-08', count))]

    def test_ranges(self):
        found = history.spread(self.series(530), 'per', 529.)
        self.assertEqual([found[years]['reason'] for years in ('3', '5', '10')], [None]*3)
        self.assertEqual((found['10']['high'], found['10']['percentile']), (529, 1))
        self.assertEqual(found['3']['weeks'], 157)
        self.assertEqual(found['3']['median'], 451)

    def test_short_history_and_too_few_values(self):
        found = history.spread(self.series(200), 'per', 10.)
        self.assertIsNone(found['3']['reason'])
        self.assertEqual(found['5']['reason'], 'history')
        self.assertNotIn('median', found['5'])
        found = history.spread(self.series(160, negative=40), 'per', 10.)
        self.assertEqual((found['3']['reason'], found['3']['weeks']), ('weeks', 120))
        self.assertEqual(found['3']['negative'], 37)
        self.assertIsNone(history.spread(self.series(160, negative=40), 'pbr', 1.)['3']['reason'])
        self.assertIsNone(history.spread(self.series(200), 'per')['3']['percentile'])
        self.assertTrue(all(item['reason'] for item in history.spread([], 'per', 1.).values()))


class CollectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(history, 'CACHE', Path(tmp.name)))
        self.enterContext(patch.object(history.toss, 'token', return_value='test'))
        self.enterContext(patch.object(history.fundamentals, 'download_facts', return_value=(dict(facts={'us-gaap': gaap(
            [year(2018, 1, '2019-02-01'), year(2019, 1, '2020-02-01')], [year(2018, 10, '2019-02-01'), year(2019, 10, '2020-02-01')])}), 1)))
        self.price, self.asked = 100., []
        self.enterContext(patch.object(history.toss, 'fetch', side_effect=self.fetch))

    def fetch(self, symbol, bars, end, access, **_):
        self.asked.append(bars)
        dates = [day for i in range(400) if (day := end-i*DAY).weekday() < 5][:bars]
        return [dict(timestamp=f'{day}T00:00:00-05:00', closePrice=self.price, currency='USD') for day in reversed(dates)], 1

    def test_new_candles_only_until_a_split(self):
        first = history.refresh('TEST', dt.date(2020, 3, 4), None)
        self.assertEqual(first['weeks'][-1], ['2020-03-04', 100.])
        second = history.refresh('TEST', dt.date(2020, 3, 11), None)
        self.assertEqual(self.asked, [history.BARS, 27])
        self.assertEqual([week[0] for week in second['weeks'][-3:]], ['2020-02-28', '2020-03-06', '2020-03-11'])
        self.assertEqual(second['weeks'][0], first['weeks'][0])
        self.price = 25.
        third = history.refresh('TEST', dt.date(2020, 3, 18), None)
        self.assertEqual(self.asked[2:], [27, history.BARS])
        self.assertEqual({close for _, close in third['weeks']}, {25.})
        self.assertEqual(history.read('TEST'), third)

    def test_failure_keeps_the_saved_result(self):
        saved = history.refresh('TEST', dt.date(2020, 3, 4), None)
        with patch.object(history.toss, 'fetch', side_effect=ValueError('down')), self.assertRaises(ValueError):
            history.refresh('TEST', dt.date(2020, 3, 11), None)
        self.assertEqual(history.read('TEST'), saved)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.stock = dict(symbol='TEST', name='시험', market='NASDAQ')
        points = [[date, 10., 2., None, None] for date, _ in weeks('2016-01-08', 530)]
        item = lambda value: dict(value=value, end=points[-1][0])
        self.saved = dict(version=1, spin_off=None, session='2026-03-04', date=points[-1][0], close=100., weeks=[], points=points, cut=None,
                          latest=dict(shares=item(10), income=item(100), equity=item(500)))
        self.value = dict(market_cap=1100., per=11., pbr=2.2, note=None, multiples=True)
        self.summary = dict(currency='USD', taxonomy='us-gaap')
        for name, value in dict(find=self.stock, last_session=dt.date(2026, 3, 4)).items():
            self.enterContext(patch.object(stocks, name, return_value=value))
        self.enterContext(patch.object(stocks.fundamentals, 'load', return_value=self.summary))
        self.read = self.enterContext(patch.object(stocks.valuation_history, 'read', return_value=self.saved))
        self.current = self.enterContext(patch.object(stocks, 'us_valuation', return_value=(self.value, 110.)))
        self.submit = self.enterContext(patch.object(stocks.TECH_WORKER, 'submit'))
        self.enterContext(patch.object(stocks, 'HISTORY_JOBS', set()))
        self.enterContext(patch.object(stocks, 'HISTORY_FAILURES', {}))
        self.client = TestClient(module.app)

    def get(self):
        response = self.client.get('/api/stocks/TEST/valuation-history')
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_ready(self):
        data = self.get()
        self.assertEqual((data['pending'], data['stale'], data['metrics']['per']['current']), (False, False, 11))
        self.assertEqual(data['metrics']['per']['ranges']['10']['percentile'], 1)
        self.submit.assert_not_called()

    def test_first_visit_collects_once(self):
        self.read.return_value = None
        self.assertTrue(self.get()['pending'])
        self.assertTrue(self.get()['pending'])
        self.submit.assert_called_once()

    def test_failure_shows_the_saved_result(self):
        self.saved['session'] = '2026-03-03'
        with patch.object(stocks, 'listed_info', side_effect=ValueError('down')), patch.object(stocks, 'TECH_PACE'):
            stocks.collect_history('TEST', dt.date(2026, 3, 4))
        data = self.get()
        self.assertEqual((data['pending'], data['stale']), (False, True))
        self.assertEqual(data['date'], self.saved['date'])
        self.read.return_value = None
        self.assertIn('가져오지 못했습니다', self.get()['message'])

    def test_other_share_basis_is_hidden(self):
        self.saved['latest']['shares']['value'] = 40
        per = self.get()['metrics']['per']
        self.assertEqual((per['message'], per['ranges']), ('주식 수 기준이 달라 표시하지 않습니다.', None))
        # A price move alone does not hide it.
        self.saved['latest']['shares']['value'] = 10
        self.current.return_value = (dict(self.value, per=15., pbr=3.), 150.)
        self.assertIsNone(self.get()['metrics']['per']['message'])

    def test_loss_now_and_quote_failure(self):
        self.current.return_value = (dict(self.value, per=None), 110.)
        per = self.get()['metrics']['per']
        self.assertIsNone(per['current'])
        self.assertIsNone(per['ranges']['10']['percentile'])
        self.current.side_effect = ValueError('down')
        per = self.get()['metrics']['per']
        self.assertEqual((per['current'], per['last']), (10, True))

    def test_unsupported(self):
        self.summary['currency'] = 'EUR'
        self.assertIn('EUR', self.get()['message'])
        self.stock['name'] = '시험 (ADR)'
        self.assertIn('ADR', self.get()['message'])
        self.stock.update(name='시험', symbol='005930', market='KOSPI')
        self.assertIn('국내', self.get()['message'])
        self.submit.assert_not_called()

    def test_ui(self):
        subprocess.run(['node', 'tests/valuation_history_ui.js'], cwd=ROOT, check=True)


if __name__ == '__main__':
    unittest.main()
