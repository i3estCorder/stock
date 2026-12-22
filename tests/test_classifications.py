from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import fundamentals as m


SP='<table><tr><th>Symbol</th><th>GICS Sector</th><th>GICS Sub-Industry</th></tr><tr><td>BRK.B</td><td>Financials</td><td>Multi-Sector Holdings</td></tr></table>'
ND='<table><tr><th>Ticker</th><th>ICB Industry[2]</th><th>ICB Subsector [3]</th></tr><tr><td>BRK.B</td><td>Technology</td><td>Software</td></tr><tr><td>NEW</td><td>Telecommunications</td><td>Telecommunications Services</td></tr></table>'


class ClassificationTests(unittest.TestCase):
    def test_tables_and_all_icb_sectors(self):
        self.assertEqual(m.parse_classifications(SP),{'BRK-B':dict(sector='금융',industry='Multi-Sector Holdings')})
        self.assertEqual(m.parse_classifications(ND,True)['NEW']['sector'],'커뮤니케이션 서비스')
        for source,target in m.ICB_SECTORS.items():
            html=ND.replace('Technology',source)
            self.assertEqual(m.parse_classifications(html,True)['BRK-B']['sector'],m.SECTORS[target])
        self.assertEqual(len(set(m.SECTORS.values())),11)

    def test_cache_precedence_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'CACHE',Path(tmp)),\
             patch.object(m,'download',side_effect=[SP.encode(),ND.encode()]) as download:
            data=m.classifications();self.assertEqual(data['BRK-B']['sector'],'금융')
            self.assertEqual(data,m.classifications());self.assertEqual(download.call_count,2)
        for failure in (OSError('down'),b'<html>changed</html>'):
            with tempfile.TemporaryDirectory() as tmp,patch.object(m,'CACHE',Path(tmp)),patch.object(m,'download') as download:
                if isinstance(failure,Exception):download.side_effect=failure
                else:download.return_value=failure
                self.assertEqual(m.classifications(),{})
                old={'AAA':dict(sector='금융',industry=None)}
                m.write_cache(Path(tmp)/'classifications.json',dict(saved='2026-01-01',data=old))
                self.assertEqual(m.classifications(),old)


if __name__=='__main__':unittest.main()
