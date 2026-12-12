import datetime as dt
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import daily
import screener as m
from toss_api import NEW_YORK

IDLE=dict(running=False,done=0,total=0,error=None,finished=None,stage=None,updated=None)
HOLDER='''import fcntl,sys,time
f=open(sys.argv[1],'a');fcntl.flock(f,fcntl.LOCK_EX);print('held',flush=True);time.sleep(30)'''


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'한글 폴더'
        for setting in (patch.object(daily.history,'FOLDER',self.root/'history'),
                        patch.object(m,'SNAPSHOT',self.root/'.cache/screener.json'),patch.dict(m.STATE,IDLE),
                        patch.object(daily,'AGENTS',self.root/'Agents'),patch('builtins.print')):
            setting.start();self.addCleanup(setting.stop)

    def snapshot(self,**changes):
        return dict(version=m.VERSION,updated='',complete=True,stocks=[{}],without_financials=[],failed=[],price_failed=[],
                    requested_session=m.toss.last_session().isoformat())|changes

    def hold(self):
        m.lock_file().parent.mkdir(parents=True,exist_ok=True)
        child=subprocess.Popen([sys.executable,'-c',HOLDER,str(m.lock_file())],stdout=subprocess.PIPE,text=True)
        self.addCleanup(child.stdout.close);self.addCleanup(child.wait);self.addCleanup(child.kill)
        self.assertEqual(child.stdout.readline().strip(),'held')
        return child

    def test_due_one_hour_after_close_in_both_clock_seasons(self):
        for day in (dt.date(2026,7,15),dt.date(2026,12,9)):
            old=dict(complete=True,requested_session=(day-dt.timedelta(days=1)).isoformat())
            at=lambda *clock:dt.datetime.combine(day,dt.time(*clock),NEW_YORK).astimezone(dt.timezone.utc)
            self.assertFalse(m.due(old,at(16,59)));self.assertTrue(m.due(old,at(17,0)))
            self.assertFalse(m.due(dict(old,requested_session=day.isoformat()),at(17,0)))

    def test_due_weekend_missing_and_incomplete(self):
        sunday=dt.datetime(2026,12,13,12,tzinfo=NEW_YORK);friday=dict(complete=True,requested_session='2026-12-11')
        self.assertFalse(m.due(friday,sunday))
        for value in (None,dict(friday,complete=False),dict(complete=True),dict(friday,requested_session='2026-12-10')):
            self.assertTrue(m.due(value,sunday))

    def test_other_process_blocks_start_and_shows_progress(self):
        child=self.hold()
        m.fundamentals.write_cache(m.SNAPSHOT.with_name('screener-progress.json'),dict(done=3,total=9,stage='prices'))
        with patch.object(m,'work') as work:
            self.assertFalse(m.refresh());self.assertIsNone(m.run());work.assert_not_called()
        self.assertFalse(m.STATE['running'])
        state=m.status()
        self.assertEqual((state['running'],state['done'],state['total'],state['stage']),(True,3,9,'prices'))
        child.kill();child.wait()
        self.assertFalse(m.status()['running'])
        with patch.object(m,'work',side_effect=lambda:m.STATE.update(running=False)):self.assertEqual(m.run(),'')
        self.assertFalse(m.collecting_elsewhere())

    def test_probe_does_not_block_a_start(self):
        m.lock_file().parent.mkdir(parents=True)
        with open(m.lock_file(),'a') as probe:
            m.fcntl.flock(probe,m.fcntl.LOCK_SH)
            with patch.object(m.time,'sleep',side_effect=lambda _:m.fcntl.flock(probe,m.fcntl.LOCK_UN)):
                handle=m.acquire()
        self.assertIsNotNone(handle);handle.close()

    def test_newer_snapshot_hides_an_old_error(self):
        finished=m.now();m.STATE.update(error='실패',finished=finished,updated=(finished-dt.timedelta(minutes=1)).isoformat())
        self.assertEqual(m.status()['error'],'실패')
        m.STATE['updated']=(finished+dt.timedelta(minutes=1)).isoformat()
        self.assertIsNone(m.status()['error'])

    def test_run_results_and_log(self):
        with patch.object(m,'read',return_value=self.snapshot()),patch.object(m,'run') as run:
            self.assertEqual(daily.run(),0);run.assert_not_called();self.assertFalse(daily.log_file().exists())
        old=self.snapshot(complete=False,failed=['AAA'])
        for value,code,text in (('',0,'성공: '),('토스 API 오류',1,'실패: 토스 API 오류'),(None,0,'건너뜀')):
            with patch.object(m,'read',return_value=old),patch.object(m,'run',return_value=value):self.assertEqual(daily.run(),code)
            self.assertIn(text,daily.log_file().read_text().splitlines()[-1])
        self.assertIn('재무 실패 1개',daily.log_file().read_text())
        with patch.object(daily,'LOG_LINES',3):
            for i in range(5):daily.record(str(i))
        self.assertEqual([line.split()[-1] for line in daily.log_file().read_text().splitlines()],['2','3','4'])

    def test_history_backfill_and_log(self):
        data = self.snapshot()
        with patch.object(m, 'read', return_value=data), patch.object(m, 'due', return_value=False):
            self.assertEqual(daily.run(), 0)
            self.assertEqual(daily.history.load(data['requested_session']), data)
            with patch.object(daily.history, 'archive', side_effect=OSError('full')):
                self.assertEqual(daily.run(), 0)
            self.assertIn('보관 실패: full', daily.log_file().read_text())
        with patch.object(m, 'read', return_value=data), patch.object(m, 'due', return_value=True), patch.object(m, 'run', return_value=''):
            self.assertEqual(daily.run(), 0)
            self.assertIn('보관 '+data['requested_session'], daily.log_file().read_text().splitlines()[-1])

    def test_history_status(self):
        with patch.object(daily.launchd, 'registered', return_value=False), patch('builtins.print') as output:
            daily.status()
            output.assert_any_call('일자별 보관: 없음')
            daily.history.archive(self.snapshot(requested_session='2026-12-11'))
            daily.status()
            output.assert_any_call('일자별 보관: 1개 (2026-12-11 ~ 2026-12-11, 0.00 MB)')

    def test_install_and_uninstall(self):
        calls,loaded=[],[True]
        def launchctl(*args):
            calls.append(args[0])
            if args[0]=='bootout':loaded[0]=False
            if args[0]=='bootstrap':loaded[0]=True
            return SimpleNamespace(returncode=0 if args[0]!='print' or loaded[0] else 1,stderr='')
        path=self.root/'Agents'/(daily.LABEL+'.plist')
        with patch.object(daily.launchd,'launchctl',side_effect=launchctl),patch.object(daily,'ROOT',self.root):
            self.assertEqual(daily.install(),0);self.assertLess(calls.index('bootout'),calls.index('bootstrap'))
            value=plistlib.loads(path.read_bytes())
            self.assertEqual(value['ProgramArguments'],[str(self.root/'.venv/bin/python'),'-B',str(self.root/'scripts/daily.py'),'run'])
            self.assertEqual((value['StartCalendarInterval'],value['RunAtLoad']),(dict(Minute=5),True))
            self.assertEqual(daily.uninstall(),0);self.assertFalse(path.exists());self.assertEqual(daily.uninstall(),0)
        with patch.object(daily.launchd,'launchctl',return_value=SimpleNamespace(returncode=5,stderr='거부')),patch.object(daily.launchd,'registered',return_value=False):
            self.assertEqual(daily.install(),1)


if __name__=='__main__':unittest.main()
