from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import fundamentals as m


def flow(start,end,value,form='10-K',filed=None):
    return dict(start=start,end=end,val=value,form=form,filed=filed or end)


def company(**concepts):
    units={name:{'units':{'shares' if 'Shares' in name else 'USD':items}} for name,items in concepts.items()}
    return dict(entityName='Example',facts={'us-gaap':units})


def yearly(values,first=2022):
    return [flow(f'{first+i}-01-01',f'{first+i}-12-31',v) for i,v in enumerate(values)]


def instant(values,first=2022):
    return [dict(end=f'{first+i}-12-31',val=v,form='10-K',filed=f'{first+i+1}-02-01') for i,v in enumerate(values)]


class FundamentalsTests(unittest.TestCase):
    def full(self,**changes):
        data=dict(Revenues=yearly([100,110,121,133.1]),OperatingIncomeLoss=yearly([10,15,20,39.93]),NetIncomeLoss=yearly([8,10,12,26.62]),
                  NetCashProvidedByUsedInOperatingActivities=yearly([10,10,10,10]),PaymentsToAcquirePropertyPlantAndEquipment=yearly([5,5,20,5]),
                  StockholdersEquity=instant([50,60,70,100]),Assets=instant([100,110,120,200]),
                  AssetsCurrent=instant([20,20,20,20]),LiabilitiesCurrent=instant([10,10,10,10]),
                  WeightedAverageNumberOfDilutedSharesOutstanding=yearly([10,10,10,10]))
        data.update(changes)
        return m.summarize(company(**{k:v for k,v in data.items() if v is not None}))

    def test_restatement_wins_and_quarters_are_not_annual(self):
        items=yearly([100])+[flow('2022-01-01','2022-12-31',90,filed='2024-02-01'),flow('2022-10-01','2022-12-31',30)]
        years=m.annual(m.records(company(Revenues=items)['facts']['us-gaap'],'Revenues'))
        self.assertEqual({k:v['val'] for k,v in years.items()},{'2022-12-31':90})

    def test_trailing_twelve_months_uses_longest_year_to_date(self):
        items=yearly([100,120])+[flow('2023-01-01','2023-09-30',80,'10-Q'),flow('2024-01-01','2024-06-30',70,'10-Q'),
                                 flow('2024-01-01','2024-09-30',110,'10-Q'),flow('2024-07-01','2024-09-30',40,'10-Q')]
        self.assertEqual(m.trailing(items),dict(value=150,end='2024-09-30'))
        self.assertEqual(m.trailing(yearly([100,120])),dict(value=120,end='2023-12-31'))
        self.assertIsNone(m.trailing(yearly([100,120])+[flow('2024-01-01','2024-09-30',110,'10-Q')]))

    def test_summary_derives_liabilities_cash_flow_and_scores(self):
        result=self.full()
        last=result['years'][-1]
        self.assertEqual((last['liabilities'],last['free_cash']),(100,5))
        scores={s['name']:s for s in result['scores']}
        # 10% growth is 60 points on the -5%..20% scale; 49.3% income growth is capped at 100.
        self.assertEqual([i['score'] for i in scores['growth']['items']],[60,60,100])
        self.assertEqual([i['score'] for i in scores['profitability']['items']],[100,100,100])
        self.assertEqual([i['score'] for i in scores['stability']['items']],[80,100,75])
        self.assertEqual(scores['stability']['score'],85)

    def test_loss_start_negative_equity_and_financial_company(self):
        result=self.full(NetIncomeLoss=yearly([-8,10,12,26.62]),StockholdersEquity=instant([50,60,70,-10]))
        scores={s['name']:s for s in result['scores']}
        self.assertIn('순이익 3년',scores['growth']['note'])
        self.assertEqual(scores['stability']['items'][0]['value'],'자본 마이너스')
        self.assertIn('ROE',scores['profitability']['note'])
        bank={s['name']:s for s in self.full(AssetsCurrent=None)['scores']}['stability']
        self.assertIsNone(bank['score']);self.assertIn('금융사',bank['note'])

    def test_no_us_gaap_annual_statement(self):
        with self.assertRaisesRegex(m.Unavailable,'ADR'):m.summarize(dict(facts={'ifrs-full':{}}))
        successor=company(NetIncomeLoss=[flow('2026-01-01','2026-06-30',5,'10-Q')])
        with self.assertRaisesRegex(m.Unavailable,'지주회사'):m.summarize(successor)

    def test_valuation_share_count_rules(self):
        summary=self.full()
        value=m.valuation(summary,20,10)
        self.assertEqual((value['market_cap'],value['pbr']),(200,2));self.assertAlmostEqual(value['per'],200/26.62)
        multiple=m.valuation(summary,20,5)
        self.assertEqual(multiple['market_cap'],200);self.assertIn('여러 종류',multiple['note'])
        self.assertEqual(m.valuation(dict(summary,diluted_shares=700.5),300,701_000_000)['market_cap'],300*701_000_000)
        for shares in (40,1):self.assertIsNone(m.valuation(summary,20,shares)['per'])
        self.assertIn('ADR',m.valuation(summary,20,10,ordinary=False)['note'])

    def test_cover_without_annual_report(self):
        import json
        today = m.dt.date(2026, 12, 12)
        for form in ('10-Q', '424B4'):
            item = dict(form=form, val=15, filed='2026-11-01', end='2026-10-30')
            data = dict(cik=123, facts=dict(dei=dict(EntityCommonStockSharesOutstanding=dict(units=dict(shares=[item])))))
            with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'CACHE', Path(tmp)), patch.object(m, 'download', return_value=json.dumps(data)):
                with self.assertRaises(m.Unavailable) as error:
                    m.load('NEW', listing_cik=123)
            summary = dict(cover_shares=error.exception.cover)
            value = m.valuation(summary, 20, 10, today=today)
            self.assertEqual((value['market_cap'], value['multiples'], value['per'], value['pbr']), (300, False, None, None))
            self.assertIsNone(m.valuation(summary, 20, 10, today=today+m.dt.timedelta(days=201))['market_cap'])

    def test_cover_page_share_count(self):
        dei=lambda *items:{'dei':{'EntityCommonStockSharesOutstanding':{'units':{'shares':[dict(val=v,end=e,filed=f) for v,e,f in items]}}}}
        self.assertEqual(m.cover_shares(dei((90,'2025-04-20','2025-05-01'),(100,'2026-10-30','2026-11-05'))),dict(value=100,end='2026-10-30'))
        classes = dei((100,'2026-10-30','2026-11-05'),(5,'2026-10-30','2026-11-05'))
        self.assertEqual(m.cover_shares(classes),dict(value=105,end='2026-10-30'))
        self.assertIsNone(m.cover_shares({}))
        today=m.dt.date(2026,12,12)
        summary=dict(self.full(),diluted_shares=None,cover_shares=dict(value=10,end='2026-10-30'))
        # No SEC diluted count: a fresh cover count that matches Toss within 5% unlocks every figure.
        value=m.valuation(summary,20,10.4,today=today)
        self.assertEqual((value['market_cap'],value['multiples']),(208,True));self.assertIsNotNone(value['per'])
        self.assertIn('표지',value['note'])
        for cover,listed in ((dict(value=10,end='2026-01-01'),10),(dict(value=10,end='2026-10-30'),11),(None,10),(dict(value=10,end='bad'),10)):
            self.assertIsNone(m.valuation(dict(summary,cover_shares=cover),20,listed,today=today)['market_cap'])
        # A merger: Toss and the cover agree but differ from the diluted count of the earnings period, so only the cap.
        merged=m.valuation(dict(summary,diluted_shares=6),20,10,today=today)
        self.assertEqual((merged['market_cap'],merged['per'],merged['pbr'],merged['multiples']),(200,None,None,False))
        # Counts that already gave a value keep the old rules even with a cover count.
        self.assertIn('여러 종류',m.valuation(dict(summary,diluted_shares=20,cover_shares=dict(value=10,end='2026-10-30')),20,10,today=today)['note'])
        self.assertIsNone(m.valuation(dict(summary,diluted_shares=10),20,10,today=today)['note'])

    def test_index_cik_table_and_unsupported_symbol(self):
        html='<table><tr><th>Symbol</th><th>Security</th><th>CIK</th></tr><tr><td>BRK.B</td><td>Berkshire</td><td>0001067983</td></tr></table>'
        self.assertEqual(m.parse_index_ciks(html),{'BRK-B':1067983})
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'CACHE',Path(tmp)),patch.object(m,'find_cik',return_value=None),patch.object(m,'sec_contact',return_value=''):
            with self.assertRaisesRegex(m.Unavailable,'SEC_CONTACT'):m.load('XYZ')

    def test_load_caches_summary(self):
        import json
        payload=json.dumps(company(NetIncomeLoss=yearly([1,2]))).encode()
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'CACHE',Path(tmp)),patch.object(m,'find_cik',return_value=1),\
             patch.object(m,'sec_contact',return_value=''),patch.object(m,'download',return_value=payload) as download:
            self.assertEqual(m.load('ABC'),m.load('abc'))
            self.assertEqual(download.call_count,1)

    def revenue(self,**concepts):
        return m.revenue_by_year(company(**concepts)['facts']['us-gaap'])

    def test_revenue_uses_total_not_one_part(self):
        tag='RevenueFromContractWithCustomerExcludingAssessedTax'
        self.assertEqual(self.revenue(Revenues=yearly([20]),**{tag:yearly([100])})['2022-12-31']['value'],100)
        bank=self.revenue(InterestAndDividendIncomeOperating=yearly([90]),**{tag:yearly([10])})
        self.assertIsNone(bank['2022-12-31']['value'])

    def test_revenue_smaller_than_its_first_nine_months_is_dropped(self):
        items=yearly([100,30])+[flow('2023-01-01','2023-09-30',80,'10-Q')]
        values=self.revenue(Revenues=items)
        self.assertEqual([v['value'] for v in values.values()],[100,None])
        # The first filing was right and only the later one is wrong.
        items[1:2]=[flow('2023-01-01','2023-12-31',110,filed='2024-02-01'),flow('2023-01-01','2023-12-31',30,filed='2024-08-01'),
                    flow('2023-01-01','2023-09-30',80,'10-Q',filed='2024-10-30')]
        self.assertEqual([tuple(v.values()) for v in self.revenue(Revenues=items).values()],[(100,True),(110,True)])

    def test_spin_off_restatement_blocks_growth_across_the_break(self):
        items=yearly([130,125,120])+[flow('2023-01-01','2023-09-30',93,'10-Q'),flow('2023-01-01','2023-12-31',66,filed='2025-12-31'),flow('2024-01-01','2024-12-31',67,filed='2025-12-31'),flow('2025-01-01','2025-12-31',68)]
        self.assertEqual([v['comparable'] for v in self.revenue(Revenues=items).values()],[True,False,True,True])
        years=m.summarize(company(Revenues=items,NetIncomeLoss=yearly([1,1,1,1])))['years']
        self.assertIsNone(m.growth_rate(years,'revenue',3));self.assertAlmostEqual(m.growth_rate(years,'revenue',1),68/67-1)

    def test_reporting_currency(self):
        for currency in ('EUR', 'CNY'):
            data = company(NetIncomeLoss=yearly([1], 2025), Revenues=yearly([10], 2025))
            for concept, val in [('NetIncomeLoss', 7), ('Revenues', 70)]:
                units = data['facts']['us-gaap'][concept]['units']
                units[currency] = yearly([val], 2025)
                if currency == 'EUR':
                    del units['USD']
            result = m.summarize(data)
            self.assertEqual((result['currency'], result['years'][0]['revenue'], result['net_income_ttm']['value']),
                             (currency, 70, 7))

    def test_ifrs_profitability_and_shares(self):
        facts = {tag: {'units': {'EUR': records}} for tag, records in {
            'Revenue': yearly([100]), 'RevenueFromContractsWithCustomers': yearly([80]),
            'ProfitLossFromOperatingActivities': yearly([25]), 'ProfitLoss': yearly([22]),
            'ProfitLossAttributableToOwnersOfParent': yearly([20]), 'Equity': instant([50]),
        }.items()}
        facts['AdjustedWeightedAverageShares'] = {'units': {'shares': yearly([10])}}
        facts['DilutedEarningsLossPerShare'] = {'units': {'EUR/shares': yearly([2])}}
        facts['DividendsPaidOrdinaryShares'] = {'units': {'EUR': yearly([10])}}
        result = m.summarize(dict(facts={'ifrs-full': facts}))
        self.assertEqual((result['currency'], result['years'][0]['end'], result['payout_ratio']), ('EUR', '2022-12-31', .5))
        self.assertEqual([i['value'] for i in result['scores'][1]['items']], ['25.0%', '20.0%', '40.0%'])

    def test_predecessor_load(self):
        import json
        prior = flow('2025-01-01', '2025-09-30', 60, '10-Q')
        old = company(NetIncomeLoss=yearly([100], 2025)+[prior])
        successor = company(NetIncomeLoss=[dict(prior, val=70, filed='2026-10-01'),
                                          flow('2026-01-01', '2026-09-30', 90, '10-Q')])
        successor['entityName'] = 'New holding company'
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'CACHE', Path(tmp)), \
             patch.object(m, 'find_cik', return_value=2115436), patch.object(m, 'sec_contact', return_value=''), \
             patch.object(m, 'download', side_effect=[json.dumps(successor), json.dumps(old)]) as download:
            result = m.load('XOM')
        self.assertEqual([c.args[0] for c in download.call_args_list], [m.FACTS_URL.format(c) for c in (2115436, 34088)])
        self.assertEqual(result['company'], successor['entityName'])
        self.assertIn('0002115436', result['source_url'])
        self.assertEqual(result['years'][-1]['net_income'], 100)
        self.assertEqual(result['net_income_ttm'], dict(value=120, end='2026-09-30'))

    def test_valuation_currency(self):
        summary = self.full()
        del summary['currency']
        self.assertAlmostEqual(m.valuation(summary, 20, 10)['per'], 200/26.62)
        value = m.valuation(dict(summary, currency='EUR'), 20, 10)
        self.assertEqual((value['market_cap'], value['per'], value['pbr']), (200, None, None))
        self.assertIn('재무제표 통화(EUR)', value['note'])

    def test_latest_equity_across_concepts(self):
        for taxonomy, income, first, second in [
                ('us-gaap', 'NetIncomeLoss', 'StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'),
                ('ifrs-full', 'ProfitLoss', 'EquityAttributableToOwnersOfParent', 'Equity')]:
            facts = {income: {'units': {'USD': yearly([10], 2025)}},
                     first: {'units': {'USD': instant([20], 2018)}},
                     second: {'units': {'USD': instant(list(range(30, 37)), 2019)}}}
            data = dict(facts={taxonomy: facts})
            self.assertEqual(m.summarize(data)['latest_equity'], dict(end='2025-12-31', value=36))
            facts[first]['units']['USD'].extend(instant([40], 2025))
            self.assertEqual(m.summarize(data)['latest_equity'], dict(end='2025-12-31', value=40))

    def test_ifrs_operating_profit_switch(self):
        facts = {name: {'units': {'EUR': values}} for name, values in [
            ('ProfitLoss', yearly([10, 11], 2024)), ('ProfitLossFromOperatingActivities', yearly([15], 2024)),
            ('OperatingProfitLossOperating', yearly([19, 20], 2024))]}
        result = m.summarize(dict(facts={'ifrs-full': facts}))
        self.assertEqual([y['operating_income'] for y in result['years']], [15, 20])

    def test_combined_valuation_notes(self):
        result = m.valuation(dict(self.full(), currency='EUR'), 20, 5)
        self.assertEqual(result['market_cap'], 200)
        self.assertEqual(result['note'], '여러 종류의 주식을 발행한 것으로 보여, SEC 공시의 전체 희석 주식 수로 계산했습니다. 재무제표 통화(EUR)가 주가 통화와 달라 PER과 PBR을 계산하지 않습니다.')

    def test_stale_diluted_shares(self):
        for year, expected in [(2013, 12), (2024, 10)]:
            result = m.summarize(company(NetIncomeLoss=yearly([20], 2025),
                                         WeightedAverageNumberOfDilutedSharesOutstanding=yearly([10], year),
                                         WeightedAverageNumberOfSharesOutstandingBasic=yearly([12], 2025)))
            self.assertEqual(result['diluted_shares'], expected)
            self.assertIsNone(result['years'][-1]['diluted_shares'])

    def test_latest_verified_eps_and_dividend_cash(self):
        def series(value):
            return yearly([value], 2025)+[flow('2025-01-01','2025-03-31',1,'10-Q'),
                                        flow('2026-01-01','2026-03-31',2,'10-Q')]
        data = company(NetIncomeLoss=series(100), WeightedAverageNumberOfDilutedSharesOutstanding=yearly([10], 2025),
                       PaymentsOfDividendsCommonStock=yearly([20], 2025), PaymentsOfDividends=series(30))
        facts = data['facts']['us-gaap']
        facts[m.EPS_TAGS[0]] = {'units': {'USD/shares': yearly([10], 2025)}}
        facts[m.EPS_TAGS[1]] = {'units': {'USD/shares': series(10)}}
        result = m.summarize(data)
        self.assertEqual((result['eps'], result['dps'], result['years'][-1]['eps']), (11, 3.1, 10))

    def test_nasdaq_cik_requires_matching_sec_ticker(self):
        import json
        self.assertEqual(m.parse_isins('<table><tr><th>Ticker</th><th>ISIN</th></tr><tr><td>NEW</td><td>US0000000001</td></tr></table>'),{'NEW':'US0000000001'})
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'CACHE',Path(tmp)),patch.object(m,'nasdaq100',return_value={'NEW':'US0000000001'}),\
             patch.object(m,'wikidata_ciks',return_value=[1,2]),patch.object(m,'download') as download:
            download.side_effect=[json.dumps(dict(tickers=t)).encode() for t in (['OLD'],['NEW'])]
            self.assertEqual(m.nasdaq_cik('NEW'),2);self.assertEqual(m.nasdaq_cik('NEW'),2)
            self.assertEqual(download.call_count,2);self.assertIsNone(m.nasdaq_cik('OTHER'))


if __name__=='__main__':unittest.main()
