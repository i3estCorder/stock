# 종목 화면 "투자 논리" 섹션 설계서

명령 시작 전에 clear를 먼저 실행한다.

## 목표

종목 상세 화면(`/stocks/{symbol}`)에 "투자 논리" 섹션을 추가한다. 두 부분으로 이루어진다.

1. 자동 점검: 앱 데이터로 매일 계산하는 점검표. 모든 종목에 나온다 (재무 데이터가 있을 때).
2. AI 투자 논리: 버튼을 누르면 서버가 `claude -p`로 작성해 저장하고, 저장된 결과를 카드로 보여준다.

## 규칙

- 사용자 출력 규칙: 코드, 주석, 화면 문구, 테스트 어디에도 엠 대시(U+2014)와 가운뎃점(U+00B7)을 쓰지 않는다. 화살표 같은 특수 기호도 쓰지 않는다.
- 기존 구조와 관례를 따른다: 백엔드 계산은 `scripts/`, 라우트는 `web/stocks.py`, 화면 스크립트는 `web/static/*.js` (IIFE + `module.exports` 패턴, `fair_value.js` 참고), 스타일은 `web/static/style.css`, 테스트는 `tests/` (unittest + node UI 테스트, `tests/test_fairvalue.py`와 `tests/fair_value_ui.js` 참고).
- 새 의존성 추가 금지.
- 수정 가능한 파일: `scripts/checkup.py`(신규), `scripts/thesis.py`(신규), `web/stocks.py`, `web/templates/stock.html`, `web/static/thesis.js`(신규), `web/static/style.css`, `tests/test_checkup.py`(신규), `tests/test_thesis.py`(신규), `tests/thesis_ui.js`(신규), `README.md`.
- 커밋하지 않는다.

## 1. 자동 점검 (`scripts/checkup.py`)

`checks(summary, value)` 순수 함수. `summary`는 `fundamentals.load(symbol)` 결과, `value`는 `fairvalue.estimate(screener.read(), symbol)` 결과. 반환:

```python
dict(basis='2026-09-03',  # 사용한 최근 분기 말, 없으면 None
     items=[dict(key, label, status, value, detail), ...])
```

`status`는 `good`, `watch`, `bad`, `none` 중 하나. 화면 표시는 각각 "양호", "주의", "경고", "자료 없음".

분기는 `summary['quarters']`를 분기 말 순서로 쓴다. 전 분기 비교는 두 분기 말 차이가 70~110일일 때만 한다. 아니면 그 항목은 `none`.

| key | label | 계산 | status |
|---|---|---|---|
| revenue_qoq | 분기 매출 | 최근 분기 매출, 전 분기 대비 증감률 | 증가 good, 감소 bad |
| growth_pace | 성장 속도 | 최근 전 분기 대비 증감률과 그 직전 분기의 전 분기 대비 증감률 비교 | 최근이 직전 이상 good, 최근이 양수지만 직전보다 낮으면 watch, 최근이 음수면 bad. 분기 3개가 연속하지 않으면 none |
| margin | 영업이익률 | 최근 분기 영업이익 / 매출, 전 분기 대비 %p 변화 | 상승 또는 1%p 이내 하락 good, 1~5%p 하락 watch, 5%p 넘게 하락 bad |
| per_vs_sector | 섹터 대비 PER | `value['methods']`의 key `per` 항목 own, median | own < median good, median 이상 1.5배 이하 watch, 1.5배 초과 bad. 값이 없으면 none (적자면 detail에 "순손실이라 PER을 계산하지 않습니다.") |
| free_cash | 잉여현금흐름 | 최근 회계연도 free_cash, `summary['years']` 중 free_cash 흑자 해 수 / 값 있는 해 수 | 최근 흑자 good, 적자 bad |

`value` 문자열 예: `"54.2B, 전 분기 대비 +30.8%"`, `"+30.8%, 직전 분기 +73.8%"`, `"80.7%, 전 분기 대비 +0.4%p"`, `"11.5배, 섹터 중앙값 30.3배"`, `"59.0B, 5년 중 4년 흑자"`. 금액은 10억 단위 소수 1자리 + B. 통화가 USD가 아니면 금액 앞에 통화 코드를 붙인다. `detail`은 판정 기준 한 줄 (예: "전 분기보다 매출이 늘면 양호, 줄면 경고").

라우트: `GET /api/stocks/{symbol}/checkup`. `find(symbol)` 후 fundamentals 오류 처리는 `fundamentals_api`와 같은 방식 (Unavailable 404, 그 외 503). value 계산이 실패해도 PER 항목만 none으로 두고 나머지는 반환한다.

## 2. AI 투자 논리 (`scripts/thesis.py`)

### 저장

- 위치: `data/thesis/{SYMBOL}.json` (`data/`는 gitignore 대상, 기존 `data/watchlist.json`과 같은 폴더).
- 형식:

```json
{"symbol":"MU","written":"2026-12-12","basis":"2026-09-03","source":"ai",
 "position":"long","conviction":"medium",
 "statement":"...",
 "pillars":["..."], "risks":["..."], "exits":["..."],
 "catalysts":[{"when":"2026-12 하순 (추정)","event":"FY27 1Q 실적 발표","note":"..."}]}
```

- `position`: long, short, avoid. `conviction`: high, medium, low.
- 쓰기는 임시 파일에 쓴 뒤 `os.replace`로 바꿔 깨진 파일이 남지 않게 한다.

### 생성

- `start(symbol)`: 이미 생성 중이면 `False`. 아니면 백그라운드 스레드로 `generate`를 돌리고 `True`. 동시에 한 종목만 실행 (모듈 수준 lock + 상태 dict). 상태는 메모리에만 둔다: `idle`, `running`, `failed`(+ 오류 문구).
- `generate(symbol)`:
  1. 입력 데이터: `fundamentals.load` 결과(`per_share_data` 제외, 최근 5년 연간 + 8분기), `fairvalue.estimate`, `peers.standing`, `checkup.checks` 결과, 오늘 날짜, 현재가. JSON으로 묶어 프롬프트에 넣는다.
  2. 실행 명령 (리스트 인자, shell 금지, stdin으로 프롬프트 전달, timeout 600초):

```
<claude 경로> -p --settings {"disableAllHooks":true} --allowedTools WebSearch WebFetch --output-format json --json-schema <스키마 JSON>
```

  - `claude` 경로: 환경변수 `CLAUDE_BIN`, 없으면 `shutil.which('claude')`, 없으면 `~/.local/bin/claude`. launchd로 실행된 서버는 PATH가 짧아서 이 순서가 필요하다.
  - cwd는 프로젝트 밖의 임시 폴더(`tempfile.gettempdir()`)로 한다. 프로젝트 CLAUDE.md나 graphify 규칙이 섞이지 않게 하기 위해서다.
  - 출력 JSON의 `is_error`가 참이거나 `structured_output`이 없으면 실패. 실패 문구는 사람이 이해할 수 있게 ("Claude 실행 파일을 찾지 못했습니다.", "작성 시간이 10분을 넘었습니다.", "Claude가 결과를 돌려주지 않았습니다." 등). stderr 원문은 로그로만.
  3. 결과 검증: 스키마 필드와 enum 확인, 리스트 길이 제한(pillars 3~5, risks 3~5, exits 1~4, catalysts 0~5), 문자열 앞뒤 공백 제거, 엠 대시와 가운뎃점은 각각 하이픈과 쉼표로 치환. 통과하면 `written`(오늘), `basis`(checkup basis), `source:"ai"`를 붙여 저장.
- 스키마는 위 형식에서 symbol, written, basis, source를 뺀 것. `additionalProperties:false`.
- 프롬프트 요지 (한국어로 작성):
  - 역할: 개인 투자자를 위한 투자 논리 작성. 근거는 주어진 앱 데이터가 우선이고, 웹 검색은 최근 실적 발표, 가이던스, 실적 발표 예정일, 제품/사업 이슈 확인에만 쓴다.
  - 논리는 반증 가능해야 한다. exits는 숫자 조건으로 쓴다 (예: "분기 매출이 전 분기보다 줄면").
  - 리스크도 근거만큼 구체적으로. 데이터로 확인하지 못한 것은 "확인 안 됨"이라고 적는다. 지어내지 않는다.
  - 각 항목은 한두 문장, 숫자에는 단위. 날짜를 추정했으면 "(추정)"을 붙인다.
  - 엠 대시, 가운뎃점, 화살표 금지. 투자 권유 문구 금지.

### 라우트

- `GET /api/stocks/{symbol}/thesis` 응답:

```json
{"state":"idle|running|failed", "error":null, "thesis":{...} 또는 null,
 "latest":"2026-09-03", "stale":false}
```

  - `latest`: 현재 checkup basis (계산 실패면 null). `stale`: 저장본 basis가 있고 latest가 그보다 늦으면 true.
  - 파일이 깨졌으면 thesis null, error에 "저장된 투자 논리를 읽지 못했습니다. 다시 써 주세요."
- `POST /api/stocks/{symbol}/thesis`: `same_origin(request)` 확인. 생성 시작이면 202 + 위 응답. 이미 생성 중이면 409 "이미 작성하고 있습니다." 재무 데이터가 없는 종목(Unavailable)은 404.
- 둘 다 `NO_STORE` 헤더.

### 기존 MU 문서 이전

`md/thesis/MU.md` 내용을 위 JSON 형식으로 옮긴 `data/thesis/MU.json`은 설계자(Claude)가 따로 만든다. 구현에서는 만들지 않는다.

## 3. 화면 디자인

### 위치

`web/templates/stock.html`의 main 열(`.stock-main`), 가격 차트 섹션 바로 다음, 분기 실적 섹션 앞에 `<section class="stock-section thesis" id="thesis-section">`.

### 와이어프레임

```
투자 논리                                         [AI로 투자 논리 쓰기]
앱 데이터로 매일 계산하는 점검과, Claude가 쓴 투자 논리입니다. 투자 권유가 아닙니다.

자동 점검   2026-09-03 분기 기준
 [양호]  분기 매출        54.2B, 전 분기 대비 +30.8%
 [주의]  성장 속도        +30.8%, 직전 분기 +73.8%
 [양호]  영업이익률       80.7%, 전 분기 대비 +0.4%p
 [양호]  섹터 대비 PER    11.5배, 섹터 중앙값 30.3배
 [양호]  잉여현금흐름     59.0B, 5년 중 4년 흑자

AI 투자 논리   매수 관점, 확신도 보통   2026-12-12 작성, 2026-09-03 분기 기준
 (stale일 때) 새 분기 실적(2026-12-03)이 반영되지 않았습니다. 다시 쓰면 반영됩니다.

 메모리 업사이클 정점 우려로 주가가 52주 고점 대비 40% 빠졌지만 ...   <- 핵심 논리, 본문보다 큰 글씨

 근거                          리스크
 - ...                         - ...
 - ...                         - ...

 이럴 때 다시 본다
 - 분기 매출이 전 분기보다 줄면
 - ...

 일정
 | 시기 | 이벤트 | 메모 |

 Claude가 앱 데이터와 웹 검색으로 작성했습니다. 작성일 이후 정보는 반영되지 않습니다.
```

### 상태별 화면

- 저장본 없음: AI 투자 논리 영역에 한 줄 "아직 작성한 투자 논리가 없습니다. 버튼을 누르면 1~3분 안에 작성합니다." 버튼 문구 "AI로 투자 논리 쓰기".
- 저장본 있음: 버튼 문구 "다시 쓰기".
- 작성 중: 버튼 비활성, 문구 "작성하는 중", 영역에 `role="status"` 한 줄 "Claude가 작성하고 있습니다. 1~3분 걸리며 이 화면을 떠나도 계속됩니다." 5초마다 GET으로 상태 확인, `running`이 끝나면 다시 그린다. 화면이 보이지 않으면(`document.hidden`) 확인을 멈추고 다시 보이면 이어간다.
- 실패: 오류 문구를 `role="alert"`로, 버튼은 "다시 쓰기"로 되살린다. 이전 저장본이 있으면 그대로 보여준다.
- 자동 점검 실패: 점검 영역에 오류 문구만, AI 영역은 독립적으로 동작.
- 재무 데이터 없는 종목(404): 섹션 전체를 숨긴다 (분기 실적 섹션과 같은 방식).

### 표시 문구 대응

- position: long "매수 관점", short "매도 관점", avoid "관망".
- conviction: high "확신도 높음", medium "확신도 보통", low "확신도 낮음".
- 섹션 소제목은 "근거", "리스크", "이럴 때 다시 본다", "일정". 영문 대문자 라벨, 번호 마커 쓰지 않는다.

### 시각 규칙

기존 디자인 토큰(`--ink`, `--muted`, `--line`, `--blue`, `--soft`, `--surface`, `--paper`)을 그대로 쓰고, 상태 색 3개만 추가한다: `--good:#1c6b47`, `--watch:#8a5a12`, `--bad:#b3261e`. 각 배경은 같은 색의 연한 틴트(예: `color-mix(in srgb, var(--good) 10%, white)`).

- 이 섹션에서 공들이는 한 곳은 자동 점검표다. 각 행 왼쪽에 상태 배지(글자 "양호/주의/경고/자료 없음", 색만으로 구분하지 않음, 고정 폭 4em, 둥근 모서리 4px), 가운데 라벨(굵게, 고정 폭 8em), 오른쪽 값(숫자 tabular-nums). 행 사이는 `--line` 1px 구분선. 행에 hover나 등장 애니메이션 넣지 않는다. `detail`은 행의 `title`이 아니라 값 아래 작은 회색 글씨(12px)로 보여준다.
- AI 영역은 조용하게: 카드 테두리나 그림자 없이 위쪽 구분선 하나로 자동 점검과 나눈다. 핵심 논리는 17px, 줄 간격 1.6, 최대 70ch. 근거와 리스크는 넓은 화면에서 2열, 900px 이하에서 1열. 리스트는 기본 불릿.
- "이럴 때 다시 본다" 목록만 왼쪽 3px `--watch` 선으로 구분한다.
- stale 안내는 `--watch` 틴트 배경 한 줄.
- 메타 정보(관점, 확신도, 작성일)는 쉼표로 잇고 `--muted` 13px.
- 버튼은 기존 `.secondary` 스타일 재사용.
- 키보드 포커스는 기존 스타일 유지, 620px 이하 모바일에서 점검 행은 배지와 라벨을 한 줄, 값을 다음 줄로.

### 스크립트 (`web/static/thesis.js`)

- 순수 함수(문구 변환, 상태 판정, 렌더 데이터 만들기)는 `module.exports`로 내보내 node 테스트에서 검증한다.
- DOM 생성은 `textContent`만 사용 (`innerHTML` 금지, AI 결과는 신뢰할 수 없는 텍스트).
- checkup과 thesis를 각각 따로 fetch한다. 스크립트 태그는 `stock.html` 하단 목록에 `?v=1`로 추가.

## 4. 테스트와 완료 증거

- `tests/test_checkup.py`: 각 항목의 good/watch/bad/none 경계, 분기 간격 70~110일 밖이면 none, 비USD 통화 표시, value 실패 시 PER만 none.
- `tests/test_thesis.py`: subprocess를 mock해서 성공 저장, `is_error`, structured_output 없음, timeout, 실행 파일 없음, 스키마 위반(enum, 길이), 엠 대시/가운뎃점 치환, 동시 실행 409, POST same_origin 거부, stale 판정, 깨진 파일 처리. 실제 `claude`는 테스트에서 실행하지 않는다.
- `tests/thesis_ui.js` + 이를 실행하는 python 테스트: 상태별 렌더(없음, 있음, 작성 중, 실패, stale), position/conviction 문구.
- 전체 테스트 통과: `.venv/bin/python -m unittest discover tests` 결과를 보고.
- README에 "투자 논리" 절 추가: 자동 점검 기준표, AI 작성 방식(`claude -p`, 웹 검색 허용, 저장 위치, CLAUDE_BIN), 투자 권유 아님.
- 완료 보고: 변경 파일 목록, 테스트 결과 원문 요약, 설계와 다르게 한 부분과 이유.
