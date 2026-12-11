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

    def test_foreign_currency_filer_is_unavailable(self):
        data=company(NetIncomeLoss=yearly([1],2025));data['facts']['us-gaap']['NetIncomeLoss']['units']['CNY']=yearly([7],2025)
        with self.assertRaisesRegex(m.Unavailable,'통화'):m.summarize(data)

    def test_nasdaq_cik_requires_matching_sec_ticker(self):
        import json
        self.assertEqual(m.parse_isins('<table><tr><th>Ticker</th><th>ISIN</th></tr><tr><td>NEW</td><td>US0000000001</td></tr></table>'),{'NEW':'US0000000001'})
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'CACHE',Path(tmp)),patch.object(m,'nasdaq100',return_value={'NEW':'US0000000001'}),\
             patch.object(m,'wikidata_ciks',return_value=[1,2]),patch.object(m,'download') as download:
            download.side_effect=[json.dumps(dict(tickers=t)).encode() for t in (['OLD'],['NEW'])]
            self.assertEqual(m.nasdaq_cik('NEW'),2);self.assertEqual(m.nasdaq_cik('NEW'),2)
            self.assertEqual(download.call_count,2);self.assertIsNone(m.nasdaq_cik('OTHER'))


if __name__=='__main__':unittest.main()
