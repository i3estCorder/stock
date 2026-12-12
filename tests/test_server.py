import io
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import server


class ServerTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp)/'한글 폴더'
        self.enterContext(patch.object(server, 'ROOT', self.root))
        self.enterContext(patch.object(server, 'AGENTS', self.root/'Agents'))
        self.path = server.AGENTS/(server.LABEL+'.plist')
        self.loaded = False
        self.launch = self.enterContext(patch.object(server.launchd.subprocess, 'run', side_effect=self.run_ctl))
        self.probe = self.enterContext(patch.object(server, 'responding', return_value=True))
        self.port = self.enterContext(patch.object(server, 'port_in_use', return_value=False))
        self.output = self.enterContext(patch('sys.stdout', new_callable=io.StringIO))

    def run_ctl(self, args, **kwargs):
        if args[1] == 'bootstrap':
            self.loaded = True
        elif args[1] == 'bootout':
            self.loaded = False
        code = int(args[1] == 'print' and not self.loaded)
        return subprocess.CompletedProcess(args, code, stdout='service = {\n\tpid = 1234\n}\n', stderr='')

    def commands(self):
        return [record.args[0][1] for record in self.launch.call_args_list]

    def test_install_plist_and_uninstall(self):
        self.loaded = True
        self.probe.side_effect = [False, True]
        with patch.object(server.time, 'sleep') as sleep:
            self.assertEqual(server.install(), 0)
            sleep.assert_called_once_with(.2)
        self.port.assert_not_called()
        self.assertLess(self.commands().index('bootout'), self.commands().index('bootstrap'))
        expected = dict(Label='local.stock-analysis.web', ProgramArguments=[str(self.root/'.venv/bin/python'),
                        '-B', '-m', 'uvicorn', 'web.app:app', '--host', '127.0.0.1', '--port', '8000', '--no-access-log'],
                        WorkingDirectory=str(self.root), KeepAlive=True, RunAtLoad=True, ThrottleInterval=10,
                        StandardOutPath=str(self.root/'.cache/logs/server.log'), StandardErrorPath=str(self.root/'.cache/logs/server.log'))
        self.assertEqual(plistlib.loads(self.path.read_bytes()), expected)
        self.assertTrue(server.log_file().parent.is_dir())
        self.assertEqual(server.uninstall(), 0)
        self.assertFalse(self.loaded)
        self.assertFalse(self.path.exists())

    def test_install_port_conflict(self):
        self.port.return_value = True
        self.assertEqual(server.install(), 1)
        self.assertEqual(self.commands(), ['print'])
        self.assertFalse(self.root.exists())

    def test_install_timeout(self):
        self.probe.return_value = False
        with patch.object(server.time, 'monotonic', side_effect=[0, 0, .2, 10]), patch.object(server.time, 'sleep'):
            self.assertEqual(server.install(), 1)
        self.assertIn('서버가 응답하지 않습니다.', self.output.getvalue())
        self.assertTrue(self.loaded)

    def test_trim_log(self):
        log = server.log_file()
        log.parent.mkdir(parents=True)
        lines = [str(i).encode().ljust(5000)+b'\n' for i in range(220)]
        for content, expected in [(b'small\n\n', b'small\n\n'), (b''.join(lines), b''.join(lines[-200:]))]:
            log.write_bytes(content)
            self.assertEqual(server.install(), 0)
            self.assertEqual(log.read_bytes(), expected)

    def test_restart(self):
        self.assertEqual(server.restart(), 1)
        self.assertNotIn('kickstart', self.commands())
        self.probe.assert_not_called()
        self.loaded = True
        self.assertEqual(server.restart(), 0)
        self.launch.assert_called_with(['launchctl', 'kickstart', '-k', server.launchd.domain()+'/'+server.LABEL],
                                      text=True, capture_output=True)
        self.probe.assert_called_once()

    def test_status(self):
        self.probe.return_value = False
        self.assertEqual(server.status(), 0)
        self.assertEqual(self.output.getvalue().splitlines(),
                         ['서버 자동 실행: 등록되지 않음', '프로세스: 실행 중 아님', '응답: 응답 없음', '마지막 로그: 없음'])
        self.output.seek(0)
        self.output.truncate()
        self.loaded = True
        self.probe.return_value = True
        log = server.log_file()
        log.parent.mkdir(parents=True)
        log.write_text('시작\n준비\n \n')
        self.assertEqual(server.status(), 0)
        self.assertEqual(self.output.getvalue().splitlines(),
                         ['서버 자동 실행: 등록됨', '프로세스: 1234', '응답: 정상', '마지막 로그: 준비'])
        self.assertEqual(self.probe.call_args_list, [call(2), call(2)])

    def test_usage(self):
        for args in ([], ['unknown']):
            result = subprocess.Popen([sys.executable, '-B', server.__file__, *args], stderr=subprocess.PIPE, text=True)
            _, stderr = result.communicate()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('사용법: server.py', stderr)


class ProbeTests(unittest.TestCase):
    def test_http_errors_and_connection_failure(self):
        opener = Mock()
        with patch.object(server.request, 'build_opener', return_value=opener):
            for code in (302, 500):
                opener.open.side_effect = HTTPError(server.URL, code, 'status', {}, io.BytesIO())
                self.assertTrue(server.responding(2))
            opener.open.side_effect = ConnectionRefusedError()
            self.assertFalse(server.responding(2))
            opener.open.assert_called_with('http://127.0.0.1:8000/', timeout=2)

    def test_tcp_connection(self):
        with patch.object(server.socket, 'create_connection') as connect:
            self.assertTrue(server.port_in_use())
            connect.assert_called_once_with(('127.0.0.1', 8000), timeout=.5)
            connect.side_effect = TimeoutError()
            self.assertFalse(server.port_in_use())
