from pathlib import Path
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from fastapi.testclient import TestClient

from web import office
from web.app import app

GOOD = '# 가나 (개발)\n\n소개 문장이다.\n\n## 하는 일\n- 만든다\n- 고친다 `a.md`\n\n## 하지 않는 일\n- 배포\n'


class OfficeTests(unittest.TestCase):
    def read(self, text=None):
        with tempfile.TemporaryDirectory() as tmp:
            if text is not None:
                (Path(tmp)/'jobs.md').write_text(text, encoding='utf-8')
            return office.read_profile('jobs', Path(tmp))

    def test_read(self):
        self.assertEqual(self.read(GOOD), dict(name='가나', role='개발', does=[[('만든다', False)], [('고친다 ', False), ('a.md', True)]], avoids=[[('배포', False)]], ai='Codex'))

    def test_missing_or_bad_format(self):
        self.assertIsNone(self.read())
        self.assertIsNone(self.read('제목 없음\n\n## 하는 일\n- a\n'))
        self.assertIsNone(self.read('# 가나 (개발)\n\n## 하는 일\n- a\n'))
        self.assertIsNone(self.read('# 가나 (개발)\n\n소개\n'))
        self.assertIsNone(self.read('# 가나 (개발)\n\n소개\n\n## 하는 일\n- a\n'))

    def test_page(self):
        page = TestClient(app).get('/office')
        self.assertEqual(page.status_code, 200)
        self.assertIn('aria-current="page">AI Office', page.text)
        self.assertEqual(page.text.count('class="office-card"'), 7)
        self.assertLess(page.text.index('>시장</a>'), page.text.index('>AI Office</a>'))
        self.assertLess(page.text.index('<h2>일론'), page.text.index('<h2>미트닉'))

    def test_page_with_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.object(office, 'ROLES', Path(tmp)):
            page = TestClient(app).get('/office')
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.text.count('정보를 읽지 못했습니다'), 7)


if __name__ == '__main__':
    unittest.main()
