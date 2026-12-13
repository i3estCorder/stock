"""Generate and store a structured investment thesis."""
from datetime import date
import math
import re
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

import checkup
import naver
import fairvalue
import fundamentals
import peers
import screener

FOLDER = Path(__file__).resolve().parents[1] / 'data' / 'thesis'
LOCK = threading.Lock()
STATES = {}
LOG = logging.getLogger(__name__)
UNREADABLE = '저장된 투자 논리를 읽지 못했습니다. 다시 써 주세요.'

STRING = dict(type='string')


def object_schema(properties):
    return dict(type='object', properties=properties, required=list(properties), additionalProperties=False)


def array_schema(items, low, high):
    return dict(type='array', items=items, minItems=low, maxItems=high)


SCHEMA = object_schema(dict(
    position=dict(type='string', enum=['long', 'short', 'avoid']),
    conviction=dict(type='string', enum=['high', 'medium', 'low']),
    statement=STRING,
    pillars=array_schema(STRING, 3, 5),
    risks=array_schema(STRING, 3, 5),
    exits=array_schema(STRING, 1, 4),
    changes=array_schema(STRING, 0, 4),
    triggers=array_schema(object_schema(dict(
        metric=dict(type='string', enum=['revenue', 'revenue_qoq', 'revenue_yoy', 'operating_margin', 'price', 'per']),
        op=dict(type='string', enum=['below', 'above']), value=dict(type='number'), text=STRING,
    )), 0, 4),
    catalysts=array_schema(object_schema(dict(when=STRING, event=STRING, note=dict(type='string', minLength=0))), 0, 5),
))


def clean(value, schema):
    kind = schema['type']
    if kind == 'object' and isinstance(value, dict) and value.keys() == schema['properties'].keys():
        return {key: clean(value[key], child) for key, child in schema['properties'].items()}
    if kind == 'array' and isinstance(value, list) and schema['minItems'] <= len(value) <= schema['maxItems']:
        return [clean(item, schema['items']) for item in value]
    if kind == 'number' and type(value) in (int, float):
        try:
            if math.isfinite(value):
                return value
        except OverflowError:
            pass
    if kind == 'string' and isinstance(value, str):
        value = value.strip().translate(str.maketrans({0x2014: '-', 0xB7: ','}))
        if (value or schema.get('minLength') == 0) and ('enum' not in schema or value in schema['enum']):
            return value
    raise ValueError('Claude 결과가 투자 논리 형식에 맞지 않습니다.')


def estimate(snapshot, symbol):
    try:
        return fairvalue.estimate(snapshot, symbol)
    except (OSError, ValueError, KeyError, TypeError):
        return None


HISTORY_FIELDS = ('written', 'basis', 'position', 'conviction', 'statement')
PREVIOUS_FIELDS = HISTORY_FIELDS + ('pillars', 'exits')


def read_saved(path, symbol):
    saved = json.loads(path.read_text(encoding='utf-8'))
    basis = saved['basis']
    written = date.fromisoformat(saved['written']).isoformat()
    if basis is not None:
        basis = date.fromisoformat(basis).isoformat()
    if saved['symbol'] != symbol or saved['source'] != 'ai':
        raise ValueError('저장된 종목 정보가 일치하지 않습니다.')
    for key in ('changes', 'triggers'):
        saved.setdefault(key, [])
    return dict(clean({key: saved[key] for key in SCHEMA['properties']}, SCHEMA),
                symbol=symbol, written=written, basis=basis, source='ai')


def atomic_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def archives(symbol):
    folder = FOLDER / 'history' / symbol
    files = []
    for path in folder.glob('*.json'):
        match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})(?:-(\d+))?', path.stem)
        if match:
            files.append((match[1], int(match[2] or 1), path))
    return [path for _, _, path in sorted(files, reverse=True)]


def history(symbol):
    entries = []
    for path in archives(symbol):
        try:
            saved = read_saved(path, symbol)
        except (OSError, ValueError, TypeError, KeyError):
            continue
        entries.append({key: saved[key] for key in HISTORY_FIELDS})
    return entries


def save(symbol, thesis):
    path = FOLDER / (symbol + '.json')
    try:
        previous = read_saved(path, symbol)
    except FileNotFoundError:
        previous = None
    except (OSError, ValueError, TypeError, KeyError):
        LOG.warning('이전 투자 논리를 보관하지 못했습니다: %s', path)
        previous = None
    if previous:
        folder = FOLDER / 'history' / symbol
        written = previous['written']
        matching = [path for path in archives(symbol) if path.stem[:10] == written]
        if matching:
            suffix = int(matching[0].stem[11:] or 1) + 1
            archive = folder / f'{written}-{suffix}.json'
        else:
            archive = folder / (written + '.json')
        atomic_write(archive, previous)
    atomic_write(path, thesis)
    for obsolete in archives(symbol)[20:]:
        obsolete.unlink(missing_ok=True)


def catalysts(stocks, today=None):
    today = today or date.today()
    events = []
    for stock in stocks:
        symbol = stock['symbol']
        saved = status(symbol, None)['thesis']
        for item in saved['catalysts'] if saved else []:
            match = re.match(r'^(\d{4}-\d{2})(?:-(\d{2}))?(?![\d-])', item['when'])
            day = None
            if match:
                try:
                    day = date.fromisoformat(match[1] + '-' + (match[2] or '01'))
                except ValueError:
                    pass
                if day and day < (today if match[2] else today.replace(day=1)):
                    continue
            events.append((day or date.max, dict(item, symbol=symbol, name=stock['name'],
                when=item['when'] if day else '날짜 미정', estimated='(추정)' in item['when'])))
    return [item for _, item in sorted(events, key=lambda row: row[0])]


def generate(symbol, *, korean=False):
    summary = naver.load(symbol) if korean else fundamentals.load(symbol)
    snapshot = naver.industry_snapshot(symbol, summary)[0] if korean else screener.read()
    value = estimate(snapshot, symbol)
    report = checkup.checks(summary, value)
    today = date.today().isoformat()
    public = {key: item for key, item in summary.items() if key != 'per_share_data'}
    public.update(years=summary.get('years', [])[-5:], quarters=summary.get('quarters', [])[-8:])
    from web.stocks import quotes
    try:
        price = quotes([symbol])[symbol]['price']
    except (OSError, ValueError, KeyError, TypeError):
        price = (value or {}).get('price')
    if korean:
        value = dict(value or {}, **naver.valuation(summary))
    data = dict(symbol=symbol, today=today, price=price, financials=public, valuation=value,
                peers=peers.standing(snapshot, symbol, peers.KOREA_GROUPS if korean else peers.GROUPS), checkup=report)
    if korean:
        data.update(market='한국 주식', currency='KRW', financial_source=summary['source'])
    previous = status(symbol, None)['thesis']
    if previous:
        data['previous'] = {key: previous[key] for key in PREVIOUS_FIELDS}
    prompt = ('개인 투자자를 위한 반증 가능한 투자 논리를 한국어로 작성하세요. 앱 데이터를 우선 사용하세요. ' +
              ('웹 검색은 DART 공시, KIND, 증권사 리포트 요약, 국내 언론에서 확인하세요. ' if korean else '') +
              '웹 검색은 최근 실적 발표, 가이던스, 발표 예정일, 제품과 사업 이슈 확인에만 사용하세요. '
              'exits는 분기 매출이 전 분기보다 줄면 같은 수치 조건으로 쓰고, 리스크도 근거만큼 구체적으로 쓰세요. '
              '확인하지 못한 것은 확인 안 됨이라고 표시하고 지어내지 마세요. 각 항목은 한두 문장, '
              '숫자에는 단위를 붙이고 추정 날짜는 (추정)이라고 표시하세요. '
              'previous와 비교한 changes의 각 문장에 강해짐, 약해짐, 유지 중 하나를 밝히고, 이전 논리가 없으면 빈 목록을 쓰세요. '
              'triggers는 앱이 최신 공시 분기나 현재 시세에 즉시 적용할 수 있는 exits만 옮기세요. '
              '특정 미래 분기의 실적 발표나 가이던스를 기다려야 하는 조건은 exits에만 남기세요. '
              '예를 들어 FY27 1분기 매출이 가이던스 하단에 못 미치면이라는 조건은 '
              '최신 공시가 FY27 1분기 실적이라는 확인이 없는 한 triggers에 넣지 마세요. '
              'revenue는 USD 10억, KRW 억원 단위이고 price는 USD 달러, KRW 원 단위입니다. '
              'per는 배수, revenue_qoq, revenue_yoy, operating_margin은 60%를 60으로 쓰세요. '
              '긴 대시, 가운뎃점, 화살표, 투자 권유 문구는 사용하지 마세요.\n' +
              json.dumps(data, ensure_ascii=False))
    executable = os.environ.get('CLAUDE_BIN') or shutil.which('claude') or str(Path.home()/'.local/bin/claude')
    command = [executable, '-p', '--settings', '{"disableAllHooks":true}', '--allowedTools', 'WebSearch', 'WebFetch',
               '--output-format', 'json', '--json-schema', json.dumps(SCHEMA)]
    try:
        result = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=600, cwd=tempfile.gettempdir())
    except FileNotFoundError:
        raise ValueError('Claude 실행 파일을 찾지 못했습니다.') from None
    except subprocess.TimeoutExpired:
        raise ValueError('작성 시간이 10분을 넘었습니다.') from None
    if result.stderr:
        LOG.warning('Claude stderr: %s', result.stderr)
    try:
        response = json.loads(result.stdout)
        if result.returncode or response.get('is_error') or 'structured_output' not in response:
            raise ValueError
    except (AttributeError, ValueError):
        raise ValueError('Claude가 결과를 돌려주지 않았습니다.') from None
    thesis = dict(clean(response['structured_output'], SCHEMA), symbol=symbol, written=today, basis=report['basis'], source='ai')
    save(symbol, thesis)


def worker(symbol, korean=False):
    state = ('idle', None)
    try:
        generate(symbol, korean=True) if korean else generate(symbol)
    except ValueError as exc:
        state = ('failed', str(exc))
    except Exception:
        LOG.exception('투자 논리 작성 실패')
        state = ('failed', '투자 논리를 작성하지 못했습니다.')
    finally:
        with LOCK:
            STATES[symbol] = state


def start(symbol):
    return start_with_conflict(symbol) is None


def start_with_conflict(symbol, *, korean=False):
    with LOCK:
        for active, (state, _) in STATES.items():
            if state == 'running':
                return active
        STATES[symbol] = ('running', None)
        try:
            threading.Thread(target=worker, args=(symbol, korean), daemon=True).start()
        except RuntimeError:
            STATES[symbol] = ('failed', '투자 논리 작성을 시작하지 못했습니다.')
            raise
        return None


def status(symbol, latest):
    with LOCK:
        state, error = STATES.get(symbol, ('idle', None))
    thesis = None
    try:
        thesis = read_saved(FOLDER / (symbol + '.json'), symbol)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, KeyError):
        if error is None:
            error = UNREADABLE
    return dict(state=state, error=error, thesis=thesis, latest=latest,
                stale=bool(thesis and thesis['basis'] and latest and latest > thesis['basis']))
