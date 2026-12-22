import datetime as dt
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import toss_api as m


def candle(day, close=100):
    return dict(timestamp=day+'T00:00:00+09:00',openPrice='100',highPrice=str(max(110,close)),
                lowPrice='90',closePrice=str(close),volume='10',currency='KRW')


class Tests(unittest.TestCase):
    def test_us_holidays(self):
        day=dt.date
        # NYSE published calendars.
        self.assertEqual(m.us_holidays(2026),{day(2026,1,1),day(2026,1,19),day(2026,2,16),day(2026,4,3),day(2026,5,25),
                         day(2026,6,19),day(2026,7,3),day(2026,9,7),day(2026,11,26),day(2026,12,25)})
        self.assertEqual(m.us_holidays(2027),{day(2027,1,1),day(2027,1,18),day(2027,2,15),day(2027,3,26),day(2027,5,31),
                         day(2027,6,18),day(2027,7,5),day(2027,9,6),day(2027,11,25),day(2027,12,24)})
        self.assertEqual(len(m.us_holidays(2028)),9)
        at=lambda *value:dt.datetime(*value,tzinfo=m.NEW_YORK)
        self.assertEqual(m.last_session(at(2026,12,25,18)),day(2026,12,24))
        self.assertEqual(m.last_session(at(2026,12,27,12)),day(2026,12,24))
        self.assertEqual(m.last_session(at(2027,1,1,18)),day(2026,12,31))
        self.assertEqual(m.last_session(at(2026,12,25,18),korean=True),day(2026,12,25))

    def test_request_hook_includes_retries(self):
        import io
        from urllib.error import HTTPError
        times=[];clock=[0.0]
        def pace():
            if times:clock[0]=max(clock[0],times[-1]+1.05)
            times.append(clock[0])
        def sleep(seconds):clock[0]+=seconds
        with patch.object(m.urllib.request,'build_opener') as factory,patch.object(m.time,'sleep',side_effect=sleep):
            factory.return_value.open.side_effect=[HTTPError('https://example.invalid',503,'',{},io.BytesIO()),
                                                    HTTPError('https://example.invalid',503,'',{},io.BytesIO()),
                                                    HTTPError('https://example.invalid',401,'',{},io.BytesIO())]
            with self.assertRaises(m.TossHTTPError):m.request('/api/v1/candles',before_request=pace)
        self.assertEqual(len(times),3)
        for a,b in zip(times,times[1:]):self.assertGreaterEqual(b-a,1.05)

    def test_fetch_passes_pacing_hook_to_each_page(self):
        pages=[{'result':{'candles':[candle('2026-12-09')],'nextBefore':'2026-12-09T00:00:00+09:00'}},
               {'result':{'candles':[candle('2026-12-08')],'nextBefore':None}}]
        hook=lambda:None
        with patch.object(m,'request',side_effect=pages) as request,patch.object(m.time,'sleep'):
            m.fetch('A',2,dt.date(2026,12,9),'fake',before_request=hook)
        self.assertEqual([call.kwargs['before_request'] for call in request.call_args_list],[hook,hook])

    def test_pagination_inclusive_duplicates_and_sort(self):
        pages=[{'result':{'candles':[candle('2026-12-09',103),candle('2026-12-08',102)],'nextBefore':'2026-12-08T00:00:00+09:00'}},
               {'result':{'candles':[candle('2026-12-08',102),candle('2026-12-07',101)],'nextBefore':None}}]
        with patch.object(m,'request',side_effect=pages) as req,patch.object(m.time,'sleep'):
            result,count=m.fetch('000660',3,dt.date(2026,12,9),'fake')
        self.assertEqual([x['closePrice'] for x in result],[101,102,103])
        self.assertEqual(count,2)
        self.assertIn('%2B09%3A00',req.call_args[0][0])

    def test_stuck_cursor_and_conflict(self):
        payload={'result':{'candles':[candle('2026-12-08')],'nextBefore':'2026-12-08T00:00:00+09:00'}}
        with patch.object(m,'request',return_value=payload),patch.object(m.time,'sleep'):
            with self.assertRaisesRegex(ValueError,'backwards'):
                m.fetch('000660',3,dt.date(2026,12,9),'fake')

    def test_bad_ohlc_rejected(self):
        bad=candle('2026-12-09')
        bad['highPrice']='50'
        with self.assertRaisesRegex(ValueError,'OHLC'):
            m.validate(bad)

    def test_insufficient_history_and_cutoff(self):
        payload={'result':{'candles':[candle('2026-12-10'),candle('2026-12-09')],'nextBefore':None}}
        with patch.object(m,'request',return_value=payload):
            with self.assertRaisesRegex(ValueError,'Insufficient'):
                m.fetch('000660',2,dt.date(2026,12,9),'fake')
    def test_conflicting_page_values(self):
        payload={'result':{'candles':[candle('2026-12-08')],'nextBefore':'2026-12-08T00:00:00+09:00'}}
        pages=[payload,{'result':{'candles':[candle('2026-12-08',101)],'nextBefore':None}}]
        with patch.object(m,'request',side_effect=pages),patch.object(m.time,'sleep'):
            with self.assertRaisesRegex(ValueError,'Conflicting'):
                m.fetch('000660',3,dt.date(2026,12,9),'fake')

    def test_partial_history_only_when_explicitly_allowed(self):
        payload={'result':{'candles':[candle('2026-12-09',103),candle('2026-12-08',102)],'nextBefore':None}}
        with patch.object(m,'request',return_value=payload):
            result,pages=m.fetch('SKHY',108,dt.date(2026,12,9),'fake',allow_partial=True)
        self.assertEqual(len(result),2)
        self.assertEqual(pages,1)


if __name__=='__main__':unittest.main()
