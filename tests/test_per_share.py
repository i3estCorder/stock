from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import fundamentals as m
import screener
from test_fundamentals import flow, yearly


def fixture(**changes):
    concepts = dict(NetIncomeLoss=yearly([500]*4),Revenues=yearly([1000]*4),
                    WeightedAverageNumberOfDilutedSharesOutstanding=yearly([100]*4),
                    EarningsPerShareDiluted=yearly([5]*4))
    concepts.update(changes)
    units = {}
    for tag, items in concepts.items():
        if items is None:continue
        unit = 'shares' if tag==m.SHARES_TAG else 'USD/shares' if tag in m.DIVIDEND_PS+m.EPS_TAGS else 'USD'
        units[tag] = dict(units={unit:items})
    return dict(entityName='Fixture',facts={'us-gaap':units})


class PerShareTests(unittest.TestCase):
    def parse(self,**changes):return m.summarize(fixture(**changes))

    def test_newer_income_requires_comparable_annual_base(self):
        base=yearly([500]*4)
        for amount, expected in ((525,'2026-03-31'),(526,'2025-12-31')):
            second=yearly([amount]*4)+[flow('2025-01-01','2025-03-31',100),flow('2026-01-01','2026-03-31',110)]
            self.assertEqual(m.latest_income([base,second],'2025-12-31')['end'],expected)
        self.assertEqual(m.latest_income([base,yearly([510]*4)],'2025-12-31')['value'],500)

    def test_recent_same_tag_conflict_and_cash_fallback(self):
        for candidate,q,expected in ((.69,.2,None),(.4,.2,1.335),(440000,.2,1.335),(.69,None,1.335)):
            records=yearly([candidate]*4)
            if q:records.append(flow('2025-07-01','2025-09-30',q))
            result=self.parse(CommonStockDividendsPerShareDeclared=records,PaymentsOfDividends=yearly([-133.5]*4))
            self.assertEqual(result['dps'],expected)
            self.assertEqual(result['years'][-1]['dps'],expected)

    def test_rejected_count_removes_references(self):
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([5.23]*4),PaymentsOfDividends=yearly([841]*4))
        checked=m.per_share(value,200)
        self.assertEqual(checked['dps'],5.23)
        self.assertIsNone(checked['eps'])
        self.assertIsNone(m.per_share(self.parse(PaymentsOfDividends=yearly([841]*4)),200)['dps'])

    def test_ordinary_preferred_and_annual_fallback(self):
        yearly_cash=yearly([200]*4)
        candidate=yearly([1.08]*4)
        pref=yearly([92]*4)
        result=self.parse(CommonStockDividendsPerShareDeclared=candidate,PaymentsOfOrdinaryDividends=yearly_cash,DividendsPreferredStock=pref)
        self.assertEqual(result['dps'],1.08)
        parts=[flow('2025-01-01','2025-09-30',100),flow('2026-01-01','2026-09-30',100)]
        result=self.parse(CommonStockDividendsPerShareDeclared=candidate,PaymentsOfOrdinaryDividends=yearly_cash+parts,
                          NetIncomeLoss=yearly([500]*4)+parts,EarningsPerShareDiluted=yearly([5]*4)+parts,DividendsPreferredStock=pref)
        self.assertEqual(result['dps'],1.08)
        self.assertEqual(result['eps'],5)
        self.assertIsNone(result['payout_ratio'])

    def test_newer_dividend_anchor_and_eps_date_distance(self):
        parts=[flow('2025-01-01','2025-06-30',1),flow('2026-01-01','2026-06-30',1)]
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([2]*4)+parts,EarningsPerShareDiluted=yearly([5]*4)+parts)
        self.assertEqual(value['dps'],2)
        self.assertIsNone(value['eps'])

    def test_penny_and_yield_guards(self):
        value=self.parse(PaymentsOfDividends=yearly([.3]*4))
        self.assertIsNone(value['dps'])
        self.assertIsNone(value['years'][-1]['dps'])
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([2]*4))
        row=screener.row(dict(symbol='A',name='A'),[],value,dict(lastPrice=5,currency='USD'),dict(sharesOutstanding=100,securityType='STOCK'))
        for name in ('dividend_yield','dps','payout_ratio','dividend_growth','dividend_growth_1y'):
            self.assertIsNone(row[name])

    def test_visa_quarter_disguised_as_annual_uses_cash(self):
        dividends=yearly([.67]*4)+[flow('2025-07-01','2025-09-30',.67,'10-Q')]
        value=self.parse(CommonStockDividendsPerShareDeclared=dividends,PaymentsOfDividends=yearly([268]*4))
        self.assertAlmostEqual(value['dps'],2.68)
        self.assertEqual(value['dps_source'],'PaymentsOfDividends')
        self.assertIsNone(self.parse(CommonStockDividendsPerShareDeclared=dividends)['dps'])

    def test_prologis_cash_paid_wins_over_bad_declared(self):
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([.03]*4),
                         CommonStockDividendsPerShareCashPaid=yearly([4.1]*4),PaymentsOfDividends=yearly([410]*4))
        self.assertEqual(value['dps'],4.1)
        self.assertTrue(all(year['dps']==4.1 for year in value['years']))

    def test_cme_variable_dividend_and_small_preferred(self):
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([5]*4),PaymentsOfDividends=yearly([1139]*4),
                         PreferredStockDividendsIncomeStatementImpact=yearly([6]*4))
        self.assertAlmostEqual(value['dps'],11.39)

    def test_coke_timing_difference_keeps_agreeing_per_share(self):
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([2.1]*4),PaymentsOfDividends=yearly([260]*4))
        self.assertEqual(value['dps'],2.1)

    def test_boeing_preferred_only_is_not_common_dividend(self):
        value=self.parse(PaymentsOfDividends=yearly([200]*4),DividendsPreferredStock=yearly([200]*4))
        self.assertIsNone(value['dps'])

    def test_citi_large_preferred_is_excluded(self):
        self.assertIsNone(self.parse(PaymentsOfDividends=yearly([100]*4),DividendsPreferredStock=yearly([21]*4))['dps'])

    def test_preferred_five_percent_boundary_and_missing_same_year_cash(self):
        for preferred,expected in ((4.9,1),(5,1),(5.01,None)):
            with self.subTest(preferred=preferred):
                value=self.parse(PaymentsOfDividends=yearly([100]*4),DividendsPreferredStock=yearly([preferred]*4),
                                 DividendsPreferredStockCash=yearly([1]*4))
                self.assertEqual(value['dps'],expected)
        # Current cash is recent but its latest fiscal-year total is not available.
        cash=yearly([100],2024)+[flow('2025-01-01','2025-09-30',75,'10-Q'),
                                 flow('2026-01-01','2026-09-30',80,'10-Q')]
        value=self.parse(PaymentsOfDividends=cash,DividendsPreferredStock=yearly([1]*4))
        self.assertIsNone(value['dps'])

    def test_split_reverse_split_and_spinoff_do_not_mix_bases(self):
        for name,latest in (('HON',40),('DD',25),('BKNG',300)):
            with self.subTest(name=name):
                shares=yearly([100]*4)+[flow('2026-01-01','2026-09-30',latest,'10-Q')]
                # Last annual + current - previous would produce -0.46 for the dividend.
                dps=yearly([2]*4)+[flow('2025-01-01','2025-09-30',3.06,'10-Q'),
                                         flow('2026-01-01','2026-09-30',.6,'10-Q')]
                cash=yearly([200]*4)+[flow('2025-01-01','2025-09-30',150,'10-Q'),
                                           flow('2026-01-01','2026-09-30',60,'10-Q')]
                income=yearly([500]*4)+[flow('2025-01-01','2025-09-30',300,'10-Q'),
                                             flow('2026-01-01','2026-09-30',100,'10-Q')]
                value=self.parse(WeightedAverageNumberOfDilutedSharesOutstanding=shares,
                                 CommonStockDividendsPerShareDeclared=dps,PaymentsOfDividends=cash,NetIncomeLoss=income)
                self.assertIsNone(value['dps']);self.assertIsNone(value['eps'])
                self.assertIsNone(value['dividend_growth']);self.assertIsNone(value['eps_growth_1y'])

    def test_avgo_stale_tag_is_not_a_dividend(self):
        self.assertIsNone(self.parse(CommonStockDividendsPerShareDeclared=yearly([2],2020))['dps'])

    def test_no_data_and_missing_share_count(self):
        value=self.parse();self.assertIsNone(value['dps']);self.assertIsNone(value['payout_ratio'])
        value=self.parse(WeightedAverageNumberOfDilutedSharesOutstanding=None,CommonStockDividendsPerShareDeclared=yearly([2]*4))
        self.assertIsNone(value['dps']);self.assertIsNone(value['eps'])

    def test_negative_eps_and_fallback(self):
        value=self.parse(NetIncomeLoss=yearly([-500]*4),EarningsPerShareDiluted=yearly([-5]*4),
                         CommonStockDividendsPerShareDeclared=yearly([2]*4))
        self.assertEqual(value['eps'],-5);self.assertIsNone(value['payout_ratio'])
        value=self.parse(EarningsPerShareDiluted=yearly([50]*4),EarningsPerShareBasicAndDiluted=yearly([5]*4))
        self.assertEqual(value['eps'],5)
        self.assertIsNone(self.parse(EarningsPerShareDiluted=yearly([-5]*4))['eps'])

    def test_candidate_recency_then_distance_and_annual_source(self):
        declared=yearly([2]*4)
        paid=yearly([2.1]*4)+[flow('2025-01-01','2025-09-30',1.5,'10-Q'),
                                 flow('2026-01-01','2026-09-30',1.5,'10-Q')]
        income=yearly([500]*4)+[flow('2025-01-01','2025-09-30',300,'10-Q'),
                                     flow('2026-01-01','2026-09-30',300,'10-Q')]
        cash=yearly([200]*4)+[flow('2025-01-01','2025-09-30',150,'10-Q'),
                                   flow('2026-01-01','2026-09-30',150,'10-Q')]
        value=self.parse(CommonStockDividendsPerShareDeclared=declared,CommonStockDividendsPerShareCashPaid=paid,
                         PaymentsOfDividends=cash,NetIncomeLoss=income)
        self.assertEqual(value['dps'],2.1);self.assertEqual(value['years'][-1]['dps'],2.1)
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([2.1]*4),
                         CommonStockDividendsPerShareCashPaid=yearly([2]*4),PaymentsOfDividends=yearly([200]*4))
        self.assertEqual(value['dps'],2)

    def test_cash_source_is_kept_for_fiscal_years(self):
        income=yearly([500]*4)+[flow('2025-01-01','2025-09-30',300,'10-Q'),
                                     flow('2026-01-01','2026-09-30',300,'10-Q')]
        cash=yearly([240]*4)+[flow('2025-01-01','2025-09-30',150,'10-Q'),
                                   flow('2026-01-01','2026-09-30',150,'10-Q')]
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([2]*4),PaymentsOfDividends=cash,NetIncomeLoss=income)
        self.assertEqual(value['dps_source'],'PaymentsOfDividends')
        self.assertEqual(value['years'][-1]['dps'],2.4)

    def test_scaled_shares_screener_and_adr(self):
        for scale in (1000,1000000):
            value=self.parse(NetIncomeLoss=yearly([500*scale]*4),PaymentsOfDividends=yearly([200*scale]*4),
                             CommonStockDividendsPerShareDeclared=yearly([2]*4))
            result=m.per_share(value,100*scale)
            self.assertEqual(result['dps'],2);self.assertEqual(result['eps'],5)
            self.assertEqual(m.valuation(value,20,100*scale)['market_cap'],2000*scale)
            for security in ('STOCK','ADR'):
                row=screener.row(dict(symbol='A',name='A'),[],value,dict(lastPrice=20,currency='USD'),
                                 dict(sharesOutstanding=100*scale,securityType=security))
                self.assertEqual(row['dividend_yield'],.1 if security=='STOCK' else None)
                self.assertEqual(row['payout_ratio'],.4)

    def test_growth_uses_annual_values_and_blocks_internal_jump(self):
        shares=yearly([100]*4)
        value=self.parse(CommonStockDividendsPerShareDeclared=yearly([1,1.1,1.21,1.331]),
                         EarningsPerShareDiluted=yearly([5,5.5,6.05,6.655]),NetIncomeLoss=yearly([500,550,605,665.5]))
        for name in ('dividend_growth','dividend_growth_1y','eps_growth','eps_growth_1y'):self.assertAlmostEqual(value[name],.1)
        years=[dict(dps=1,eps=2,diluted_shares=count) for count in (100,200,200,200)]
        self.assertIsNone(m.per_share_growth(years,'dps',3));self.assertEqual(m.per_share_growth(years,'eps',1),0)

    def test_booking_fallback_uses_latest_years_and_keeps_primary_income(self):
        value=self.parse(NetIncomeLoss=yearly([1],2015),NetIncomeLossAvailableToCommonStockholdersBasic=yearly([500]*4))
        self.assertEqual([year['end'] for year in value['years']][-1],'2025-12-31')
        self.assertEqual(value['years'][-1]['net_income'],500);self.assertEqual(value['eps'],5)
        value=self.parse(NetIncomeLossAvailableToCommonStockholdersBasic=yearly([999]*4))
        self.assertEqual(value['years'][-1]['net_income'],500);self.assertEqual(value['net_income_ttm']['value'],500)


if __name__=='__main__':unittest.main()
