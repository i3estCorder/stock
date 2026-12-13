명령 시작 전에 clear를 먼저 실행한다.

# 투자 논리 이력, 조건 점검, 일정 달력

기존 투자 논리 기능(scripts/thesis.py, scripts/checkup.py, web/stocks.py, web/static/thesis.js, md/spec-thesis.md)을 확장한다. 기존 규칙은 그대로 지킨다: textContent만 사용, 원자적 저장(os.replace), 동시에 하나만 작성, 긴 대시와 가운뎃점 치환.

## 1. 투자 논리 이력

### 저장
- 새 논리를 저장하기 직전에, 기존 `data/thesis/{SYM}.json`이 읽히면 `data/thesis/history/{SYM}/{written}.json`으로 옮긴다. 같은 이름이 있으면 `{written}-2.json`, `-3`처럼 붙인다.
- 종목마다 최근 20개만 남기고, 오래된 것부터 지운다.
- 기존 파일을 읽지 못하면 보관하지 않고 덮어쓴다. 이 경우 로그를 남긴다.

### 작성 프롬프트
- 이전 논리가 있으면 그 내용을 프롬프트 데이터에 `previous`로 넣는다: written, basis, position, conviction, statement, pillars, exits.
- 지시: 이전 논리와 비교해 달라진 점을 `changes`에 쓴다. 각 항목에는 강해짐, 약해짐, 유지 중 하나를 문장으로 밝힌다. 이전 논리가 없으면 빈 목록으로 둔다.

### 스키마 추가
- `changes`: 문자열 0~4개.
- 예전에 저장된 파일에는 changes와 triggers가 없다. status()에서 빈 목록으로 채워서 읽는다. MU, MRVL, GOOGL 파일이 계속 읽혀야 한다.

### API
- `GET /api/stocks/{symbol}/thesis/history`: 보관된 논리 목록을 최신순으로 준다. 항목: written, basis, position, conviction, statement.
- 읽지 못한 파일은 건너뛴다.

### 화면 (투자 논리 카드)
- 이전 논리가 있으면 메타 줄에 확신도 변화를 붙인다. 예: "확신도 보통에서 높음으로 (2026-12-12 대비)". 같으면 "확신도 유지".
- changes가 있으면 근거 위에 "지난번과 달라진 점" 목록을 둔다.
- 카드 아래에 `<details>` "이전 논리 n개"를 둔다. 펼치면 각 항목의 날짜, 입장, 확신도, 요지를 보여 준다. 기본은 접힌 상태다.
- 인쇄할 때는 details를 숨긴다.

## 2. 조건 자동 점검

### 스키마 추가
`triggers`: 0~4개. 각 항목의 필드:
- metric: `revenue`, `revenue_qoq`, `revenue_yoy`, `operating_margin`, `price`, `per` 중 하나.
- op: `below` 또는 `above`.
- value: 숫자.
- text: 사람이 읽는 조건 문장.

단위:
- revenue는 10억 달러(B).
- revenue_qoq, revenue_yoy, operating_margin은 % 숫자다. 60%는 60으로 쓴다.
- price는 달러, per는 배.

clean()이 number 타입을 처리하게 한다. 유한한 숫자만 받고 bool은 받지 않는다.

### 프롬프트
- exits 가운데 위 지표로 확인할 수 있는 조건만 triggers로도 쓴다.
- 확인할 수 없는 조건(가이던스 등)은 넣지 않는다.

### 평가
- `checkup.triggers(summary, triggers, price, per)`를 추가한다.
- 최신 분기에 대해 평가한다:
  - 전 분기 비교는 기존 consecutive 규칙을 따른다.
  - revenue_yoy는 분기 행에 이미 있는 전년 대비 값을 쓴다. 필드 이름은 fundamentals.py에서 확인한다. 그 값이 비교 불가이면 계산하지 않는다.
  - per는 checks()와 같은 출처를 쓴다.
  - price는 현재가를 쓴다.
- 결과 항목: key `trigger_{i}`, label = text, status. 조건에 걸리면 bad, 아니면 good, 값이 없으면 none. value에는 "현재 값, 기준 값"을 쓴다.

### API
- `GET /api/stocks/{symbol}/checkup` 응답에 `triggers` 목록을 추가한다.
- 저장된 논리가 없거나 읽지 못하면 빈 목록을 준다.

### 화면
- 자동 점검 표 아래에 "투자 논리 조건" 소제목과 같은 형식의 행을 둔다.
- 목록이 비어 있으면 이 부분을 숨긴다.
- AI를 다시 돌리지 않아도 매일 최신 데이터로 다시 평가된다.

## 3. 관심종목 일정 달력

### API
`GET /api/watchlist/catalysts`:
- 관심종목 가운데 투자 논리가 있는 종목의 catalysts를 모은다.
- 항목: symbol, name, when, event, note, estimated. estimated는 when에 "(추정)"이 있는지 여부다.

정렬과 거르기:
- when의 앞부분에서 YYYY-MM-DD 또는 YYYY-MM를 읽어 시간순으로 정렬한다.
- 읽은 날짜가 오늘보다 앞이면 뺀다. 월만 있으면 이번 달보다 앞일 때만 뺀다.
- 날짜를 읽지 못한 항목은 맨 뒤에 둔다. 이 항목은 화면에 "날짜 미정"으로 표시한다.

### 화면 (stocks.html 관심종목 섹션 아래)
- "다가오는 일정" 표를 둔다. 열은 시기, 종목, 이벤트, 메모다. 종목은 상세 화면 링크로 연결한다.
- 비어 있으면 "투자 논리를 쓴 관심종목의 일정이 여기에 모입니다." 문구를 보여 준다.
- 디자인은 기존 matches-table과 맞춘다. 390px 화면에서 가로로 넘치지 않아야 한다.

## 공통
- 테스트를 추가한다:
  - number 정제
  - 예전 파일 호환
  - 보관 파일 이름 충돌과 20개 제한
  - triggers 평가(각 metric, 값 없음, 비연속 분기)
  - 일정 정렬, 지난 일정 제외, 날짜 미정
- 전체 테스트를 통과시킨다.
- CSS나 JS를 바꾸면 캐시 버전을 올린다. style.css는 chart78로 올린다.
- README의 투자 논리 절에 세 기능을 짧게 추가한다.
- 헤드리스로 다음 스크린샷을 찍고 경로를 보고한다:
  - MU 상세: 조건 행, 이전 논리 펼침
  - 관심종목 화면: 일정 표, 데스크톱과 390px
- 실제 AI 작성 확인: MU로 한 번 실행해서 changes와 triggers가 채워지고 이전 파일이 history로 옮겨지는지 본다.
