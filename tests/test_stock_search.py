"""Search relevance and daily market-cap cache."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import naver
import screener
import stock_search


class SearchTests(unittest.TestCase):
    def test_match_groups_common_shares_and_market_cap(self):
        def stock(symbol, name, common=True):
            return dict(symbol=symbol, name=name, market='KOSPI', common=common)
        stocks = [
            stock('1', '삼성시총미상'),
            stock('2', '삼성전자우', False),
            stock('3', '삼성물산'),
            stock('4', '삼성전자'),
            stock('5', '유사삼성'),
            stock('6', '삼성'),
            stock('7', '삼성바이오로직스'),
        ]
        with patch.object(stock_search, 'catalog', return_value=stocks), \
                patch.object(naver, 'market_caps', return_value={'2': 100, '3': 20, '4': 80, '5': 100, '7': 70}):
            self.assertEqual([item['symbol'] for item in stock_search.search(' 삼성 ')],
                             ['6', '4', '7', '3', '1', '2', '5'])
            self.assertEqual(stock_search.search('삼성', limit=3)[-1]['symbol'], '7')

    def test_us_code_and_name_still_rank_first(self):
        stocks = [
            dict(symbol='NMU', name='뉴마이크론', market='NYSE'),
            dict(symbol='MUA', name='마이크론 파트너', market='NYSE'),
            dict(symbol='MU', name='마이크론', market='NASDAQ'),
        ]
        with patch.object(stock_search, 'catalog', return_value=stocks), \
                patch.object(naver, 'market_caps') as domestic, \
                patch.object(screener, 'read', return_value={'stocks': [
                    dict(symbol='MUA', market_cap=500), dict(symbol='MU', market_cap=10),
                ]}):
            for query in ('MU', '마이크론'):
                self.assertEqual([item['symbol'] for item in stock_search.search(query)],
                                 ['MU', 'MUA', 'NMU'])
            domestic.assert_not_called()

    def test_market_caps_pagination_units_and_stale_cache(self):
        first = {'totalCount': 101, 'stocks': [{'itemCode': '005930', 'marketValueRaw': '120000000'}]}
        second = {'totalCount': 101, 'stocks': [{'itemCode': '005935', 'marketValue': '1,234'}]}
        kosdaq = {'totalCount': 1, 'stocks': [{'itemCode': '196170', 'marketValue': '5'}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(naver, 'CACHE', Path(tmp)), \
                patch.object(naver, 'request', side_effect=[first, second, kosdaq]) as request:
            result = naver.collect_market_caps()
            self.assertEqual(result, {'005930': 120000000, '005935': 123400000000, '196170': 500000000})
            self.assertIn('page=2', request.call_args_list[1].args[0])
            self.assertEqual(naver.market_caps(), result)
            self.assertEqual(request.call_count, 3)
            path = Path(tmp)/'market_caps.json'
            cached = json.loads(path.read_text())
            cached['saved'] = '2000-01-01'
            path.write_text(json.dumps(cached))
            request.side_effect = OSError('unavailable')
            naver.refresh_market_caps()
            self.assertEqual(json.loads(path.read_text()), cached)
