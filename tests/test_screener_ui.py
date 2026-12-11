import json
from pathlib import Path
import subprocess
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import screener


class ScreenerUiTests(unittest.TestCase):
    def test_browser_state_with_mock_dom_and_api(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run(['node',str(root/'tests/screener_ui.js')],cwd=root,
                              input=json.dumps(dict(groups=screener.GROUPS,fields=screener.FIELDS),sort_keys=True),
                              text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_chart_scripts(self):
        root=Path(__file__).resolve().parents[1]
        for name in ('chart_indicators.js','stock_chart_ui.js'):
            result=subprocess.run(['node',str(root/'tests'/name)],cwd=root,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__=='__main__':unittest.main()
