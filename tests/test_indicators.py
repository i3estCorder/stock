import datetime as dt
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from indicators import chart_values,ema,rsi,technical_values,TECHNICAL_FIELDS


def candles(count):
    return [dict(timestamp=(dt.date(2026,11,1)+dt.timedelta(days=i)).isoformat()+'T00:00:00+09:00',
                 openPrice=100+i-.25,highPrice=101+i,lowPrice=99+i,closePrice=100+i,volume=1000+i) for i in range(count)]


class IndicatorTests(unittest.TestCase):
    def test_technical_hand_calculations(self):
        import math
        import statistics
        data=candles(253);value=technical_values(data);close=352
        for period in (20,50,200):
            self.assertAlmostEqual(value[f'sma{period}_gap'],close/((close+close-period+1)/2)-1)
        self.assertAlmostEqual(value['high52_gap'],352/353-1)
        self.assertAlmostEqual(value['low52_gap'],352/100-1)
        for name,span in (('1w',5),('1m',21),('3m',63),('6m',126),('1y',252)):
            self.assertAlmostEqual(value['return_'+name],352/(352-span)-1)
        self.assertEqual(value['average_volume'],(1233+1252)/2)
        self.assertAlmostEqual(value['relative_volume'],1252/((1232+1251)/2))
        logs=[math.log((100+i)/(99+i)) for i in range(233,253)]
        self.assertAlmostEqual(value['volatility'],statistics.stdev(logs)*math.sqrt(252))
        self.assertEqual(value['rsi'],100)
        self.assertEqual(value['technical_date'],data[-1]['timestamp'][:10])

    def test_short_history_zero_volume_and_missing_inputs(self):
        self.assertTrue(all(technical_values([])[key] is None for key in TECHNICAL_FIELDS))
        data=candles(20);value=technical_values(data)
        self.assertIsNotNone(value['sma20_gap']);self.assertIsNotNone(value['rsi'])
        for key in ('sma50_gap','high52_gap','return_1m','volatility','relative_volume'):self.assertIsNone(value[key])
        for candle in data:candle['volume']=0
        data.append(dict(data[-1]));value=technical_values(data)
        self.assertEqual(value['average_volume'],0);self.assertIsNone(value['relative_volume'])
        data[-1]['closePrice']=None;data[-2]['volume']=None
        value=technical_values(data)
        for key in ('rsi','sma20_gap','return_1w','volatility','average_volume','relative_volume'):self.assertIsNone(value[key])
        data[-1]['closePrice']=float('inf');self.assertIsNone(technical_values(data)['sma20_gap'])
        data=candles(253);data[-1]['highPrice']=None
        value=technical_values(data)
        self.assertIsNone(value['high52_gap']);self.assertIsNotNone(value['low52_gap']);self.assertIsNotNone(value['return_1y'])
        data[-1]['lowPrice']=None;data[-1]['timestamp']=None
        value=technical_values(data);self.assertIsNone(value['low52_gap']);self.assertIsNone(value['technical_date'])
    def test_rsi_wilder_known_sequence(self):
        prices=[44.34,44.09,44.15,43.61,44.33,44.83,45.10,45.42,45.84,46.08,45.89,46.03,45.61,46.28,46.28]
        values=rsi(prices)
        self.assertTrue(all(v is None for v in values[:14]))
        self.assertAlmostEqual(values[14],70.4641350211,places=7)

    def test_flat_and_monotonic_series(self):
        self.assertEqual(rsi([100]*40)[-1],50)
        self.assertEqual(rsi(list(range(100,140)))[-1],100)
        self.assertEqual(rsi(list(range(140,100,-1)))[-1],0)
        self.assertIsNone(ema([100]*40,12)[10])
        self.assertEqual(ema([100]*40,12)[11],100)

    def test_macd_seed_and_linear_ramp(self):
        values=chart_values(candles(60),60)
        self.assertIsNone(values[24]['macd'])
        self.assertAlmostEqual(values[25]['macd'],7)
        self.assertIsNone(values[32]['signal'])
        self.assertAlmostEqual(values[33]['signal'],7)
        self.assertAlmostEqual(values[-1]['histogram'],0)

    def test_warmup_and_no_future_lookahead(self):
        data=candles(80)
        prefix=chart_values(data[:40],40)
        full=chart_values(data,80)
        self.assertEqual(prefix,full[:40])
        tail=chart_values(data,20)
        self.assertEqual(tail,full[-20:])
        self.assertIsNotNone(tail[0]['rsi'])
        self.assertIsNotNone(tail[0]['signal'])
        invalid=candles(2);invalid[0]['highPrice']=1
        with self.assertRaises(ValueError):chart_values(invalid,2)
