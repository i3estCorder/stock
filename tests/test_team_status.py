import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import team_status as ts

ENV = ' HOME=/Users/a API_KEY=secret-value NOTE=--effort max ORCA_AGENT_SESSION_ID=orca-1 LANG=ko'


def answer(model, effort='high', **extra):
    return json.dumps(dict(type='assistant', effort=effort, message=dict(model=model), **extra))


class TeamStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(ts, 'SESSIONS', self.tmp/'sessions.json'))
        self.enterContext(patch.object(ts, 'CLAUDE', self.tmp))
        self.enterContext(patch.dict(ts._cache, clear=True))
        ts.SESSIONS.write_text(json.dumps({'가': 'orca-1', '나': 'orca-2'}), encoding='utf-8')

    def team(self, command, comm='/bin/claude'):
        def run(*args, check=False):
            return f'  7 01:02 {comm}\n  8 03:04 /bin/zsh\n' if check else f'  7 {command}{ENV}\n'
        with patch.object(ts, 'run', side_effect=run):
            return ts.read_team()

    def test_parse_command(self):
        full = ts.parse_command('/bin/claude --effort medium --model=claude-opus-5-5 --resume abc'+ENV)
        self.assertEqual(full, dict(orca='orca-1', model='claude-opus-5-5', effort='medium', session='abc'))
        self.assertEqual(ts.parse_command('/bin/claude --session-id abc'+ENV), dict(orca='orca-1', model=None, effort=None, session='abc'))
        self.assertIsNone(ts.parse_command('/bin/claude')['orca'])

    def test_last_values(self):
        lines = [answer('claude-opus-5-5'), answer('claude-sonnet-5-5', 'low'), answer('claude-haiku-5-5', isSidechain=True),
                 answer('<synthetic>'), '{"type":"user","text":"\\"assistant\\""}', '{"assistant" broken']
        self.assertEqual(ts.last_claude(lines), ('claude-sonnet-5-5', 'low'))
        self.assertIsNone(ts.last_claude([]))
        turn = [json.dumps(dict(type='turn_context', payload=dict(model=m, effort='low'))) for m in ('gpt-a', 'gpt-b')]
        self.assertEqual(ts.last_codex(turn), ('gpt-b', 'low'))
        log = ['I1 config_options.go:220] Setting default model override: Gemini 4 (High)',
               'I1 config_options.go:48] Switching model in session 8f-9 to: Gemini 4 (Low) (enum: M5)', 'I1 other.go:1] to: Gemini 9 (High)']
        self.assertEqual(ts.last_agy(log), ('Gemini 4', 'low'))

    def test_read_last_widens_from_the_end(self):
        path = self.tmp/'big.jsonl'
        path.write_text(answer('claude-opus-5-5')+'\n'+('x'*1000+'\n')*600, encoding='utf-8')
        self.assertEqual(ts.read_last(path, ts.last_claude), ('claude-opus-5-5', 'high'))

    def test_label(self):
        self.assertEqual([ts.label(m) for m in ('claude-opus-5-5', 'claude-haiku-4-5-20251001', 'claude-opus-5-5[1m]', 'claude-sonnet-5', 'gpt-6-luna')],
                         ['Opus 5.5', 'Haiku 4.5', 'Opus 5.5', 'Sonnet 5', 'gpt-6-luna'])

    def test_team(self):
        (self.tmp/'p').mkdir()
        (self.tmp/'p'/'abc.jsonl').write_text(answer('claude-sonnet-5-5', 'low'), encoding='utf-8')
        team = self.team('/bin/claude --effort high --model claude-opus-5-5 --resume abc')
        self.assertEqual(team['가'], dict(ai='Claude', model='Sonnet 5.5', effort='low', at_start=False))
        self.assertEqual(team['나'], dict(reason='실행 중인 세션이 없음'))
        self.assertNotIn('secret', str(team))
        # 아직 답한 적이 없으면 시작 인자를 쓴다.
        self.assertEqual(self.team('/bin/claude --model claude-opus-5-5 --session-id new')['가'],
                         dict(ai='Claude', model='Opus 5.5', effort='기본값', at_start=True))
        self.assertIn('reason', self.team('/bin/claude')['가'])
        self.assertIn('reason', self.team('/bin/agy', '/bin/agy')['가'])

    def test_log_after_clear(self):
        (self.tmp/'p').mkdir()
        old, new = self.tmp/'p'/'old.jsonl', self.tmp/'p'/'new.jsonl'
        old.write_text(answer('claude-opus-5-5'), encoding='utf-8')
        new.write_text(answer('claude-sonnet-5-5', 'low'), encoding='utf-8')
        ts.SESSIONS.write_text(json.dumps({'가': 'orca-1', 'claude': {'orca-1': 'new'}}), encoding='utf-8')
        # 등록한 기록과 시작 인자의 기록 중 최근 것을 쓴다.
        for old_time, new_time, model in ((1, 2, 'Sonnet 5.5'), (2, 1, 'Opus 5.5')):
            os.utime(old, (old_time, old_time))
            os.utime(new, (new_time, new_time))
            team = self.team('/bin/claude --session-id old')
            self.assertEqual((list(team), team['가']['model']), (['가'], model))

    def test_oldest_process_wins(self):
        def run(*args, check=False):
            if check:
                return '7 59:59 /bin/claude\n8 01-00:00:01 /bin/claude\n9 23:00:00 /bin/claude\n'
            return ''.join(f'{pid} /bin/claude --model m{pid}{ENV}\n' for pid in (7, 8, 9))
        with patch.object(ts, 'run', side_effect=run):
            self.assertEqual(ts.processes()['orca-1'][1], '8')

    def test_failures(self):
        for error in (OSError(), subprocess.TimeoutExpired('ps', 5), subprocess.CalledProcessError(1, 'ps')):
            with patch.object(ts, 'run', side_effect=error):
                self.assertEqual({row['reason'] for row in ts.read_team().values()}, {'실행 중인 프로세스를 읽지 못함'})
        for text in ('{', '[]', '{"가": 1}'):
            ts.SESSIONS.write_text(text, encoding='utf-8')
            with patch.object(ts, 'run', return_value=''):
                self.assertEqual(ts.read_team(), {})

    def test_cache(self):
        with patch.object(ts, 'read_team', return_value={}) as read, patch.object(ts.time, 'monotonic') as now:
            for now.return_value in (100, 129, 130, 131):
                ts.team_status()
        self.assertEqual(read.call_count, 2)


if __name__ == '__main__':
    unittest.main()
