import datetime as dt
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import candles as c


def row(stamp, price=10):
    return dict(timestamp=stamp+'+09:00',openPrice=price,highPrice=price+1,lowPrice=price-1,
                closePrice=price,volume=5,currency='USD')


class GroupTests(unittest.TestCase):
    def test_midnight_and_sparse_minutes(self):
        data=[row('2026-12-11T23:59',9),row('2026-12-12T00:00',11),row('2026-12-12T00:04',12)]
        p=c.group(data,'5')
        self.assertEqual([dt.datetime.fromtimestamp(x['time'],dt.timezone.utc).strftime('%H:%M') for x in p],['00:00','00:05'])
        self.assertEqual([p[0][k] for k in ('open','high','low','close','volume')],[9,12,8,11,10])

    def test_calendar_groups(self):
        data=[row(d+'T14:00') for d in ('2025-12-31','2026-01-02','2026-01-05','2026-02-02')]
        for interval,times in [('1w',['2025-12-31','2026-01-05','2026-02-02']),('1M',['2025-12-31','2026-01-02','2026-02-02']),('1y',['2025-12-31','2026-01-02'])]:
            self.assertEqual([p['time'] for p in c.group(data,interval)],times)


class CacheTests(unittest.TestCase):
    def setUp(self):
        c.STORE.clear()
        self.addCleanup(c.STORE.clear)
        for obj,attr in ((c.toss,'token'),(c.time,'sleep')):
            mock=patch.object(obj,attr);mock.start();self.addCleanup(mock.stop)
        self.now=0
        self.fail=None
        self.offset=0
        self.latest=100
        self.adjust={}
        mock=patch.object(c,'page',side_effect=self.page);self.page_mock=mock.start();self.addCleanup(mock.stop)
        mock=patch.object(c.time,'monotonic',side_effect=lambda:self.now);mock.start();self.addCleanup(mock.stop)

    def page(self,symbol,base,cursor,access):
        start=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc)
        t=c.toss.timestamp(cursor) if cursor else start+dt.timedelta(days=self.latest)
        if self.fail==self.page_mock.call_count:raise ValueError('fixture')
        return {t:dict(close=self.adjust.get(t,1))},(t-dt.timedelta(days=1)).isoformat()

    def test_refresh_merge_overlap_and_adjustment(self):
        rows,_=c.load('A','1d',False);self.assertEqual(len(rows),5)
        c.load('A','1d',False);self.assertEqual(self.page_mock.call_count,5)
        self.now=20;self.latest+=2
        rows,_=c.load('A','1d',False);self.assertEqual(len(rows),7)
        self.now=40;self.latest-=2
        self.adjust[dt.datetime(2026,1,1,tzinfo=dt.timezone.utc)+dt.timedelta(days=self.latest)]=2
        rows,_=c.load('A','1d',False);self.assertEqual(len(rows),5);self.assertEqual(rows[-1]['close'],2)

    def test_limits_and_partial_failure(self):
        self.fail=3
        rows,more=c.load('A','1m',False);self.assertEqual(len(rows),2);self.assertTrue(more)
        self.fail=None
        rows,_=c.load('A','1m',True);self.assertEqual(len(rows),12)
        for base,limit in [('1m',100),('1d',60)]:
            while c.load('A',base,True)[1]:pass
            self.assertEqual(c.STORE['A',base].pages,limit)
