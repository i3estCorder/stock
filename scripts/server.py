"""Manage the local web server as a macOS user LaunchAgent."""
from collections import deque
from http.client import HTTPException
from pathlib import Path
import plistlib
import re
import socket
import sys
import time
from urllib import error, request

import launchd

ROOT = Path(__file__).resolve().parents[1]
LABEL = 'local.stock-analysis.web'
HOST = '127.0.0.1'
PORT = 8000
URL = f'http://{HOST}:{PORT}'
AGENTS = Path.home()/'Library'/'LaunchAgents'


def log_file():
    return ROOT/'.cache'/'logs'/'server.log'


def plist():
    return dict(Label=LABEL, ProgramArguments=[str(ROOT/'.venv/bin/python'), '-B', '-m', 'uvicorn',
                'web.app:app', '--host', HOST, '--port', str(PORT), '--no-access-log'],
                WorkingDirectory=str(ROOT), RunAtLoad=True, KeepAlive=True, ThrottleInterval=10,
                StandardOutPath=str(log_file()), StandardErrorPath=str(log_file()))


def port_in_use():
    try:
        with socket.create_connection((HOST, PORT), timeout=.5):
            return True
    except OSError:
        return False


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def responding(timeout):
    # A redirect from the root route is already a response.
    opener = request.build_opener(request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(URL+'/', timeout=timeout):
            return True
    except error.HTTPError as exc:
        exc.close()
        return True
    except (OSError, HTTPException):
        return False


def wait_for_server(success):
    deadline = time.monotonic() + 10
    while (remaining := deadline - time.monotonic()) > 0:
        if responding(min(.2, remaining)):
            print(success)
            return 0
        time.sleep(min(.2, max(0, deadline - time.monotonic())))
    print('서버가 응답하지 않습니다. .cache/logs/server.log를 확인해 주세요.')
    return 1


def install():
    if not launchd.registered(LABEL) and port_in_use():
        print('8000번 포트를 다른 프로세스가 쓰고 있습니다. 직접 띄운 서버를 먼저 종료한 뒤 다시 실행해 주세요.')
        return 1
    path = AGENTS/(LABEL+'.plist')
    log = log_file()
    try:
        AGENTS.mkdir(parents=True, exist_ok=True)
        log.parent.mkdir(parents=True, exist_ok=True)
        launchd.unload(LABEL)
        if log.exists() and log.stat().st_size > 1024*1024:
            with log.open('rb') as source:
                tail = deque(source, maxlen=200)
            temp = log.with_suffix('.tmp')
            temp.write_bytes(b''.join(tail))
            temp.replace(log)
        path.write_bytes(plistlib.dumps(plist()))
        result = launchd.bootstrap(path)
    except OSError as exc:
        print('서버 자동 실행을 등록하지 못했습니다:', exc)
        return 1
    if result.returncode:
        print('서버 자동 실행을 등록하지 못했습니다:', result.stderr.strip() or f'launchctl 오류 {result.returncode}')
        return 1
    return wait_for_server(f'서버 자동 실행을 등록했습니다. {URL} (로그인할 때 시작하고 꺼지면 다시 띄웁니다)')


def restart():
    if not launchd.registered(LABEL):
        print('서버 자동 실행이 등록되어 있지 않습니다. 먼저 install을 실행해 주세요.')
        return 1
    result = launchd.launchctl('kickstart', '-k', f'{launchd.domain()}/{LABEL}')
    if result.returncode:
        print('서버를 다시 시작하지 못했습니다:', result.stderr.strip() or f'launchctl 오류 {result.returncode}')
        return 1
    return wait_for_server('서버를 다시 시작했습니다.')


def uninstall():
    launchd.unload(LABEL)
    if launchd.registered(LABEL):
        print('서버 자동 실행을 해제하지 못했습니다. 잠시 후 다시 시도해 주세요.')
        return 1
    (AGENTS/(LABEL+'.plist')).unlink(missing_ok=True)
    print('서버 자동 실행을 해제했습니다.')
    return 0


def status():
    result = launchd.launchctl('print', f'{launchd.domain()}/{LABEL}')
    pid = re.search(r'^\s*pid = (\d+)\s*$', result.stdout, re.MULTILINE) if not result.returncode else None
    print('서버 자동 실행:', '등록되지 않음' if result.returncode else '등록됨')
    print('프로세스:', pid[1] if pid else '실행 중 아님')
    print('응답:', '정상' if responding(2) else '응답 없음')
    try:
        with log_file().open(encoding='utf-8', errors='replace') as source:
            last = deque((line.rstrip() for line in source if line.strip()), maxlen=1)
    except FileNotFoundError:
        last = []
    print('마지막 로그:', last[0] if last else '없음')
    return 0


COMMANDS = dict(install=install, uninstall=uninstall, restart=restart, status=status)

if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit('사용법: server.py [install|uninstall|restart|status]')
    sys.exit(COMMANDS[sys.argv[1]]())
