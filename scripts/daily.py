"""Collect the screener data once per US trading day; launchd checks every hour."""
import contextlib
import datetime as dt
import os
from pathlib import Path
import plistlib
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import history
import launchd
import screener

LABEL = 'local.stock-analysis.daily'
AGENTS = Path.home()/'Library'/'LaunchAgents'
LOG_LINES = 500


def log_file():
    return screener.SNAPSHOT.parent/'logs'/'daily.log'


def record(text):
    path = log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text().splitlines() if path.exists() else []
    stamp = dt.datetime.now().astimezone().isoformat(timespec='seconds')
    temp = path.with_suffix('.tmp')
    temp.write_text('\n'.join([*lines, f'{stamp} {text}'][-LOG_LINES:])+'\n')
    temp.replace(path)


def run():
    """Exit code: 0 when nothing is due, another collection is running or this one succeeded."""
    snapshot = screener.read()
    try:
        history.ensure(snapshot)
    except (OSError, ValueError) as exc:
        record(f'보관 실패: {exc}')
    if not screener.due(snapshot):
        return 0
    started = time.monotonic()
    # The token helper prints its progress, which has no place in a scheduled job.
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        error = screener.run()
    if error is None:
        record('건너뜀: 다른 수집이 진행 중')
        return 0
    data = screener.read() or {}
    text = (f"거래일 {data.get('requested_session') or '-'}, 종목 {len(data.get('stocks', []))}개, "
            f"재무 실패 {len(data.get('failed', []))}개, 일봉 실패 {len(data.get('price_failed', []))}개, "
            f"{time.monotonic()-started:.0f}초")
    if data.get('listings_failed'):
        text += ', 신규 상장주 확인 실패'
    path = history.session_path(data)
    if not error and path and path.is_file():
        text += f", 보관 {data['requested_session']}"
    record(f'실패: {error} ({text})' if error else f'성공: {text}')
    return 1 if error else 0


def plist():
    return dict(Label=LABEL, ProgramArguments=[str(ROOT/'.venv/bin/python'), '-B', str(ROOT/'scripts/daily.py'), 'run'],
                WorkingDirectory=str(ROOT), StartCalendarInterval=dict(Minute=5), RunAtLoad=True,
                StandardOutPath='/dev/null', StandardErrorPath='/dev/null')


def install():
    path = AGENTS/(LABEL+'.plist')
    AGENTS.mkdir(parents=True, exist_ok=True)
    launchd.unload(LABEL)
    path.write_bytes(plistlib.dumps(plist()))
    result = launchd.bootstrap(path)
    if result.returncode:
        print('자동 수집을 등록하지 못했습니다:', result.stderr.strip() or f'launchctl 오류 {result.returncode}')
        return 1
    print('자동 수집을 등록했습니다. 매시 5분에 새 거래일 데이터가 있는지 확인합니다.')
    return 0


def uninstall():
    launchd.unload(LABEL)
    if launchd.registered(LABEL):
        print('자동 수집을 해제하지 못했습니다. 잠시 후 다시 시도해 주세요.')
        return 1
    (AGENTS/(LABEL+'.plist')).unlink(missing_ok=True)
    print('자동 수집을 해제했습니다.')
    return 0


def status():
    snapshot = screener.read()
    print('자동 수집:', '등록됨' if launchd.registered(LABEL) else '등록되지 않음')
    print('데이터 거래일:', (snapshot or {}).get('requested_session') or '없음')
    print('수집 상태:', '진행 중' if screener.status()['running'] else '새로 수집할 데이터 있음' if screener.due(snapshot) else '최신')
    lines = log_file().read_text().splitlines() if log_file().exists() else []
    info = history.summary()
    if info['count']:
        print(f"일자별 보관: {info['count']}개 ({info['first']} ~ {info['last']}, {info['bytes']/1_000_000:.2f} MB)")
    else:
        print('일자별 보관: 없음')
    print('마지막 기록:', lines[-1] if lines else '없음')
    return 0


COMMANDS = dict(run=run, install=install, uninstall=uninstall, status=status)

if __name__ == '__main__':
    name = sys.argv[1] if len(sys.argv) > 1 else 'run'
    if name not in COMMANDS or len(sys.argv) > 2:
        sys.exit('사용법: daily.py [run|install|uninstall|status]')
    sys.exit(COMMANDS[name]())
