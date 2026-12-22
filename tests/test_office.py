from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from fastapi.testclient import TestClient

from web import office
from web.app import app

GOOD = '# 가나 (개발)\n팀: 개발팀\n\n소개 문장이다.\n\n## 하는 일\n- 만든다\n- 고친다 `a.md`\n\n## 하지 않는 일\n- 배포\n'


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(unittest.mock.patch.object(office.team_status, 'team_status', return_value={}))

    def read(self, text=None):
        with tempfile.TemporaryDirectory() as tmp:
            if text is not None:
                (Path(tmp)/'jobs.md').write_text(text, encoding='utf-8')
            return office.read_profile('jobs', Path(tmp))

    def test_read(self):
        self.assertEqual(self.read(GOOD), dict(name='가나', team='개발팀', role='개발', on_call=None, does=[[('만든다', False)], [('고친다 ', False), ('a.md', True)]], avoids=[[('배포', False)]]))

    def test_missing_or_bad_format(self):
        self.assertIsNone(self.read())
        self.assertIsNone(self.read('제목 없음\n\n## 하는 일\n- a\n'))
        self.assertIsNone(self.read('# 가나 (개발)\n\n## 하는 일\n- a\n'))
        self.assertIsNone(self.read('# 가나 (개발)\n팀: 개발팀\n\n소개\n'))
        self.assertIsNone(self.read(GOOD.replace('팀: 개발팀\n', '')))
        self.assertIsNone(self.read(GOOD.replace('팀: 개발팀', '팀:')))
        self.assertIsNone(self.read('# 가나 (개발)\n팀: 개발팀\n\n소개\n\n## 하는 일\n- a\n'))

    def test_page(self):
        page = TestClient(app).get('/office')
        self.assertEqual(page.status_code, 200)
        self.assertIn('aria-current="page">AI Office', page.text)
        self.assertEqual(page.text.count('class="office-card"'), 14)
        self.assertEqual(page.text.count('class="office-less">접기<'), 14)
        self.assertLess(page.text.index('>시장</a>'), page.text.index('>AI Office</a>'))
        self.assertEqual(page.text.count('<section'), 2)
        self.assertLess(page.text.index('<h2>개발팀 <small>7명</small></h2>'), page.text.index('<h2>증권팀 <small>7명</small></h2>'))
        self.assertLess(page.text.index('<h3>미트닉'), page.text.index('<h3>버핏'))
        self.assertLess(page.text.index('<h3>일론'), page.text.index('<h3>미트닉'))

    def test_page_with_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.object(office, 'ROLES', Path(tmp)):
            page = TestClient(app).get('/office')
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.text.count('정보를 읽지 못했습니다'), 14)

    def test_two_teams(self):
        with tempfile.TemporaryDirectory() as tmp:
            for key, team in dict(a='개발팀', b='증권팀', d='개발팀').items():
                (Path(tmp)/f'{key}.md').write_text(GOOD.replace('가나', key).replace('개발팀', team), encoding='utf-8')
            with unittest.mock.patch.object(office, 'ROLES', Path(tmp)), unittest.mock.patch.object(office, 'STAFF', ['x', 'a', 'b', 'c', 'd']):
                page = TestClient(app).get('/office').text
        first, second = page.split('<section')[1:]
        self.assertIn('<h2>개발팀 <small>3명</small></h2>', first)
        self.assertIn('<h2>증권팀 <small>2명</small></h2>', second)
        # 읽지 못한 x는 첫 팀에, c는 바로 앞 직원 b의 팀에 남는다.
        self.assertEqual([[key for key in 'xabcd' if f'data-avatar="{key}"' in part] for part in (first, second)], [['x', 'a', 'd'], ['b', 'c']])

    def test_models(self):
        team = {'일론': dict(ai='Claude', model='Opus 5.5', effort='low', at_start=False), '셜록': dict(ai='Claude', model='Opus 5.5', effort='기본값', at_start=True), '잡스': dict(reason='실행 중인 세션이 없음')}
        with unittest.mock.patch.object(office.team_status, 'team_status', return_value=team):
            page = TestClient(app).get('/office').text
        self.assertIn('Claude Opus 5.5<small>effort low</small>', page)
        self.assertIn('effort 기본값 (시작 때 값)</small>', page)
        self.assertIn('확인 불가<small>실행 중인 세션이 없음</small>', page)

    def test_no_session_label(self):
        no_session, on_call = '확인 불가<small>실행 중인 세션이 없음</small>', '호출 대기<small>필요할 때 세션을 엽니다</small>'
        closed, broken = dict(reason='실행 중인 세션이 없음'), dict(reason='세션 기록을 읽지 못함')
        running = dict(ai='Claude', model='Opus 5.5', effort='high', at_start=False)
        for line, status, expected in [
            ('운영: 호출\n', {}, on_call),
            ('운영: 봇\n', {}, '호출 대기<small>메시지를 받으면 일합니다</small>'),
            ('운영: 호출\n', {'가나': closed}, on_call),
            ('운영: 상시\n', {}, no_session),
            ('', {}, no_session),
            ('운영: 호출\n', {'가나': broken}, '확인 불가<small>세션 기록을 읽지 못함</small>'),
            ('운영: 호출\n', {'가나': running}, 'Claude Opus 5.5<small>effort high</small>'),
        ]:
            with self.subTest(line=line, status=status), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp)/'a.md').write_text(GOOD.replace('팀: 개발팀\n', '팀: 개발팀\n'+line), encoding='utf-8')
                with (unittest.mock.patch.object(office, 'ROLES', Path(tmp)), unittest.mock.patch.object(office, 'STAFF', ['a']),
                      unittest.mock.patch.object(office.team_status, 'team_status', return_value=status)):
                    page = TestClient(app).get('/office').text
                self.assertIn(f'<span class="office-ai">{expected}</span>', page)

    def test_avatar_definitions(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(['node', str(root/'tests/avatars.js')], cwd=root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        page = TestClient(app).get('/office').text
        for key in office.STAFF:
            self.assertIn(f'data-avatar="{key}"', page)


if __name__ == '__main__':
    unittest.main()
