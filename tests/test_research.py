from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from fastapi.testclient import TestClient

import memo
from web import research
from web.app import app

REPORT = '상태: 완료\n# 보고\n## 결론\n**관찰.** 아직 이르다.\n## 가장 강한 반대 의견 (멍거)\n이익이 정점이다.\n## 확신 정도\n보통\n'


class MemoTests(unittest.TestCase):
    def test_untrusted_text_is_escaped(self):
        out = memo.render('<script>alert(1)</script> [x](javascript:alert(1)) **<b>**\n\n| <i> |\n|---|\n| <img src=x> |\n\n```\n</pre><script>\n```\n\n[a"b](https://a.com/"onclick="x)')
        for bad in ('<script', '<img', '<i>', '<b>', 'href="javascript', '"onclick="', '</pre><'):
            self.assertNotIn(bad, out)

    def test_blocks(self):
        out = memo.render('# 큰 제목\n## 제목\n문단 하나\n이어짐\n1. 첫째\n   - 안쪽 `a|b`\n2. 둘째\n- 다른 목록\n---\n> 인용\n\n|항목|값|\n|:--|--:|\n|매출|1,234억원|\n')
        self.assertEqual(out.replace('\n', ''), '<h3>큰 제목</h3><h3>제목</h3><p>문단 하나 이어짐</p><ol start="1"><li>첫째<ul><li>안쪽 <code>a|b</code></li></ul></li><li>둘째</li></ol>'
                         '<ul><li>다른 목록</li></ul><blockquote><p>인용</p></blockquote><div class="table-scroll" tabindex="0"><table><thead><tr><th>항목</th><th class="number">값</th></tr></thead>'
                         '<tbody><tr><td>매출</td><td class="number">1,234억원</td></tr></tbody></table></div>')

    def test_links(self):
        self.assertIn('href="https://a.com/x_(y)?a=1&amp;b=2"', memo.render('[글](https://a.com/x_(y)?a=1&b=2)'))
        self.assertIn('>a.com/b</a>.', memo.render('출처 https://www.a.com/b.'))


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(research, 'RESEARCH', self.root))
        self.client = TestClient(app)

    def write(self, slug, **files):
        (self.root/slug).mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (self.root/slug/(name.replace('_', '-')+'.md')).write_text(text, encoding='utf-8')

    def test_states_and_verdict(self):
        self.write('2026-12-22-abc', **{'00_task': '# 가나 (1)\n요청: 봐 줘\n흐름: (달리오, 린치) 다음 멍거 다음 버핏\n', '07_report': REPORT, '02_sector': '상태: 진행\n쓰는 중 비밀\n'})
        self.write('market', **{'2026_12_22': '상태: 완료\n## 금리\n그대로\n'})
        item = research.study(self.root/'2026-12-22-abc')
        self.assertEqual([(n['name'], n['state']) for n in item['notes']], [('달리오', '완료'), ('린치', '작성 중'), ('멍거', '대기'), ('버핏', '완료')])
        self.assertEqual((item['verdict'], item['against'], item['done']), ('관찰', '이익이 정점이다.', False))
        page = self.client.get('/research/2026-12-22-abc').text
        self.assertNotIn('비밀', page)
        self.assertEqual((page.count('이익이 정점이다.'), page.count('id="dalio"'), page.count('id="lynch"')), (1, 1, 0))
        self.assertIn('2/4명 완료', self.client.get('/research').text)

    def test_empty_and_missing(self):
        self.assertIn('아직 분석이 없습니다', self.client.get('/research').text)
        (self.root.parent/'2026-12-22-out').mkdir(exist_ok=True)
        self.addCleanup((self.root.parent/'2026-12-22-out').rmdir)
        for slug in ('2026-12-22-none', 'market', '..%2f2026-12-22-out', '2026-12-22-A'):
            self.assertEqual(self.client.get('/research/'+slug).status_code, 404)
        self.write('2026-12-22-bad')
        self.assertEqual(self.client.get('/research').status_code, 200)


if __name__ == '__main__':
    unittest.main()
