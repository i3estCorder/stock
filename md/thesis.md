# 투자 논리

종목 상세 화면(`/stocks/{symbol}`)의 "투자 논리" 섹션과, 관심종목 화면의 일정 표와 연결 표를 다룬다. 공통 규칙은 [README.md](README.md)에 있다.

섹션은 두 부분이다.

1. 자동 점검: 앱 데이터로 매일 계산하는 점검표. 재무 데이터가 있는 모든 종목에 나온다.
2. AI 투자 논리: 버튼을 누르면 서버가 `claude -p`로 작성해 저장하고, 저장본을 카드로 보여 준다.

관련 파일: `scripts/checkup.py`, `scripts/thesis.py`, `web/stocks.py`, `web/static/thesis.js`, `web/static/relations.js`, `web/static/stocks.js`, `web/templates/stock.html`, `web/templates/stocks.html`.

## 1. 자동 점검 (`scripts/checkup.py`)

### checks(summary, value)

- `summary`는 `fundamentals.load(symbol)` 결과다(국내는 [korea.md](korea.md)의 같은 모양 결과). `value`는 `fairvalue.estimate` 결과다.
- 반환: `dict(basis, items)`. basis는 사용한 최근 분기 말이고, 없으면 None이다.
- 항목: key, label, status, value, detail.
- status는 `good`, `watch`, `bad`, `none`이다. 화면 문구는 "양호", "주의", "경고", "자료 없음"이다.
- 전 분기 비교는 두 분기 말 차이가 70~110일일 때만 한다. 아니면 그 항목은 none이다.

| key | label | 계산 |
|---|---|---|
| revenue_qoq | 분기 매출 | 최근 분기 매출, 전 분기 대비 증감률 |
| growth_pace | 성장 속도 | 최근 전 분기 대비 증감률과 직전 분기의 증감률 비교. 분기 3개가 연속하지 않으면 none |
| margin | 영업이익률 | 최근 분기 영업이익 / 매출, 전 분기 대비 %p 변화 |
| per_vs_sector | 섹터 대비 PER | `value['methods']`의 per 항목 own과 median. 적자면 none과 "순손실이라 PER을 계산하지 않습니다." |
| free_cash | 잉여현금흐름 | 최근 회계연도 free_cash, 흑자 연수 / 값 있는 연수 |

판정 경계는 루트 README의 "투자 논리" 표와 같다.

- value 문구 예: "54.2B, 전 분기 대비 +30.8%", "11.5배, 섹터 중앙값 30.3배".
- 금액은 USD면 10억 단위 소수 1자리와 B다. KRW면 1조 이상은 "x.x조원", 그 아래는 "x,xxx억원"이다.
- detail은 판정 기준 한 줄이다. 값 아래에 작은 회색 글씨로 보여 준다.

### triggers(summary, triggers, price, per)

저장된 논리의 triggers를 최신 분기에 대해 평가한다. AI를 다시 돌리지 않아도 매일 최신 데이터로 다시 평가된다.

- metric: `revenue`, `revenue_qoq`, `revenue_yoy`, `operating_margin`, `price`, `per`.
- 단위:
  - revenue는 USD 10억 또는 KRW 억원이다.
  - 비율은 % 숫자다(60%는 60).
  - price는 USD 달러 또는 KRW 원이다. per는 배다.
- 전 분기 비교는 위 연속 분기 규칙을 따른다. revenue_yoy는 분기 행의 전년 대비 값을 쓴다. per는 checks()와 같은 출처를 쓴다.
- 결과 항목: key `trigger_{i}`, label은 조건 문장, status는 걸리면 bad, 아니면 good, 값이 없으면 none.
- value는 "현재 값, 기준 값"이다. 비율은 소수 첫째 자리, 매출은 통화별 금액 포맷, 주가는 통화 포맷, PER은 "12.3배"로 쓴다.

### API

`GET /api/stocks/{symbol}/checkup`:

- 응답은 checks 결과에 `triggers` 목록을 더한 것이다. 저장된 논리가 없거나 읽지 못하면 triggers는 빈 목록이다.
- 재무 오류 처리는 `fundamentals_api`와 같다: Unavailable은 404, 그 외는 503.
- value 계산이 실패해도 PER 항목만 none으로 두고 나머지를 반환한다.

## 2. AI 투자 논리 (`scripts/thesis.py`)

### 저장 형식

- 위치: `data/thesis/{SYMBOL}.json`. `data/`는 git에서 제외된다.
- 쓰기는 임시 파일에 쓴 뒤 `os.replace`로 바꾼다.
- 필드:
  - 붙이는 값: symbol, written(작성일), basis(checkup basis), source("ai"), peers_used.
  - AI가 쓰는 값(스키마): position, conviction, statement, pillars, risks, exits, changes, triggers, related, catalysts.
- 예전 파일에 없는 필드(changes, triggers, related, peers_used)는 읽을 때 빈 목록으로 채운다.

### 스키마

`additionalProperties:false`, 모든 필드 필수.

| 필드 | 형식 |
|---|---|
| position | long, short, avoid |
| conviction | high, medium, low |
| statement | 문자열 |
| pillars, risks | 문자열 3~5개 |
| exits | 문자열 1~4개 |
| changes | 문자열 0~4개 |
| triggers | 0~4개. metric, op(below, above), value(number), text |
| related | 0~6개. name, symbol(빈 문자열 허용), relation, note |
| catalysts | 0~5개. when, event, note |

결과 정제(clean):

- 스키마 필드와 enum을 확인한다.
- 문자열 앞뒤 공백을 지운다. 엠 대시는 하이픈, 가운뎃점은 쉼표로 바꾼다.
- number는 유한한 숫자만 받고 bool은 받지 않는다.

### 실행

- `start(symbol)`: 이미 작성 중이면 False. 아니면 백그라운드 스레드로 generate를 돌린다.
  - 동시에 한 종목만 실행한다(모듈 lock과 상태 dict).
  - 상태는 메모리에만 둔다: idle, running, failed(오류 문구 포함).
- 명령: 리스트 인자, shell 금지, stdin으로 프롬프트, timeout 600초.

```
<claude> -p --settings {"disableAllHooks":true} --safe-mode --tools WebSearch,WebFetch --allowedTools WebSearch WebFetch --output-format json --json-schema <스키마>
```

- `claude` 경로는 `CLAUDE_BIN`, `shutil.which('claude')`, `~/.local/bin/claude` 순으로 찾는다. launchd 서버는 PATH가 짧기 때문이다.
- cwd는 `tempfile.gettempdir()`다. 프로젝트 CLAUDE.md와 graphify 규칙이 섞이지 않게 하기 위해서다.
- 출력의 `is_error`가 참이거나 `structured_output`이 없으면 실패다.
  - 실패 문구는 사람이 읽을 수 있게 쓴다. 예: "Claude 실행 파일을 찾지 못했습니다.", "작성 시간이 10분을 넘었습니다."
  - stderr 원문은 로그에만 남긴다.

### 프롬프트 데이터

- fundamentals(per_share_data 제외, 최근 5년과 8분기), fairvalue, peers.standing, checkup, 오늘 날짜, 현재가.
- `previous`: 이전 논리의 written, basis, position, conviction, statement, pillars, exits, related.
- `peers`: 연관 종목의 저장된 논리(6절).
- 국내 종목: 국내 종목이라는 사실, 통화, 출처(네이버 또는 DART), consensus를 넣는다. 국내 업종 순위는 `KOREA_GROUPS`로 만든다.

### 프롬프트 지시 요지

- 근거는 앱 데이터가 우선이다. 웹 검색은 최근 실적, 가이던스, 발표 예정일, 제품과 사업 이슈 확인에만 쓴다. 국내 종목은 DART, KIND, 증권사 리포트 요약, 국내 언론을 찾는다.
- 논리는 반증 가능해야 한다. exits는 숫자 조건으로 쓴다.
- 확인하지 못한 것은 "확인 안 됨"이라고 쓴다. 지어내지 않는다. 추정한 날짜에는 "(추정)"을 붙인다.
- triggers에는 exits 가운데 위 지표로 확인할 수 있는 조건만 넣는다. 가이던스처럼 아직 발표되지 않은 값과 비교하는 조건은 넣지 않는다.
- changes에는 이전 논리와 비교해 강해짐, 약해짐, 유지를 밝힌다. 이전 논리가 없으면 빈 목록이다.
- related에는 확인한 회사만 비중 순으로 넣는다. symbol은 확실할 때만 쓴다.
- 엠 대시, 가운뎃점, 화살표, 투자 권유 문구를 쓰지 않는다.

### API

`GET /api/stocks/{symbol}/thesis` 응답:

```json
{"state":"idle|running|failed", "error":null, "thesis":{...}, "latest":"2026-09-03", "stale":false,
 "mentioned_by":[...], "basis_symbol":"000660", "basis_name":"SK하이닉스"}
```

- latest는 현재 checkup basis다. stale은 저장본 basis보다 latest가 늦을 때 true다.
- 파일이 깨졌으면 thesis는 null이고 error는 "저장된 투자 논리를 읽지 못했습니다. 다시 써 주세요."다.
- basis_symbol과 basis_name은 ADR 원주 기준일 때만 있다(8절).

`POST /api/stocks/{symbol}/thesis`:

- `same_origin(request)`을 확인한다.
- 시작하면 202와 위 응답을 준다. 이미 작성 중이면 409 "이미 작성하고 있습니다."를 준다.
- 재무가 없는 종목은 404다.

두 라우트 모두 `NO_STORE` 헤더를 쓴다.

### 화면

위치: `.stock-main`의 가격 차트 다음, 분기 실적 앞(`#thesis-section`).

- 상태별:
  - 저장본 없음: "아직 작성한 투자 논리가 없습니다. 버튼을 누르면 1~3분 안에 작성합니다." 버튼은 "AI로 투자 논리 쓰기"다.
  - 저장본 있음: 버튼은 "다시 쓰기"다.
  - 작성 중: 버튼을 막고 `role="status"` 안내를 보여 준다. 5초마다 다시 확인하고, `document.hidden`이면 멈춘다.
  - 실패: `role="alert"`로 오류를 보여 준다. 이전 저장본은 그대로 둔다.
  - 자동 점검 실패: 점검 영역에만 오류를 보여 주고, AI 영역은 따로 동작한다.
  - 재무 없음(404): 섹션 전체를 숨긴다.
- 카드 순서:
  1. 메타 줄: 관점, 확신도, 작성일, 분기 기준
  2. 참고한 다른 투자 논리
  3. stale 안내
  4. 핵심 논리
  5. 지난번과 달라진 점
  6. 근거, 리스크
  7. 관련 회사
  8. 다른 투자 논리에서 언급
  9. 이럴 때 다시 본다
  10. 일정
  11. 이전 논리 n개(details)
- 문구 대응:
  - position: long "매수 관점", short "매도 관점", avoid "관망".
  - conviction: "확신도 높음, 보통, 낮음".
- 시각 규칙:
  - 상태 색은 `--good:#1c6b47`, `--watch:#8a5a12`, `--bad:#b3261e`이고 배경은 각 색의 연한 틴트다.
  - 점검 행: 상태 배지(글자 포함, 4em), 라벨(굵게, 8em), 값(tabular-nums). 행 사이에 1px 선을 둔다.
  - AI 영역: 카드 테두리 없이 위쪽 구분선 하나로 나눈다.
  - 글자: 핵심 논리 15px 굵기 500 최대 70ch, 소제목 14px, 목록 14px, 메타 13px 회색.
  - 근거와 리스크는 900px 이하에서 1열이다.
  - "이럴 때 다시 본다"는 왼쪽 3px `--watch` 선으로 구분한다.
  - 620px 이하에서는 점검 행의 값을 다음 줄로 내린다.

## 3. 이력

- 저장 직전에 기존 파일이 읽히면 `data/thesis/history/{SYM}/{written}.json`으로 옮긴다.
  - 이름이 겹치면 `-2`, `-3`을 붙인다.
  - 종목마다 최근 20개만 남긴다.
  - 기존 파일을 읽지 못하면 보관하지 않고 덮어쓰며 로그를 남긴다.
- `GET /api/stocks/{symbol}/thesis/history`: 최신순으로 written, basis, position, conviction, statement를 준다. 읽지 못한 파일은 건너뛴다.
- 화면:
  - 메타 줄에 확신도 변화를 붙인다. 예: "확신도 보통에서 높음으로 (2026-12-12 대비)", 같으면 "확신도 유지".
  - 카드 아래 `<details>` "이전 논리 n개"는 기본으로 접혀 있다. 인쇄에서는 숨긴다.

## 4. 관심종목 일정

`GET /api/watchlist/catalysts`:

- 관심종목 가운데 투자 논리가 있는 종목의 catalysts를 모은다. 국내 종목도 포함한다.
- 항목: symbol, name, when, event, note, estimated. estimated는 when에 "(추정)"이 있는지 여부다.
- when 앞부분의 YYYY-MM-DD 또는 YYYY-MM으로 정렬한다.
  - 날짜가 오늘보다 앞이면 뺀다. 월만 있으면 이번 달보다 앞일 때만 뺀다.
  - 날짜를 읽지 못한 항목은 맨 뒤에 "날짜 미정"으로 둔다.

화면(관심종목 섹션 아래 "다가오는 일정"):

- 열: 시기, 종목(상세 링크), 이벤트, 메모.
- 비어 있으면 "투자 논리를 쓴 관심종목의 일정이 여기에 모입니다."를 보여 준다.
- 관심종목을 넣거나 빼면 바로 다시 불러온다. 390px에서 가로로 넘치지 않아야 한다.

## 5. 관련 회사

- relation 문구: customer "고객사", supplier "공급사", competitor "경쟁사", partner "협력사", target "인수 대상", acquirer "인수자".
- relation은 이 종목 입장에서 상대 회사가 무엇인지를 뜻한다.
- 저장할 때 정규화(`normalize_related`):
  - symbol을 stock_search catalog로 확인한다. 없으면 이름이 정확히 같은 종목으로 채우고, 그래도 없으면 빈 문자열이다.
  - catalog 캐시가 비어 있으면 정규식을 통과한 symbol은 그대로 두고 이름 매칭만 건너뛴다.
  - 자기 자신은 빼고, 같은 symbol은 첫 항목만 남긴다. 외부 요청은 하지 않는다.
- 카드의 "관련 회사" 목록:
  - 각 줄은 관계 칩, 이름, 근거 순서다.
  - 관계 칩은 점검 상태 칩과 같은 padding과 모양이다.
  - 이름은 굵게(600) 쓰고, symbol이 있으면 링크로 만든다. 근거는 한 단계 흐린 색이다.
  - 관심종목이면 "관심종목" 표시를 붙인다.
- 역방향 `mentioned_by`:
  - 대상은 `data/thesis/*.json` 전체에서 이 종목을 related로 언급한 논리다.
  - 항목: symbol, name, relation, note, written. 읽지 못하는 파일은 건너뛴다.
  - 문구는 기준 회사가 드러나게 쓴다. 예: "마이크론 테크놀로지 투자 논리에서 이 종목을 고객사로 언급". 조사 "로"와 "으로"는 받침에 맞춘다.
- 관심종목 연결 `GET /api/watchlist/links`:
  - 관심종목 두 종목이 어느 방향이든 related로 이어진 경우만 보여 준다.
  - 같은 쌍이 양쪽 논리에 다 있으면 한 줄로 합친다. 관계와 근거는 짝을 맞춰 세로로 정렬한다.
  - 화면은 "다가오는 일정" 아래의 "관심종목 연결" 표다. 열은 종목, 관계, 상대 종목, 근거다.
  - 비어 있으면 "투자 논리에서 서로 언급한 관심종목이 아직 없습니다."를 보여 준다. 관심종목을 바꾸면 다시 불러온다.
- 인쇄에도 관련 회사가 나온다.

## 6. 연관 종목 맥락 (`peer_context`)

작성할 때 이미 저장된 다른 종목의 논리를 `peers`로 넘긴다. 추가 AI 호출은 없고, graphify는 쓰지 않는다.

- 대상: 저장된 논리가 있는 종목 가운데 다음 순서로 최대 6개를 고른다.
  1. 이전 논리의 related
  2. 이 종목을 언급한 논리(mentions)
  3. 관심종목
- 자기 자신은 빼고, ADR과 원주는 같은 회사로 본다. 읽지 못하는 파일은 건너뛴다.
- 항목:
  - 식별: symbol, name, 들어온 경로와 relation
  - 논리: written, conviction, position
  - 내용: statement(300자), risks와 exits(각 200자)
  - related: name, symbol, relation만
- 지시:
  - peers는 오래됐을 수 있으니 사실 확인은 앱 데이터와 웹 검색을 우선한다.
  - 함께 노출된 위험이 있으면 근거나 risks에 반영한다.
  - 실제로 관련된 회사는 related에 넣고, 내용을 그대로 옮기지 않는다.
- `peers_used`(`reflected_peers`): 넘긴 peers 가운데 결과에 실제로 반영된 종목만 저장한다.
  - 결과 related에 있는 종목은 반영된 것이다. ADR 대응도 포함한다.
  - statement, pillars, risks, exits, changes에 symbol이나 회사 이름이 나오는 종목도 반영된 것이다.
  - 하나도 없으면 빈 목록이다.
- 화면: 메타 줄 아래 "참고한 다른 투자 논리: MU"를 링크로 보여 준다. 빈 목록이면 숨긴다.

## 7. 같은 회사 판단 (`company_aliases`)

- catalog에서 자동으로 만든다. 하드코딩하지 않는다.
- 이름에서 "(ADR)"를 뗀 값이 코스피나 코스닥 종목명과 정확히 같으면 같은 회사다.
- 현재 대응: SKHY와 000660, KEP와 015760, KT와 030200, LPL과 034220, SKM과 017670.
- 쓰는 곳: 관심종목 연결, "관심종목" 표시, mentioned_by, peer_context, peers_used.
- 링크는 저장된 symbol 그대로 둔다.

## 8. ADR 원주 기준

국내 원주가 있는 ADR은 투자 논리와 자동 점검을 원주 기준으로 처리한다. 회사 하나에 논리 파일 하나만 둔다.

- API:
  - `GET`과 `POST /api/stocks/SKHY/thesis`는 000660 기준이다. 읽기, 작성, 상태, 409, 저장 파일(`data/thesis/000660.json`)이 모두 같다.
  - 응답에 `basis_symbol`과 `basis_name`을 넣는다.
  - `GET /api/stocks/SKHY/checkup`은 000660의 원화 재무로 계산한다.
- 화면:
  - 섹션 설명 아래에 "국내 원주 SK하이닉스(000660)의 재무와 투자 논리를 보여 줍니다."를 둔다. 000660은 링크다.
  - 금액은 원화 그대로이고 ADR 가격과 섞지 않는다. 000660에서 작성 중이면 SKHY에서도 "작성 중"이다.
- 원주가 없는 ADR과 일반 미국 종목은 그대로다. 재무가 없으면 404다. SKHY의 분기 실적 등 다른 재무 섹션은 범위 밖이다.

## 9. 관심종목 논리 점검

관심종목 화면에서 어느 종목의 투자 논리를 다시 봐야 하는지 한 번에 보여 준다. 새 계산은 없다. 자동 점검(1절)과 저장된 논리 상태(2절)를 모은다.

### API: `GET /api/watchlist/theses`

- `checkup_api`의 계산을 함수 하나(예: `checkup_report(stock)`)로 빼고, 종목 화면 API와 이 API가 같이 쓴다. 결과는 지금과 같아야 한다.
- 관심종목마다 `thesis_stock`으로 기준 종목을 정한다(ADR은 원주). 같은 기준 종목이 두 번 나오면 첫 항목만 둔다.
- 현재가가 필요한 trigger(price, per)가 있는 종목은 `quotes`를 한 번에 모아 부른다.
- 한 종목이 실패해도 나머지는 반환한다. 실패한 종목은 `error`에 사람이 읽을 문구를 넣는다.
- 항목 필드:
  - 종목: `symbol`(관심종목 기호), `name`, `basis_symbol`
  - 논리: `has_thesis`, `written`, `position`, `conviction`, `basis`, `latest`, `stale`
  - 경고: `trigger_bad`(걸린 조건 목록. label과 value), `trigger_count`, `check_bad`(경고인 자동 점검 목록. label과 value)
  - `check_bad`에는 섹터 대비 PER(per_vs_sector)을 넣지 않는다. 밸류에이션은 논리를 쓸 때 이미 반영하고, 실적이 바뀌지 않아도 계속 경고로 남기 때문이다.
  - `level`: `alert`, `stale`, `ok`, `none`, `error` 가운데 하나
- level 규칙:
  - 걸린 조건이나 경고인 자동 점검이 있으면 alert
  - 아니고 stale이면 stale
  - 저장된 논리가 없으면 none. 재무가 없는 종목(Unavailable)도 논리가 없으면 error가 아니라 none이다.
  - 논리가 있는데 재무를 가져오지 못했거나, 논리가 없어도 Unavailable이 아닌 실패면 error다.
  - 그 밖은 ok
- 정렬: alert, stale, ok, none, error 순서. 같은 level 안에서는 관심종목 순서를 지킨다.
- `NO_STORE` 헤더를 쓴다.

### 화면 (stocks.html)

관심종목 표 바로 아래, "다가오는 일정" 위에 "투자 논리 점검" 섹션을 둔다.

- 첫 줄 요약: "경고 n개 종목, 새 실적 반영 안 됨 n개 종목". 둘 다 0이면 "다시 볼 투자 논리가 없습니다."
- 표의 열은 종목(상세 링크), 상태, 내용, 작성이다.
  - 상태 칩: alert "경고", stale "새 실적", ok "이상 없음", none "논리 없음", error "확인 실패". 색은 자동 점검 칩과 같다(alert는 bad, stale은 watch, ok는 good, none과 error는 회색). 상태 색 변수는 `:root`에 둔다.
  - 내용:
    - alert는 걸린 조건과 경고인 자동 점검을 줄마다 "label: value"로 쓴다.
    - stale은 "새 분기 실적({latest})이 반영되지 않았습니다."
    - none은 "투자 논리를 쓰면 조건을 매일 점검합니다." 재무가 없는 종목은 "재무 자료가 없어 자동 점검을 하지 않습니다."
    - error는 오류 문구.
  - 작성: "2026-12-12, 매수 관점, 확신도 보통". 논리가 없으면 비운다.
  - ADR 종목은 종목 칸에 "원주 000660 기준"을 작게 붙인다.
- 처음에는 "불러오는 중"을 보여 주고 따로 fetch한다. 관심종목 표를 막지 않는다.
- 관심종목을 넣거나 빼면 일정 표와 같이 다시 불러온다.
- 관심종목이 비어 있으면 섹션을 숨긴다.
- 390px에서 가로로 넘치지 않는다. 표는 기존 matches-table 모양을 쓴다.

## 검증 포인트

- `/api/watchlist/theses`의 MU 항목 trigger_bad와 check_bad가 `/api/stocks/MU/checkup`의 bad 항목과 같다. SKHY 항목은 000660 기준이다.
- `/api/stocks/MU/checkup`의 items와 triggers를 최신 분기 수치와 직접 계산해 대조한다.
- 예전 형식 파일(MRVL, GOOGL)이 화면에서 그대로 읽힌다.
- 깨진 thesis 파일이나 history 파일이 있어도 API가 실패하지 않는다.
- `../`나 이상한 문자를 넣은 종목 코드로 `data/thesis` 밖에 접근할 수 없다.
- 인쇄 미리보기에서 이전 논리 목록은 숨겨지고 관련 회사는 나온다.
- SKHY 화면에 000660 논리와 원화 점검이 나온다. MU와 SKHY가 관심종목 연결 표에서 이어진다.

## 검증에서 고친 것

- MU 저장본에 아직 발표되지 않은 가이던스와 비교하는 trigger가 있었다. 데이터에서 지우고 프롬프트 지시를 보강했다.
- 조건 점검 value의 숫자가 "80.6782%"처럼 나왔다. 통화와 단위별 포맷으로 바꿨다.
- 관심종목을 넣거나 빼도 일정 표가 새로고침 전까지 그대로였다. 바로 다시 불러오게 했다.
- 역방향 문구가 관계 방향을 오해하게 읽혔다. 기준 회사 이름과 조사 처리를 넣었다.
- SKHY와 000660이 다른 회사로 취급돼 연결과 언급이 비었다. company_aliases를 추가했다.
- peers_used에 관련 없는 관심종목(TSLA 등)이 남았다. 반영된 종목만 저장하게 했다. 000660은 ['MU']로 다시 계산했다.
- SKHY 작성이 SEC 재무가 없어 404로 끝났다. 8절의 원주 기준으로 바꿨다.
