import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from fastapi.testclient import TestClient
import moves
import thesis
from web import stocks
from web.app import app

STOCK = dict(symbol='ABC', name='가나다', market='NASDAQ')
DAY = '2026-11-04'
URL = '/api/stocks/ABC/moves'


def closes(returns):
    day, price = dt.date(2026, 1, 1), 100.
    rows = [(day, price)]
    for change in returns:
        day += dt.timedelta(days=1)
        price *= 1+change
        rows.append((day, price))
    return rows


def source(**changes):
    return dict(dict(title='제목', publisher='매체', published='2026-11-04', url='https://news.example.com/a?b=1'), **changes)


def answer(**changes):
    return dict(dict(summary='실적이 예상을 넘었습니다.', category='earnings', confidence='high', sources=[source()]), **changes)


class RuleTests(unittest.TestCase):
    def test_threshold(self):
        quiet = [.01, -.01]*30
        limit = 2.5*moves.statistics.stdev(quiet)
        self.assertLess(limit, .03)
        self.assertEqual(len(moves.find(closes(quiet+[.0301]))), 1)
        self.assertEqual(moves.find(closes(quiet+[.0299])), [])
        self.assertEqual(len(moves.find(closes(quiet+[-.0301]))), 1)
        busy = [.02, -.02]*30
        limit = 2.5*moves.statistics.stdev(busy)
        self.assertGreater(limit, .05)
        self.assertEqual(len(moves.find(closes(busy+[limit+.0001]))), 1)
        self.assertEqual(moves.find(closes(busy+[limit-.0001])), [])
        # With the day itself in the deviation this one would not stand out.
        self.assertGreater(2.5*moves.statistics.stdev(busy[1:]+[limit+.0001]), limit+.0001)

    def test_history_span_and_limit(self):
        self.assertEqual(moves.find([]), [])
        self.assertEqual(moves.find(closes([.01, -.01]*29+[.01, .2])), [])  # 59 returns before the day
        self.assertEqual(len(moves.find(closes([.01, -.01]*30+[.2]))), 1)
        self.assertEqual(len(moves.find(closes([.01, -.01]*30+[.2]+[0]*251))), 1)
        self.assertEqual(moves.find(closes([.01, -.01]*30+[.2]+[0]*252)), [])
        rows = moves.find(closes([.001, -.001]*30+([.2]+[.001, -.001]*30)*4))
        self.assertEqual([r['date'] for r in rows], sorted((r['date'] for r in rows), reverse=True))
        with patch.object(moves, 'LIMIT', 2):
            self.assertEqual(moves.find(closes([.001, -.001]*30+([.2]+[.001, -.001]*30)*4)), rows[:2])

    def test_only_completed_days(self):
        history = closes([.01, -.01]*30+[.2])
        rows = [dict(timestamp=f'{day}T00:00:00+09:00', closePrice=close, currency='KRW') for day, close in history]
        with patch.object(moves.candles, 'load', return_value=(rows, False)):
            for end, count in ((history[-1][0], 1), (history[-2][0], 0)):
                with patch.object(moves.toss, 'last_session', return_value=end) as session:
                    found, last = moves.load('005930', True)
                session.assert_called_once_with(korean=True)
                self.assertEqual((len(found), last), (count, end.isoformat()))


class AnswerTests(unittest.TestCase):
    def test_links(self):
        for url in ('http://example.com', 'https://news.example.co.kr:443/a#b', 'https://xn--9n2bp8q.xn--3e0b707e/', 'https://local.example.com/'):
            self.assertTrue(moves.host(url), url)
        for url in ('javascript:alert(1)', 'data:text/html,x', 'ftp://example.com/a', '//example.com/a', 'https://user@example.com/',
                    'https://user:pw@example.com/', 'https://good.com\\@evil.com/', 'https://exa mple.com', 'https://example.com/\n',
                    'https://127.0.0.1/', 'http://localhost:8000/', 'http://[::1]/', 'https://[bad/', 'https://example.com:port/',
                    'http://printer.local/', 'http://a.internal/', 'http://foo.localhost/', 'http://FOO.LOCAL/',
                    'https://\u0430pple.com/', 'https://exam\u200bple.com/', 'https://%61pple.com/',
                    'https:///a', 'https://example.com/'+'a'*2000):
            self.assertIsNone(moves.host(url), url)

    def test_without_sources(self):
        nothing = dict(summary=moves.UNCONFIRMED, category='unknown', confidence='low', sources=[])
        self.assertEqual(moves.tidy(answer(sources=[])), nothing)
        self.assertEqual(moves.tidy(answer(sources=[source(url='javascript:alert(1)')])), nothing)
        self.assertEqual(moves.tidy(answer(category='unknown')), nothing)
        self.assertEqual(len(moves.tidy(answer(sources=[source(), source(), source(url='https://x@example.com')]))['sources']), 1)
        for bad in (answer(category='rumor'), answer(sources=[source()]*5), answer(extra=1), answer(summary=''), None):
            with self.assertRaises(ValueError):
                moves.tidy(bad)

    def test_timing(self):
        self.assertEqual([moves.timing(day, DAY) for day in ('2026-11-01', '2026-11-07', '2026-11-08', '', '11월 4일')],
                         ['', '', 'late', 'unknown', 'unknown'])


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(moves, 'FOLDER', self.folder))
        self.enterContext(patch.object(thesis, 'STATES', {}))
        self.enterContext(patch.object(stocks, 'resolve', side_effect=lambda code: STOCK if code == 'ABC' else None))
        self.load = self.enterContext(patch.object(moves, 'load', return_value=([dict(date=DAY, change=.0812)], '2026-12-24')))
        # Only the name thesis uses; replacing threading.Thread itself would also break the test client.
        self.thread = self.enterContext(patch.object(thesis, 'threading')).Thread
        self.run_cli = self.enterContext(patch.object(thesis.subprocess, 'run'))
        self.client = TestClient(app)

    def reply(self, value):
        self.run_cli.return_value = subprocess.CompletedProcess([], 0, json.dumps(dict(structured_output=value)), '')

    def finish(self):
        """Run the job the last request started."""
        call = self.thread.call_args.kwargs
        call['target'](*call['args'])
        return self.client.get(URL).json()['moves'][0]

    def test_reading_never_starts_claude(self):
        self.assertEqual(self.client.get(URL).json(), dict(
            moves=[dict(date=DAY, change=.0812, state='idle', error=None, reason=None)], error=None, session='2026-12-24'))
        self.thread.assert_not_called()
        self.run_cli.assert_not_called()

    def test_search_and_failed_retry(self):
        self.reply(answer(sources=[source(published='2026-12-01')]))
        self.assertEqual(self.client.post(URL+'/'+DAY).json()['moves'][0]['state'], 'running')
        row = self.finish()
        self.assertEqual((row['state'], row['reason']['summary'], row['reason']['written']),
                         ('idle', '실적이 예상을 넘었습니다.', dt.date.today().isoformat()))
        self.assertEqual((row['reason']['sources'][0]['host'], row['reason']['sources'][0]['timing']), ('news.example.com', 'late'))
        command, options = self.run_cli.call_args.args[0], self.run_cli.call_args.kwargs
        self.assertEqual(command[command.index('--tools')+1], 'WebSearch,WebFetch')
        self.assertIn('--safe-mode', command)
        self.assertIn(thesis.WEB_RULE, options['input'])
        # Nothing but the public name of the stock and the move calculated here.
        self.assertEqual(json.loads(options['input'].split('\n', 1)[1]),
                         dict(symbol='ABC', name='가나다', market='NASDAQ', date=DAY, change_percent=8.12))
        for result in (dict(summary='형식 오류'), None):
            self.reply(result)
            self.client.post(URL+'/'+DAY)
            failed = self.finish()
            self.assertEqual((failed['state'], failed['reason']), ('failed', row['reason']))
            self.assertTrue(failed['error'])
        self.reply(answer(sources=[]))
        self.client.post(URL+'/'+DAY)
        row = self.finish()
        self.assertEqual((row['state'], row['error'], row['reason']['summary']), ('idle', None, moves.UNCONFIRMED))
        self.assertEqual([path.name for path in self.folder.iterdir()], ['ABC.json'])

    def test_rejected_requests(self):
        self.assertEqual(self.client.post(URL+'/'+DAY, headers={'Origin': 'https://other.example'}).status_code, 403)
        for day in ('2026-11-05', 'x', '..', '2026-11-04 '):
            self.assertIn(self.client.post(URL+'/'+day).status_code, (400, 404, 405), day)
        self.assertEqual(self.client.post('/api/stocks/NONE/moves/'+DAY).status_code, 404)
        self.assertEqual(self.client.post('/api/stocks/..%2Fthesis%2FABC/moves/'+DAY).status_code, 404)
        self.load.side_effect = OSError('offline')
        self.assertEqual(self.client.post(URL+'/'+DAY).status_code, 503)
        self.thread.assert_not_called()

    def test_one_job_at_a_time(self):
        self.client.post(URL+'/'+DAY)
        again = self.client.post(URL+'/'+DAY)
        self.assertEqual((again.status_code, again.json()['detail']), (409, '이미 찾고 있습니다.'))
        self.assertEqual(thesis.start_with_conflict('ABC'), 'ABC '+DAY)
        with patch.object(stocks, 'thesis_summary', return_value=dict(quarters=[], years=[])):
            busy = self.client.post('/api/stocks/ABC/thesis')
        self.assertEqual((busy.status_code, busy.json()['detail']),
                         (409, f'급변일 이유(ABC {DAY})를 찾고 있습니다. 끝난 뒤 다시 눌러 주세요.'))
        thesis.STATES.clear()
        self.assertIsNone(thesis.start_with_conflict('ABC'))
        busy = self.client.post(URL+'/'+DAY)
        self.assertEqual((busy.status_code, busy.json()['detail']), (409, '투자 논리(ABC)를 작성하고 있습니다. 끝난 뒤 다시 눌러 주세요.'))
        self.assertEqual(self.thread.call_count, 2)

    def test_damaged_file_is_kept(self):
        path = self.folder/'ABC.json'
        for text in ('{', '[]', '{"symbol":"XYZ","moves":{}}', '{"symbol":"ABC","moves":{"../x":{}}}'):
            path.write_text(text, encoding='utf-8')
            self.assertTrue(self.client.get(URL).json()['error'])
            self.reply(answer())
            self.client.post(URL+'/'+DAY)
            self.assertEqual(self.finish()['state'], 'failed')
            self.assertEqual(path.read_text(encoding='utf-8'), text)
        self.run_cli.assert_not_called()

    def test_ui(self):
        subprocess.run(['node', 'tests/moves_ui.js'], cwd=ROOT, check=True)


if __name__ == '__main__':
    unittest.main()
