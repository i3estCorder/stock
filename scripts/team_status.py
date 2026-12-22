"""실행 중인 팀 세션에서 직원별 모델과 effort를 읽는다.

프로세스의 인자와 환경변수에는 키가 들어 있을 수 있다. 세션 ID, 모델, effort만 꺼내고 나머지는 반환하거나 기록하지 않는다.
"""
import json
from pathlib import Path
import re
import subprocess
import threading
import time

SESSIONS = Path(__file__).resolve().parents[1]/'team'/'sessions.json'
CLAUDE = Path.home()/'.claude'/'projects'
AI = {'claude': 'Claude', 'codex': 'Codex', 'agy': 'Antigravity'}
KEEP_SECONDS = 30
NO_SESSION = '실행 중인 세션이 없음'
AGY_MODEL = re.compile(r'config_options\.go:\d+\] (?:Setting default model override|Switching model in session \S+ to): (.+?) \((\w+)\)')

_lock = threading.Lock()
_cache = {}


def run(*args, check=False):
    return subprocess.run(args, capture_output=True, text=True, errors='replace', timeout=5, check=check).stdout


def parse_command(text):
    """`ps eww`의 한 줄(인자 뒤에 환경변수)에서 필요한 값 넷만 꺼낸다."""
    orca = re.findall(r'\sORCA_AGENT_SESSION_ID=([\w-]+)', text)
    args = re.split(r'\s[A-Z_][A-Z0-9_]*=', text, maxsplit=1)[0]

    def option(names):
        found = re.search(rf'\s--(?:{names})[= ]([\w.\[\]-]+)', args)
        return found[1] if found else None
    return dict(orca=orca[-1] if orca else None, model=option('model'), effort=option('effort'),
                session=option('resume|session-id'))


def records(lines, kind):
    """기록의 마지막 줄부터, 종류가 kind인 JSON 줄만."""
    for line in reversed(lines):
        if f'"{kind}"' in line:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get('type') == kind:
                yield row


def last_claude(lines):
    for row in records(lines, 'assistant'):
        model = (row.get('message') or {}).get('model')
        if model and model != '<synthetic>' and not row.get('isSidechain'):
            return model, row.get('effort')


def last_codex(lines):
    for row in records(lines, 'turn_context'):
        payload = row.get('payload') or {}
        if payload.get('model'):
            return payload['model'], payload.get('effort')


def last_agy(lines):
    for line in reversed(lines):
        if found := AGY_MODEL.search(line):
            return found[1], found[2].lower()


def read_last(path, find):
    """기록이 수십 MB라 끝부분부터 읽고, 없으면 범위를 넓힌다."""
    size, span = path.stat().st_size, 1 << 18
    while True:
        with path.open('rb') as file:
            file.seek(max(0, size-span))
            lines = file.read().decode('utf-8', 'replace').split('\n')
        found = find(lines if span >= size else lines[1:])
        if found or span >= size:
            return found
        span *= 8


def open_log(pid, pattern):
    """프로세스가 열어 둔 파일 중 이름이 맞는 가장 최근 파일."""
    names = {line[1:] for line in run('/usr/sbin/lsof', '-p', pid, '-Fn').splitlines() if re.search(pattern, line)}
    return max(map(Path, names), key=lambda path: path.stat().st_mtime, default=None)


def label(model):
    """claude-opus-5-5를 Opus 5.5로. 모르는 형식은 그대로 둔다."""
    found = re.match(r'claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?![\w])', model)
    return f"{found[1].title()} {found[2]}{'.'+found[3] if found[3] else ''}" if found else model


def claude_log(*sessions):
    """세션 ID들의 기록 중 가장 최근 파일. /clear 뒤에는 시작 인자의 ID가 옛 기록을, 다시 시작한 뒤에는 등록한 ID가 옛 기록을 가리킬 수 있다."""
    paths = [path for session in sessions if session for path in CLAUDE.glob(f'*/{session}.jsonl')]
    return max(paths, key=lambda path: path.stat().st_mtime, default=None)


def read_one(kind, pid, command, registered=None):
    if kind == 'claude':
        path = claude_log(command['session'], registered)
        found = read_last(path, last_claude) if path else None
    else:
        path = open_log(pid, r'/rollout-[^/]*\.jsonl$' if kind == 'codex' else r'/log/acp-server-[^/]*\.log$')
        found = read_last(path, last_codex if kind == 'codex' else last_agy) if path else None
    model, effort = found or (command['model'], None)
    if not model:
        return dict(reason='세션 기록에서 모델을 찾지 못함')
    return dict(ai=AI[kind], model=label(model), effort=effort or command['effort'] or '기본값', at_start=not effort)


def processes():
    """Orca 세션 ID별 (종류, pid, 꺼낸 값)."""
    kinds, ages = {}, {}
    for line in run('/bin/ps', '-axo', 'pid=,etime=,comm=', check=True).splitlines():
        pid, age, name = line.split(None, 2)
        if (kind := name.strip().rsplit('/', 1)[-1]) in AI:
            kinds[pid], ages[pid] = kind, (len(age), age)      # [[일-]시:]분:초라 길수록, 같은 길이면 클수록 오래됐다
    found = {}
    if kinds:
        for line in run('/bin/ps', 'eww', '-p', ','.join(kinds), '-o', 'pid=,command=').splitlines():
            pid, _, text = line.strip().partition(' ')
            command = parse_command(text)
            if pid in kinds and command['orca']:
                # 세션 안에서 실행한 자식도 같은 ID를 물려받으므로 먼저 시작한 쪽을 쓴다.
                older = found.get(command['orca'])
                if not older or ages[pid] > ages[older[1]]:
                    found[command['orca']] = (kinds[pid], pid, command)
    return found


def read_team():
    """직원 이름별 dict(ai, model, effort, at_start). 읽지 못한 직원은 dict(reason)."""
    try:
        saved = json.loads(SESSIONS.read_text(encoding='utf-8'))
        claude = saved.get('claude') or {}      # Orca 세션 ID별 Claude 세션 ID
        sessions = {name: orca for name, orca in saved.items() if isinstance(orca, str)}
    except (OSError, ValueError, AttributeError):
        return {}
    try:
        running = processes()
    except (OSError, ValueError, subprocess.SubprocessError):
        return {name: dict(reason='실행 중인 프로세스를 읽지 못함') for name in sessions}
    team = {}
    for name, orca in sessions.items():
        if orca not in running:
            team[name] = dict(reason=NO_SESSION)
            continue
        try:
            team[name] = read_one(*running[orca], claude.get(orca))
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
            team[name] = dict(reason='세션 기록을 읽지 못함')
    return team


def team_status():
    """read_team 결과를 30초 동안 기억한다."""
    with _lock:
        if not _cache or time.monotonic()-_cache['at'] >= KEEP_SECONDS:
            _cache.update(team=read_team(), at=time.monotonic())
        return _cache['team']
