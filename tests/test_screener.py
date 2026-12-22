import datetime as dt
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from fastapi.testclient import TestClient
from web import app as module
import screener as m

IDLE=dict(running=False,done=0,total=0,error=None,finished=None,stage=None,updated=None)


def summary():
    years=[dict(revenue=100*1.1**i,operating_income=20,net_income=10) for i in range(4)]
    return dict(years=years,scores=[dict(name='growth',score=60),dict(name='profitability',score=70),dict(name='stability',score=None)],
                diluted_shares=10,net_income_ttm=dict(value=10),latest_equity=dict(value=50))


class ListingTests(unittest.TestCase):
    def test_ipo_sources_cached(self):
        today = dt.date.today()
        html = ('<table><tr><th>IPO Date</th><th>Symbol</th></tr>'
                f'<tr><td>{today:%b %d, %Y}</td><td>NEW</td></tr>'
                '<tr><td>Jan 01, 2000</td><td>OLD</td></tr></table>')
        detail = 'ticker:"NEW",cik:"00123",lastUpdated:1796947200000,id:"sharesout",hover:"1,234"'
        with tempfile.TemporaryDirectory() as tmp, patch.object(m.fundamentals, 'CACHE', Path(tmp)), \
                patch.object(m.listings, 'page', side_effect=[html, html, detail]) as page:
            for _ in range(2):
                self.assertEqual(m.listings.recent(today), {'NEW': today.isoformat()})
                self.assertEqual(m.listings.details('NEW', today)['shares']['value'], 1234)
            self.assertEqual(page.call_count, 3)
            # Expired copies are used when the site is down.
            for path in Path(tmp).rglob('*.json'):
                path.write_text(path.read_text().replace(today.isoformat(), str(today-dt.timedelta(days=2)), 1))
            page.side_effect = OSError('offline')
            self.assertEqual(len(m.listings.recent(today)), 1)
            self.assertEqual(m.listings.details('NEW', today)['shares']['value'], 1234)
            self.assertGreater(page.call_count, 3)


    def test_company_shares(self):
        today = dt.date(2026, 12, 22)
        def shares(symbol, listed, count, diluted=None, ordinary=True):
            with patch.object(m.listings, 'details', return_value=dict(shares=dict(value=count, end='2026-12-22'))):
                return m.listings.company_shares(symbol, listed, diluted, ordinary, today)
        self.assertEqual(shares('V', 100, 102), 100)
        self.assertIsNone(shares('V', 100, 110))
        self.assertEqual((shares('BRK.B', 100, 150), shares('IBKR', 150, 40)), (150, 150))
        self.assertEqual((shares('BRK.B', 100, 90), shares('IBKR', 40, 150)), (None, None))
        self.assertEqual(shares('PDD', 100, 100, 410, False), 100)
        self.assertIsNone(shares('PDD', 100, 100, 100, False))
        self.assertIsNone(shares('TSM', 100, 100, 100, False))

    def test_market_cap_only_row(self):
        data = dict(summary(), diluted_shares=None)
        quote, info = dict(lastPrice='20', currency='USD'), dict(sharesOutstanding='10', securityType='STOCK')
        found = dict(cik=1, shares=dict(value=10, end=dt.date.today().isoformat()))
        with patch.object(m.listings, 'details', return_value=found):
            item = m.row(dict(symbol='V', name='V'), [], data, quote, info, '정보기술')
        self.assertEqual((item['market_cap'], item['per'], item['psr'], item['cap_only']), (200, None, None, True))
        self.assertIn('시가총액만', m.fairvalue.residual_income(item, data)['note'])
        self.assertEqual(m.fairvalue.fit([item]).get('results', {}), {})
        with patch.object(m.listings, 'details', side_effect=OSError('offline')):
            item = m.row(dict(symbol='V', name='V'), [], data, quote, info, '정보기술')
        self.assertIsNone(item['market_cap'])
        self.assertNotIn('cap_only', item)


class ScreenerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        listed=[dict(symbol=s,name=s) for s in ('AAA','BRK.B','NEW','OUTSIDE')]
        self.loads={'AAA':summary(),'BRK.B':summary(),'NEW':m.fundamentals.Unavailable('없음')}
        self.settings=[patch.object(m.listings,'recent',return_value={}),patch.object(m.listings,'page',side_effect=OSError('offline')),
                       patch.object(m.history,'FOLDER',Path(self.tmp.name)/'history'),
                       patch.object(m,'SNAPSHOT',Path(self.tmp.name)/'screener.json'),
                       patch.object(m,'TECHNICAL_CACHE',Path(self.tmp.name)/'technicals'),
                       patch.object(m.fundamentals,'classifications',return_value={}),
                       patch.object(m.toss,'fetch',side_effect=self.fetch),
                       patch.dict(m.STATE,IDLE),patch.object(m.time,'sleep'),
                       patch.object(m.stock_search,'catalog',return_value=listed),patch.object(m.fundamentals,'sp500',return_value={'AAA':1,'BRK-B':2,'NEW':3}),patch.object(m.fundamentals,'nasdaq100',return_value={'AAA':'x'}),
                       patch.object(m.fundamentals,'load',side_effect=self.load),patch.object(m.toss,'token',return_value='test'),
                       patch.object(m.toss,'request',side_effect=self.request)]
        for setting in self.settings:setting.start()
        self.client=TestClient(module.app)

    def tearDown(self):
        for setting in reversed(self.settings):setting.stop()
        self.tmp.cleanup()

    def load(self,symbol,days,**kwargs):
        value=self.loads[symbol]
        if isinstance(value,Exception):raise value
        return value

    def request(self,path,token):
        symbols=path.split('symbols=')[1].split('%2C')
        if '/prices?' in path:return dict(result=[dict(symbol=s,lastPrice='20',currency='USD') for s in symbols])
        return dict(result=[dict(symbol=s,sharesOutstanding='10',securityType='STOCK') for s in symbols])

    def fetch(self,symbol,bars,end,access,**kwargs):
        kwargs['before_request']()
        return ([dict(timestamp=(end-dt.timedelta(days=252-i)).isoformat(),
                      closePrice=100+i,highPrice=101+i,lowPrice=99+i,volume=100) for i in range(253)],2)

    def test_collects_index_members_only(self):
        m.work();data=m.read()
        self.assertEqual([s['symbol'] for s in data['stocks']],['AAA','BRK.B','NEW'])
        self.assertEqual(data['without_financials'],['NEW'])
        stock=data['stocks'][0]
        self.assertEqual([s['indices'] for s in data['stocks']],[['SP500','NASDAQ100'],['SP500'],['SP500']])
        self.assertEqual((stock['market_cap'],stock['per'],stock['growth'],stock['stability']),(200,20,60,None))
        self.assertEqual(stock['levels'], summary()['years'][-1])
        self.assertAlmostEqual(stock['revenue_growth'],.1)
        self.assertEqual((m.STATE['done'],m.STATE['total'],m.STATE['error']),(3,3,None))

    def test_recent_listing_threshold_and_missing_cover(self):
        date = dt.date.today().isoformat()
        m.listings.recent.return_value = dict(NEW=date, OUTSIDE=date)
        self.loads['OUTSIDE'] = m.fundamentals.Unavailable('연간 실적 없음')
        details = dict(cik=123, shares=dict(value=10, end=date))
        with patch.object(m.listings, 'details', return_value=details):
            m.work()
            data = m.read()
            member, ipo = data['stocks'][-2:]
            self.assertEqual((member['symbol'], member['market_cap']), ('NEW', 200))
            self.assertEqual((ipo['symbol'], ipo['indices'], ipo['market_cap']), ('OUTSIDE', [], 200))
            self.assertIsNone(ipo['per'])
            self.assertEqual(data['without_financials'], ['NEW', 'OUTSIDE'])
            m.fundamentals.load.assert_called_with('OUTSIDE', m.FACTS_DAYS, listing_cik=123)
            m.listings.recent.return_value = dict(OUTSIDE=date)
            details['shares']['value'] = 9
            m.work()
            self.assertEqual(len(m.read()['stocks']), 3)

    def test_listing_network_failure(self):
        m.listings.recent.side_effect = OSError('offline')
        self.loads['NEW'].cover = dict(value=15, end=dt.date.today().isoformat())
        m.work()
        data = m.read()
        self.assertTrue(data['complete'])
        self.assertTrue(data['listings_failed'])
        self.assertEqual([r['market_cap'] for r in data['stocks']], [200, 200, 300])

    def test_partial_listing_failure_keeps_other_listings(self):
        date = dt.date.today().isoformat()
        m.stock_search.catalog.return_value.append(dict(symbol='OTHER', name='Other'))
        m.listings.recent.return_value = dict(OUTSIDE=date, OTHER=date)
        self.loads['OUTSIDE'] = summary()
        details = dict(cik=123, shares=dict(value=10, end=date))
        with patch.object(m.listings, 'details', side_effect=[details, OSError('offline')]) as lookup:
            m.work()
        self.assertEqual(lookup.call_count, 2)
        data = m.read()
        self.assertEqual([r['symbol'] for r in data['stocks']], ['AAA', 'BRK.B', 'NEW', 'OUTSIDE'])
        self.assertEqual((data['failed'], data['listings_failed']), (['OTHER'], False))

    def test_listing_without_reachable_financials_stays(self):
        date = dt.date.today().isoformat()
        m.listings.recent.return_value = dict(OUTSIDE=date)
        self.loads['OUTSIDE'] = OSError('offline')
        with patch.object(m.listings, 'details', return_value=dict(cik=123, shares=dict(value=10, end=date))):
            m.work()
        data = m.read()
        self.assertEqual((data['stocks'][-1]['symbol'], data['stocks'][-1]['market_cap']), ('OUTSIDE', 200))
        self.assertEqual(data['failed'], ['OUTSIDE'])
        # Saved figures that cannot be calculated must not discard the listing either.
        self.loads['OUTSIDE'] = dict(summary(), scores=None)
        with patch.object(m.listings, 'details', return_value=dict(cik=123, shares=dict(value=10, end=date))):
            m.work()
        self.assertEqual((m.read()['stocks'][-1]['symbol'], m.read()['listings_failed']), ('OUTSIDE', False))

    def test_failed_download_uses_saved_financials(self):
        def load(symbol, days, cache_only=False, **kwargs):
            if symbol == 'AAA' and not cache_only:
                raise OSError('down')
            return self.load(symbol, days)
        with patch.object(m.fundamentals, 'load', side_effect=load):
            m.work()
        data = m.read()
        self.assertEqual((data['stocks'][0]['symbol'], data['stocks'][0]['per'], data['failed']), ('AAA', 20, ['AAA']))

    def test_unavailable_and_foreign_currency_rows(self):
        self.loads['AAA']['currency'] = 'EUR'
        m.work()
        foreign, _, bare = m.read()['stocks']
        self.assertEqual((bare['price'], bare['financials_note']), (20, '없음'))
        self.assertIsNotNone(bare['rsi'])
        self.assertTrue(all(bare[key] is None for key in set(m.FIELDS)-set(m.TECHNICAL_FIELDS)-{'price'}))
        self.assertTrue(all(foreign[key] is None for key in ('per', 'pbr', 'psr', 'fcf_yield', 'dividend_yield', 'dps', 'eps')))
        self.assertAlmostEqual(foreign['net_margin'], 10/self.loads['AAA']['years'][-1]['revenue'])

    def test_history_failure_and_recovery(self):
        with patch.object(m.history, 'archive', side_effect=OSError('full')):
            m.work()
        self.assertTrue(m.read()['complete'])
        self.assertIsNone(m.status()['error'])
        self.assertIn('full', m.status()['history_error'])
        m.work()
        data = m.read()
        self.assertEqual(m.history.load(data['requested_session']), data)
        self.assertIsNone(m.status()['history_error'])

    def test_technical_closes_version(self):
        import json
        session = m.toss.last_session()
        m.fetch_technicals('AAA', session, lambda: None)
        path = m.technical_path('AAA')
        data = json.loads(path.read_text())
        self.assertEqual(data['version'], 2)
        self.assertEqual(data['closes'], [[str(session-dt.timedelta(days=252-i)), 100+i] for i in range(253)])
        data['closes'] = data['closes'][-70:]
        path.write_text(json.dumps(data))
        self.assertEqual(m.cached_closes('AAA'), data['closes'])
        self.assertNotIn('closes', m.cached_technicals('AAA', session))
        path.write_text(json.dumps(dict(data, version=1)))
        self.assertIsNone(m.cached_technicals('AAA', session))
        self.assertEqual(m.cached_closes('AAA'), [])

    def test_requests_are_split_into_batches(self):
        with patch.object(m,'BATCH',2):self.assertEqual(len(m.batches('prices',['A','B','C'],'test')),3)
        self.assertEqual(m.toss.request.call_count,2)

    def test_failure_keeps_previous_snapshot(self):
        m.work();before=m.SNAPSHOT.read_text()
        self.loads['AAA']=HTTPError('https://example.invalid',429,'',{},None)
        m.work()
        self.assertEqual(m.SNAPSHOT.read_text(),before);self.assertIn('SEC가 요청을 제한',m.status()['error'])
        self.loads['AAA']=summary()
        with patch.object(m.toss,'request',side_effect=m.toss.TossHTTPError(401,'secret detail')):m.work()
        self.assertIn('토스 API',m.status()['error']);self.assertNotIn('secret',m.status()['error'])

    def test_single_failure_is_reported_but_not_fatal(self):
        self.loads['AAA']=OSError('down');m.work()
        self.assertEqual(m.read()['failed'],['AAA']);self.assertEqual(len(m.read()['stocks']),2)

    def test_refresh_only_when_old_and_not_after_recent_failure(self):
        with patch.object(m,'refresh') as refresh:
            m.refresh_if_old(dict(complete=True,requested_session=m.toss.last_session().isoformat()));refresh.assert_not_called()
            m.refresh_if_old(dict(complete=True,requested_session='2026-01-02'));m.refresh_if_old(None)
            self.assertEqual(refresh.call_count,2)
            m.STATE.update(error='실패',finished=m.now());m.refresh_if_old(None)
            self.assertEqual(refresh.call_count,2)

    def test_page_and_api(self):
        self.assertIn('href="/screener" aria-current="page"',self.client.get('/screener').text)
        self.assertEqual(self.client.post('/api/screener/refresh',headers={'origin':'https://unrelated.invalid'}).status_code,403)
        first=self.client.get('/api/screener').json()
        self.assertEqual((first['updated'],first['stocks']),(None,[]))
        deadline=time.monotonic()+5
        while m.status()['running'] and time.monotonic()<deadline:pass
        rows = self.client.get('/api/screener').json()['stocks']
        self.assertEqual(len(rows),3)
        self.assertNotIn('levels', rows[0])

    def test_second_refresh_is_ignored_while_running(self):
        m.STATE['running']=True
        self.assertFalse(m.refresh())

    def test_thread_start_failure_clears_stage(self):
        with patch.object(m.threading.Thread,'start',side_effect=RuntimeError('fixture')):
            with self.assertRaises(RuntimeError):m.refresh()
        self.assertFalse(m.STATE['running']);self.assertIsNone(m.STATE['stage'])

    def test_financial_fcf_requires_current_balances(self):
        data=summary();last=data['years'][-1];last['free_cash']=10
        def value(sector):
            return m.row(dict(symbol='A',name='A'),[],data,dict(lastPrice=20,currency='USD'),
                         dict(sharesOutstanding=10,securityType='STOCK'),sector)['fcf_yield']
        for sector in ('금융',None):
            self.assertIsNone(value(sector))
            last['current_assets']=30;self.assertIsNone(value(sector))
            last['current_liabilities']=10;self.assertEqual(value(sector),.05)
            last['current_assets']=None;self.assertIsNone(value(sector))
            last.pop('current_assets');last.pop('current_liabilities')
        self.assertEqual(value('정보기술'),.05)
        with patch.object(m.fundamentals,'classifications',return_value={'AAA':dict(sector='금융',industry='Banks')}):
            self.loads['AAA']=data;m.work()
        self.assertIsNone(m.read()['stocks'][0]['fcf_yield'])

    def test_stage_one_saved_before_prices_and_resume(self):
        def fetch(*args,**kwargs):
            snapshot=m.read()
            self.assertFalse(snapshot['complete'])
            self.assertEqual(m.status()['stage'],'prices')
            self.assertTrue(all('rsi' in item for item in snapshot['stocks']))
            return self.fetch(*args,**kwargs)
        with patch.object(m.toss,'fetch',side_effect=fetch):m.work()
        self.assertTrue(m.read()['complete'])
        self.assertEqual(m.status()['updated'],m.read()['updated'])
        with patch.object(m.toss,'fetch') as fetch:m.work();fetch.assert_not_called()

    def test_single_price_failure_and_recent_fallback(self):
        m.work()
        session=m.toss.last_session()
        path=m.technical_path('AAA')
        cached=__import__('json').loads(path.read_text())
        cached['session']=(session-dt.timedelta(days=1)).isoformat()
        cached['metrics']['technical_date']=(session-dt.timedelta(days=7)).isoformat()
        m.fundamentals.write_cache(path,cached)
        with patch.object(m.toss,'fetch',side_effect=ValueError('down')):m.work()
        data=m.read();self.assertTrue(data['complete']);self.assertEqual(data['price_failed'],['AAA'])
        self.assertIsNotNone(data['stocks'][0]['rsi'])
        cached['metrics']['technical_date']=(session-dt.timedelta(days=8)).isoformat()
        m.fundamentals.write_cache(path,cached)
        with patch.object(m.toss,'fetch',side_effect=ValueError('down')):m.work()
        self.assertIsNone(m.read()['stocks'][0]['rsi'])

    def test_interrupted_run_resumes_completed_symbols(self):
        def interrupted(symbol,*args,**kwargs):
            if symbol=='BRK.B':raise m.toss.TossHTTPError(401,'fixture')
            return self.fetch(symbol,*args,**kwargs)
        with patch.object(m.toss,'fetch',side_effect=interrupted):m.work()
        self.assertFalse(m.read()['complete']);self.assertTrue(m.technical_path('AAA').exists())
        with patch.object(m.toss,'fetch',side_effect=self.fetch) as fetch,patch.object(m.toss,'token',return_value='test') as token:
            m.work()
            self.assertEqual([call.args[0] for call in fetch.call_args_list],['BRK.B','NEW'])
            self.assertEqual(token.call_count,3)
        self.assertTrue(m.read()['complete'])

    def test_price_auth_and_consecutive_failures_keep_stage_one(self):
        for error in (m.toss.TossHTTPError(401,'private'),m.toss.TossHTTPError(403,'private')):
            with patch.object(m.toss,'fetch',side_effect=error):m.work()
            self.assertFalse(m.read()['complete']);self.assertIn('권한',m.status()['error'])
            self.assertNotIn('private',m.status()['error'])
        result=dict(stocks=[dict(symbol='S'+str(i)) for i in range(12)],price_failed=[],complete=False)
        with patch.object(m.toss,'fetch',side_effect=ValueError('down')) as fetch:
            with self.assertRaisesRegex(ValueError,'10개'):m.prices(result,m.toss.last_session())
            self.assertEqual(fetch.call_count,10)

    def test_intermediate_refresh_and_cached_status(self):
        with patch.object(m,'refresh') as refresh:
            m.refresh_if_old(dict(updated=m.now().isoformat(),complete=False));refresh.assert_called_once()
        m.work()
        with patch.object(m,'read') as read:
            m.status();m.status();read.assert_not_called()

    def test_pacing_across_symbols_and_pages(self):
        clock=[0.0];starts=[]
        def sleep(seconds):clock[0]+=seconds
        def fetch(symbol,bars,end,access,**kwargs):
            for _ in range(2):kwargs['before_request']();starts.append(clock[0])
            return self.fetch(symbol,bars,end,access,**dict(kwargs,before_request=lambda:None))
        with patch.object(m.time,'monotonic',side_effect=lambda:clock[0]),patch.object(m.time,'sleep',side_effect=sleep),\
             patch.object(m.toss,'fetch',side_effect=fetch):m.work()
        self.assertEqual(len(starts),6)
        for a,b in zip(starts,starts[1:]):self.assertGreaterEqual(b-a,1.05-1e-9)

    def test_new_financial_fields_and_missing_inputs(self):
        data=summary();last=data['years'][-1]
        last.update(revenue=100,net_income=10,operating_income=20,equity=50,assets=200,
                    liabilities=150,current_assets=60,current_liabilities=30,free_cash=-5)
        stock=m.row(dict(symbol='A',name='A'),[],data,dict(lastPrice=20,currency='USD'),dict(sharesOutstanding=10,securityType='STOCK'))
        expected=dict(pbr=4,psr=2,fcf_yield=-.025,net_margin=.1,roe=.2,roa=.05,debt_ratio=3,current_ratio=2)
        for key,value in expected.items():self.assertAlmostEqual(stock[key],value)
        self.assertAlmostEqual(stock['revenue_growth_1y'],100/data['years'][-2]['revenue']-1)
        self.assertEqual(stock['net_income_growth'],0)
        stock=m.row(dict(symbol='A',name='A'),[],data,dict(lastPrice=None,currency='USD'),dict(sharesOutstanding=None,securityType='STOCK'))
        for key in ('price','market_cap','pbr','psr','fcf_yield'):self.assertIsNone(stock[key])
        self.assertIsNone(m.finite(float('inf')))
        # A merger confirmed by the cover page: market cap only, no ratios built on it.
        merged=dict(data,cover_shares=dict(value=100,end=m.dt.date.today().isoformat()))
        stock=m.row(dict(symbol='A',name='A'),[],merged,dict(lastPrice=20,currency='USD'),dict(sharesOutstanding=100,securityType='STOCK'))
        self.assertEqual(stock['market_cap'],2000)
        for key in ('per','pbr','psr','fcf_yield'):self.assertIsNone(stock[key])
        for security,shares in (('ADR',10),('STOCK',100)):
            stock=m.row(dict(symbol='A',name='A'),[],data,dict(lastPrice=20,currency='USD'),dict(sharesOutstanding=shares,securityType=security))
            for key in ('market_cap','pbr','psr','fcf_yield'):self.assertIsNone(stock[key])
        for year in data['years']:year['net_income']=None;year['revenue']=None
        last.update(equity=float('inf'),current_liabilities=None)
        stock=m.row(dict(symbol='A',name='A'),[],data,dict(lastPrice=20,currency='USD'),dict(sharesOutstanding=10,securityType='STOCK'))
        for key in ('roe','psr','net_margin','net_income_growth','revenue_growth_1y','debt_ratio','current_ratio'):self.assertIsNone(stock[key])

    def test_all_groups_render_and_api_new_fields(self):
        page=self.client.get('/screener').text
        self.assertIn('id="tab-dividend"',page)
        self.assertIn('특별배당을 포함',page)
        self.assertLess(page.index('id="tab-growth"'),page.index('id="tab-dividend"'))
        self.assertLess(page.index('id="tab-dividend"'),page.index('id="tab-stability"'))
        for group in m.GROUPS:self.assertIn('id="tab-'+group['key']+'"',page)
        for key in m.FIELDS:self.assertIn('name="'+key+'_min"',page)
        m.work()
        with patch.object(m,'refresh_if_old'):
            data=self.client.get('/api/screener').json()
        for key in m.FIELDS:self.assertIn(key,data['stocks'][0])


if __name__=='__main__':unittest.main()
